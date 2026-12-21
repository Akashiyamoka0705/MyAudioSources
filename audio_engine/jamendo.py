"""Staging-only Jamendo native track lookup.

Not registered in any production gateway. Requires explicit authorized test
configuration, an application-specific client ID and attribution readiness.
No downloading, random URL resolution, media persistence or offline access.
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from dataclasses import replace
from urllib.parse import parse_qsl, urlsplit

import httpx

from .core import Candidate, SearchRequest, match_score

API = "https://api.jamendo.com/v3.0/tracks/"
MAX_RESULTS = 5
MAX_BYTES = 512 * 1024
ID_RE = re.compile(r"[1-9][0-9]{0,15}")
LICENSE_RE = re.compile(
    r"/licenses/(?:by|by-sa|by-nd|by-nc|by-nc-sa|by-nc-nd)/(?:3\.0|4\.0)/"
)


class JamendoError(ValueError):
    pass


class _Gate:
    """Conservative process-local pacing; no immediate retries."""
    def __init__(self):
        self.lock = threading.Lock()
        self.next_at = 0.0

    async def enter(self):
        with self.lock:
            now = time.monotonic()
            delay = max(0.0, self.next_at - now)
            if delay > 2:
                raise JamendoError("jamendo_local_cooldown")
            self.next_at = now + delay + 2
        if delay:
            await asyncio.sleep(delay)

    def cooldown(self, seconds=60):
        with self.lock:
            self.next_at = max(self.next_at, time.monotonic() + max(60, seconds))


_GATE = _Gate()


def _plain(value):
    if not isinstance(value, str) or len(value) > 300:
        return ""
    if any(ord(c) < 32 or c in "<>" for c in value):
        return ""
    return value.strip()


def _license(value):
    if not isinstance(value, str) or len(value) > 200:
        return ""
    try:
        p = urlsplit(value)
        if (p.scheme not in ("http", "https") or p.netloc != "creativecommons.org"
                or p.query or p.fragment or not LICENSE_RE.fullmatch(p.path)):
            return ""
        # Known standard CC license page, normalized to HTTPS.
        return "https://creativecommons.org" + p.path
    except ValueError:
        return ""


def _stream_url(value, track_id, client_id):
    """Accept only the documented storage stream shape, never download URLs."""
    if not isinstance(value, str) or len(value) > 1000 or client_id in value:
        return ""
    try:
        p = urlsplit(value)
        if (p.scheme != "https" or p.netloc != "prod-1.storage.jamendo.com"
                or p.path != "/" or p.fragment):
            return ""
        pairs = parse_qsl(p.query, strict_parsing=True, max_num_fields=3)
        params = dict(pairs)
        if len(params) != len(pairs) or set(params) - {"trackid", "format", "from"}:
            return ""
        if params.get("trackid") != track_id or params.get("format") != "flac":
            return ""
        if "from" in params and not re.fullmatch(r"app-[A-Za-z0-9_-]{1,80}", params["from"]):
            return ""
        return value
    except ValueError:
        return ""


def _record(row, client_id):
    if not isinstance(row, dict):
        return None
    ident = row.get("id")
    if not isinstance(ident, str) or not ID_RE.fullmatch(ident):
        return None
    title, artist, album = (_plain(row.get(key)) for key in ("name", "artist_name", "album_name"))
    duration = row.get("duration")
    license_url = _license(row.get("license_ccurl"))
    page = "https://www.jamendo.com/track/" + ident
    stream = _stream_url(row.get("audio"), ident, client_id)
    if (not title or not artist or type(duration) not in (int, float)
            or not 0 < duration <= 86400 or not license_url or not stream
            or row.get("shareurl") != page):
        return None
    return {"id": ident, "title": title, "artist": artist, "album": album,
            "duration": duration, "codec": "flac", "quality": "Requested FLAC (unverified)",
            "sourcePage": page, "license": license_url, "creatorCredit": artist,
            "_stream": stream}


class JamendoStagingAdapter:
    source_id = "jamendo"
    source_name = "Jamendo"
    tier = "discovery"
    # Registry must never enable this staging implementation.
    enabled = False

    def __init__(self, client_id="", *, authorized_test=False, noncommercial=False,
                 attribution_ready=False, client=None, gate=None):
        self._client_id = client_id if isinstance(client_id, str) else ""
        self._authorized = (authorized_test is True and noncommercial is True
                            and attribution_ready is True
                            and bool(re.fullmatch(r"[A-Za-z0-9_-]{4,100}", self._client_id)))
        self._client = client
        self._gate = gate or _GATE

    def _require_authorized(self):
        if not self._authorized:
            raise JamendoError("jamendo_staging_not_authorized")

    async def _rows(self, params):
        self._require_authorized()
        await self._gate.enter()
        client = self._client or httpx.AsyncClient(timeout=6, trust_env=False, follow_redirects=False)
        try:
            async with client.stream("GET", API, params={
                "client_id": self._client_id, "format": "json", "audioformat": "flac",
                "limit": str(MAX_RESULTS), "type": "single albumtrack", **params,
            }, headers={"Accept": "application/json", "User-Agent": "MyAudioSources/0.3"},
                follow_redirects=False) as response:
                if response.status_code in (429, 503):
                    retry = response.headers.get("Retry-After", "")
                    # Date-form instructions fall back to a cautious hour.
                    self._gate.cooldown(int(retry) if retry.isdecimal() and len(retry) <= 12
                                        else 3600 if retry else 60)
                if response.status_code != 200:
                    raise JamendoError("jamendo_http_error")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise JamendoError("jamendo_response_too_large")
                payload = json.loads(data)
            if not isinstance(payload, dict):
                raise JamendoError("jamendo_invalid_response")
            headers, rows = payload.get("headers"), payload.get("results")
            if (not isinstance(headers, dict) or headers.get("status") != "success"
                    or type(headers.get("code")) is not int or headers["code"] != 0
                    or not isinstance(rows, list) or len(rows) > MAX_RESULTS):
                raise JamendoError("jamendo_api_error")
            return rows
        except JamendoError:
            raise
        except (httpx.HTTPError, ValueError):
            # Never propagate a request URL containing the client ID.
            raise JamendoError("jamendo_request_failed") from None
        finally:
            if self._client is None:
                await client.aclose()

    async def search(self, request: SearchRequest):
        self._require_authorized()
        # Jamendo does not confirm ISRC in this endpoint. Do not infer it.
        if request.isrc:
            return []
        query = " ".join(x for x in (request.title, request.artist) if x) or request.query
        query = query.strip()[:300]
        if not query:
            return []
        strict = replace(request, strict_identity=True)
        output, seen = [], set()
        for raw in await self._rows({"search": query}):
            row = _record(raw, self._client_id)
            if row is None or row["id"] in seen:
                continue
            candidate = Candidate.from_mapping(row, self.source_id, self.source_name, self.tier)
            if match_score(strict, candidate)[0] < 0.78:
                continue
            seen.add(row["id"])
            output.append({k:v for k,v in row.items() if not k.startswith("_")})
        return output

    async def resolve(self, candidate: Candidate):
        self._require_authorized()
        if (candidate.source_id != self.source_id or not ID_RE.fullmatch(candidate.track_id)
                or candidate.isrc or not candidate.title or not candidate.artist
                or candidate.duration_seconds is None):
            raise JamendoError("jamendo_invalid_recording")
        rows = await self._rows({"id": candidate.track_id})
        row = _record(rows[0], self._client_id) if len(rows) == 1 else None
        if row is None or row["id"] != candidate.track_id:
            raise JamendoError("jamendo_recording_or_license_changed")
        current = Candidate.from_mapping(row, self.source_id, self.source_name, self.tier)
        prior = SearchRequest(candidate.title, title=candidate.title, artist=candidate.artist,
                              album=candidate.album, duration_seconds=candidate.duration_seconds,
                              strict_identity=True)
        if (match_score(prior, current)[0] < 0.78 or row["album"] != candidate.album
                or abs(row["duration"] - candidate.duration_seconds) > 2):
            raise JamendoError("jamendo_recording_or_license_changed")
        return {"url": row["_stream"], "codec": "flac", "quality": "Requested FLAC (unverified)",
                "evidence": {"access_class": "jamendo_noncommercial_stream",
                             "sourcePage": row["sourcePage"], "creatorCredit": row["creatorCredit"],
                             "license": row["license"], "providerCredit": "Jamendo",
                             "persistent_cache_allowed": False}}
