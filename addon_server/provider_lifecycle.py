"""Offline provider incident classification. No network or routing side effects."""
from dataclasses import dataclass
from enum import Enum


class Incident(str, Enum):
    HEALTHY = "healthy"
    TRACK_UNAVAILABLE = "track_unavailable"
    ENDPOINT_UNAVAILABLE = "endpoint_unavailable"
    ACCESS_DENIED = "access_denied"
    RATE_LIMITED = "rate_limited"
    UPSTREAM_FAILURE = "upstream_failure"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Observation:
    stage: str
    status: int | None = None
    transport_failure: bool = False
    validated: bool = False


def classify(observation: Observation) -> Incident:
    """Classify evidence, not inferred causes; never infer credential expiry."""
    if observation.stage not in {"manifest", "search", "stream"}:
        return Incident.UNKNOWN
    status = observation.status
    if observation.transport_failure:
        return Incident.UPSTREAM_FAILURE if status is None else Incident.UNKNOWN
    if type(status) is not int:
        return Incident.UNKNOWN
    if status in {401, 403}:
        return Incident.ACCESS_DENIED
    if status == 429:
        return Incident.RATE_LIMITED
    if 500 <= status <= 599:
        return Incident.UPSTREAM_FAILURE
    if status in {404, 410}:
        return (Incident.TRACK_UNAVAILABLE if observation.stage == "stream"
                else Incident.ENDPOINT_UNAVAILABLE)
    if 200 <= status <= 299 and observation.validated:
        return Incident.HEALTHY
    return Incident.UNKNOWN


class ProviderState(str, Enum):
    AVAILABLE = "available"
    DEGRADED = "degraded"
    SUSPENDED = "suspended"
    RECOVERING = "recovering"
    DISABLED = "disabled"


def transition(state: ProviderState, event: str) -> ProviderState:
    """Pure lifecycle transitions; caller must establish evidence and authority.

    Recovery success means full qualification, not a single HTTP success.
    Unknown events fail closed by retaining state.
    """
    if event == "operator_disable":
        return ProviderState.DISABLED
    if state == ProviderState.DISABLED:
        return ProviderState.SUSPENDED if event == "operator_enable" else state
    if event == "confirmed_incident":
        return ProviderState.SUSPENDED
    if state == ProviderState.AVAILABLE and event == "degraded_evidence":
        return ProviderState.DEGRADED
    if state == ProviderState.DEGRADED and event == "qualified_success":
        return ProviderState.AVAILABLE
    if state == ProviderState.SUSPENDED and event == "authorized_recovery_due":
        return ProviderState.RECOVERING
    if state == ProviderState.RECOVERING:
        if event == "qualified_success":
            return ProviderState.AVAILABLE
        if event == "recovery_failed":
            return ProviderState.SUSPENDED
    return state


def normal_routing_allowed(state: ProviderState) -> bool:
    return state in {ProviderState.AVAILABLE, ProviderState.DEGRADED}


@dataclass(frozen=True)
class ProbeEvidence:
    """One completed authorized validation cycle, not an individual retry.

    Caller must deduplicate cycles and establish fresh distinct recording
    references. No raw identifiers, URLs or credentials belong here.
    """
    cycle: int
    incident: Incident
    fresh_distinct_track_failures: int = 0


def suspension_event(evidence: tuple[ProbeEvidence, ...]) -> str:
    """Evaluate the last three distinct consecutive validation cycles.

    Input must be chronological and scoped to one provider instance and
    configuration generation. Rate limits require a separate Retry-After
    gate; they are not evidence of a server outage.
    """
    if not evidence:
        return "unknown"
    recent = evidence[-3:]
    if any(type(e.cycle) is not int or e.cycle < 0 for e in recent):
        return "unknown"
    if any(a.cycle >= b.cycle for a, b in zip(recent, recent[1:])):
        return "unknown"
    last = recent[-1]
    if last.incident in {Incident.HEALTHY, Incident.UNKNOWN, Incident.RATE_LIMITED}:
        return "unknown"
    if last.incident == Incident.ACCESS_DENIED:
        return "confirmed_incident"  # stop normal access; cause not inferred
    def eligible(e):
        return (e.incident in {Incident.ENDPOINT_UNAVAILABLE, Incident.UPSTREAM_FAILURE}
                or (e.incident == Incident.TRACK_UNAVAILABLE
                    and type(e.fresh_distinct_track_failures) is int
                    and e.fresh_distinct_track_failures >= 2))
    if len(recent) == 3 and all(eligible(e) for e in recent):
        return "confirmed_incident"
    return "degraded_evidence" if eligible(last) else "unknown"


@dataclass(frozen=True)
class RecoveryPlan:
    reason: str
    not_before: int | None = None


def plan_recovery(state: ProviderState, incident: Incident, *, now: int,
                  failed_cycles: int, authorized: bool,
                  retry_after_seconds: int | None = None) -> RecoveryPlan:
    """Offline scheduling recommendation only, never dispatch or grant access.

    Caller supplies trusted time, durable failure count and current permission.
    Retry-After must be validated and normalized by the future collector.
    """
    max_time = 253402300799
    if (type(now) is not int or not 0 <= now <= max_time
            or type(failed_cycles) is not int or not 0 <= failed_cycles <= 1000000
            or not isinstance(incident, Incident)):
        return RecoveryPlan("invalid_evidence")
    if state is not ProviderState.SUSPENDED or authorized is not True:
        return RecoveryPlan("not_authorized")
    if incident in {Incident.ACCESS_DENIED, Incident.ENDPOINT_UNAVAILABLE}:
        return RecoveryPlan("configuration_review_required")
    if incident not in {Incident.UPSTREAM_FAILURE, Incident.TRACK_UNAVAILABLE,
                        Incident.RATE_LIMITED}:
        return RecoveryPlan("qualification_review_required")
    if incident is Incident.RATE_LIMITED and retry_after_seconds is None:
        return RecoveryPlan("rate_limit_review_required")
    if retry_after_seconds is not None and (type(retry_after_seconds) is not int
            or not 0 <= retry_after_seconds <= max_time - now):
        return RecoveryPlan("invalid_evidence")
    delay = min(86400, 3600 * 2**min(failed_cycles, 5))
    delay = max(delay, retry_after_seconds or 0)
    if delay > max_time - now:
        return RecoveryPlan("invalid_evidence")
    return RecoveryPlan("scheduled_candidate", now + delay)


