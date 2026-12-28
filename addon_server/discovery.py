"""Isolated ReChord-compatible discovery-only endpoints.

These routes are intentionally namespaced under /discovery so the existing
production /manifest.json, /search and /stream fallback gateway is unchanged.
Only reviewed public adapters are registered here; known private providers are
integrated separately after discovery qualification is complete.
"""
from __future__ import annotations

import asyncio
import os
import threading
import time
from collections import OrderedDict, deque
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request

from audio_engine import (
    AudiusSourceAdapter,
    Candidate,
    InternetArchiveSourceAdapter,
    SearchRequest,
    SourceRegistry,
    probe_media_url_async,
)
from audio_engine.media_range_probe import probe_media_range_async
from audio_engine.core import media_qualification
from audio_engine.search_diagnostics import public_source_search
from audio_engine.commercial_metadata import commercial_search, _musicbrainz_cache, resolve_gateway_intent
from audio_engine.metadata import ISRC_RE
from audio_engine.wikimedia import WikimediaSourceAdapter
from audio_engine.openverse import OpenverseCatalog, OpenverseError
from .discovery_catalog import catalog_task, lookup_catalog, search_with_catalog
from .discovery_fixture import qualify_fixture
from .discovery_control import router as control_router
from .discovery_testbench import router as testbench_router


MAX_CANDIDATES_PER_SOURCE = 5
CACHE_TTL_SECONDS = 30 * 60
MAX_CACHED_TRACKS = 500
MAX_SEARCHES_PER_MINUTE = 15
MAX_SEARCH_CLIENTS = 1000

router = APIRouter()
router.include_router(control_router)
router.include_router(testbench_router)


class _LimitedAdapter:
    """Bound per-request work while retaining the adapter's reviewed contract."""
    def __init__(self, adapter: Any):
        self._adapter = adapter
        self.source_id = adapter.source_id
        self.source_name = adapter.source_name
        self.tier = adapter.tier
        self.enabled = getattr(adapter, "enabled", True)

    async def search(self, request: SearchRequest):
        rows = await search_with_catalog(self._adapter, request)
        return list(rows[:MAX_CANDIDATES_PER_SOURCE]) if isinstance(rows, list) else []

    async def resolve(self, candidate: Candidate):
        return await self._adapter.resolve(candidate)


registry = SourceRegistry()
registry.register(_LimitedAdapter(AudiusSourceAdapter()))
_openverse = OpenverseCatalog()
registry.register(_LimitedAdapter(WikimediaSourceAdapter(lead_catalog=_openverse
    if os.getenv("DISCOVERY_OPENVERSE_COMMONS_LEADS", "").lower() == "true" else None)))
registry.register(_LimitedAdapter(InternetArchiveSourceAdapter()))

_cache: OrderedDict[str, tuple[Candidate, float]] = OrderedDict()
_cache_lock = threading.Lock()
_rate_hits: dict[str, deque[float]] = {}
_rate_lock = threading.Lock()
_search_semaphore = asyncio.Semaphore(4)


def _cache_candidate(candidate: Candidate) -> str:
    token = uuid4().hex
    now = time.monotonic()
    with _cache_lock:
        expired = [key for key, (_, expiry) in _cache.items() if expiry <= now]
        for key in expired:
            _cache.pop(key, None)
        while len(_cache) >= MAX_CACHED_TRACKS:
            _cache.popitem(last=False)
        _cache[token] = (candidate, now + CACHE_TTL_SECONDS)
    return token


def _get_cached_candidate(token: str) -> Candidate:
    now = time.monotonic()
    with _cache_lock:
        item = _cache.get(token)
        if item is None or item[1] <= now:
            _cache.pop(token, None)
            raise HTTPException(status_code=404, detail="Discovery result expired or unknown")
        _cache.move_to_end(token)
        return item[0]


