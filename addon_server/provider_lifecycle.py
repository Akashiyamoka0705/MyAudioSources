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
