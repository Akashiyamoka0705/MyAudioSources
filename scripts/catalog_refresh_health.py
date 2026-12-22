"""Read-only catalog refresh assessment; never mutates storage."""
from datetime import datetime, timezone


def assess(readiness, refresh, now):
    """Classify verified-read freshness, not record age or remote revision."""
    try:
        if now.tzinfo is None:
            raise ValueError("Clock must be timezone aware")
        state = readiness["state"]
        outcome = refresh["outcome"]
        failures = refresh["consecutive_failures"]
        if state not in {"ready", "restored_previous", "not_initialized",
                         "unavailable", "not_started", "disabled"}:
            raise ValueError("Unknown readiness")
        if outcome not in {"not_attempted", "checking", "failed", "verified"}:
            raise ValueError("Unknown outcome")
        if type(failures) is not int or failures < 0:
            raise ValueError("Invalid failures")
        def age(value):
            if value is None:
                return None
            stamp = datetime.fromisoformat(value)
            if stamp.tzinfo is None:
                raise ValueError("Naive timestamp")
            seconds = (now - stamp).total_seconds()
            if seconds < -60:
                raise ValueError("Future timestamp")
            return max(0, seconds)
        elapsed = age(refresh["last_success_at"])
        attempt = age(refresh["last_attempt_at"])
        if outcome == "verified" and (elapsed is None or attempt is None or failures):
            raise ValueError("Inconsistent verified state")
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return "unverified"
    if state == "disabled":
        return "disabled"
    if state not in {"ready", "restored_previous"} or elapsed is None:
        return "no_verified_catalog"
    if failures >= 3:
        return "repeated_failures"
    if elapsed > 75 * 60:
        return "stale"
    if elapsed > 45 * 60 or outcome == "failed" or state == "restored_previous":
        return "warning"
    if outcome == "checking":
        return "checking" if attempt is not None and attempt <= 120 else "warning"
    return "healthy" if outcome == "verified" else "unverified"
