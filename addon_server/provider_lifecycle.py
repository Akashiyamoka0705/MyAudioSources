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
