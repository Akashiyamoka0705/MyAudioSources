"""Metadata-only enrichment adapters.

These adapters identify recordings; they never resolve or return playable media URLs.
"""
from __future__ import annotations

import asyncio
import re
import time
import threading
import weakref
import os
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence
from urllib.parse import quote

import httpx


MAX_RESPONSE_BYTES = 1_000_000


class _AsyncRequestGate:
    """Serialize requests across adapter instances in the current process."""

    def __init__(self, interval: float):
        self.interval = interval
        self.lock = asyncio.Lock()
        self.last_request_at = 0.0

    async def wait_turn(self) -> None:
        async with self.lock:
            wait = self.interval - (time.monotonic() - self.last_request_at)
            if wait > 0:
                await asyncio.sleep(wait)
            self.last_request_at = time.monotonic()


_GATE_MAP_LOCK = threading.Lock()
_GATE_BY_LOOP: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _musicbrainz_request_gate() -> _AsyncRequestGate:
    loop = asyncio.get_running_loop()
    with _GATE_MAP_LOCK:
        gate = _GATE_BY_LOOP.get(loop)
        if gate is None:
            gate = _AsyncRequestGate(1.0)
            _GATE_BY_LOOP[loop] = gate
        return gate


class DistributedMusicBrainzRequestGate:
    """Redis-coordinated one-request-per-second gate shared by all workers.

    Redis server time is authoritative, and the Lua reservation is atomic.
    If Redis is configured but unavailable, acquisition fails closed: no
    MusicBrainz HTTP request is sent without a shared reservation.
    """

    _SCRIPT = """
    local t = redis.call('TIME')
    local now = (tonumber(t[1]) * 1000) + math.floor(tonumber(t[2]) / 1000)
    local next_at = tonumber(redis.call('GET', KEYS[1]) or '0')
    if next_at > now then
        return next_at - now
    end
    local interval = tonumber(ARGV[1])
    redis.call('PSETEX', KEYS[1], interval * 3, now + interval)
    return 0
    """

    def __init__(self, redis_client, *, interval: float = 1.0,
                 key: str = "myaudiosources:musicbrainz:next-request"):
        self.redis = redis_client
        self.interval_ms = max(1000, int(float(interval) * 1000))
        self.key = key

    async def wait_turn(self) -> None:
        while True:
            try:
                wait_ms = int(await self.redis.eval(
                    self._SCRIPT, 1, self.key, self.interval_ms
                ))
            except Exception as exc:
                raise MetadataAdapterError("musicbrainz_shared_rate_limiter_unavailable") from exc
            if wait_ms <= 0:
                return
            await asyncio.sleep(max(wait_ms / 1000.0, 0.01))


def _configured_distributed_gate():
    redis_url = os.environ.get("MUSICBRAINZ_REDIS_URL", "").strip()
    if not redis_url:
        return None, None
    from urllib.parse import urlsplit
    parsed = urlsplit(redis_url)
    if parsed.scheme != "rediss" or not parsed.hostname or parsed.username is None:
        raise MetadataAdapterError("musicbrainz_redis_url_must_use_authenticated_tls")
    try:
        from redis.asyncio import Redis
    except ImportError as exc:
        raise MetadataAdapterError("musicbrainz_redis_dependency_missing") from exc
    client = Redis.from_url(redis_url, decode_responses=True,
                            socket_connect_timeout=3, socket_timeout=3,
                            health_check_interval=30)
    return DistributedMusicBrainzRequestGate(client), client


MAX_RESULTS = 20
ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}$")


