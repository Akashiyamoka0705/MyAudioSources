"""Read-only, one-request-per-provider diagnostic; no media or credentials."""
from __future__ import annotations

import argparse
import asyncio
import json
import socket
import re

import httpx

from audio_engine.wikimedia import API as COMMONS_API, USER_AGENT
from audio_engine.internet_archive import SEARCH_URL

MAX_BODY = 1_500_000
COMMONS_PARAMS = {
    "action": "query", "format": "json", "formatversion": "2",
    "generator": "search", "gsrnamespace": "6", "gsrlimit": "5",
    "gsrsearch": 'filetype:audio "Goldberg" "Variations"',
    "prop": "imageinfo", "iiprop": "url|mime|mediatype|size|extmetadata",
    "iiextmetadatafilter": "LicenseUrl|LicenseShortName|Restrictions|ObjectName|Artist",
    "iilimit": "1", "maxlag": "5",
}
ARCHIVE_PARAMS = {
    "q": 'mediatype:audio AND (title:"Goldberg Variations" OR creator:"Goldberg Variations")',
    "fl[]": "identifier,title,creator,year,licenseurl",
    "rows": "20", "page": "1", "output": "json",
}
COMMONS_CODES = frozenset({
    "maxlag", "ratelimited", "readonly", "search-error", "search-text-disabled",
    "search-title-disabled", "nosrsearch", "badvalue", "invalidparammix",
    "missingparam", "unknown_parameter", "permissiondenied", "assertuserfailed",
    "internal_api_error", "invalidtitle", "badtitle",
})


# The diagnostic inputs are fixed public terms, not user searches. Only a
# bounded machine code composed of identifier characters is emitted.
def _commons_error_code(value):
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", value):
        if value in COMMONS_CODES or value.startswith(("internal_api_error_", "cirrussearch-", "search-")):
            return value
        # Unknown codes: only ordinary hyphenated or underscored identifiers.
        if "-" in value or "_" in value:
            return value
    return "other"


def _transport_code(exc):
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        return "timeout"
    current = exc
    seen = set()
    for _ in range(6):
        if id(current) in seen:
            break
        seen.add(id(current))
        if isinstance(current, socket.gaierror):
            return "dns_error"
        current = current.__cause__
        if current is None:
            break
    if isinstance(exc, httpx.ConnectError):
        return "connection_error"
    if isinstance(exc, httpx.RemoteProtocolError):
        return "protocol_error"
    return "request_error"


async def probe(client, source, url, params):
    base = {"source": source}
    try:
        async with asyncio.timeout(10):
            async with client.stream("GET", url, params=params,
                    headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                    follow_redirects=False) as response:
                base["http_status"] = response.status_code
                if response.status_code != 200:
                    return {**base, "status": "http_error",
                            "retry_after_present": "Retry-After" in response.headers}
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > MAX_BODY:
                        return {**base, "status": "oversize"}
                    body.extend(chunk)
            payload = json.loads(body)
            if not isinstance(payload, dict):
                return {**base, "status": "invalid_response"}
            if source == "wikimedia-commons":
                if "error" in payload:
                    err = payload["error"]
                    code = err.get("code") if isinstance(err, dict) else None
                    return {**base, "status": "api_error",
                            "error_code": _commons_error_code(code)}
                query = payload.get("query")
                rows = query.get("search" if "list" in params else "pages") if isinstance(query, dict) else None
                # A documented empty generator result has batchcomplete and no query.
                if rows is None and query is None and "batchcomplete" in payload:
                    rows = []
            else:
                if "error" in payload:
                    return {**base, "status": "api_error"}
                query = payload.get("response")
                rows = query.get("docs") if isinstance(query, dict) else None
            if not isinstance(rows, list):
                return {**base, "status": "invalid_response"}
            return {**base, "status": "ok", "result_count": len(rows)}
    except (httpx.RequestError, TimeoutError) as exc:
        return {**base, "status": "transport_error", "error_code": _transport_code(exc)}
    except (ValueError, UnicodeError):
        return {**base, "status": "invalid_json"}


async def main(simple_commons=False):
    async with httpx.AsyncClient(timeout=8, trust_env=False, follow_redirects=False) as client:
        if simple_commons:
            # Separate documented search module, no generator or imageinfo.
            result = [await probe(client, "wikimedia-commons", COMMONS_API, {
                "action": "query", "format": "json", "formatversion": "2",
                "list": "search", "srnamespace": "6", "srlimit": "5",
                "srsearch": "Goldberg Variations", "maxlag": "5",
            })]
        else:
            result = await asyncio.gather(
                probe(client, "wikimedia-commons", COMMONS_API, COMMONS_PARAMS),
                probe(client, "internet-archive", SEARCH_URL, ARCHIVE_PARAMS),
            )
    print(json.dumps({"diagnostic_only": True, "requests": result}, sort_keys=True))
    return 0 if all(row["status"] == "ok" for row in result) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--simple-commons", action="store_true")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.simple_commons)))
