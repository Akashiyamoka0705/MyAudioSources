"""Dormant, health-only agent identity model. No route, env, disk or network I/O."""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import re
from threading import Lock

MAX_BODY = 16 * 1024
STALE_SECONDS = 900
FUTURE_SECONDS = 300
SCOPES = ("windows", "linux")


class AgentIdentityError(ValueError):
    """Fixed reason code; never include credentials or untrusted content."""


def _digest(token):
    if (not isinstance(token, str) or not 1 <= len(token) <= 512
            or not re.fullmatch(r"[!-~]+", token)):
        raise AgentIdentityError("invalid_credential")
    return hashlib.sha256(token.encode("ascii")).digest()


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise AgentIdentityError("invalid_time")
    return value.astimezone(timezone.utc)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AgentIdentityError("invalid_report")
        result[key] = value
    return result


def _invalid_constant(_):
    raise AgentIdentityError("invalid_report")


def validated_health_report(body, *, now):
    """Pure shared validation and explicit outbound health projection."""
    now = _utc(now)
    if type(body) is not bytes or not 0 < len(body) <= MAX_BODY:
        raise AgentIdentityError("invalid_body_size")
    try:
        report = json.loads(body.decode("utf-8"), object_pairs_hook=_unique,
                            parse_constant=_invalid_constant)
        if not isinstance(report, dict) or type(report.get("schema_version")) is not int or report["schema_version"] != 1:
            raise ValueError
        version = report["agent_version"]
        state = report["status"]
        timestamp = report["timestamp_utc"]
        if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z.+_-]{1,32}", version):
            raise ValueError
        if state not in ("healthy", "warning", "critical"):
            raise ValueError
        if not isinstance(timestamp, str) or len(timestamp) > 40:
            raise ValueError
        source_time = _utc(datetime.fromisoformat(timestamp.replace("Z", "+00:00")))
        storage = report["storage"]
        readings = {}
        for key in ("total_gib", "used_gib", "free_gib", "free_percent", "threshold_gib"):
            value = storage[key]
            if type(value) not in (int, float) or not 0 <= value <= 1_000_000 or not math.isfinite(value):
                raise ValueError
            if key == "free_percent" and value > 100:
                raise ValueError
            readings[key] = round(float(value), 3)
        folders = report.get("required_directories", {})
        warnings = report.get("warnings", [])
        if not isinstance(folders, dict) or len(folders) > 32 or any(
            not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", k) or type(v) is not bool for k, v in folders.items()
        ):
            raise ValueError
        if not isinstance(warnings, list) or len(warnings) > 20 or any(
            not isinstance(v, str) or len(v) > 120 for v in warnings
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        raise AgentIdentityError("invalid_report") from None
    age = (now - source_time).total_seconds()
    if age > STALE_SECONDS or age < -FUTURE_SECONDS:
        raise AgentIdentityError("report_time_out_of_bounds")
    # Neither raw reports nor paths, warnings, payload identity or credentials survive.
    return source_time, {
        "schema_version": 1, "agent_version": version,
        "timestamp_utc": source_time.isoformat(), "status": state,
        "storage": readings,
    }


def _project(body, now):
    source_time, report = validated_health_report(body, now=now)
    return (source_time, report["agent_version"], report["status"],
            report["storage"]["free_gib"], report["storage"]["free_percent"])


class AgentIdentityStore:
    """Two fixed scopes, independent slots, caller-supplied trusted UTC clock.

    Internal status reader; no public route or persistent/replay store.
    """
    def __init__(self, *, windows_token=None, linux_token=None):
        if linux_token is not None and (
            not isinstance(linux_token, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{32,512}", linux_token)
        ):
            raise AgentIdentityError("invalid_credential")
        self._credentials = {
            scope: _digest(token) for scope, token in
            (("windows", windows_token), ("linux", linux_token)) if token is not None
        }
        if len(self._credentials) == 2 and hmac.compare_digest(
            self._credentials["windows"], self._credentials["linux"]
        ):
            raise AgentIdentityError("shared_credential")
        self._reports = {}
        self._lock = Lock()

    @staticmethod
    def _scope(scope):
        if scope not in SCOPES:
            raise AgentIdentityError("unknown_scope")

    def accept(self, scope, authorization, body, *, now, required_version=None):
        self._scope(scope)
        expected = self._credentials.get(scope)
        if expected is None:
            raise AgentIdentityError("reporting_disabled")
        if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
            raise AgentIdentityError("unauthorized")
        try:
            supplied = _digest(authorization[7:])
        except AgentIdentityError:
            raise AgentIdentityError("unauthorized") from None
        if not hmac.compare_digest(expected, supplied):
            raise AgentIdentityError("unauthorized")
        now = _utc(now)
        projected = _project(body, now)
        if required_version is not None and projected[1] != required_version:
            raise AgentIdentityError("unapproved_version")
        with self._lock:
            previous = self._reports.get(scope)
            if previous is not None and (projected[0] <= previous[1][0] or now < previous[0]):
                raise AgentIdentityError("replayed_or_out_of_order")
            self._reports[scope] = (now, projected)
        return {"accepted": True, "received_at": now.isoformat()}

    def status(self, scope, *, now):
        self._scope(scope)
        now = _utc(now)
        with self._lock:
            entry = self._reports.get(scope)
        if entry is None:
            return {"state": "not_seen", "last_seen": None}
        received, (source_time, version, state, free, percent) = entry
        age = max(0, int((now - received).total_seconds()))
        # Keep the legacy response shape; timing policy is stricter in this model.
        stale = now < received or age > STALE_SECONDS or (now - source_time).total_seconds() > STALE_SECONDS
        return {
            "state": "stale" if stale else state,
            "last_seen": received.isoformat(),
            "age_seconds": age,
            "agent_version": version,
            "storage": {"free_gib": free, "free_percent": percent},
        }
