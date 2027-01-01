"""Dormant Linux reporting relay contract. No socket, file, service or env I/O.

Only a trusted injected transport can perform a request. The real adapter,
restricted spool reader, credentials and endpoint are separate acceptance gates.
"""
from datetime import datetime, timezone
import json
import re

from addon_server.agent_identity import (
    AgentIdentityError, FUTURE_SECONDS, STALE_SECONDS, validated_health_report,
)

# Proposed route, deliberately NOT the live Windows heartbeat.
LINUX_HEARTBEAT_URL = "https://myaudiosources-rechord.onrender.com/agent/linux/heartbeat"
APPROVED_VERSION = "0.4.0-linux-dev15"
TIMEOUT_SECONDS = 10
MAX_RECEIPT_BYTES = 1024


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _receipt_ok(body, now):
    if type(body) is not bytes or not 0 < len(body) <= MAX_RECEIPT_BYTES:
        return False
    try:
        receipt = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(receipt, dict) or set(receipt) != {"accepted", "received_at"}:
            return False
        timestamp = receipt["received_at"]
        if receipt["accepted"] is not True or not isinstance(timestamp, str) or len(timestamp) > 40:
            return False
        received = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if received.utcoffset() is None:
            return False
        age = (now.astimezone(timezone.utc) - received.astimezone(timezone.utc)).total_seconds()
        return -FUTURE_SECONDS <= age <= STALE_SECONDS
    except (ValueError, TypeError, OverflowError, RecursionError):
        return False


def relay_once(raw_report, linux_token, *, now, transport, enabled=False):
    """One explicit attempt, no retry or state mutation; returns fixed reason.

    Trusted transport contract: callable(method, url, headers, body, timeout,
    follow_redirects, max_response_bytes) -> (HTTP status int, bounded bytes).
    The future real adapter must enforce TLS, no proxy, no redirects, total
    deadline and bounded read; this offline contract cannot enforce adapter I/O.
    """
    if enabled is not True:
        return "disabled"
    if not isinstance(linux_token, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{32,512}", linux_token):
        return "credential_unavailable"
    try:
        _, report = validated_health_report(raw_report, now=now)
    except AgentIdentityError as exc:
        # Only fixed reason codes leave the validation boundary.
        return "stale_report" if str(exc) == "report_time_out_of_bounds" else "invalid_report"
    if report["agent_version"] != APPROVED_VERSION:
        return "unapproved_version"
    body = json.dumps(report, separators=(",", ":"), allow_nan=False).encode("utf-8")
    try:
        status, receipt = transport(
            method="POST", url=LINUX_HEARTBEAT_URL,
            headers={"Authorization": "Bearer " + linux_token,
                     "Content-Type": "application/json", "Accept": "application/json"},
            body=body, timeout=TIMEOUT_SECONDS, follow_redirects=False,
            max_response_bytes=MAX_RECEIPT_BYTES,
        )
    except Exception:
        # Never forward exception details, request headers or raw body.
        return "transport_failed"
    if type(status) is not int:
        return "response_rejected"
    if status in (401, 403):
        return "authentication_failed"
    if status == 404:
        return "endpoint_unavailable"
    if status == 409:
        return "report_conflict"
    if status == 429:
        return "rate_limited"
    if 300 <= status < 400:
        return "redirect_rejected"
    if 500 <= status < 600 or status == 408:
        return "endpoint_unavailable"
    if status == 200:
        return "delivered" if _receipt_ok(receipt, now) else "receipt_rejected"
    return "response_rejected"