def _enforce_search_rate_limit(client_key: str) -> None:
    """Apply a small per-client in-memory limit; never persist client addresses."""
    now = time.monotonic()
    key = (client_key or "unknown")[:100]
    with _rate_lock:
        if key not in _rate_hits and len(_rate_hits) >= MAX_SEARCH_CLIENTS:
            _rate_hits.pop(next(iter(_rate_hits)))
        hits = _rate_hits.setdefault(key, deque())
        while hits and now - hits[0] >= 60:
            hits.popleft()
        if len(hits) >= MAX_SEARCHES_PER_MINUTE:
            raise HTTPException(status_code=429, detail="Discovery search rate limit exceeded")
        hits.append(now)


def _audio_quality(integrity: str) -> str:
    if integrity == "verified_flac":
        return "LOSSLESS"
    if integrity == "verified_lossy":
        return "LOSSY"
    return "UNKNOWN"


def _track_row(candidate: Candidate, token: str) -> dict[str, Any]:
    integrity = str(candidate.evidence.get("integrity", ""))
    detected = candidate.evidence.get("detected_codec") or candidate.evidence.get("detected_container")
    row = {
        "id": token,
        "title": candidate.title,
        "artist": candidate.artist,
        "album": candidate.album,
        "duration": candidate.duration_seconds,
        "format": str(detected or "unknown")[:40],
        "audioQuality": _audio_quality(integrity),
    }
    if candidate.source_id == "wikimedia-commons":
        row["source"] = "Wikimedia Commons"
        row["sourcePage"] = "https://commons.wikimedia.org/?curid=" + candidate.track_id
    return row


def _require_public_https(url: Any) -> str:
    if not isinstance(url, str) or len(url) > 4096:
        raise HTTPException(status_code=502, detail="Source did not return a valid media URL")
    parsed = urlsplit(url)
    if (parsed.scheme.lower() != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.fragment
            or parsed.port not in (None, 443)):
        raise HTTPException(status_code=502, detail="Source did not return a safe HTTPS media URL")
    return url


def _discovery_codec_evidence(media: dict[str, Any]) -> dict[str, Any]:
    if (media.get("detected_codec") == "aac" and media.get("integrity") == "valid_media_container"
            and media.get("aac_adts_verified_headers") == 2):
        media = dict(media)
        media["integrity"] = "verified_lossy"
        media["sample_rate"] = media.get("aac_adts_sample_rate")
        # Channel configuration 7 denotes 8 channels; no claim about SBR.
        config = media.get("aac_adts_channel_configuration")
        if type(config) is int and 1 <= config <= 7:
            media["channels"] = 8 if config == 7 else config
    return media


async def _probe_candidate(candidate: Candidate) -> dict[str, Any]:
    preflight = media_qualification(candidate, {}, candidate.evidence.get("resolverEvidence"))
    if preflight["status"] == "rejected":
        return {"mediaQualification": preflight}
    media = _discovery_codec_evidence(await probe_media_url_async(candidate.stream_url))
    media["mediaQualification"] = media_qualification(candidate, media, candidate.evidence.get("resolverEvidence"))
    if media["mediaQualification"]["status"] == "rejected":
        return media
    if candidate.source_id == "wikimedia-commons" and media.get("integrity") != "verified_flac":
        return {"integrity":"unknown","stream_probe":"transport_unverified"}
    try:
        seek = await probe_media_range_async(candidate.stream_url)
        media["stream_probe"] = seek.get("status", "transport_unverified")
    except Exception as exc:
        media["stream_probe"] = "range_probe_error"
        media["range_probe_error"] = type(exc).__name__
    return media


@router.get("/manifest.json")
async def discovery_manifest():
    return {
        "id": "org.myaudiosources.discovery",
        "name": "MyAudioSources Discovery",
        "version": "0.4.1",
        "resources": ["search", "stream"],
        "searchMetadata": True,
        "bitchordAuth": False,
    }


@router.get("/search")
async def discovery_search(
    request_context: Request,
    q: str = Query(..., min_length=1, max_length=300),
    title: str = Query("", max_length=300),
    artist: str = Query("", max_length=300),
    album: str = Query("", max_length=300),
    duration: float | None = Query(None, gt=0, le=86400),
    isrc: str = Query("", max_length=20),
):
    """Return only identity-qualified, media-probed discovery candidates."""
    query = q.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query is required")
    search_request = SearchRequest(
        query=query,
        title=title.strip() or query,
        artist=artist.strip(),
        album=album.strip(),
        duration_seconds=duration,
        isrc=isrc.strip().upper(),
        browse=not any((title.strip(), artist.strip(), album.strip(), duration, isrc.strip())),
        strict_identity=True,
    )
    return await search_discovery(request_context, search_request)