@dataclass(frozen=True)
class MetadataRelease:
    """One edition/release linked to a recording; never a playback source."""
    release_id: str
    title: str
    date: str = ""
    country: str = ""
    status: str = ""
    release_group_id: str = ""
    media_formats: tuple[str, ...] = ()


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
    releases: tuple[MetadataRelease, ...] = ()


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
                 user_agent: str = "MyAudioSources/0.1 (https://github.com/Akashiyamoka0705/MyAudioSources)",
                 rate_limiter=None):
        if not user_agent or len(user_agent) > 200 or "\n" in user_agent or "\r" in user_agent:
            raise MetadataAdapterError("invalid_user_agent")
        self._user_agent = user_agent
        self._rate_limiter = rate_limiter
        self._redis_client = None
        if self._rate_limiter is None:
            self._rate_limiter, self._redis_client = _configured_distributed_gate()
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(8.0), follow_redirects=False, trust_env=False,
        )
        self._owns_client = client is None

    async def aclose(self):
        if self._owns_client:
            await self._client.aclose()
        if self._redis_client is not None:
            await self._redis_client.aclose()

    async def _get_json(self, path: str, params: Mapping[str, str]) -> Mapping[str, Any]:
        # A configured Redis gate replaces—not supplements—the local gate.
        # If shared coordination is unavailable, fail closed before HTTP.
        gate = self._rate_limiter or _musicbrainz_request_gate()
        await gate.wait_turn()
        try:
            response = await self._client.get(
                f"{self.BASE_URL}/{path}", params=params,
                headers={"User-Agent": self._user_agent, "Accept": "application/json"},
            )
        except httpx.TimeoutException as exc:
            raise MetadataAdapterError("musicbrainz_timeout") from exc
        except httpx.HTTPError as exc:
            raise MetadataAdapterError("musicbrainz_request_failed") from exc
        if response.status_code != 200:
            error = MetadataAdapterError(f"musicbrainz_http_{response.status_code}")
            if response.status_code in (429, 503):
                # Respect both standard Retry-After forms; never expose headers.
                retry = response.headers.get("Retry-After", "")
                try:
                    if retry.isdecimal() and len(retry) <= 12:
                        error.retry_after = int(retry)
                    elif retry:
                        from email.utils import parsedate_to_datetime
                        error.retry_after = max(0, parsedate_to_datetime(retry).timestamp() - time.time())
                except (ValueError, OverflowError, TypeError):
                    pass
            raise error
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
        artist_credit_parts = []
        if isinstance(credits, list):
            for credit in credits:
                if isinstance(credit, Mapping):
                    name = credit.get("name")
                    if not name and isinstance(credit.get("artist"), Mapping):
                        name = credit["artist"].get("name")
                    if name:
                        artist_credit_parts.append(str(name)[:160])
                    # MusicBrainz join phrases carry meaningful credit semantics
                    # such as "feat.", "&", or "with"; preserve their order.
                    joinphrase = credit.get("joinphrase")
                    if isinstance(joinphrase, str):
                        artist_credit_parts.append(joinphrase[:80])
                elif isinstance(credit, str):
                    artist_credit_parts.append(credit[:160])
        artist_credit = "".join(artist_credit_parts).strip()[:300]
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
        mapped_releases = []
        if isinstance(releases, list):
            for release in releases[:25]:
                if not isinstance(release, Mapping):
                    continue
                release_id = str(release.get("id") or "")[:80]
                release_title = str(release.get("title") or "").strip()[:300]
                if not release_id or not release_title:
                    continue
                group = release.get("release-group")
                group_id = str(group.get("id") or "")[:80] if isinstance(group, Mapping) else ""
                media = release.get("media") or []
                formats = tuple(dict.fromkeys(
                    str(item.get("format") or "")[:80]
                    for item in media[:10]
                    if isinstance(item, Mapping) and item.get("format")
                )) if isinstance(media, list) else ()
                mapped_releases.append(MetadataRelease(
                    release_id=release_id, title=release_title,
                    date=str(release.get("date") or "")[:20],
                    country=str(release.get("country") or "")[:2].upper(),
                    status=str(release.get("status") or "")[:40],
                    release_group_id=group_id, media_formats=formats,
                ))
        return MetadataRecord(
            source_id="musicbrainz", record_id=record_id, title=title,
            artist=artist_credit, album=album, duration_seconds=duration,
            isrcs=isrcs, release_date=release_date,
            disambiguation=str(row.get("disambiguation") or "")[:300],
            evidence={"metadata_only": True, "source": "MusicBrainz"},
            releases=tuple(mapped_releases),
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
            "fmt": "json", "inc": "artist-credits+releases+isrcs",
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


def enrich_candidate_metadata(candidate: Any, records: Sequence[MetadataRecord]) -> Mapping[str, Any]:
    """Attach corroborating metadata evidence without changing playback fields.

    ISRC equality is preferred. Without a shared ISRC, only near-exact title
    and artist matches with a plausible duration are accepted. Conflicting
    ISRCs are surfaced as a warning rather than silently merged.
    """
    from difflib import SequenceMatcher
    import unicodedata

    def norm(value: str) -> str:
        text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z0-9]+", " ", text).strip()

    # Keep this list conservative: generic words such as "edit" alone create
    # false positives. These markers describe materially different recordings.
    version_terms = {"live", "remix", "remaster", "acoustic", "instrumental",
                     "demo", "karaoke", "radio edit", "extended", "sped up", "slowed",
                     "mono", "stereo", "orchestral", "a cappella", "acapella",
                     "clean", "explicit", "re-recorded", "re recorded"}
    def versions(value: str) -> tuple[str, ...]:
        normalized = norm(value)
        return tuple(sorted(term for term in version_terms
                            if re.search(r"\b" + re.escape(term) + r"\b", normalized)))

    candidate_isrc = str(getattr(candidate, "isrc", "") or "").upper()
    candidate_title = norm(getattr(candidate, "title", ""))
    candidate_artist = norm(getattr(candidate, "artist", ""))
    candidate_duration = getattr(candidate, "duration_seconds", None)
    candidate_versions = versions(getattr(candidate, "title", ""))
    accepted = []
    isrc_conflict = False
    best_title_score = 0.0
    best_artist_score = 0.0
    version_mismatch_seen = False
    duration_mismatch_seen = False

    for record in records:
        record_isrcs = tuple(value.upper() for value in record.isrcs)
        if candidate_isrc and record_isrcs:
            title_score = SequenceMatcher(None, candidate_title, norm(record.title)).ratio()
            artist_score = SequenceMatcher(None, candidate_artist, norm(record.artist)).ratio()
            duration_delta = None
            if candidate_duration is not None and record.duration_seconds is not None:
                duration_delta = abs(float(candidate_duration) - float(record.duration_seconds))
            best_title_score = max(best_title_score, title_score)
            best_artist_score = max(best_artist_score, artist_score)
            record_versions = versions(record.title)
            if candidate_versions != record_versions and title_score >= 0.90 and artist_score >= 0.85:
                version_mismatch_seen = True
            if duration_delta is not None and duration_delta > 5 and title_score >= 0.90 and artist_score >= 0.85:
                duration_mismatch_seen = True
            if candidate_isrc in record_isrcs:
                # ISRC is strong evidence, but flag grossly contradictory metadata.
                if (title_score < 0.65 or artist_score < 0.55
                        or candidate_versions != record_versions
                        or (duration_delta is not None and duration_delta > 30)):
                    isrc_conflict = True
                    continue
                accepted.append((1.0, "isrc_exact", record))
                continue
            if title_score >= 0.90 and artist_score >= 0.85:
                isrc_conflict = True
            continue

        title_score = SequenceMatcher(None, candidate_title, norm(record.title)).ratio()
        artist_score = SequenceMatcher(None, candidate_artist, norm(record.artist)).ratio()
        best_title_score = max(best_title_score, title_score)
        best_artist_score = max(best_artist_score, artist_score)
        if title_score >= 0.90 and artist_score >= 0.85 and candidate_versions != versions(record.title):
            version_mismatch_seen = True
        if (candidate_duration is not None and record.duration_seconds is not None
                and abs(float(candidate_duration) - float(record.duration_seconds)) > 5
                and title_score >= 0.90 and artist_score >= 0.85):
            duration_mismatch_seen = True
        if title_score < 0.96 or artist_score < 0.92:
            continue
        if candidate_versions != versions(record.title):
            continue
        if candidate_duration is not None and record.duration_seconds is not None:
            if abs(float(candidate_duration) - float(record.duration_seconds)) > 5:
                continue
        accepted.append((title_score * 0.7 + artist_score * 0.3, "title_artist_duration", record))

    evidence: dict[str, Any] = {"metadata_source": "musicbrainz"}
    if accepted:
        accepted.sort(key=lambda item: (-item[0], item[2].record_id))
        # Do not arbitrarily select one of several equally strong recordings.
        # This can occur with same-title/same-artist recordings whose version
        # distinctions are absent from provider metadata.
        top_score = accepted[0][0]
        top_records = [item for item in accepted
                       if abs(item[0] - top_score) < 0.005]
        distinct_top_ids = sorted({item[2].record_id for item in top_records})
        if len(distinct_top_ids) > 1:
            evidence.update({
                "metadata_status": "ambiguous",
                "metadata_ambiguity": "multiple_equally_strong_recordings",
                "metadata_candidate_record_ids": distinct_top_ids[:10],
                "metadata_match_score": round(top_score, 3),
            })
            current = getattr(candidate, "evidence", None)
            if isinstance(current, dict):
                current["metadata_enrichment"] = evidence
            return evidence
        score, match_type, record = accepted[0]
        evidence.update({
            "metadata_status": "corroborated",
            "metadata_match_type": match_type,
            "metadata_match_score": round(score, 3),
            "metadata_record_id": record.record_id,
            "metadata_title": record.title,
            "metadata_artist": record.artist,
            "metadata_recording_disambiguation": record.disambiguation,
            "metadata_album": record.album,
            "metadata_duration_seconds": record.duration_seconds,
            "metadata_isrcs": list(record.isrcs),
            "metadata_version_markers": list(versions(record.title)),
            "metadata_release_ids": [release.release_id for release in record.releases],
            "metadata_release_group_ids": list(dict.fromkeys(
                release.release_group_id for release in record.releases if release.release_group_id
            )),
        })
        candidate_album = norm(getattr(candidate, "album", ""))
        if candidate_album:
            release_matches = [release for release in record.releases
                               if norm(release.title) == candidate_album]
            evidence["metadata_release_match"] = bool(release_matches)
            evidence["metadata_release_match_status"] = (
                "exact_release_title" if release_matches else
                "not_listed_by_metadata_source" if record.releases else "release_data_unavailable"
            )
            evidence["metadata_matching_release_ids"] = [r.release_id for r in release_matches]
            evidence["metadata_matching_release_group_ids"] = list(dict.fromkeys(
                r.release_group_id for r in release_matches if r.release_group_id
            ))
            evidence["metadata_matching_release_details"] = [
                {"release_id": r.release_id, "title": r.title, "date": r.date,
                 "country": r.country, "status": r.status,
                 "release_group_id": r.release_group_id,
                 "media_formats": list(r.media_formats)}
                for r in release_matches
            ]
        else:
            evidence["metadata_release_match_status"] = (
                "candidate_album_missing" if record.releases else "release_data_unavailable"
            )
    elif isrc_conflict:
        evidence.update({"metadata_status": "conflict", "metadata_conflict": "isrc_mismatch"})
    else:
        reason = "no_close_recording_match"
        if best_title_score >= 0.90 and best_artist_score < 0.85:
            reason = "artist_credit_mismatch"
        elif best_title_score >= 0.90 and version_mismatch_seen:
            reason = "recording_version_mismatch"
        elif best_title_score >= 0.90 and duration_mismatch_seen:
            reason = "recording_duration_mismatch"
        elif best_title_score < 0.90:
            reason = "recording_title_mismatch"
        evidence.update({"metadata_status": "no_match", "metadata_no_match_reason": reason,
                         "metadata_best_title_score": round(best_title_score, 3),
                         "metadata_best_artist_score": round(best_artist_score, 3)})
    current = getattr(candidate, "evidence", None)
    if isinstance(current, dict):
        current["metadata_enrichment"] = evidence
    return evidence


