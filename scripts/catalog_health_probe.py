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


def collect(read=read_endpoint, clock=lambda: datetime.now(timezone.utc)):
    try:
        readiness = read("status")
        refresh = read("refresh-status")
        now = clock()
        state = assess(readiness, refresh, now)
        return {"state": state, "observedAt": now.isoformat(),
                "transport": "received"}
    except Exception:
        return {"state": "unverified", "observedAt": clock().isoformat(),
                "transport": "probe_failed"}
