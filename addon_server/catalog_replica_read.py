"""Dormant authenticated read-only snapshot contract; no route or Drive I/O."""
import hashlib
import hmac
import re

from .audius_catalog import MAX_SNAPSHOT_BYTES, checksum, parse_snapshot

SNAPSHOT_URL = "https://myaudiosources-rechord.onrender.com/agent/catalog/snapshot"


def _credential_digest(value, *, catalog=False):
    pattern = r"[A-Za-z0-9._~-]{32,512}" if catalog else r"[!-~]{1,512}"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("invalid_replica_credential")
    return hashlib.sha256(value.encode("ascii")).digest()


def _error(status):
    # No upstream exception, receipt, credential or private reference in errors.
    return status, {"Cache-Control": "no-store"}, b""


class CatalogReplicaReader:
    """Trusted caller injects latest verified Drive read only.

    Explicit None disables a credential scope. Actual provisioning, streaming
    bounds, HTTP authentication adapter and store selection remain external.
    """
    def __init__(self, *, catalog_token, windows_token, linux_token):
        self._digest = None if catalog_token is None else _credential_digest(catalog_token, catalog=True)
        if self._digest is not None:
            for token in (windows_token, linux_token):
                if token is not None and hmac.compare_digest(self._digest, _credential_digest(token)):
                    raise ValueError("shared_replica_credential")

    def read(self, authorization, *, latest):
        """Return (status, headers, body); calls latest at most once on auth."""
        if self._digest is None:
            return _error(503)
        if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
            return _error(401)
        try:
            supplied = _credential_digest(authorization[7:], catalog=True)
        except ValueError:
            return _error(401)
        if not hmac.compare_digest(self._digest, supplied):
            return _error(401)
        try:
            result = latest()
            if result is None:
                return _error(503)
            data, receipt = result
            if type(data) is not bytes or not 0 < len(data) <= MAX_SNAPSHOT_BYTES:
                return _error(503)
            if not isinstance(receipt, dict) or set(receipt) != {
                "revision", "sha256", "record_count", "recovered_previous"
            }:
                return _error(503)
            # A recovered older snapshot is useful for server cold start, but
            # never present it as the latest snapshot to a new replica.
            if receipt["recovered_previous"] is not False:
                return _error(503)
            digest = checksum(data)
            expected = receipt["sha256"]
            if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
                return _error(503)
            if not hmac.compare_digest(digest, expected):
                return _error(503)
            snapshot = parse_snapshot(data)
            if (type(receipt["revision"]) is not int or receipt["revision"] != snapshot["revision"]
                    or type(receipt["record_count"]) is not int
                    or receipt["record_count"] != len(snapshot["records"])):
                return _error(503)
        except Exception:
            return _error(503)
        return 200, {
            "Content-Type": "application/json",
            "Content-Encoding": "identity",
            "Content-Length": str(len(data)),
            "X-Catalog-SHA256": digest,
            "Cache-Control": "no-store",
        }, data