class CachedMetadataEnricher:
    """Bounded process-local TTL cache for one metadata source.

    Only metadata records are cached. No stream URLs, media bytes, credentials,
    or provider resolver responses are accepted or persisted. Positive results
    live for seven days; empty results live for fifteen minutes.
    """

    def __init__(self, adapter: MetadataEnricher, *, max_entries: int = 1000,
                 positive_ttl: float = 7 * 24 * 60 * 60,
                 negative_ttl: float = 15 * 60):
        from collections import OrderedDict
        self.adapter = adapter
        self.source_id = str(getattr(adapter, "source_id", "metadata"))
        self.max_entries = max(1, min(int(max_entries), 10000))
        self.positive_ttl = max(1.0, float(positive_ttl))
        self.negative_ttl = max(1.0, float(negative_ttl))
        self._cache = OrderedDict()
        self._inflight = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def _normalize(value: str) -> str:
        import unicodedata
        normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
        return re.sub(r"\s+", " ", normalized).strip()

    async def _fetch_and_cache(self, key, operation: str, query: str, limit: int):
        if operation == "isrc":
            records = tuple(await self.adapter.lookup_isrc(query, limit=limit))
        else:
            records = tuple(await self.adapter.search(query, limit=limit))
        ttl = self.positive_ttl if records else self.negative_ttl
        async with self._lock:
            self._cache[key] = (time.monotonic() + ttl, records)
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
        return records

    async def _get(self, operation: str, query: str, limit: int):
        key = (self.source_id, operation, self._normalize(query), int(limit))
        now = time.monotonic()
        async with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > now:
                self._cache.move_to_end(key)
                return cached[1]
            if cached:
                self._cache.pop(key, None)
            task = self._inflight.get(key)
            if task is None:
                task = asyncio.create_task(self._fetch_and_cache(key, operation, query, limit))
                self._inflight[key] = task
                task.add_done_callback(
                    lambda completed, cache_key=key: asyncio.create_task(
                        self._remove_inflight(cache_key, completed)
                    )
                )
        # Shield the shared lookup so cancellation of one caller does not
        # cancel the request for other callers waiting on the same cache key.
        return await asyncio.shield(task)

    async def _remove_inflight(self, key, task):
        # Retrieve a failure even if all shielded waiters have disconnected.
        if not task.cancelled():
            task.exception()
        async with self._lock:
            if self._inflight.get(key) is task:
                self._inflight.pop(key, None)

    async def search(self, query: str, *, limit: int = 10) -> Sequence[MetadataRecord]:
        return await self._get("search", query, max(1, min(int(limit), MAX_RESULTS)))

    async def lookup_isrc(self, isrc: str, *, limit: int = 10) -> Sequence[MetadataRecord]:
        normalized = str(isrc or "").strip().upper()
        if not ISRC_RE.fullmatch(normalized):
            raise MetadataAdapterError("invalid_isrc")
        return await self._get("isrc", normalized, max(1, min(int(limit), MAX_RESULTS)))

    async def aclose(self):
        close = getattr(self.adapter, "aclose", None)
        if close:
            await close()

