"""Allowlisted, privacy-safe catalog-search telemetry (no exception text)."""
from __future__ import annotations

import socket
import ssl

import httpx

# Fixed categories, not arbitrary upstream response messages.
SEARCH_FAILURES = frozenset({
    "timeout", "rate_limited", "upstream_unavailable", "access_denied",
    "http_error", "invalid_response", "request_failed", "local_budget",
    "api_error", "internal_error", "dns_error", "tls_error", "connection_error",
    "protocol_error", "read_error", "write_error", "proxy_error",
})
PUBLIC_DISCOVERY_SOURCES = frozenset({"audius", "wikimedia-commons", "internet-archive", "jamendo"})
SEARCH_STATES = frozenset({"matched", "no_candidates", "no_eligible_match", "search_error"})

_CODES = {
    "commons_rate_limited_locally": "local_budget",
    "openverse_local_budget": "local_budget",
    "commons_api_error": "api_error",
    "commons_api_maxlag": "upstream_unavailable",
    "commons_api_ratelimited": "rate_limited",
    "commons_search_busy": "upstream_unavailable",
    "commons_search_cooldown": "local_budget",
    "commons_invalid_response": "invalid_response",
    "commons_response_too_large": "invalid_response",
    "audius_json_invalid": "invalid_response",
    "audius_invalid_response": "invalid_response",
    "audius_response_too_large": "invalid_response",
    "internet_archive_json_invalid": "invalid_response",
    "internet_archive_invalid_response": "invalid_response",
    "internet_archive_response_too_large": "invalid_response",
    "openverse_invalid_response": "invalid_response",
    "openverse_payload_too_large": "invalid_response",
    "openverse_timeout": "timeout",
    "openverse_http_429": "rate_limited",
    "openverse_http_403": "access_denied",
    "openverse_http_503": "upstream_unavailable",
    "openverse_http_error": "http_error",
    "audius_api_redirect_rejected": "invalid_response",
    "internet_archive_redirect_rejected": "invalid_response",
    "audius_http_error": "http_error",
    "internet_archive_http_error": "http_error",
    "audius_request_failed": "request_failed",
    "internet_archive_request_failed": "request_failed",
    "commons_request_failed": "request_failed",
    "openverse_request_failed": "request_failed",
}
_ADAPTER_ERRORS = {"AudiusAdapterError", "WikimediaError", "InternetArchiveError", "OpenverseError"}


def _request_error_category(exc: httpx.RequestError) -> str:
    """Only exception classes, never messages, URLs, or TLS/DNS details."""
    current = exc
    seen = set()
    for _ in range(8):
        if id(current) in seen:
            break
        seen.add(id(current))
        if isinstance(current, socket.gaierror):
            return "dns_error"
        if isinstance(current, ssl.SSLError):
            return "tls_error"
        cause = current.__cause__ or (
            current.__context__ if not current.__suppress_context__ else None
        )
        if not isinstance(cause, Exception):
            break
        current = cause
    for cls, code in (
        (httpx.ConnectError, "connection_error"),
        (httpx.ProtocolError, "protocol_error"),
        (httpx.ReadError, "read_error"),
        (httpx.WriteError, "write_error"),
        (httpx.ProxyError, "proxy_error"),
        (httpx.DecodingError, "invalid_response"),
    ):
        if isinstance(exc, cls):
            return code
    return "request_failed"


def classify_search_error(exc: Exception) -> str:
    """Distinguish upstream status from parser/internal bugs without logging messages."""
    fallback = "internal_error"
    current = exc
    seen = set()
    for _ in range(5):
        if id(current) in seen:
            break
        seen.add(id(current))
        if isinstance(current, (TimeoutError, httpx.TimeoutException)):
            return "timeout"
        if isinstance(current, httpx.HTTPStatusError):
            code = current.response.status_code
            if code == 429:
                return "rate_limited"
            if code in (401, 403):
                return "access_denied"
            if 500 <= code <= 599:
                return "upstream_unavailable"
            return "http_error"
        if isinstance(current, httpx.RequestError):
            return _request_error_category(current)
        if type(current).__name__ in _ADAPTER_ERRORS and len(current.args) == 1:
            value = current.args[0]
            if isinstance(value, str) and value in _CODES:
                fallback = _CODES[value]
                if fallback not in {"http_error", "request_failed"}:
                    return fallback
        cause = current.__cause__
        if not isinstance(cause, Exception):
            break
        current = cause
    return fallback


def public_source_search(rows):
    """Bound public telemetry to reviewed IDs, states and categories only."""
    if not isinstance(rows, list):
        return []
    result = {}
    for row in rows[:32]:
        if not isinstance(row, dict):
            continue
        source, state = row.get("sourceId"), row.get("status")
        if not isinstance(source, str) or source not in PUBLIC_DISCOVERY_SOURCES:
            continue
        if not isinstance(state, str) or state not in SEARCH_STATES:
            continue
        item = {"sourceId": source, "status": state}
        if state == "search_error":
            code = row.get("failureCode")
            item["failureCode"] = code if isinstance(code, str) and code in SEARCH_FAILURES else "internal_error"
        result[source] = item
    return [result[key] for key in sorted(result)]


