"""Internet Archive public-audio adapter.

Searches public audio items and resolves only openly licensed, original audio
files. It never authenticates, downloads full media, or treats metadata labels
as proof of audio quality. The common bounded media probe remains mandatory.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Mapping
from urllib.parse import quote, urlsplit

import httpx

from .core import Candidate, SearchRequest, match_score

SEARCH_URL = "https://archive.org/advancedsearch.php"
METADATA_BASE = "https://archive.org/metadata"
MAX_RESULTS = 20
TIMEOUT_SECONDS = 8.0
MAX_JSON_BYTES = 2 * 1024 * 1024
AUDIO_EXTENSIONS = {".flac", ".mp3", ".ogg", ".oga", ".m4a", ".aac", ".wav"}
# Conservative allowlist: exact canonical license URLs only. Do not infer
# permission from free-form rights text or substring matches.
ALLOWED_LICENSE_PATHS = {
    "/publicdomain/zero/1.0",
    "/publicdomain/mark/1.0",
    "/licenses/by/3.0",
    "/licenses/by/4.0",
}


class InternetArchiveError(ValueError):
    """Sanitized Internet Archive adapter error."""


def _normalize_match(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _relevance(request: SearchRequest, row: Mapping[str, Any]) -> float:
    """Rank IA's broad full-text results by requested recording identity."""
    wanted_title = _normalize_match(request.title or request.query)
    got_title = _normalize_match(_text(row.get("title"), 300))
    wanted_artist = _normalize_match(request.artist)
    got_artist = _normalize_match(_text(row.get("creator"), 300))
    if not wanted_title or not got_title:
        return 0.0
    title_score = SequenceMatcher(None, wanted_title, got_title).ratio()
    if wanted_artist:
        artist_score = SequenceMatcher(None, wanted_artist, got_artist).ratio()
        return title_score * 0.7 + artist_score * 0.3
    return title_score


def _text(value: Any, limit: int = 500) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value or "").strip()[:limit]


def _permissive_license(metadata: Mapping[str, Any]) -> str:
    # IA's free-form rights/description fields are not machine-verifiable
    # licenses. Accept only an exact HTTPS Creative Commons canonical URL.
    raw = _text(metadata.get("licenseurl"), 1000)
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw.strip())
        host = (parsed.hostname or "").lower()
        path = parsed.path.rstrip("/").lower()
        if (parsed.scheme.lower() != "https" or host != "creativecommons.org"
                or parsed.username or parsed.password or parsed.port
                or parsed.query or parsed.fragment
                or path not in ALLOWED_LICENSE_PATHS):
            return ""
    except ValueError:
        return ""
    return f"https://creativecommons.org{path}/"


