"""Metadata-only enrichment adapters.

These adapters identify recordings; they never resolve or return playable media URLs.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence
from urllib.parse import quote

import httpx


MAX_RESPONSE_BYTES = 1_000_000
MAX_RESULTS = 20
ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}$")


@dataclass(frozen=True)
class MetadataRecord:
    source_id: str
    record_id: str
    title: str
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = None
    isrcs: tuple[str, ...] = ()
    release_date: str = ""
    disambiguation: str = ""
    evidence: Mapping[str, Any] | None = None


class MetadataEnricher(Protocol):
    source_id: str

    async def search(self, query: str, *, limit: int = 10) -> Sequence[MetadataRecord]: ...


class MetadataAdapterError(RuntimeError):
    pass


class MusicBrainzMetadataAdapter:
    """MusicBrainz recording metadata lookup, limited to <=1 request/second.

    The public API is metadata-only. It is not a playback provider. Callers must
    supply a descriptive User-Agent; no credentials or user cookies are used.
    """

    source_id = "musicbrainz"
    BASE_URL = "https://musicbrainz.org/ws/2"

    def __init__(self, client: httpx.AsyncClient | None = None,
                 user_agent: str = "MyAudioSources/0.1 (https://github.com/Akashiyamoka0705/MyAudioSources)"):
        if not user_agent or len(user_agent) > 200 or "\n" in user_agent or "\r" in user_agent:
            raise MetadataAdapterError("invalid_user_agent")
        self._user_agent = user_agent
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(8.0), follow_redirects=False, trust_env=False,
        )
        self._owns_client = client is None
        self._lock = asyncio.Lock()
        self._last_request_at = 0.0

    async def aclose(self):
        if self._owns_client:
            await self._client.aclose()

    async def _get_json(self, path: str, params: Mapping[str, str]) -> Mapping[str, Any]:
        async with self._lock:
            wait = 1.0 - (time.monotonic() - self._last_request_at)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request_at = time.monotonic()
            try:
                response = await self._client.get(
                    f"{self.BASE_URL}/{path}", params=params,
                    headers={"User-Agent": self._user_agent, "Accept": "application/json"},
                )
            except httpx.HTTPError as exc:
                raise MetadataAdapterError("musicbrainz_request_failed") from exc
        if response.status_code != 200:
            raise MetadataAdapterError(f"musicbrainz_http_{response.status_code}")
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise MetadataAdapterError("musicbrainz_response_too_large")
        try:
            payload = response.json()
        except ValueError as exc:
            raise MetadataAdapterError("musicbrainz_invalid_json") from exc
        if not isinstance(payload, Mapping):
            raise MetadataAdapterError("musicbrainz_invalid_payload")
        return payload

    @staticmethod
    def _map_record(row: Mapping[str, Any]) -> MetadataRecord | None:
        record_id = str(row.get("id") or "")[:80]
        title = str(row.get("title") or "").strip()[:300]
        if not record_id or not title:
            return None
        credits = row.get("artist-credit") or []
        artists = []
        if isinstance(credits, list):
            for credit in credits:
                if isinstance(credit, Mapping):
                    name = credit.get("name")
                    if not name and isinstance(credit.get("artist"), Mapping):
                        name = credit["artist"].get("name")
                    if name:
                        artists.append(str(name)[:160])
                elif isinstance(credit, str):
                    artists.append(credit[:160])
        releases = row.get("releases") or []
        album = ""
        release_date = ""
        if isinstance(releases, list) and releases and isinstance(releases[0], Mapping):
            album = str(releases[0].get("title") or "")[:300]
            release_date = str(releases[0].get("date") or "")[:20]
        raw_length = row.get("length")
        duration = None
        if isinstance(raw_length, (int, float)) and not isinstance(raw_length, bool) and raw_length > 0:
            duration = round(float(raw_length) / 1000, 3)
        raw_isrcs = row.get("isrcs") or []
        isrcs = tuple(str(value).upper() for value in raw_isrcs
                      if isinstance(value, str) and ISRC_RE.fullmatch(value.upper()))[:20]
        return MetadataRecord(
            source_id="musicbrainz", record_id=record_id, title=title,
            artist="; ".join(artists)[:300], album=album, duration_seconds=duration,
            isrcs=isrcs, release_date=release_date,
            disambiguation=str(row.get("disambiguation") or "")[:300],
            evidence={"metadata_only": True, "source": "MusicBrainz"},
        )

    async def search(self, query: str, *, limit: int = 10) -> Sequence[MetadataRecord]:
        query = str(query or "").strip()
        if not query:
            return ()
        safe_limit = max(1, min(int(limit), MAX_RESULTS))
        payload = await self._get_json("recording", {
            "query": query[:500], "fmt": "json", "limit": str(safe_limit),
            "inc": "isrcs+artist-credits+releases",
        })
        rows = payload.get("recordings") or []
        if not isinstance(rows, list):
            raise MetadataAdapterError("musicbrainz_invalid_recordings")
        output = []
        for row in rows[:safe_limit]:
            if isinstance(row, Mapping):
                mapped = self._map_record(row)
                if mapped:
                    output.append(mapped)
        return tuple(output)

    async def lookup_isrc(self, isrc: str, *, limit: int = 10) -> Sequence[MetadataRecord]:
        normalized = str(isrc or "").strip().upper()
        if not ISRC_RE.fullmatch(normalized):
            raise MetadataAdapterError("invalid_isrc")
        safe_limit = max(1, min(int(limit), MAX_RESULTS))
        payload = await self._get_json(f"isrc/{quote(normalized, safe='')}", {
            "fmt": "json", "inc": "artist-credits+releases",
        })
        rows = payload.get("recordings") or []
        if not isinstance(rows, list):
            raise MetadataAdapterError("musicbrainz_invalid_recordings")
        output = []
        for row in rows[:safe_limit]:
            if isinstance(row, Mapping):
                mapped = self._map_record(row)
                if mapped:
                    output.append(mapped)
        return tuple(output)
