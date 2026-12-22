"""Metadata-only discovery; no preview URLs, audio retrieval or playback rights."""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
import weakref
from dataclasses import replace

import httpx

from .metadata import (CachedMetadataEnricher, MetadataRecord, MetadataAdapterError,
                       MusicBrainzMetadataAdapter, _AsyncRequestGate)
from .core import Candidate, SearchRequest, match_score, _browse_norm
from .query_intent import classify_query, resolve_request_intent

ITUNES_URL = "https://itunes.apple.com/search"
_gates = weakref.WeakKeyDictionary()
_lock = threading.Lock()
_musicbrainz_caches = weakref.WeakKeyDictionary()
_itunes_caches = weakref.WeakKeyDictionary()


def _gate():
    with _lock:
        loop = asyncio.get_running_loop()
        if loop not in _gates:
            _gates[loop] = _AsyncRequestGate(4.0)
        return _gates[loop]


class ITunesMetadataAdapter:
    source_id = "itunes"

    def __init__(self, client=None, gate=None):
        self.client = client
        self.gate = gate

    async def search(self, query, *, limit=15):
        limit = max(1, min(20, int(limit)))
        client = self.client or httpx.AsyncClient(timeout=6, trust_env=False, follow_redirects=False)
        try:
            await (self.gate or _gate()).wait_turn()
            async with client.stream("GET", ITUNES_URL,
                params={"term":query[:300], "media":"music", "entity":"song", "country":"PH", "limit":str(limit)},
                headers={"Accept":"application/json","User-Agent":"MyAudioSources/0.1"},
                follow_redirects=False) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 1024 * 1024:
                        raise MetadataAdapterError("itunes_payload_too_large")
                payload = json.loads(data)
            rows = payload.get("results")
            if not isinstance(rows,list):
                raise MetadataAdapterError("itunes_invalid_payload")
            out = []
            for row in rows[:limit]:
                if not isinstance(row,dict) or row.get("kind") != "song":
                    continue
                ident, title, artist = row.get("trackId"), row.get("trackName"), row.get("artistName")
                if type(ident) is not int or ident < 1 or not isinstance(title,str) or not isinstance(artist,str):
                    continue
                if not title.strip() or not artist.strip():
                    continue
                millis = row.get("trackTimeMillis")
                duration = millis/1000 if type(millis) is int and 0 < millis <= 86400000 else None
                out.append(MetadataRecord("itunes",str(ident),title[:300],artist[:300],
                            str(row.get("collectionName") or "")[:300],duration))
            return tuple(out)
        finally:
            if self.client is None:
                await client.aclose()


class _MusicBrainzCommercialClient:
    """Lazy per-call clients behind a bounded, process-local cooldown.

    The underlying adapter still acquires the configured shared rate gate.
    No bypass or immediate retry is attempted on upstream failure.
    """
    source_id = "musicbrainz"

    def __init__(self, factory=None, clock=time.monotonic):
        self.factory = factory or MusicBrainzMetadataAdapter
        self.clock = clock
        self.cooldown_until = 0.0
        self.lock = asyncio.Lock()

    async def _fetch(self, operation, query, limit):
        async def run():
            async with self.lock:
                if self.clock() < self.cooldown_until:
                    raise MetadataAdapterError("musicbrainz_cooldown")
                adapter = self.factory()
                try:
                    return await getattr(adapter, operation)(query, limit=limit)
                except MetadataAdapterError as exc:
                    if str(exc) in {"musicbrainz_http_429", "musicbrainz_http_503"}:
                        self.cooldown_until = self.clock() + max(60, getattr(exc, "retry_after", 0) or 0)
                    raise
                finally:
                    await adapter.aclose()
        # Bound the entire shared fetch (including gate waits and cleanup).
        return await asyncio.wait_for(run(), 8)

    async def search(self, query, *, limit=20):
        return await self._fetch("search", query, limit)

    async def lookup_isrc(self, query, *, limit=20):
        return await self._fetch("lookup_isrc", query, limit)


def _musicbrainz_cache():
    with _lock:
        loop = asyncio.get_running_loop()
        if loop not in _musicbrainz_caches:
            _musicbrainz_caches[loop] = CachedMetadataEnricher(
                _MusicBrainzCommercialClient(), max_entries=256,
                positive_ttl=900, negative_ttl=60)
        return _musicbrainz_caches[loop]



class _BoundedITunesClient:
    source_id = "itunes"

    async def search(self, query, *, limit=20):
        return await asyncio.wait_for(ITunesMetadataAdapter().search(query, limit=limit), 8)


def _itunes_cache():
    with _lock:
        loop = asyncio.get_running_loop()
        if loop not in _itunes_caches:
            _itunes_caches[loop] = CachedMetadataEnricher(
                _BoundedITunesClient(), max_entries=256, positive_ttl=900, negative_ttl=60)
        return _itunes_caches[loop]


def _browse_lucene(query):
    terms = re.findall(r"[^\W_]+", query, flags=re.UNICODE)[:12]
    return " AND ".join('(recording:"'+t+'" OR artist:"'+t+'" OR release:"'+t+'")' for t in terms)


