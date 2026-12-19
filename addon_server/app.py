"""MyAudioSources ReChord add-on gateway.

This service speaks the ReChord/BitChord HTTP add-on protocol and proxies only
explicitly configured, host-pinned upstream add-ons. It never executes add-on
code and never downloads audio media.
"""
import asyncio
import base64
import ipaddress
import json
import os
import socket
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query

from addon_server.drive_store import GoogleDriveStore
from fastapi.responses import JSONResponse

MAX_JSON_BYTES = 512 * 1024
TIMEOUT_SECONDS = 8.0
USER_AGENT = "MyAudioSources-Gateway/0.1"
ALLOWED_HOSTS = {
    "muzo": {"bitchord-addon.kouzu.in"},
    "serein": {"serein-alt.gaury.dev"},
}

app = FastAPI(title="MyAudioSources ReChord Gateway", version="0.1.0")
DATABASE_REFRESH_SECONDS = 300
_database_lock = asyncio.Lock()


def _drive_is_configured() -> bool:
    return all(os.environ.get(key, "").strip() for key in (
        "GOOGLE_DRIVE_CLIENT_ID", "GOOGLE_DRIVE_CLIENT_SECRET",
        "GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_DRIVE_FOLDER_ID",
    ))


def _read_local_database() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "database" / "provider-database.template.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict) and value.get("schemaVersion") == 1 and isinstance(value.get("providers"), list):
            return value
    except (OSError, json.JSONDecodeError):
        pass
    return {"schemaVersion": 1, "providers": []}


async def _refresh_provider_database(force: bool = False) -> None:
    now = time.monotonic()
    if not force and now - getattr(app.state, "database_last_attempt", 0.0) < DATABASE_REFRESH_SECONDS:
        return
    async with _database_lock:
        now = time.monotonic()
        if not force and now - getattr(app.state, "database_last_attempt", 0.0) < DATABASE_REFRESH_SECONDS:
            return
        app.state.database_last_attempt = now
        if not hasattr(app.state, "provider_database"):
            app.state.provider_database = _read_local_database()
            app.state.database_source = "local_seed"
            app.state.database_loaded_at = datetime.now(timezone.utc).isoformat()
        if not _drive_is_configured():
            app.state.database_status = "not_configured"
            return
        try:
            def load_from_drive():
                store = getattr(app.state, "drive_store", None)
                if store is None:
                    store = GoogleDriveStore()
                    app.state.drive_store = store
                value = store.read_json("providers.json", category="database")
                if value is None:
                    value = store.read_json("last_known_good.json", category="backup")
                return value
            value = await asyncio.to_thread(load_from_drive)
            if value is not None:
                if value.get("schemaVersion") != 1 or not isinstance(value.get("providers"), list):
                    raise ValueError("provider_database_schema_invalid")
                app.state.provider_database = value
                app.state.database_source = "google_drive"
                app.state.database_loaded_at = datetime.now(timezone.utc).isoformat()
                app.state.database_status = "connected"
            else:
                app.state.database_status = "empty_drive_using_local_seed"
        except Exception:
            # Never replace a known-good in-memory catalog with an empty/error result.
            app.state.database_status = "unavailable_using_last_known_good"


@dataclass(frozen=True, repr=False)
class Upstream:
    provider: str
    instance: str
    base_url: str
    host: str

    def __repr__(self) -> str:
        # Never include the secret-bearing base path in debug representations.
        return f"Upstream(provider={self.provider!r}, instance={self.instance!r}, host={self.host!r})"


def _base_from_manifest(raw: str, provider: str, instance: str,
                        configured_host: str | None = None) -> Upstream:
    parsed = urllib.parse.urlsplit(raw.strip())
    allowed = ALLOWED_HOSTS[provider]
    if provider == "serein" and instance == "alternate" and configured_host:
        # The alternate host is explicitly pinned by the deployer after discovery
        # and endpoint validation; it is never learned from an upstream redirect.
        allowed = {configured_host.strip().lower()}
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or parsed.port not in (None, 443)
            or parsed.hostname.lower() not in allowed
            or not parsed.path.endswith("/manifest.json")):
        raise ValueError("upstream_manifest_url_rejected")
    base_path = parsed.path[:-len("/manifest.json")].rstrip("/")
    base = urllib.parse.urlunsplit(("https", parsed.netloc, base_path, "", ""))
    return Upstream(provider, instance, base, parsed.hostname.lower())


def configured_upstreams() -> list[Upstream]:
    """Read private manifest URLs from runtime environment; never return them in API output."""
    result = []
    # Try Serein before Muzo so the credit-limited Muzo source remains a fallback.
    for provider, instance, env_name in (
        ("serein", "primary", "SEREIN_ADDON_URL"),
        ("serein", "alternate", "SEREIN_ALT_ADDON_URL"),
        ("muzo", "primary", "MUZO_ADDON_URL"),
    ):
        raw = os.environ.get(env_name, "").strip()
        if not raw:
            continue
        try:
            host = os.environ.get("SEREIN_ALT_ALLOWED_HOST", "") if instance == "alternate" else None
            result.append(_base_from_manifest(raw, provider, instance, host))
        except ValueError:
            # Bad configuration is excluded, without reflecting its secret value.
            continue
    return result


def _assert_public_dns(host: str) -> None:
    records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = {item[4][0] for item in records}
    if not addresses:
        raise ValueError("dns_no_addresses")
    for address in addresses:
        if not ipaddress.ip_address(address.split("%", 1)[0]).is_global:
            raise ValueError("non_public_dns_address_refused")


