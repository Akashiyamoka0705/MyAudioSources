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