class IntentLookup:
    """Bounded, metadata-only consensus; never merge cross-catalog IDs."""

    def __init__(self, itunes=None, musicbrainz=None, *, timeout=7.0):
        self.itunes = itunes
        self.musicbrainz = musicbrainz
        self.timeout = timeout

    async def search(self, query, *, limit=10):
        async def get(adapter, text):
            if not text:
                return ()
            try:
                return tuple(await asyncio.wait_for(adapter.search(text, limit=limit), self.timeout))
            except Exception:
                return ()
        batches = await asyncio.gather(
            get(self.itunes or _itunes_cache(), query),
            get(self.musicbrainz or _musicbrainz_cache(), _browse_lucene(query)))
        classified = [(classify_query(query, rows), rows) for rows in batches]
        known = [(intent, rows) for intent, rows in classified if intent.kind != "unknown"]
        if not known:
            return ()
        if len(known) == 1:
            return known[0][1]
        if any(intent.kind == "ambiguous" for intent, _ in known):
            return tuple(r for intent, _ in known for r in intent.records[:20])
        kinds = {intent.kind for intent, _ in known}
        if len(kinds) != 1:
            return tuple(r for intent, _ in known for r in intent.records[:20])
        if kinds & {"title", "recording"}:
            identities = {(_browse_norm(intent.records[0].title), _browse_norm(intent.records[0].artist))
                          for intent, _ in known}
            if len(identities) != 1:
                return tuple(r for intent, _ in known for r in intent.records[:20])
        if kinds <= {"artist", "album"}:
            # Interleave agreed browse evidence so either catalog can supply missing leads.
            # Keep source-specific records intact; do not infer recording equivalence.
            groups = [intent.records[:20] for intent, _ in reversed(known)]
            return tuple(group[i] for i in range(20) for group in groups if i < len(group))
        # Prefer MusicBrainz when both agree; each source retains its own IDs.
        return known[-1][1]


async def resolve_gateway_intent(request, *, lookup=None):
    """Use one shared preflight per gateway request; structured inputs are authoritative."""
    if request.intent_checked:
        return request
    refined = await resolve_request_intent(request, lookup or IntentLookup(),
                                           constrain_ambiguous=True, timeout=7.5)
    return replace(refined, intent_checked=True)

def _failure_reason(exc):
    """Expose only fixed diagnostic categories, not exception messages."""
    if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, MetadataAdapterError):
        code = str(exc)
        if code == "musicbrainz_timeout":
            return "timeout"
        if code == "musicbrainz_cooldown":
            return "cooldown"
        if code == "musicbrainz_shared_rate_limiter_unavailable":
            return "shared_rate_limiter_unavailable"
        if code in {"musicbrainz_redis_url_must_use_authenticated_tls",
                    "musicbrainz_redis_dependency_missing"}:
            return "configuration_error"
        if code == "musicbrainz_request_failed":
            return "transport_error"
        if code in {"musicbrainz_http_429", "musicbrainz_http_503"}:
            return "upstream_throttled_or_unavailable"
        if re.fullmatch(r"musicbrainz_http_[1-5][0-9]{2}", code):
            return "upstream_http_error"
        return "invalid_or_unavailable_metadata"
    if isinstance(exc, httpx.HTTPStatusError):
        return ("upstream_throttled_or_unavailable" if exc.response.status_code in (429, 503)
                else "upstream_http_error")
    if isinstance(exc, httpx.HTTPError):
        return "transport_error"
    return "unexpected_error"


async def commercial_search(request, *, itunes=None, musicbrainz=None):
    async def apple():
        query = " ".join(part for part in (request.title, request.artist, request.album) if part) or request.query
        return await itunes.search(query) if itunes is not None else await _itunes_cache().search(query, limit=20)
    async def mb():
        adapter = musicbrainz or _musicbrainz_cache()
        if request.isrc:
            return await adapter.lookup_isrc(request.isrc, limit=20)
        # Quoted field values, never accept raw Lucene syntax from a user.
        def escape(value):
            return value.replace("\\", " ").replace('"', " ")
        if request.title and not request.browse:
            query = 'recording:"' + escape(request.title) + '"'
            if request.artist:
                query += ' AND artist:"' + escape(request.artist) + '"'
        else:
            query = _browse_lucene(request.query)
            if not query:
                return ()
        return await adapter.search(query, limit=20)
    async def safe(name, call):
        try:
            rows = await asyncio.wait_for(call(), 9)
            return name, "available", rows, None
        except Exception as exc:
            return name, "unavailable", (), _failure_reason(exc)
    batches = await asyncio.gather(safe("itunes",apple), safe("musicbrainz",mb))
    results = []
    seen = set()
    for source,status,rows,reason in batches:
        for row in rows:
            # An exact requested ISRC may be present among several IDs on the same record.
            confirmed_isrc = (request.isrc if request.isrc and request.isrc in row.isrcs
                              else row.isrcs[0] if len(row.isrcs) == 1 else "")
            albums = [row.album]
            if request.album or request.browse:
                albums.extend(release.title for release in row.releases)
            matches = [(*match_score(request, Candidate(source, source, "metadata", row.record_id,
                        row.title, row.artist, album, row.duration_seconds, confirmed_isrc)), album)
                       for album in albums]
            score, evidence, matched_album = max(matches, key=lambda match: match[0])
            # Album-only metadata browsing may return exact release members.
            if score < 0.78 and request.browse and _browse_norm(request.query):
                exact = next((a for a in albums if _browse_norm(a) == _browse_norm(request.query)), None)
                if exact:
                    score, evidence, matched_album = 0.90, {"identity": "browse_album"}, exact
            if score < 0.78:
                continue
            key = (source, row.record_id)
            if key in seen:
                continue
            seen.add(key)
            results.append((score,{"source":source,"title":row.title,"artist":row.artist,"album":matched_album,
                                  "recordId":row.record_id,"isrcs":list(row.isrcs),
                                  "duration":row.duration_seconds,"identity":evidence["identity"],
                                  "playable":False,"metadataOnly":True}))
    results.sort(key=lambda pair:-pair[0])
    return {"results":[row for _,row in results[:20]],"sources":{name:status for name,status,_,_ in batches},
            "sourceDiagnostics":{name:{"status":status,"reason":reason} for name,status,_,reason in batches}}

