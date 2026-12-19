"""Bounded HTTPS media-byte probe. Never downloads a full track or logs signed URLs."""
from __future__ import annotations
import asyncio
import ipaddress
import socket
import urllib.error
import re
import urllib.parse
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_PREFIX_BYTES = 65536
TIMEOUT_SECONDS = 8
USER_AGENT = "MyAudioSources-MediaProbe/0.1"

class MediaProbeError(ValueError):
    pass

def _validate_public_https(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.fragment):
        raise MediaProbeError("unsafe_media_url")
    try:
        records = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        addresses = {row[4][0].split("%", 1)[0] for row in records}
    except OSError as exc:
        raise MediaProbeError("media_dns_failed") from exc
    if not addresses or any(not ipaddress.ip_address(value).is_global for value in addresses):
        raise MediaProbeError("media_host_not_public")
    return parsed.hostname.lower()

def _validate_content_range(content_range: str, body_length: int) -> bool:
    """Validate a zero-based Content-Range response against the bounded body."""
    match = re.fullmatch(r"bytes 0-(\d+)/(\d+|\*)", content_range.strip())
    if not match:
        raise MediaProbeError("invalid_content_range")
    end = int(match.group(1))
    total = match.group(2)
    if end >= MAX_PREFIX_BYTES or body_length != end + 1:
        raise MediaProbeError("content_range_body_mismatch")
    if total != "*" and int(total) <= end:
        raise MediaProbeError("invalid_content_range")
    return True

class _SafeRedirects(HTTPRedirectHandler):
    def __init__(self):
        super().__init__()
        self.count = 0
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.count += 1
        if self.count > 3:
            raise MediaProbeError("too_many_media_redirects")
        _validate_public_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def inspect_media_prefix(data: bytes) -> dict:
    if data.startswith(b"fLaC") and len(data) >= 42:
        header = data[4:8]
        block_type = header[0] & 0x7F
        block_length = int.from_bytes(header[1:4], "big")
        if block_type == 0 and block_length == 34:
            packed = int.from_bytes(data[18:26], "big")
            return {"integrity": "verified_flac", "detected_codec": "flac",
                    "sample_rate": (packed >> 44) & 0xFFFFF,
                    "channels": ((packed >> 41) & 0x7) + 1,
                    "bit_depth": ((packed >> 36) & 0x1F) + 1,
                    "total_samples": packed & ((1 << 36) - 1)}
        return {"integrity": "valid_media_container", "detected_codec": "flac",
                "codec_details": "streaminfo_missing_or_incomplete"}
    if data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return {"integrity": "valid_media_container", "detected_codec": "mp3"}
    if data.startswith(b"OggS"):
        return {"integrity": "valid_media_container", "detected_container": "ogg"}
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return {"integrity": "valid_media_container", "detected_container": "mp4",
                "codec_details": "requires_deeper_box_inspection"}
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return {"integrity": "valid_media_container", "detected_container": "wav"}
    if len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xF6) == 0xF0:
        return {"integrity": "valid_media_container", "detected_codec": "aac"}
    return {"integrity": "unknown", "detected_codec": None}

def probe_media_url(url: str) -> dict:
    _validate_public_https(url)
    request = Request(url, headers={"Range": f"bytes=0-{MAX_PREFIX_BYTES - 1}",
                                    "Accept": "*/*", "User-Agent": USER_AGENT})
    opener = build_opener(_SafeRedirects())
    try:
        response = opener.open(request, timeout=TIMEOUT_SECONDS)
    except urllib.error.HTTPError as exc:
        response = exc
    except (urllib.error.URLError, OSError, MediaProbeError) as exc:
        raise MediaProbeError("media_request_failed") from exc
    with response:
        status = int(response.status)
        if status not in (200, 206):
            raise MediaProbeError(f"media_http_{status}")
        body = response.read(MAX_PREFIX_BYTES)
        if not body:
            raise MediaProbeError("empty_media_response")
        range_supported = False
        content_range = ""
        if status == 206:
            content_range = response.headers.get("Content-Range", "")
            _validate_content_range(content_range, len(body))
            range_supported = True
        result = inspect_media_prefix(body)
        result.update({"http_status": status, "bytes_inspected": len(body),
                       "stream_probe": "range_supported" if range_supported else "range_ignored",
                       "range_supported": range_supported,
                       "content_type": response.headers.get("Content-Type", "").split(";", 1)[0][:100]})
        if status == 206:
            result["content_range"] = content_range[:120]
        return result

async def probe_media_url_async(url: str) -> dict:
    return await asyncio.to_thread(probe_media_url, url)
