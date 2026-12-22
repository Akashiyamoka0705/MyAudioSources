"""Collect sanitized live catalog health evidence without credentials."""
import json
from datetime import datetime, timezone
from urllib.request import Request, build_opener, HTTPRedirectHandler
from .catalog_refresh_health import assess

BASE = "https://myaudiosources-rechord.onrender.com/discovery/catalog/"
MAX_BYTES = 4096


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_endpoint(name):
    if name not in ("status", "refresh-status"):
        raise ValueError("Unexpected endpoint")
    request = Request(BASE + name, headers={"Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=10) as response:
        if response.headers.get_content_type() != "application/json":
            raise ValueError("Unexpected response type")
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Response too large")
        return json.loads(data)


def metrics(readiness, refresh, now):
    """Allowlist numeric metrics and normalized UTC timestamps only."""
    result = {}
    for key in ("revision", "record_count"):
        value = readiness.get(key)
        result[key] = value if type(value) is int and 0 <= value <= 2**53-1 else None
    state = readiness.get("state")
    result["readiness"] = state if state in ("ready", "restored_previous",
        "not_initialized", "unavailable", "not_started", "disabled") else "unknown"
    failures = refresh.get("consecutive_failures")
    result["consecutiveFailures"] = failures if type(failures) is int and 0 <= failures <= 2**53-1 else None
    outcome = refresh.get("outcome")
    result["outcome"] = outcome if outcome in ("verified", "checking", "failed", "not_attempted") else "unknown"
    stamps = {}
    for key in ("last_attempt_at", "last_success_at"):
        try:
            stamp = datetime.fromisoformat(refresh.get(key))
            if stamp.tzinfo is None or (stamp-now).total_seconds() > 60:
                raise ValueError("Invalid timestamp")
            stamps[key] = stamp.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            stamps[key] = None
        result[key] = stamps[key].isoformat() if stamps[key] else None
    success, attempt = stamps["last_success_at"], stamps["last_attempt_at"]
    result["verifiedReadAgeSeconds"] = round(max(0, (now-success).total_seconds()), 3) if success else None
    result["refreshDurationSeconds"] = (
        round((success-attempt).total_seconds(), 3)
        if outcome == "verified" and success and attempt and success >= attempt else None)
    return result


def collect(read=read_endpoint, clock=lambda: datetime.now(timezone.utc)):
    try:
        readiness = read("status")
        refresh = read("refresh-status")
        now = clock()
        state = assess(readiness, refresh, now)
        return {"state": state, "observedAt": now.isoformat(),
                "transport": "received",
                "metrics": metrics(readiness, refresh, now) if state != "unverified" else None}
    except Exception:
        return {"state": "unverified", "observedAt": clock().isoformat(),
                "transport": "probe_failed"}
