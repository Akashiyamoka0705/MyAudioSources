"""Bounded non-zero HTTP Range probe for transport-level seek qualification."""
from __future__ import annotations

import asyncio
import re
import urllib.error
from urllib.request import Request, build_opener, ProxyHandler

from audio_engine.media_probe import (
    MediaProbeError, TIMEOUT_SECONDS, USER_AGENT, _PinnedHTTPSHandler,
    _SafeRedirects, _validate_public_https,
)

DEFAULT_SEEK_OFFSET = 1024 * 1024
MAX_SEEK_PROBE_BYTES = 16 * 1024


def probe_media_range(url: str, start: int = DEFAULT_SEEK_OFFSET,
                      length: int = MAX_SEEK_PROBE_BYTES) -> dict:
    """Request a small range away from byte zero; never fetch a full resource."""
    if start < 1 or length < 1 or length > MAX_SEEK_PROBE_BYTES:
        raise MediaProbeError("invalid_seek_probe_bounds")
    _validate_public_https(url)
    end = start + length - 1
    request = Request(url, headers={
        "Range": f"bytes={start}-{end}",
        "Accept": "*/*",
        "User-Agent": USER_AGENT,
    })
    opener = build_opener(
        ProxyHandler({}),
        _PinnedHTTPSHandler(),
        _SafeRedirects(),
    )
    try:
        response = opener.open(request, timeout=TIMEOUT_SECONDS)
    except urllib.error.HTTPError as exc:
        if exc.code == 416:
            exc.close()
            return {
                "status": "range_unsatisfiable",
                "http_status": 416,
                "range_start": start,
                "range_end": None,
                "bytes_inspected": 0,
                "total_bytes": None,
            }
        response = exc
    except (urllib.error.URLError, OSError, MediaProbeError) as exc:
        raise MediaProbeError("seek_range_request_failed") from exc

    with response:
        status = int(response.status)
        if status == 200:
            body = response.read(length)
            return {
                "status": "range_ignored",
                "http_status": status,
                "range_start": start,
                "range_end": None,
                "bytes_inspected": len(body),
                "total_bytes": None,
            }
        if status != 206:
            raise MediaProbeError(f"seek_range_http_{status}")

        body = response.read(length + 1)
        header = response.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", header.strip())
        if not match:
            raise MediaProbeError("invalid_seek_content_range")
        actual_start, actual_end = int(match.group(1)), int(match.group(2))
        total = None if match.group(3) == "*" else int(match.group(3))
        expected_length = actual_end - actual_start + 1
        if (actual_start != start or actual_end > end or actual_end < actual_start
                or len(body) != expected_length or len(body) > length
                or (total is not None and (total <= actual_end or actual_end >= total))):
            raise MediaProbeError("seek_content_range_body_mismatch")
        return {
            "status": "range_supported",
            "http_status": status,
            "range_start": actual_start,
            "range_end": actual_end,
            "bytes_inspected": len(body),
            "total_bytes": total,
        }


async def probe_media_range_async(url: str, start: int = DEFAULT_SEEK_OFFSET,
                                  length: int = MAX_SEEK_PROBE_BYTES) -> dict:
    return await asyncio.to_thread(probe_media_range, url, start, length)
