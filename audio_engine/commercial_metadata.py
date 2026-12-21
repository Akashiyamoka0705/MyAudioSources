"""Metadata-only discovery; no preview URLs, audio retrieval or playback rights."""
from __future__ import annotations

import asyncio
import json
import re
import threading
import weakref

import httpx

from .metadata import MetadataRecord, MetadataAdapterError, MusicBrainzMetadataAdapter, _AsyncRequestGate
from .core import Candidate, SearchRequest, match_score

ITUNES_URL = "https://itunes.apple.com/search"
_gates = weakref.WeakKeyDictionary()
_lock = threading.Lock()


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


async def commercial_search(request, *, itunes=None, musicbrainz=None):
    async def apple():
        query = " ".join(part for part in (request.title, request.artist, request.album) if part) or request.query
        return await (itunes or ITunesMetadataAdapter()).search(query)
    async def mb():
        adapter = musicbrainz or MusicBrainzMetadataAdapter()
        try:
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
                terms = re.findall(r"[^\W_]+", request.query, flags=re.UNICODE)[:12]
                if not terms:
                    return ()
                query = " AND ".join('(recording:"'+t+'" OR artist:"'+t+'")' for t in terms)
            return await adapter.search(query, limit=20)
        finally:
            if musicbrainz is None:
                await adapter.aclose()
    async def safe(name, call):
        try:
            rows = await asyncio.wait_for(call(), 9)
            return name, "available", rows
        except Exception:
            return name, "unavailable", ()
    batches = await asyncio.gather(safe("itunes",apple), safe("musicbrainz",mb))
    results = []
    seen = set()
    for source,status,rows in batches:
        for row in rows:
            # An exact requested ISRC may be present among several IDs on the same record.
            confirmed_isrc = (request.isrc if request.isrc and request.isrc in row.isrcs
                              else row.isrcs[0] if len(row.isrcs) == 1 else "")
            albums = [row.album]
            if request.album:
                albums.extend(release.title for release in row.releases)
            matches = [(*match_score(request, Candidate(source, source, "metadata", row.record_id,
                        row.title, row.artist, album, row.duration_seconds, confirmed_isrc)), album)
                       for album in albums]
            score, evidence, matched_album = max(matches, key=lambda match: match[0])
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
    return {"results":[row for _,row in results[:20]],"sources":{name:status for name,status,_ in batches}}