async def search_discovery(request_context, search_request, *, deadline=None, early_accept=None):
    client_key = request_context.client.host if request_context.client else "unknown"
    _enforce_search_rate_limit(client_key)
    try:
        async with _search_semaphore:
            search_request = await resolve_gateway_intent(search_request)
            app = request_context.scope.get("app")
            runtime = getattr(app.state, "audius_catalog", None) if app is not None else None
            task = asyncio.create_task(lookup_catalog(runtime, search_request))
            context = catalog_task.set(task)
            try:
                result = await registry.find_best_audio(
                    search_request,
                    probe_candidate=_probe_candidate,
                    metadata_enricher=_musicbrainz_cache(),
                    report_trigger="live",
                    report_run_id="rechord-" + uuid4().hex,
                    **({"deadline":deadline,"early_accept":early_accept} if deadline is not None else {}),
                )
            finally:
                catalog_task.reset(context)
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "discovery_search_internal_error", "errorType": type(exc).__name__},
        ) from exc

    candidates = []
    selected = result.get("selected")
    if isinstance(selected, Candidate):
        candidates.append(selected)
    else:
        report = result.get("discoveryReport", {})
        if isinstance(report, dict) and report.get("pipelineStatus") in {"failed", "partial", "blocked"}:
            stages = report.get("stages", {}) if isinstance(report.get("stages"), dict) else {}
            detail = {
                "code": "discovery_sources_unavailable",
                "pipelineStatus": report.get("pipelineStatus"),
                "sourceSearch": public_source_search(report.get("sourceSearch")),
            }
            for key, output_key in (
                ("catalog_search", "catalogSearch"),
                ("stream_resolution", "streamResolution"),
                ("media_inspection", "mediaInspection"),
                ("transport_verification", "transportVerification"),
            ):
                stage = stages.get(key, {}) if isinstance(stages.get(key), dict) else {}
                detail[output_key] = {
                    "status": stage.get("status", "unknown"),
                    "failedCount": int(stage.get("failedCount", 0) or 0),
                }
            raise HTTPException(status_code=503, detail=detail)
    alternatives = result.get("alternatives", [])
    if isinstance(alternatives, list):
        candidates.extend(item for item in alternatives if isinstance(item, Candidate))

    tracks = []
    for candidate in candidates[:5]:
        token = _cache_candidate(candidate)
        tracks.append(_track_row(candidate, token))
    return {"tracks": tracks}