class InternetArchiveSourceAdapter:
    source_id = "internet-archive"
    source_name = "Internet Archive"
    tier = "last_resort"
    enabled = True

    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client

    async def _get_json(self, url: str, params: Mapping[str, str] | None = None) -> Any:
        client = self._client
        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False,
                                       trust_env=False, limits=httpx.Limits(max_connections=3))
        try:
            async with client.stream("GET", url, params=params,
                                     headers={"Accept": "application/json", "User-Agent": "MyAudioSources/0.1"},
                                     follow_redirects=False) as response:
                if response.is_redirect:
                    raise InternetArchiveError("internet_archive_redirect_rejected")
                response.raise_for_status()
                chunks, total = [], 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_JSON_BYTES:
                        raise InternetArchiveError("internet_archive_response_too_large")
                    chunks.append(chunk)
                try:
                    import json
                    return json.loads(b"".join(chunks))
                except (ValueError, UnicodeDecodeError) as exc:
                    raise InternetArchiveError("internet_archive_json_invalid") from exc
        except InternetArchiveError:
            raise
        except httpx.HTTPStatusError as exc:
            raise InternetArchiveError("internet_archive_http_error") from exc
        except httpx.HTTPError as exc:
            raise InternetArchiveError("internet_archive_request_failed") from exc
        finally:
            if owns_client:
                await client.aclose()

    async def search(self, request: SearchRequest) -> list[dict[str, Any]]:
        phrase = (request.query or request.title).strip()[:200]
        if not phrase:
            return []
        # Escape Lucene phrase metacharacters; search only audio items.
        safe_phrase = phrase.replace("\\", " ").replace('"', " ")
        query = f'mediatype:audio AND (title:"{safe_phrase}" OR creator:"{safe_phrase}")'
        payload = await self._get_json(SEARCH_URL, {
            "q": query,
            "fl[]": "identifier,title,creator,year,licenseurl",
            "rows": str(MAX_RESULTS),
            "page": "1",
            "output": "json",
        })
        response = payload.get("response") if isinstance(payload, Mapping) else None
        docs = response.get("docs") if isinstance(response, Mapping) else None
        if not isinstance(docs, list):
            raise InternetArchiveError("internet_archive_invalid_response")
        results = []
        for row in docs[:MAX_RESULTS] if isinstance(docs, list) else []:
            if not isinstance(row, Mapping):
                continue
            identifier = _text(row.get("identifier"), 120)
            title = _text(row.get("title"), 300)
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", identifier) or not title:
                continue
            creator = _text(row.get("creator"), 300)
            results.append({
                "id": identifier,
                "title": title,
                "artist": creator,
                "album": "",
                "duration": None,
                "codec": "",
                "quality": "Internet Archive item; file and rights verification pending",
            })
        # Archive search can return loosely related collections and podcasts.
        # Keep all valid rows for recall, but put the closest title/artist matches
        # first so bounded smoke probes and later resolution spend their budget well.
        results.sort(key=lambda row: (-(match_score(request, Candidate.from_mapping(
            row, self.source_id, self.source_name, self.tier))[0] if request.strict_identity
            else _relevance(request, row)), row["id"]))
        return results

    async def resolve(self, candidate: Candidate) -> dict[str, Any]:
        identifier = str(candidate.track_id)
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", identifier):
            raise InternetArchiveError("invalid_internet_archive_identifier")
        payload = await self._get_json(f"{METADATA_BASE}/{quote(identifier, safe='')}")
        if not isinstance(payload, Mapping) or payload.get("error"):
            raise InternetArchiveError("internet_archive_item_unavailable")
        metadata = payload.get("metadata")
        if not isinstance(metadata, Mapping) or metadata.get("mediatype") != "audio":
            raise InternetArchiveError("internet_archive_not_audio")
        if metadata.get("access-restricted-item") or metadata.get("private") is True:
            raise InternetArchiveError("internet_archive_item_restricted")
        license_text = _permissive_license(metadata)
        if not license_text:
            raise InternetArchiveError("internet_archive_license_not_allowlisted")
        files = payload.get("files")
        if not isinstance(files, list):
            raise InternetArchiveError("internet_archive_files_missing")
        choices = []
        for item in files:
            if not isinstance(item, Mapping) or item.get("source") != "original":
                continue
            name = _text(item.get("name"), 500)
            suffix = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
            if suffix not in AUDIO_EXTENSIONS or item.get("private") in ("true", True):
                continue
            try:
                size = int(item.get("size", 0))
            except (TypeError, ValueError):
                size = 0
            if size <= 0:
                continue
            choices.append((0 if suffix == ".flac" else 1, name, suffix, size))
        if not choices:
            raise InternetArchiveError("internet_archive_original_audio_missing")
        # An item can be an entire album; do not arbitrarily stream its first
        # original file as though it were the requested recording.
        stems = {name.rsplit(".", 1)[0].casefold() for _, name, _, _ in choices}
        if len(stems) != 1:
            raise InternetArchiveError("internet_archive_multi_track_item_ambiguous")
        choices.sort()
        _, filename, suffix, size = choices[0]
        url = f"https://archive.org/download/{quote(identifier, safe='')}/{quote(filename, safe='')}"
        codec = suffix.lstrip(".")
        return {
            "url": url,
            "codec": codec,
            "quality": f"Internet Archive original file ({codec}; unverified)",
            "evidence": {
                "source_protocol": "internet_archive_public_item",
                "access_class": "public_item",
                "rights_metadata": license_text,
                "file_size_bytes": size,
                "file_origin": "original",
            },
        }


