"""Pure watchdog recommendations; never dispatch, mutate state or suppress failures."""
from addon_server.provider_lifecycle import Incident, ProviderState, FALLBACK_ORDER


def recommend(provider, state, incident, *, verified_internal_fault=False):
    """Caller must establish fresh authenticated scope and diagnostic provenance."""
    if (provider not in FALLBACK_ORDER or not isinstance(state, ProviderState)
            or not isinstance(incident, Incident)
            or type(verified_internal_fault) is not bool):
        return "evidence_review"
    if verified_internal_fault:
        return "internal_repair_review" if incident is Incident.UNKNOWN else "evidence_review"
    if incident is Incident.HEALTHY:
        return "qualification_review" if state in (ProviderState.SUSPENDED, ProviderState.RECOVERING) else "observe"
    if incident in (Incident.ACCESS_DENIED, Incident.ENDPOINT_UNAVAILABLE):
        return "configuration_review"
    if incident is Incident.RATE_LIMITED:
        return "rate_limit_wait"
    if incident is Incident.UPSTREAM_FAILURE:
        return "external_wait"
    if incident is Incident.TRACK_UNAVAILABLE:
        return "track_evidence_review"
    return "evidence_review"


def repair_decision(provider, state, incident, *, scope_verified=False,
                    verified_internal_fault=False):
    """Return advisory policy only; keep every incident visible.

    Scope verification requires current authenticated provider state and
    fresh matching observation. This function does not authenticate inputs.
    """
    action = "evidence_review"
    if scope_verified is True:
        action = recommend(provider, state, incident,
                           verified_internal_fault=verified_internal_fault)
    expected_external = (
        scope_verified is True
        and state is ProviderState.SUSPENDED
        and verified_internal_fault is False
        and action in ("external_wait", "configuration_review",
                       "rate_limit_wait", "track_evidence_review")
    )
    return {
        "action": action,
        "expected_suspended_failure": expected_external,
        "internal_repair_review": action == "internal_repair_review",
        "report_visible": True,
        "automatic_retry": False,
    }


def incident_key(provider, generation, episode, incident):
    """Stable identity for an authenticated incident episode, not a probe.

    The caller must persist the episode across repeated observations and
    allocate a new episode after qualified recovery or a distinct incident.
    Never include URLs, credentials, track names or raw error messages.
    """
    if (provider not in FALLBACK_ORDER
            or type(generation) is not int or not 0 <= generation < 2**63
            or type(episode) is not int or not 0 <= episode < 2**63
            or not isinstance(incident, Incident)
            or incident in (Incident.HEALTHY, Incident.UNKNOWN)):
        return None
    return f"provider-incident-v1:{provider}:{generation}:{episode}:{incident.value}"


def valid_incident_key(key):
    """Accept only canonical, bounded incident identities."""
    if type(key) is not str or len(key) > 128:
        return False
    parts = key.split(":")
    if len(parts) != 5 or parts[0] != "provider-incident-v1":
        return False
    _, provider, generation, episode, kind = parts
    for number in (generation, episode):
        if not number or len(number) > 19 or not number.isascii() or not number.isdecimal():
            return False
    try:
        incident = Incident(kind)
    except ValueError:
        return False
    return key == incident_key(provider, int(generation), int(episode), incident)


def escalation_disposition(key, recorded_keys, *, scope_verified=False):
    """Advisory deduplication against trusted durable escalation receipts.

    No receipt is created here. Unknown scope or unavailable receipts must
    never be interpreted as a confirmed duplicate.
    """
    if (scope_verified is not True or not valid_incident_key(key)
            or not isinstance(recorded_keys, (set, frozenset))):
        return "evidence_review"
    return "existing_incident" if key in recorded_keys else "new_incident_review"

def incident_report(provider, state, incident, *, generation=None, episode=None,
                    scope_verified=False, verified_internal_fault=False,
                    recorded_keys=None):
    """Construct a sanitized offline advisory, not an authorization or receipt.

    Trusted caller must verify scope, provenance and durable receipt availability.
    No raw diagnostic content is copied into the report.
    """
    provider_ok = type(provider) is str and provider in FALLBACK_ORDER
    state_ok = isinstance(state, ProviderState)
    incident_ok = isinstance(incident, Incident)
    key = incident_key(provider, generation, episode, incident) if provider_ok else None
    scope = (scope_verified is True and provider_ok and state_ok and incident_ok
             and type(verified_internal_fault) is bool
             and (incident in (Incident.HEALTHY, Incident.UNKNOWN) or key is not None))
    decision = repair_decision(provider, state, incident, scope_verified=scope,
                               verified_internal_fault=verified_internal_fault)
    # Deduplication is a separate advisory decision, never an authority to hide
    # internal or unknown faults, or incidents with inconsistent evidence.
    if not scope or verified_internal_fault is not False or decision["action"] == "evidence_review":
        key = None
    return {
        "schemaVersion": 1,
        "provider": provider if provider_ok else "unknown",
        "state": state.value if state_ok else "unknown",
        "incident": incident.value if incident_ok else "unknown",
        "scopeVerified": scope,
        "incidentKey": key,
        "escalationDisposition": escalation_disposition(key, recorded_keys, scope_verified=scope),
        **decision,
    }
