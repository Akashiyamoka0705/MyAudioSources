"""Bounded HTTPS media-byte probe. Never downloads a full track or logs signed URLs."""
from __future__ import annotations
import asyncio
import ipaddress
import socket
import ssl
import http.client
import urllib.error
import re
import xml.etree.ElementTree as ET
import urllib.parse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .recording_media import mp3_duration_tag, inspect_adts
from .mp4_audio_init import inspect_mp4_audio_init, has_fragment_prefix

MAX_PREFIX_BYTES = 65536
TIMEOUT_SECONDS = 8
USER_AGENT = "MyAudioSources-MediaProbe/0.1 (https://github.com/Akashiyamoka0705/MyAudioSources)"

class MediaProbeError(ValueError):
    pass

def _resolve_public_sockaddrs(host: str, port: int):
    """Resolve and validate addresses that will be used directly for connect()."""
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise MediaProbeError("media_dns_failed") from exc
    if not records:
        raise MediaProbeError("media_dns_failed")
    for row in records:
        address = row[4][0].split("%", 1)[0]
        try:
            if not ipaddress.ip_address(address).is_global:
                raise MediaProbeError("media_host_not_public")
        except ValueError as exc:
            raise MediaProbeError("media_dns_invalid_address") from exc
    return records

def _validate_public_https(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.fragment):
        raise MediaProbeError("unsafe_media_url")
    _resolve_public_sockaddrs(parsed.hostname, 443)
    return parsed.hostname.lower()

