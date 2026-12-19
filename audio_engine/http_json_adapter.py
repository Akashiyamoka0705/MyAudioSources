"""Reviewed, declarative adapter for compatible HTTPS JSON audio APIs.

Only trusted in-repository configuration is accepted. The adapter never loads
code or endpoints from remote configuration and never forwards API credentials
to media/CDN hosts.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Mapping
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from .core import Candidate, SearchRequest

MAX_JSON_BYTES = 1024 * 1024
MAX_RESULTS = 20
REQUEST_TIMEOUT_SECONDS = 8.0


class HTTPJSONAdapterError(ValueError):
    """Sanitized adapter/configuration error; never includes URLs or secrets."""


def _safe_host_url(value: str, allowed_hosts: tuple[str, ...]) -> str:
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError as exc:
        raise HTTPJSONAdapterError("invalid_endpoint_url") from exc
    if (parsed.scheme != "https" or not host or parsed.username or parsed.password
            or port not in (None, 443) or parsed.fragment
            or host not in {item.lower() for item in allowed_hosts}):
        raise HTTPJSONAdapterError("endpoint_host_not_allowed")
    return urlunsplit(("https", host, parsed.path.rstrip("/"), parsed.query, ""))


def _relative_endpoint(base_url: str, path: str) -> str:
    if (not isinstance(path, str) or not path or path.startswith("/")
            or "://" in path or any(part in {".", ".."} for part in path.split("/"))
            or "?" in path or "#" in path):
        raise HTTPJSONAdapterError("invalid_endpoint_path")
    return base_url.rstrip("/") + "/" + path


def _read_path(value: Any, path: str) -> Any:
    current = value
    if not path:
        return current
    for part in path.split("."):
        if isinstance(current, Mapping):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None
    return current


def _bounded_json(response: httpx.Response) -> Any:
    if len(response.content) > MAX_JSON_BYTES:
        raise HTTPJSONAdapterError("upstream_json_too_large")
    try:
        return response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPJSONAdapterError("upstream_json_invalid") from exc


@dataclass(frozen=True)
class HTTPJSONAdapterConfig:
    source_id: str
    source_name: str
    tier: str
    api_base_url: str
    api_hosts: tuple[str, ...]
    media_hosts: tuple[str, ...]
    search_path: str
    resolve_path: str
    result_path: str = ""
    query_parameter: str = "q"
    limit_parameter: str = "limit"
    api_key_env: str = ""
    api_key_header: str = "Authorization"
    api_key_prefix: str = "Bearer "
    search_fields: Mapping[str, str] = field(default_factory=lambda: {
        "id": "id", "title": "title", "artist": "artist", "album": "album",
        "duration": "duration", "isrc": "isrc", "codec": "codec",
        "quality": "quality", "sampleRate": "sampleRate", "bitDepth": "bitDepth",
    })
    resolve_url_path: str = "url"
    resolve_fields: Mapping[str, str] = field(default_factory=lambda: {
        "codec": "codec", "quality": "quality", "sampleRate": "sampleRate",
        "bitDepth": "bitDepth",
    })
    extra_search_params: Mapping[str, str] = field(default_factory=dict)


class HTTPJSONSourceAdapter:
    """A small common-REST adapter; unusual APIs should use dedicated adapters."""

    def __init__(self, config: HTTPJSONAdapterConfig, client: httpx.AsyncClient | None = None):
        if (not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", config.source_id)
                or not config.source_name or len(config.source_name) > 120
                or config.tier not in {"discovery", "curated", "last_resort"}):
            raise HTTPJSONAdapterError("invalid_adapter_identity")
        if not config.api_hosts or not config.media_hosts:
            raise HTTPJSONAdapterError("explicit_host_allowlists_required")
        self.config = config
        self.source_id = config.source_id
        self.source_name = config.source_name
        self.tier = config.tier
        self.enabled = True
        self._client = client
        self._base_url = _safe_host_url(config.api_base_url, config.api_hosts)
        if urlsplit(self._base_url).query:
            raise HTTPJSONAdapterError("api_base_query_not_allowed")
        if config.api_key_header and not re.fullmatch(r"[A-Za-z0-9-]{1,80}", config.api_key_header):
            raise HTTPJSONAdapterError("invalid_api_key_header")
        if config.api_key_env and not re.fullmatch(r"[A-Z][A-Z0-9_]{0,127}", config.api_key_env):
            raise HTTPJSONAdapterError("invalid_api_key_environment_name")
        _relative_endpoint(self._base_url, config.search_path)
        _relative_endpoint(self._base_url, config.resolve_path)

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "MyAudioSources/0.1"}
        if self.config.api_key_env:
            secret = os.environ.get(self.config.api_key_env, "").strip()
            if secret:
                headers[self.config.api_key_header] = self.config.api_key_prefix + secret
        return headers

    async def _get_json(self, url: str, params: Mapping[str, str] | None = None) -> Any:
        client = self._client
        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=False,
                                       trust_env=False, limits=httpx.Limits(max_connections=4))
        try:
            async with client.stream("GET", url, params=params, headers=self._headers(), follow_redirects=False) as response:
                if response.is_redirect:
                    raise HTTPJSONAdapterError("upstream_redirect_rejected")
                response.raise_for_status()
                chunks = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_JSON_BYTES:
                        raise HTTPJSONAdapterError("upstream_json_too_large")
                    chunks.append(chunk)
                try:
                    return json.loads(b"".join(chunks))
                except (ValueError, UnicodeDecodeError) as exc:
                    raise HTTPJSONAdapterError("upstream_json_invalid") from exc
        except HTTPJSONAdapterError:
            raise
        except httpx.HTTPStatusError as exc:
            raise HTTPJSONAdapterError("upstream_http_error") from exc
        except httpx.HTTPError as exc:
            raise HTTPJSONAdapterError("upstream_request_failed") from exc
        finally:
            if owns_client:
                await client.aclose()

    async def search(self, request: SearchRequest) -> list[dict[str, Any]]:
        params = dict(self.config.extra_search_params)
        params[self.config.query_parameter] = (request.query or request.title).strip()[:300]
        params[self.config.limit_parameter] = str(MAX_RESULTS)
        payload = await self._get_json(_relative_endpoint(self._base_url, self.config.search_path), params)
        rows = _read_path(payload, self.config.result_path)
        if not isinstance(rows, list):
            return []
        normalized = []
        for row in rows[:MAX_RESULTS]:
            if not isinstance(row, Mapping):
                continue
            item = {target: _read_path(row, source_path)
                    for target, source_path in self.config.search_fields.items()}
            if item.get("id") is None or item.get("title") is None:
                continue
            item["id"] = str(item["id"])[:500]
            item["title"] = str(item["title"])[:300]
            item["artist"] = str(item.get("artist") or "")[:300]
            item["album"] = str(item.get("album") or "")[:300]
            normalized.append(item)
        return normalized

    async def resolve(self, candidate: Candidate) -> dict[str, Any]:
        track_id = quote(str(candidate.track_id), safe="")
        path = self.config.resolve_path.replace("{track_id}", track_id)
        url = _relative_endpoint(self._base_url, path)
        payload = await self._get_json(url)
        stream_url = _read_path(payload, self.config.resolve_url_path)
        if not isinstance(stream_url, str) or not stream_url:
            raise HTTPJSONAdapterError("stream_url_missing")
        # Do not allow API responses to redirect playback to arbitrary hosts.
        _safe_host_url(stream_url, self.config.media_hosts)
        result: dict[str, Any] = {"url": stream_url}
        for target, source_path in self.config.resolve_fields.items():
            value = _read_path(payload, source_path)
            if value is not None:
                result[target] = value
        return result
