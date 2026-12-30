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