class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a just-validated IP while retaining hostname TLS verification/SNI."""
    def connect(self):
        records = _resolve_public_sockaddrs(self.host, self.port)
        last_error = None
        for family, socktype, proto, _canonname, sockaddr in records:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(self.timeout)
            try:
                # Connect to the exact sockaddr whose IP was checked above. No
                # second DNS lookup is performed by the socket connection.
                sock.connect(sockaddr)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                last_error = exc
                sock.close()
        raise MediaProbeError("media_connect_failed") from last_error

class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PinnedHTTPSConnection, req)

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

def is_stream_manifest_content_type(content_type: str | None) -> bool:
    """Identify streaming manifests that must not be counted as audio bytes."""
    normalized = (content_type or "").split(";", 1)[0].strip().lower()
    return normalized in {
        "application/dash+xml",
        "application/vnd.apple.mpegurl",
        "application/x-mpegurl",
        "audio/mpegurl",
        "audio/x-mpegurl",
    }



def inspect_dash_manifest_structure(data: bytes) -> dict:
    """Return non-sensitive DASH structure metadata; never expose segment URLs."""
    if not data or len(data) > MAX_PREFIX_BYTES:
        raise MediaProbeError("dash_manifest_size_invalid")
    upper = data.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise MediaProbeError("dash_manifest_entities_rejected")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise MediaProbeError("dash_manifest_xml_invalid") from exc
    if root.tag.rsplit("}", 1)[-1] != "MPD":
        raise MediaProbeError("dash_manifest_root_invalid")
    elements = list(root.iter())
    local = lambda element: element.tag.rsplit("}", 1)[-1]
    representations = sum(local(e) == "Representation" for e in elements)
    base_urls = sum(local(e) == "BaseURL" for e in elements)
    templates = [e for e in elements if local(e) == "SegmentTemplate"]
    lists = [e for e in elements if local(e) == "SegmentList"]
    segment_urls = sum(local(e) == "SegmentURL" for e in elements)
    media_templates = [e.attrib.get("media", "") for e in templates]
    initialization_templates = [e.attrib.get("initialization", "") for e in templates]
    representation_codecs = sorted({
        value for e in elements if local(e) == "Representation"
        for value in (e.attrib.get("codecs", ""),) if value
    })
    return {
        "manifest_type": "dash_mpd",
        "dynamic": root.attrib.get("type", "static").lower() == "dynamic",
        "period_count": sum(local(e) == "Period" for e in elements),
        "adaptation_set_count": sum(local(e) == "AdaptationSet" for e in elements),
        "representation_count": representations,
        "representation_codecs": representation_codecs,
        "base_url_count": base_urls,
        "segment_template_count": len(templates),
        "segment_list_count": len(lists),
        "segment_url_count": segment_urls,
        "has_template_media": any(bool(value) for value in media_templates),
        "media_template_uses_number": any("$Number" in value for value in media_templates),
        "media_template_uses_time": any("$Time" in value for value in media_templates),
        "media_template_uses_representation_id": any("$RepresentationID" in value for value in media_templates),
        "media_template_uses_bandwidth": any("$Bandwidth" in value for value in media_templates),
        "has_initialization": any(bool(value) for value in initialization_templates),
        "initialization_uses_representation_id": any("$RepresentationID" in value for value in initialization_templates),
        "has_timeline": any(any(local(c) == "SegmentTimeline" for c in e) for e in templates),
        "has_segment_base": any(local(e) == "SegmentBase" for e in elements),
    }


def _dash_local_name(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def resolve_dash_probe_urls(data: bytes, manifest_url: str) -> dict:
    """Resolve only the first init/media URLs for a simple static DASH audio MPD.

    URLs are returned to the caller for immediate use and must never be logged.
    Unsupported or ambiguous MPDs fail closed.
    """
    _validate_public_https(manifest_url)
    if not data or len(data) > MAX_PREFIX_BYTES:
        raise MediaProbeError("dash_manifest_size_invalid")
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise MediaProbeError("dash_manifest_entities_rejected")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise MediaProbeError("dash_manifest_xml_invalid") from exc
    if _dash_local_name(root) != "MPD" or root.attrib.get("type", "static").lower() != "static":
        raise MediaProbeError("dash_manifest_not_static_mpd")

    periods = [e for e in root if _dash_local_name(e) == "Period"]
    if len(periods) != 1:
        raise MediaProbeError("dash_period_ambiguous")
    period = periods[0]
    adaptations = [e for e in period if _dash_local_name(e) == "AdaptationSet"]
    candidates = []
    for adaptation in adaptations:
        reps = [e for e in adaptation if _dash_local_name(e) == "Representation"]
        for rep in reps:
            mime = (rep.attrib.get("mimeType") or adaptation.attrib.get("mimeType") or "").lower()
            codecs = (rep.attrib.get("codecs") or adaptation.attrib.get("codecs") or "").lower()
            if mime.startswith("audio/") or any(x in codecs for x in ("flac", "mp4a", "opus", "vorbis", "ac-3", "ec-3")):
                candidates.append((adaptation, rep))
    if len(candidates) != 1:
        raise MediaProbeError("dash_audio_representation_ambiguous")
    adaptation, representation = candidates[0]

    def inherited_base(parent, child):
        bases = [e.text.strip() for e in parent if _dash_local_name(e) == "BaseURL" and e.text and e.text.strip()]
        if len(bases) > 1:
            raise MediaProbeError("dash_base_url_ambiguous")
        return urllib.parse.urljoin(child, bases[0]) if bases else child

    base_url = manifest_url
    base_url = inherited_base(root, base_url)
    base_url = inherited_base(period, base_url)
    base_url = inherited_base(adaptation, base_url)
    base_url = inherited_base(representation, base_url)
    _validate_public_https(base_url)

    merged = {}
    timeline = None
    for scope in (root, period, adaptation, representation):
        templates = [e for e in scope if _dash_local_name(e) == "SegmentTemplate"]
        if len(templates) > 1:
            raise MediaProbeError("dash_segment_template_ambiguous")
        if templates:
            merged.update(templates[0].attrib)
            found = next((e for e in templates[0] if _dash_local_name(e) == "SegmentTimeline"), None)
            if found is not None:
                timeline = found
    media_template = merged.get("media")
    init_template = merged.get("initialization")
    if not media_template or not init_template:
        raise MediaProbeError("dash_template_incomplete")

    number = int(merged.get("startNumber", "1"))
    time_value = None
    if timeline is not None:
        first_s = next((e for e in timeline if _dash_local_name(e) == "S"), None)
        if first_s is None or "d" not in first_s.attrib:
            raise MediaProbeError("dash_timeline_invalid")
        time_value = int(first_s.attrib.get("t", "0"))
    elif "$Time" in media_template:
        raise MediaProbeError("dash_time_template_without_timeline")

    representation_id = representation.attrib.get("id", "")
    bandwidth = representation.attrib.get("bandwidth", "")

    def expand(template):
        # DASH's $ is a literal dollar. All other unrecognized tokens fail closed.
        sentinel = "\\x00DOLLAR\\x00"
        value = template.replace("$$", sentinel)
        substitutions = {
            "Number": str(number),
            "Time": str(time_value) if time_value is not None else "",
            "RepresentationID": representation_id,
            "Bandwidth": bandwidth,
        }
        pattern = re.compile(r"\$(Number|Time|RepresentationID|Bandwidth)(?:%0(\d+)d)?\$")
        def replace(match):
            key, width = match.group(1), match.group(2)
            if key not in substitutions or (key in ("RepresentationID", "Bandwidth") and not substitutions[key]):
                raise MediaProbeError("dash_template_value_missing")
            result = substitutions[key]
            if width and key in ("Number", "Time", "Bandwidth"):
                if len(width)>2 or int(width)>12:
                    raise MediaProbeError("dash_template_width_unsupported")
                result = result.zfill(int(width))
            return result
        value = pattern.sub(replace, value).replace(sentinel, "$")
        if "$" in value:
            raise MediaProbeError("dash_template_token_unsupported")
        return value

    media_url = urllib.parse.urljoin(base_url, expand(media_template))
    init_url = urllib.parse.urljoin(base_url, expand(init_template))
    _validate_public_https(media_url)
    _validate_public_https(init_url)
    return {"initialization_url": init_url, "media_url": media_url}


def probe_dash_segment_url(url: str, max_bytes: int = 8192, start_byte: int = 0) -> dict:
    """Fetch a bounded byte range from one DASH segment; never return its URL."""
    if max_bytes < 512 or max_bytes > 16384 or start_byte < 0 or start_byte > 16 * 1024 * 1024:
        raise MediaProbeError("invalid_dash_segment_probe_bounds")
    _validate_public_https(url)
    request = Request(url, headers={
        "Range": f"bytes={start_byte}-{start_byte + max_bytes - 1}",
        "Accept": "*/*",
        "User-Agent": USER_AGENT,
    })
    opener = build_opener(urllib.request.ProxyHandler({}),
                          _PinnedHTTPSHandler(context=ssl.create_default_context()),
                          _SafeRedirects())
    try:
        response = opener.open(request, timeout=TIMEOUT_SECONDS)
    except urllib.error.HTTPError as exc:
        response = exc
    except (urllib.error.URLError, OSError, MediaProbeError) as exc:
        raise MediaProbeError("dash_segment_request_failed") from exc
    with response:
        status = int(response.status)
        if status not in (200, 206):
            raise MediaProbeError(f"dash_segment_http_{status}")
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise MediaProbeError("dash_segment_probe_limit_exceeded")
        if not body:
            raise MediaProbeError("dash_segment_empty")
        if status == 206:
            header = response.headers.get("Content-Range", "")
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", header.strip())
            if not match:
                raise MediaProbeError("dash_segment_content_range_malformed")
            returned_start, returned_end = int(match.group(1)), int(match.group(2))
            if returned_start != start_byte or returned_end - returned_start + 1 != len(body):
                raise MediaProbeError("dash_segment_body_length_mismatch")
        info = inspect_media_prefix(body)
        return {
            "http_status": status,
            "bytes_inspected": len(body),
            "range_supported": status == 206,
            "range_start": start_byte,
            "range_end": start_byte + len(body) - 1,
            "content_type": response.headers.get("Content-Type", "").split(";", 1)[0][:100],
            "integrity": info.get("integrity", "unknown"),
            "detected_codec": info.get("detected_codec"),
            "detected_container": info.get("detected_container"),
            **({"audio_init":inspect_mp4_audio_init(body), "fragment_prefix":has_fragment_prefix(body)} if start_byte==0 else {}),
        }


def probe_dash_manifest_segments(manifest_url: str) -> dict:
    """Resolve and probe one initialization and one media segment, bounded."""
    _validate_public_https(manifest_url)
    request = Request(manifest_url, headers={
        "Range": f"bytes=0-{MAX_PREFIX_BYTES - 1}",
        "Accept": "application/dash+xml,*/*",
        "User-Agent": USER_AGENT,
    })
    opener = build_opener(urllib.request.ProxyHandler({}),
                          _PinnedHTTPSHandler(context=ssl.create_default_context()),
                          _SafeRedirects())
    try:
        response = opener.open(request, timeout=TIMEOUT_SECONDS)
    except urllib.error.HTTPError as exc:
        response = exc
    except (urllib.error.URLError, OSError, MediaProbeError) as exc:
        raise MediaProbeError("dash_manifest_fetch_failed") from exc
    with response:
        if int(response.status) not in (200, 206):
            raise MediaProbeError("dash_manifest_http_error")
        data = response.read(MAX_PREFIX_BYTES + 1)
        if len(data) > MAX_PREFIX_BYTES:
            raise MediaProbeError("dash_manifest_size_invalid")
        if not data:
            raise MediaProbeError("dash_manifest_empty")
        if int(response.status) == 206:
            _validate_content_range(response.headers.get("Content-Range", ""), len(data))
    urls = resolve_dash_probe_urls(data, manifest_url)
    initialization = probe_dash_segment_url(urls["initialization_url"])
    media = probe_dash_segment_url(urls["media_url"])
    media_nonzero_range = probe_dash_segment_url(urls["media_url"], max_bytes=4096, start_byte=1024)
    return {
        "status": "segments_probed",
        "initialization": initialization,
        "media": media,
        "media_nonzero_range": media_nonzero_range,
    }


_MP3_BITRATES_MPEG1 = {
    1: (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    2: (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    3: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
}
_MP3_BITRATES_MPEG2 = {
    1: (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
    2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    3: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}


def _parse_mp3_frame_header(data: bytes, offset: int) -> dict | None:
    if offset < 0 or offset + 4 > len(data):
        return None
    b0, b1, b2, b3 = data[offset:offset + 4]
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        return None
    version_id = (b1 >> 3) & 0x03
    layer_id = (b1 >> 1) & 0x03
    bitrate_index = (b2 >> 4) & 0x0F
    sample_index = (b2 >> 2) & 0x03
    padding = (b2 >> 1) & 0x01
    if version_id == 1 or layer_id == 0 or bitrate_index in (0, 15) or sample_index == 3:
        return None
    layer = 4 - layer_id
    bitrate_table = _MP3_BITRATES_MPEG1 if version_id == 3 else _MP3_BITRATES_MPEG2
    bitrate_kbps = bitrate_table[layer][bitrate_index]
    if bitrate_kbps <= 0:
        return None
    sample_rate = (44100, 48000, 32000)[sample_index]
    if version_id == 2:
        sample_rate //= 2
    elif version_id == 0:
        sample_rate //= 4
    if layer == 1:
        frame_length = (12 * bitrate_kbps * 1000 // sample_rate + padding) * 4
    elif layer == 3 and version_id == 3:
        frame_length = 144 * bitrate_kbps * 1000 // sample_rate + padding
    else:
        frame_length = 72 * bitrate_kbps * 1000 // sample_rate + padding
    channel_mode = (b3 >> 6) & 0x03
    return {
        "version_id": version_id,
        "layer": layer,
        "bitrate_kbps": bitrate_kbps,
        "sample_rate": sample_rate,
        "channels": 1 if channel_mode == 3 else 2,
        "frame_length": frame_length,
    }


def _inspect_mp3(data: bytes) -> dict | None:
    has_id3 = data.startswith(b"ID3")
    start = 0
    if has_id3:
        if len(data) < 10 or any(value & 0x80 for value in data[6:10]):
            return {"integrity": "valid_media_container", "detected_codec": "mp3"}
        tag_size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        start = 10 + tag_size + (10 if data[5] & 0x10 else 0)
        if start >= len(data) - 4:
            return {"integrity": "valid_media_container", "detected_codec": "mp3"}

    scan_end = min(len(data) - 3, start + 4096)
    for offset in range(start, max(start, scan_end)):
        first = _parse_mp3_frame_header(data, offset)
        if first is None:
            continue
        second_offset = offset + first["frame_length"]
        second = _parse_mp3_frame_header(data, second_offset)
        same_stream = (
            second is not None
            and second["version_id"] == first["version_id"]
            and second["layer"] == first["layer"]
            and second["sample_rate"] == first["sample_rate"]
        )
        result = {
            "integrity": "verified_lossy" if same_stream else "valid_media_container",
            "detected_codec": "mp3",
            "sample_rate": first["sample_rate"],
            "channels": first["channels"],
            "frame_bitrate_kbps": first["bitrate_kbps"],
            "mpeg_version": {3: "1", 2: "2", 0: "2.5"}[first["version_id"]],
            "layer": first["layer"],
        }
        if same_stream:
            result["verified_frame_headers"] = 2
            if offset == start:
                result.update(mp3_duration_tag(data, offset, first))
        return result
    if has_id3:
        return {"integrity": "valid_media_container", "detected_codec": "mp3"}
    return None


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
    adts = inspect_adts(data)
    if adts:
        return {"integrity":"valid_media_container","detected_codec":"aac", **adts}
    mp3 = _inspect_mp3(data)
    if mp3 is not None:
        return mp3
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
    opener = build_opener(urllib.request.ProxyHandler({}),
                          _PinnedHTTPSHandler(context=ssl.create_default_context()),
                          _SafeRedirects())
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
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0][:100]
        result = inspect_media_prefix(body)
        result.update({"http_status": status, "bytes_inspected": len(body),
                       "stream_probe": "range_supported" if range_supported else "range_ignored",
                       "range_supported": range_supported,
                       "content_type": content_type})
        if content_type.lower() == "application/dash+xml":
            try:
                result["manifest_structure"] = inspect_dash_manifest_structure(body)
                result["manifest_structure_status"] = "parsed"
            except MediaProbeError as exc:
                result["manifest_structure"] = None
                result["manifest_structure_status"] = str(exc)
        if status == 206:
            result["content_range"] = content_range[:120]
            total = content_range.rsplit("/", 1)[-1]
        else:
            total = response.headers.get("Content-Length", "")
        if not response.headers.get("Content-Encoding") and total.isascii() and total.isdigit() and len(total) <= 18:
            result["object_length"] = int(total)
        return result

async def probe_media_url_async(url: str) -> dict:
    return await asyncio.to_thread(probe_media_url, url)