async def _get_json(upstream: Upstream, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    if not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path:
        raise ValueError("invalid_upstream_path")
    _assert_public_dns(upstream.host)
    url = upstream.base_url + path
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
        response = await client.get(url, params=params, headers=headers)
    if response.is_redirect:
        raise ValueError("upstream_redirect_refused")
    if response.status_code != 200:
        raise ValueError(f"upstream_http_{response.status_code}")
    if len(response.content) > MAX_JSON_BYTES:
        raise ValueError("upstream_response_too_large")
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("upstream_json_root_invalid")
    return payload


def _encode_track_id(provider: str, instance: str, raw_id: str) -> str:
    token = base64.urlsafe_b64encode(raw_id.encode("utf-8")).decode("ascii").rstrip("=")
    return f"{provider}.{instance}.{token}"


def _decode_track_id(value: str) -> tuple[str, str, str]:
    try:
        provider, instance, token = value.split(".", 2)
        if provider not in ALLOWED_HOSTS or instance not in {"primary", "alternate"}:
            raise ValueError
        padded = token + "=" * (-len(token) % 4)
        raw_id = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        if not raw_id or len(raw_id) > 500:
            raise ValueError
        return provider, instance, raw_id
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Unknown track identifier") from exc


@app.on_event("startup")
async def initialize_provider_database():
    await _refresh_provider_database(force=True)


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "service": "MyAudioSources ReChord Gateway"}


@app.get("/manifest.json")
async def manifest():
    return {
        "id": "myaudiosources-rechord",
        "name": "MyAudioSources · ReChord",
        "version": "0.1.0",
        "description": "Validated multi-provider gateway with provider-isolated track IDs.",
        "resources": ["search", "stream"],
    }


@app.get("/search")
async def search(q: str = Query(default="", max_length=200),
                 title: str = Query(default="", max_length=200),
                 artist: str = Query(default="", max_length=200),
                 quality: str = Query(default="", max_length=80),
                 atmos: str = Query(default="", max_length=40)):
    query = q.strip()
    if not query:
        return {"tracks": []}
    await _refresh_provider_database()
    upstreams = configured_upstreams()
    if not upstreams:
        raise HTTPException(status_code=503, detail="No providers are configured")
    tracks: list[dict[str, Any]] = []
    failures = 0
    for upstream in upstreams:
        params = {"q": query}
        for key, value in (("title", title), ("artist", artist), ("quality", quality), ("atmos", atmos)):
            if value:
                params[key] = value
        try:
            payload = await _get_json(upstream, "/search", params)
            rows = payload.get("tracks", [])
            if not isinstance(rows, list):
                failures += 1
                continue
            for row in rows[:30]:
                if not isinstance(row, dict) or not isinstance(row.get("id"), (str, int)):
                    continue
                item = dict(row)
                item["id"] = _encode_track_id(upstream.provider, upstream.instance, str(row["id"]))
                # Force playback through our namespaced /stream route.
                item.pop("streamURL", None)
                tracks.append(item)
            # First provider with usable results wins; later providers are fallbacks.
            # This avoids spending Muzo search credits when an earlier source works.
            if tracks:
                break
        except (httpx.HTTPError, ValueError, OSError, KeyError):
            failures += 1
            continue
    if not tracks and failures and not upstreams:
        raise HTTPException(status_code=503, detail="No providers are configured")
    if not tracks and failures == len(upstreams) and upstreams:
        raise HTTPException(status_code=503, detail="Configured providers are temporarily unavailable")
    return {"tracks": tracks}


@app.get("/stream/{track_id:path}")
async def stream(track_id: str,
                 quality: str = Query(default="", max_length=80),
                 atmos: str = Query(default="", max_length=40)):
    provider, instance, raw_id = _decode_track_id(track_id)
    upstream = next((item for item in configured_upstreams()
                     if item.provider == provider and item.instance == instance), None)
    if upstream is None:
        raise HTTPException(status_code=503, detail="The provider instance is not configured")
    params = {}
    if quality:
        params["quality"] = quality
    if atmos:
        params["atmos"] = atmos
    encoded_id = urllib.parse.quote(raw_id, safe="")
    try:
        payload = await _get_json(upstream, f"/stream/{encoded_id}", params)
    except (httpx.HTTPError, ValueError, OSError) as exc:
        raise HTTPException(status_code=502, detail="The selected provider could not resolve this stream") from exc
    media_url = payload.get("url")
    if not isinstance(media_url, str) or not media_url.startswith("https://"):
        raise HTTPException(status_code=404, detail="The provider returned no playable HTTPS stream")
    # Return provider-declared metadata unchanged, but do not fetch the media URL.
    return JSONResponse(payload)


@app.get("/status")
async def status():
    """Safe health summary; no private URL paths, query strings or credentials are returned."""
    await _refresh_provider_database()
    rows = []
    for upstream in configured_upstreams():
        try:
            manifest_data = await _get_json(upstream, "/manifest.json")
            rows.append({"provider": upstream.provider, "instance": upstream.instance,
                         "host": upstream.host, "manifest": "ok",
                         "name": str(manifest_data.get("name", ""))[:80]})
        except (httpx.HTTPError, ValueError, OSError):
            rows.append({"provider": upstream.provider, "instance": upstream.instance,
                         "host": upstream.host, "manifest": "unavailable"})
    database = getattr(app.state, "provider_database", _read_local_database())
    return {
        "providers": rows,
        "providerDatabase": {
            "source": getattr(app.state, "database_source", "local_seed"),
            "status": getattr(app.state, "database_status", "not_checked"),
            "recordCount": len(database.get("providers", [])),
            "lastLoadedAt": getattr(app.state, "database_loaded_at", None),
            "driveConfigured": _drive_is_configured(),
        },
    }
