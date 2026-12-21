"""Audius public-catalog discovery adapter.

Uses only Audius' documented read/search and public track-stream endpoints.
Gated and unlisted tracks are excluded. Stream URLs are resolved through the
official API endpoint; media bytes must still pass the engine's independent
bounded probe. This adapter does not sign gated requests or bypass access.
"""
from __future__ import annotations

import os
import re
from difflib import SequenceMatcher
from typing import Any, Mapping
from urllib.parse import quote

import httpx

from .core import Candidate, SearchRequest, match_score

API_BASE = "https://api.audius.co/v1"
API_HOST = "api.audius.co"
MAX_RESULTS = 20
TIMEOUT_SECONDS = 8.0


class AudiusAdapterError(ValueError):
    """Sanitized Audius adapter error."""


class AudiusSourceAdapter:
    source_id = "audius"
    source_name = "Audius"
    tier = "discovery"
    enabled = True

    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "MyAudioSources/0.1"}
        api_key = os.environ.get("AUDIUS_API_KEY", "").strip()
        if api_key:
            headers["x-api-key"] = api_key
        return headers

    async def _request_json(self, path: str, params: Mapping[str, str]) -> Any:
        if not path.startswith("/") or "://" in path or ".." in path.split("/"):
            raise AudiusAdapterError("invalid_audius_endpoint")
        client = self._client
        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False,
                                       trust_env=False, limits=httpx.Limits(max_connections=3))
        try:
            async with client.stream(
                "GET", API_BASE + path, params=params, headers=self._headers(),
                follow_redirects=False,
            ) as response:
                if response.is_redirect:
                    raise AudiusAdapterError("audius_api_redirect_rejected")
                response.raise_for_status()
                chunks = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > 1024 * 1024:
                        raise AudiusAdapterError("audius_response_too_large")
                    chunks.append(chunk)
                try:
                    return __import__("json").loads(b"".join(chunks))
                except (ValueError, UnicodeDecodeError) as exc:
                    raise AudiusAdapterError("audius_json_invalid") from exc
        except AudiusAdapterError:
            raise
        except httpx.HTTPStatusError as exc:
            raise AudiusAdapterError("audius_http_error") from exc
        except httpx.HTTPError as exc:
            raise AudiusAdapterError("audius_request_failed") from exc
        finally:
            if owns_client:
                await client.aclose()

    async def search(self, request: SearchRequest) -> list[dict[str, Any]]:
        query = (request.query or request.title).strip()[:300]
        if not query:
            return []

        # Search the supplied phrase first, then a complementary title/artist
        # variant (or title-only fallback). This improves recall when a catalog
        # tokenizes title and artist differently without broadening access.
        variants = [query]
        if request.title and request.artist:
            combined = f"{request.title} {request.artist}".strip()[:300]
            title_only = request.title.strip()[:300]
            alternate = title_only if combined.casefold() == query.casefold() else combined
            if alternate and alternate.casefold() != query.casefold():
                variants.append(alternate)

        if request.browse_kind in {"artist", "album"} and request.browse_leads:
            alternate = request.browse_leads[0].strip()[:300]
            if alternate and alternate.casefold() != query.casefold():
                variants.append(alternate)
        elif request.browse and not request.artist and len(query.split()) >= 3:
            # A shorter phrase is a recall hint only. Every result is still
            # matched against the complete original user query.
            alternate = " ".join(query.split()[:-1])
            if alternate and alternate.casefold() != query.casefold():
                variants.append(alternate)

        tracks_by_id: dict[str, dict[str, Any]] = {}
        for index, search_query in enumerate(variants[:2]):
            if request.browse and index and any(
                match_score(request, Candidate.from_mapping(row, self.source_id, self.source_name, self.tier))[0] >= 0.78
                for row in tracks_by_id.values()
            ):
                break
            try:
                payload = await self._request_json(
                    "/tracks/search", {"query": search_query, "limit": str(MAX_RESULTS), "sort_method": "relevant"}
                )
            except AudiusAdapterError:
                if not tracks_by_id:
                    raise
                break
            rows = payload.get("data") if isinstance(payload, Mapping) else None
            if not isinstance(rows, list):
                if not tracks_by_id:
                    raise AudiusAdapterError("audius_invalid_response")
                break
            for track in rows[:MAX_RESULTS]:
                if not isinstance(track, Mapping):
                    continue
                # Do not attempt to bypass gated or intentionally unlisted releases.
                if track.get("is_stream_gated") is True or track.get("is_unlisted") is True:
                    continue
                track_id = track.get("id")
                title = track.get("title")
                if not isinstance(track_id, (str, int)) or not isinstance(title, str) or not title.strip():
                    continue
                key = str(track_id)[:200]
                if key in tracks_by_id:
                    continue
                user = track.get("user") if isinstance(track.get("user"), Mapping) else {}
                artist = str(user.get("name") or user.get("handle") or "")[:300]
                duration = track.get("duration")
                if isinstance(duration, bool) or not isinstance(duration, (int, float)):
                    duration = None
                tracks_by_id[key] = {
                    "id": key,
                    "title": title.strip()[:300],
                    "artist": artist,
                    "album": str(track.get("album", {}).get("name", ""))[:300]
                             if isinstance(track.get("album"), Mapping) else "",
                    "duration": duration,
                    "isrc": str(track.get("isrc") or "").upper()[:20],
                    "codec": "mp3",
                    "quality": "Audius public stream endpoint (MP3; unverified)",
                }

        results = list(tracks_by_id.values())
        # Audius can return loosely related rows; reorder locally so bounded
        # resolution/probe budgets prioritize title and optional artist fit.
        wanted_title = (request.title or request.query).casefold().strip()
        wanted_artist = request.artist.casefold().strip()
        def relevance(row):
            if request.strict_identity:
                item = Candidate.from_mapping(row, self.source_id, self.source_name, self.tier)
                return match_score(request, item)[0]
            title_score = SequenceMatcher(None, wanted_title, row["title"].casefold()).ratio()
            artist_score = (SequenceMatcher(None, wanted_artist, row["artist"].casefold()).ratio()
                            if wanted_artist else 0.5)
            return title_score * 0.72 + artist_score * 0.28
        return [row for _, row in sorted(
            enumerate(results), key=lambda pair: (-relevance(pair[1]), pair[0])
        )][:MAX_RESULTS]

    async def lookup_public_track(self, track_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", track_id):
            raise AudiusAdapterError("invalid_audius_track_id")
        payload = await self._request_json(f"/tracks/{quote(track_id, safe='')}", {})
        track = payload.get("data") if isinstance(payload, Mapping) else None
        if (not isinstance(track, Mapping) or str(track.get("id")) != track_id
                or track.get("is_stream_gated") is True or track.get("is_unlisted") is True
                or not isinstance(track.get("title"), str) or not track["title"].strip()):
            raise AudiusAdapterError("cached_track_not_public_or_unavailable")
        user = track.get("user") if isinstance(track.get("user"), Mapping) else {}
        duration = track.get("duration")
        return {"id": track_id, "title": track["title"][:300],
                "artist": str(user.get("name") or user.get("handle") or "")[:300],
                "duration": duration if isinstance(duration, (int, float)) and not isinstance(duration, bool) else None,
                "isrc": str(track.get("isrc") or "").upper()[:20],
                "album": str(track.get("album", {}).get("name") or "")[:300]
                         if isinstance(track.get("album"), Mapping) else ""}

    async def resolve(self, candidate: Candidate) -> dict[str, Any]:
        track_id = str(candidate.track_id)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", track_id):
            raise AudiusAdapterError("invalid_audius_track_id")
        # The official endpoint resolves public tracks. Gated tracks were
        # filtered during search; no wallet signing or access-control bypass.
        return {
            "url": f"{API_BASE}/tracks/{quote(track_id, safe='')}/stream",
            "codec": "mp3",
            "quality": "Audius public stream endpoint (MP3; unverified)",
            "evidence": {"source_protocol": "audius_public_api", "access_class": "public_only"},
        }


