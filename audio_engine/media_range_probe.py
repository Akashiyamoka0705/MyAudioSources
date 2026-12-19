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


def _request_range(url: str, start: int, end: int, total_hint: int | None = None) -> dict:
    request = Request(url, headers={
        "Range": f"bytes={start}-{end}",
        "Accept": "*/*",
        "User-Agent": USER_AGENT,
    })
    opener = build_opener(ProxyHandler({}), _PinnedHTTPSHandler(), _SafeRedirects())
    try:
        response = opener.open(request, timeout=TIMEOUT_SECONDS)
    except urllib.error.HTTPError as exc:
        if exc.code == 416:
            content_range = exc.headers.get("Content-Range", "") if exc.headers else ""
            match = re.fullmatch(r"bytes \*/(\d+)", content_range.strip())
            total = int(match.group(1)) if match else total_hint
            exc.close()
            return {
                "status": "range_unsatisfiable",
                "http_status": 416,
                "range_start": start,
                "range_end": None,
                "bytes_inspected": 0,
                "total_bytes": total,
                "reason": (
                    "requested_offset_at_or_beyond_eof"
                    if total is not None and start >= total
                    else "server_rejected_range"
                ),
            }
        response = exc
    except (urllib.error.URLError, OSError, MediaProbeError) as exc:
        raise MediaProbeError("seek_range_request_failed") from exc

    with response:
        status = int(response.status)
        if status == 200:
            body = response.read(end - start + 1)
            return {
                "status": "range_ignored",
                "http_status": status,
                "range_start": start,
                "range_end": None,
                "bytes_inspected": len(body),
                "total_bytes": total_hint,
            }
        if status != 206:
            raise MediaProbeError(f"seek_range_http_{status}")

        body = response.read(end - start + 2)
        header = response.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", header.strip())
        if not match:
            raise MediaProbeError("invalid_seek_content_range")
        actual_start, actual_end = int(match.group(1)), int(match.group(2))
        total = None if match.group(3) == "*" else int(match.group(3))
        expected_length = actual_end - actual_start + 1
        if (
            actual_start != start
            or actual_end > end
            or actual_end < actual_start
            or len(body) != expected_length
            or len(body) > end - start + 1
            or (total is not None and total <= actual_end)
        ):
            raise MediaProbeError("seek_content_range_body_mismatch")
        return {
            "status": "range_supported",
            "http_status": status,
            "range_start": actual_start,
            "range_end": actual_end,
            "bytes_inspected": len(body),
            "total_bytes": total,
        }


def probe_media_range(
    url: str,
    start: int = DEFAULT_SEEK_OFFSET,
    length: int = MAX_SEEK_PROBE_BYTES,
) -> dict:
    """Request a small range away from byte zero; never fetch a full resource.

    If a fixed offset is beyond EOF, retry once at a non-zero midpoint using
    the total length reported by a standards-compliant 416 Content-Range.
    """
    if start < 1 or length < 1 or length > MAX_SEEK_PROBE_BYTES:
        raise MediaProbeError("invalid_seek_probe_bounds")
    _validate_public_https(url)
    end = start + length - 1
    result = _request_range(url, start, end)
    total = result.get("total_bytes")
    if (
        result["status"] == "range_unsatisfiable"
        and total is not None
        and total > 1
        and start >= total
    ):
        retry_start = max(1, total // 2)
        retry_end = min(total - 1, retry_start + length - 1)
        if retry_end >= retry_start:
            return _request_range(url, retry_start, retry_end, total)
    return result


async def probe_media_range_async(
    url: str,
    start: int = DEFAULT_SEEK_OFFSET,
    length: int = MAX_SEEK_PROBE_BYTES,
) -> dict:
    return await asyncio.to_thread(probe_media_range, url, start, length)
