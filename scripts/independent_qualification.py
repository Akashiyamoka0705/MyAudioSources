"""Validate reviewed evidence structure; never approve or activate providers."""
import re
from datetime import date, timedelta
from urllib.parse import urlsplit

GATES = ("official_api", "service_access", "recording_rights",
         "adapter_security", "media", "client_playback")
MAX_AGE_DAYS = 30


def public_reference(value):
    if not isinstance(value, str) or len(value) > 500:
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname)
                and "." in url.hostname and not url.username and not url.password
                and url.port in (None, 443) and not url.query and not url.fragment
                and not any(ord(c) < 33 for c in value))
    except ValueError:
        return False


def evaluate(record, expected_revision, today=None):
    """Return structural readiness for human review, not verified authorization."""
    today = today or date.today()
    if not isinstance(record, dict):
        return {"state": "blocked", "reasons": ["invalid_record"]}
    reasons = []
    revision = record.get("adapterRevision")
    if (not isinstance(expected_revision, str)
            or not re.fullmatch(r"[0-9a-f]{40}", expected_revision)
            or revision != expected_revision):
        reasons.append("revision_mismatch")
    gates = record.get("gates")
    if not isinstance(gates, dict):
        gates = {}
    for name in GATES:
        gate = gates.get(name)
        if not isinstance(gate, dict) or gate.get("status") != "reviewed_pass":
            reasons.append(name + ":not_passed")
            continue
        refs = gate.get("references")
        if not isinstance(refs, list) or not 1 <= len(refs) <= 5 or not all(map(public_reference, refs)):
            reasons.append(name + ":invalid_references")
        try:
            reviewed = date.fromisoformat(gate.get("reviewedOn", ""))
            if not today - timedelta(days=MAX_AGE_DAYS) <= reviewed <= today:
                raise ValueError("outside review window")
        except (TypeError, ValueError):
            reasons.append(name + ":invalid_review_date")
    return {"state": "blocked" if reasons else "ready_for_manual_review",
            "reasons": reasons}


def qualification_for_candidate(full_name, records, expected_revision, today=None):
    """Consume only explicitly supplied review records, never repository text."""
    if not isinstance(records, dict) or full_name not in records:
        return {"state": "blocked", "reasons": ["reviewed_evidence_not_supplied"]}
    record = records[full_name]
    if not isinstance(record, dict) or record.get("fullName") != full_name:
        return {"state": "blocked", "reasons": ["candidate_identity_mismatch"]}
    return evaluate(record, expected_revision, today)