@dataclass(frozen=True)
class QualificationEvidence:
    """Sanitized evidence from one authorized, fresh qualification cycle."""
    provider: str
    generation: int
    cycle: int
    authorized: bool = False
    manifest: bool = False
    search: bool = False
    identity: bool = False
    resolution: bool = False
    media_quality: bool = False
    range_supported: bool = False
    quota_reserved: bool = False
    han_permission_verified: bool = False


def qualification_complete(evidence: QualificationEvidence, *,
                           provider: str, generation: int, cycle: int) -> bool:
    """Offline evidence contract, not authentication or a state mutation.

    Caller must verify provenance, freshness, current configuration, distinct
    authorized fixture identity and reservation before trusting any flag.
    """
    if not isinstance(evidence, QualificationEvidence):
        return False
    if provider not in ("serein.primary", "serein.alternate", "muzo.primary", "han.primary"):
        return False
    if any(type(v) is not int or v < 0 for v in
           (generation, cycle, evidence.generation, evidence.cycle)):
        return False
    if (evidence.provider, evidence.generation, evidence.cycle) != (provider, generation, cycle):
        return False
    required = (evidence.authorized, evidence.manifest, evidence.search,
                evidence.identity, evidence.resolution, evidence.media_quality,
                evidence.range_supported)
    if provider == "han.primary":
        required += (evidence.quota_reserved, evidence.han_permission_verified)
    return all(flag is True for flag in required)


class RecoveryOutcome(str, Enum):
    QUALIFIED = "qualified"
    EXTERNAL_WAIT = "external_wait"
    CONFIGURATION_REVIEW = "configuration_review"
    RATE_LIMIT_WAIT = "rate_limit_wait"
    INTERNAL_REPAIR = "internal_repair"
    EVIDENCE_REVIEW = "evidence_review"


def recovery_outcome(evidence: QualificationEvidence, *, provider: str,
                     generation: int, cycle: int, incident: Incident,
                     verified_internal_fault: bool = False) -> RecoveryOutcome:
    """Pure result classification; no retry, activation or repair side effects.

    Internal faults require independent diagnostic evidence, not an upstream
    HTTP error or an incomplete qualification. Contradictions fail closed.
    """
    if (not isinstance(evidence, QualificationEvidence)
            or provider not in ("serein.primary", "serein.alternate", "muzo.primary", "han.primary")
            or any(type(v) is not int or v < 0 for v in
                   (generation, cycle, evidence.generation, evidence.cycle))
            or (evidence.provider, evidence.generation, evidence.cycle) != (provider, generation, cycle)
            or evidence.authorized is not True
            or not isinstance(incident, Incident)
            or type(verified_internal_fault) is not bool):
        return RecoveryOutcome.EVIDENCE_REVIEW
    complete = qualification_complete(evidence, provider=provider, generation=generation, cycle=cycle)
    if complete:
        return (RecoveryOutcome.QUALIFIED if incident is Incident.HEALTHY
                and not verified_internal_fault else RecoveryOutcome.EVIDENCE_REVIEW)
    if verified_internal_fault:
        return (RecoveryOutcome.INTERNAL_REPAIR if incident is Incident.UNKNOWN
                else RecoveryOutcome.EVIDENCE_REVIEW)
    if incident in {Incident.ACCESS_DENIED, Incident.ENDPOINT_UNAVAILABLE}:
        return RecoveryOutcome.CONFIGURATION_REVIEW
    if incident is Incident.RATE_LIMITED:
        return RecoveryOutcome.RATE_LIMIT_WAIT
    if incident in {Incident.UPSTREAM_FAILURE, Incident.TRACK_UNAVAILABLE}:
        return RecoveryOutcome.EXTERNAL_WAIT
    return RecoveryOutcome.EVIDENCE_REVIEW


FALLBACK_ORDER = ("serein.primary", "serein.alternate", "muzo.primary", "han.primary")


def eligible_fallbacks(configured, accepted, *, han_activated=False, after=None):
    """Offline selection from authenticated availability, not raw state.

    Caller must obtain a fresh guarded routing decision for each dispatch.
    Han additionally needs explicit activation and per-attempt quota gates.
    """
    if (not isinstance(configured, tuple) or not isinstance(accepted, tuple)
            or any(type(p) is not str or p not in FALLBACK_ORDER for p in configured+accepted)
            or len(set(configured)) != len(configured)
            or len(set(accepted)) != len(accepted)
            or type(han_activated) is not bool
            or (after is not None and after not in FALLBACK_ORDER)):
        return ()
    start = FALLBACK_ORDER.index(after)+1 if after is not None else 0
    return tuple(p for p in FALLBACK_ORDER[start:]
                 if p in configured and p in accepted
                 and (p != "han.primary" or han_activated))