@router.get("/stream/{track_id}")
async def discovery_stream(track_id: str):
    """Re-resolve and re-probe a previously qualified discovery result."""
    if not isinstance(track_id, str) or len(track_id) != 32:
        raise HTTPException(status_code=404, detail="Discovery result expired or unknown")
    candidate = _get_cached_candidate(track_id)
    adapter = registry.get(candidate.source_id)
    if adapter is None:
        raise HTTPException(status_code=404, detail="Discovery source is no longer available")
    try:
        resolved = await adapter.resolve(candidate)
        if not isinstance(resolved, dict):
            raise HTTPException(status_code=502, detail="Source could not resolve the selected stream")
        if media_qualification(candidate, {}, resolved.get("evidence"))["status"] == "rejected":
            raise HTTPException(status_code=502, detail="Selected stream is a preview")
        media_url = _require_public_https(resolved.get("url"))
        probe = _discovery_codec_evidence(await probe_media_url_async(media_url))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Selected discovery stream is temporarily unavailable") from exc

    qualification = media_qualification(candidate, probe, resolved.get("evidence"))
    if qualification["status"] == "rejected":
        raise HTTPException(status_code=502, detail="Selected stream no longer meets recording qualification")

    try:
        seek = await probe_media_range_async(media_url)
        range_state = seek.get("status", "transport_unverified")
    except Exception:
        range_state = "range_probe_error"

    integrity = str(probe.get("integrity", ""))
    if candidate.source_id == "wikimedia-commons" and integrity != "verified_flac":
        raise HTTPException(status_code=502, detail="Original FLAC verification failed")
    if integrity not in {"verified_flac", "verified_lossy", "valid_media_container"}:
        raise HTTPException(status_code=502, detail="Selected stream no longer meets media qualification")
    codec = str(probe.get("detected_codec") or "")[:40]
    container = str(probe.get("detected_container") or "")[:40]
    if integrity == "verified_flac":
        quality = "Lossless · FLAC (STREAMINFO verified)"
    elif integrity == "verified_lossy":
        quality = f"Lossy · {codec or 'MP3'} (frame headers verified)"
    elif integrity == "valid_media_container":
        quality = "Media container verified; codec not confirmed"
    else:
        quality = "Reachable stream; codec not confirmed"

    payload: dict[str, Any] = {
        "url": media_url,
        "format": codec or container or "unknown",
        "quality": quality,
        "codec": codec,
        "container": container,
        "manifest": str(probe.get("manifest_type") or "none")[:40],
        "audioQuality": _audio_quality(integrity),
        "rangeSupport": range_state,
        "durationVerification": qualification["status"],
    }
    if candidate.source_id == "wikimedia-commons":
        payload["source"] = "Wikimedia Commons"
        payload["sourcePage"] = "https://commons.wikimedia.org/?curid=" + candidate.track_id
    sample_rate = probe.get("sample_rate")
    bit_depth = probe.get("bit_depth")
    channels = probe.get("channels")
    if isinstance(sample_rate, (int, float)) and not isinstance(sample_rate, bool):
        payload["sampleRate"] = sample_rate
    if isinstance(bit_depth, (int, float)) and not isinstance(bit_depth, bool):
        payload["bitDepth"] = bit_depth
    if isinstance(channels, int) and not isinstance(channels, bool):
        payload["channels"] = channels
    return payload



@router.get("/metadata/search")
async def discovery_metadata_search(
    request_context: Request, q: str = Query(..., min_length=1, max_length=300),
    title: str = Query("", max_length=300), artist: str = Query("", max_length=300),
    album: str = Query("", max_length=300), duration: float | None = Query(None, gt=0, le=86400),
    isrc: str = Query("", max_length=12),
):
    query = q.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query is required")
    _enforce_search_rate_limit(request_context.client.host if request_context.client else "unknown")
    async with _search_semaphore:
        title, artist, album, isrc = title.strip(), artist.strip(), album.strip(), isrc.strip().upper()
        if (artist or album or duration is not None or isrc) and not title:
            raise HTTPException(status_code=400, detail="Title is required with recording identity filters")
        if isrc and not ISRC_RE.fullmatch(isrc):
            raise HTTPException(status_code=400, detail="Invalid ISRC")
        return await commercial_search(SearchRequest(query, title=title, artist=artist, album=album,
            duration_seconds=duration, isrc=isrc, browse=not bool(title), strict_identity=True))


@router.get("/leads/search")
async def discovery_leads_search(request_context: Request, q: str = Query(..., min_length=1, max_length=200)):
    query = q.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query is required")
    _enforce_search_rate_limit(request_context.client.host if request_context.client else "unknown")
    async with _search_semaphore:
        try:
            rows = await _openverse.leads(query)
            return {"source":"openverse","status":"available","results":rows}
        except OpenverseError:
            return {"source":"openverse","status":"unavailable","results":[]}



# Isolated diagnostic, never registered as a playback source. One reservation
# per process per minute, including failed attempts; no arbitrary URL/query.
_fixture_lock = threading.Lock()
_fixture_next_at = 0.0


@router.get("/qualification/cc0")
async def discovery_cc0_qualification(request: Request):
    global _fixture_next_at
    if request.query_params:
        raise HTTPException(400, detail="Fixture does not accept query parameters")
    now = time.monotonic()
    with _fixture_lock:
        if now < _fixture_next_at:
            raise HTTPException(429, detail="Fixture cooldown active")
        _fixture_next_at = now + 60
    report = await qualify_fixture()
    if report["outcome"] != "qualified_fixture":
        raise HTTPException(503, detail=report)
    return report
