"""Offline credential expiry advice. No credential reads, writes or requests."""
from enum import Enum

from addon_server.provider_lifecycle import FALLBACK_ORDER, Incident

# Proposed offline freshness budget; runtime needs trusted time and provenance.
MAX_EVIDENCE_AGE_SECONDS = 300


class ExpirySource(Enum):
    OFFICIAL_METADATA = "official_metadata"
    OPERATOR_VERIFIED_OFFICIAL_EVIDENCE = "operator_verified_official_evidence"


def _bounded_int(value):
    return type(value) is int and 0 <= value < 2**63


def credential_expiry_advice(provider, incident, *, generation=None,
                             evidence_generation=None, source=None,
                             expiry_at=None, observed_at=None, now=None,
                             scope_verified=False, clock_verified=False,
                             renewal_authorized=False, renewal_method_verified=False):
    """Classify only explicit expiry evidence, never HTTP status or URL shape.

    Scope, source and time flags must come from a trusted authorized collector.
    This pure helper cannot authenticate those inputs or renew credentials.
    """
    evidence_ok = (
        type(provider) is str and provider in FALLBACK_ORDER
        and isinstance(incident, Incident)
        and scope_verified is True and clock_verified is True
        and isinstance(source, ExpirySource)
        and all(_bounded_int(v) for v in
                (generation, evidence_generation, expiry_at, observed_at, now))
        and generation == evidence_generation
        and 0 <= now - observed_at <= MAX_EVIDENCE_AGE_SECONDS
    )
    status = "expiry_unverified"
    action = ("configuration_review" if incident in
              (Incident.ACCESS_DENIED, Incident.ENDPOINT_UNAVAILABLE)
              else "evidence_review")
    if evidence_ok:
        if now >= expiry_at:
            status = "expiry_confirmed"
            action = ("authorized_renewal_review"
                      if renewal_authorized is True and renewal_method_verified is True
                      else "private_operator_review")
        else:
            status = "expiry_not_reached"
    return {
        "schemaVersion": 1,
        "status": status,
        "action": action,
        "automatic_renewal": False,
        "automatic_retry": False,
        "provider_activation": False,
    }
