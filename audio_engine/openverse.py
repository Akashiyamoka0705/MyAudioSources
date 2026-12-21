"""Bounded open-media catalog lookup. Results are leads, never stream URLs."""
from __future__ import annotations

import asyncio
from collections import deque
import json
import re
import threading
import time
from urllib.parse import unquote, urlsplit
from email.utils import parsedate_to_datetime

import httpx

API = "https://api.openverse.org/v1/audio/"
MAX_BYTES = 1_000_000
MAX_ROWS = 10
USER_AGENT = "MyAudioSourcesBot/0.3 (https://github.com/Akashiyamoka0705/MyAudioSources)"


class OpenverseError(ValueError):
    pass


class _Gate:
    """Conservative anonymous process-wide budget; no retries or pagination."""
    def __init__(self):
        self.lock = threading.Lock()
        self.hits = deque()
        self.blocked_until = 0.0

    def enter(self):
        with self.lock:
            now = time.monotonic()
            while self.hits and self.hits[0] <= now - 86400:
                self.hits.popleft()
            if now < self.blocked_until or len(self.hits) >= 80 or (
                    self.hits and now - self.hits[-1] < 15):
                raise OpenverseError("openverse_local_budget")
            self.hits.append(now)

    def cooldown(self, seconds=3600):
        with self.lock:
            self.blocked_until = max(self.blocked_until, time.monotonic() + max(3600,seconds))


_GATE = _Gate()


def _plain(value):
    if not isinstance(value, str) or len(value) > 300 or any(ord(c) < 32 or c in "<>" for c in value):
        return ""
    return value.strip()


def valid_commons_title(title):
    return (isinstance(title,str) and 11 <= len(title) <= 300
            and title.startswith("File:") and title.lower().endswith(".flac")
            and not any(ord(c) < 32 or c in "/\\|%#?<>[]" for c in title))


def _retry_after(value):
    try:
        if isinstance(value,str) and value.isdecimal() and len(value)<=12:
            return max(3600,int(value))
        if value:
            return max(3600,parsedate_to_datetime(value).timestamp()-time.time())
    except (ValueError,TypeError,OverflowError):
        pass
    return 3600


def commons_title(row):
    """Extract ONLY a native file title, never a fetchable URL."""
    if row.get("license") != "cc0":
        return None
    if row.get("source") not in ("wikimedia", "wikimedia_commons", "wikimedia-commons"):
        return None
    url = row.get("foreign_landing_url")
    if not isinstance(url, str) or len(url) > 2000:
        return None
    try:
        p = urlsplit(url)
        if (p.scheme != "https" or p.netloc != "commons.wikimedia.org"
                or p.query or p.fragment or not p.path.startswith("/wiki/File:")):
            return None
        title = unquote(p.path[len("/wiki/"):], errors="strict").replace("_", " ")
        if not valid_commons_title(title):
            return None
        return title
    except (ValueError, UnicodeError):
        return None


class OpenverseCatalog:
    def __init__(self, client=None, gate=None):
        self.client = client
        self.gate = gate or _GATE

    async def _search(self, query, *, cc0_flac_only=False):
        if not isinstance(query, str) or not query.strip():
            return []
        # Treat user input as words, not API query syntax.
        query = " ".join(re.findall(r"[^\W_]+", query, flags=re.UNICODE)[:16])[:200]
        if not query:
            return []
        self.gate.enter()
        client = self.client or httpx.AsyncClient(timeout=3, trust_env=False, follow_redirects=False)
        try:
            async with asyncio.timeout(3.5):
                async with client.stream("GET", API, params={
                    "q": query, "category": "music", "page_size": str(MAX_ROWS),
                    "mature": "false",
                    **({"license":"cc0", "extension":"flac"} if cc0_flac_only else {}),
                }, headers={"Accept":"application/json","User-Agent":USER_AGENT},
                    follow_redirects=False) as response:
                    if response.status_code in (403,429,503):
                        self.gate.cooldown(_retry_after(response.headers.get("Retry-After")))
                        raise OpenverseError(f"openverse_http_{response.status_code}")
                    if response.status_code != 200:
                        raise OpenverseError("openverse_http_error")
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(data) + len(chunk) > MAX_BYTES:
                            raise OpenverseError("openverse_payload_too_large")
                        data.extend(chunk)
                payload = json.loads(data)
            rows = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                raise OpenverseError("openverse_invalid_response")
            return [r for r in rows[:MAX_ROWS] if isinstance(r, dict)
                    and r.get("category") == "music" and r.get("mature") is False]
        except OpenverseError:
            raise
        except (httpx.TimeoutException, TimeoutError):
            raise OpenverseError("openverse_timeout") from None
        except (httpx.HTTPError, ValueError):
            raise OpenverseError("openverse_request_failed") from None
        finally:
            if self.client is None:
                await client.aclose()

    async def commons_titles(self, query):
        titles = [commons_title(row) for row in await self._search(query, cc0_flac_only=True)]
        return list(dict.fromkeys(t for t in titles if t))[:2]

    async def leads(self, query):
        results = []
        for row in await self._search(query):
            title, artist = _plain(row.get("title")), _plain(row.get("creator"))
            source = _plain(row.get("source"))
            license_code = _plain(row.get("license"))
            if not title or not artist or not re.fullmatch(r"[a-z0-9_-]{1,50}", source):
                continue
            if license_code not in {"cc0","pdm","by","by-sa","by-nc","by-nc-sa","by-nd","by-nc-nd"}:
                continue
            results.append({"source":source,"title":title,"artist":artist,
                            "reportedLicense":license_code,"playable":False,
                            "metadataOnly":True,"requiresPrimaryVerification":True})
        return results
