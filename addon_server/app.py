"""MyAudioSources ReChord add-on gateway.

This service speaks the ReChord/BitChord HTTP add-on protocol and proxies only
explicitly configured, host-pinned upstream add-ons. It never executes add-on
code and never downloads audio media.
"""
import asyncio
import base64
import ipaddress
import json
import math
import hmac
import http.client
import ssl
import urllib.error
import urllib.request
import os
import re
import socket
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, Request

from addon_server.drive_store import GoogleDriveStore
from fastapi.responses import JSONResponse

MAX_JSON_BYTES = 512 * 1024
TIMEOUT_SECONDS = 8.0
USER_AGENT = "MyAudioSources-Gateway/0.1"
ALLOWED_HOSTS = {
    "muzo": {"bitchord-addon.kouzu.in"},
    "serein": {"serein-alt.gaury.dev", "serein.gaury.dev", "addon.serein.gaury.dev"},
}

app = FastAPI(title="MyAudioSources ReChord Gateway", version="0.1.0")
DATABASE_REFRESH_SECONDS = 300
METRICS_FLUSH_EVERY = 10
PROVIDER_FAILURE_THRESHOLD = 3
PROVIDER_COOLDOWN_SECONDS = (60, 300, 900)
_metrics_lock = asyncio.Lock()
_database_lock = asyncio.Lock()


def _empty_metrics() -> dict[str, Any]:
    return {"schemaVersion": 1, "providers": {}}


def _metric_key(upstream: "Upstream") -> str:
    return f"{upstream.provider}.{upstream.instance}"


async def _ensure_metrics_loaded() -> None:
    if getattr(app.state, "provider_metrics_loaded", False):
        return
    app.state.provider_metrics_loaded = True
    app.state.provider_metrics = _empty_metrics()
    if not _drive_is_configured():
        return
    try:
        def load():
            store = getattr(app.state, "drive_store", None) or GoogleDriveStore()
            app.state.drive_store = store
            return store.read_json("provider_metrics.json", category="metrics")
        value = await asyncio.to_thread(load)
        if isinstance(value, dict) and value.get("schemaVersion") == 1 and isinstance(value.get("providers"), dict):
            app.state.provider_metrics = value
    except Exception:
        return


def _safe_upstream_error_code(exc: BaseException) -> str:
    """Return a bounded diagnostic code; never persist exception text or URLs."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException)):
        return "upstream_timeout"
    message = str(exc).lower()
    if message.startswith("upstream_http_"):
        suffix = message.rsplit("_", 1)[-1]
        if suffix.isdigit():
            status = int(suffix)
            if status in {401, 403, 404, 429}:
                return f"upstream_http_{status}"
            if 500 <= status <= 599:
                return "upstream_http_5xx"
            return "upstream_http_error"
    known = {
        "upstream_redirect_refused": "upstream_redirect_refused",
        "upstream_json_invalid": "upstream_json_invalid",
        "upstream_json_root_invalid": "upstream_json_invalid",
        "upstream_response_too_large": "upstream_response_too_large",
        "upstream_dns_failed": "upstream_dns_error",
        "upstream_dns_no_addresses": "upstream_dns_error",
        "upstream_dns_invalid_address": "upstream_dns_error",
        "upstream_tls_failed": "upstream_tls_error",
        "upstream_connect_failed": "upstream_connect_error",
        "upstream_request_failed": "upstream_network_error",
    }
    for prefix, code in known.items():
        if message.startswith(prefix):
            return code
    if isinstance(exc, (httpx.HTTPError, OSError)):
        return "upstream_network_error"
    return "upstream_error"


async def _record_provider_event(upstream: "Upstream", event: str, elapsed_ms: float, error_code: str | None = None) -> None:
    await _ensure_metrics_loaded()
    async with _metrics_lock:
        metrics = app.state.provider_metrics
        row = metrics["providers"].setdefault(_metric_key(upstream), {
            "searchAttempts": 0, "searchSuccesses": 0, "searchEmpty": 0,
            "searchErrors": 0, "streamAttempts": 0, "streamSuccesses": 0,
            "streamErrors": 0, "avgSearchResponseMs": None, "avgStreamResponseMs": None, "lastOutcome": None,
            "lastChecked": None, "consecutiveFailures": 0, "totalFailureStreaks": 0,
            "cooldownUntil": None, "cooldownCount": 0, "lastFailure": None, "lastErrorCode": None,
            "errorCodeCounts": {},
        })
        # Backward-compatible migration for metrics written before error-code
        # aggregation was introduced.
        if not isinstance(row.get("errorCodeCounts"), dict):
            row["errorCodeCounts"] = {}
        if event.startswith("search_"):
            row["searchAttempts"] += 1
            if event == "search_success":
                row["searchSuccesses"] += 1
            elif event == "search_empty":
                row["searchEmpty"] += 1
            else:
                row["searchErrors"] += 1
        else:
            row["streamAttempts"] += 1
            if event == "stream_success":
                row["streamSuccesses"] += 1
            else:
                row["streamErrors"] += 1
        latency_key = "avgSearchResponseMs" if event.startswith("search_") else "avgStreamResponseMs"
        sample_count = row["searchAttempts"] if event.startswith("search_") else row["streamAttempts"]
        previous = row[latency_key]
        row[latency_key] = round(float(elapsed_ms) if previous is None else
                                 ((float(previous) * (sample_count - 1) + float(elapsed_ms)) / sample_count), 1)
        now_epoch = time.time()
        row["lastOutcome"] = event
        row["lastChecked"] = datetime.now(timezone.utc).isoformat()
        if event in {"search_error", "stream_error"}:
            streak = int(row.get("consecutiveFailures", 0)) + 1
            row["consecutiveFailures"] = streak
            row["lastFailure"] = event
            safe_code = error_code if isinstance(error_code, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", error_code) else "upstream_error"
            row["lastErrorCode"] = safe_code
            counts = row["errorCodeCounts"]
            counts[safe_code] = int(counts.get(safe_code, 0)) + 1
            if streak == 1:
                row["totalFailureStreaks"] = int(row.get("totalFailureStreaks", 0)) + 1
            if streak >= PROVIDER_FAILURE_THRESHOLD:
                tier = min(streak - PROVIDER_FAILURE_THRESHOLD, len(PROVIDER_COOLDOWN_SECONDS) - 1)
                duration = PROVIDER_COOLDOWN_SECONDS[tier]
                row["cooldownUntil"] = max(float(row.get("cooldownUntil") or 0), now_epoch + duration)
                row["cooldownCount"] = int(row.get("cooldownCount", 0)) + 1
        elif event in {"search_success", "stream_success"}:
            row["consecutiveFailures"] = 0
            row["cooldownUntil"] = None
            row["lastFailure"] = None
            row["lastErrorCode"] = None
        app.state.metrics_pending = getattr(app.state, "metrics_pending", 0) + 1
        should_flush = app.state.metrics_pending >= METRICS_FLUSH_EVERY
    if should_flush and _drive_is_configured():
        try:
            async with _metrics_lock:
                snapshot = json.loads(json.dumps(app.state.provider_metrics))
                app.state.metrics_pending = 0
            def save():
                store = getattr(app.state, "drive_store", None) or GoogleDriveStore()
                app.state.drive_store = store
                store.save_json("provider_metrics.json", snapshot, category="metrics")
            await asyncio.to_thread(save)
        except Exception:
            app.state.metrics_pending = max(getattr(app.state, "metrics_pending", 0), METRICS_FLUSH_EVERY)


def _is_provider_cooling_down(upstream: "Upstream", now: float | None = None) -> bool:
    row = getattr(app.state, "provider_metrics", {}).get("providers", {}).get(_metric_key(upstream), {})
    until = row.get("cooldownUntil")
    return bool(until and float(until) > (time.time() if now is None else now))


def _ranked_upstreams(upstreams: list["Upstream"]) -> list["Upstream"]:
    """Try Serein main first and automatically fall back to alternate on error/empty results.

    Muzo precedes Han Hi-Res to preserve curated fallback order. Health history never
    permanently changes configured priority; each request can recover to main.
    """
    priority = {
        ("serein", "primary"): 0,
        ("serein", "alternate"): 1,
        ("muzo", "primary"): 2,
        ("hanhires", "primary"): 3,
    }
    original = {_metric_key(item): index for index, item in enumerate(upstreams)}
    return sorted(
        upstreams,
        key=lambda item: (priority.get((item.provider, item.instance), 99),
                          original[_metric_key(item)]),
    )


def _filter_upstreams(upstreams: list["Upstream"], provider: str = "",
                      instance: str = "") -> list["Upstream"]:
    """Optionally isolate a provider and instance for controlled diagnostics."""
    selected = upstreams
    if provider:
        selected = [item for item in selected if item.provider == provider]
    if instance:
        selected = [item for item in selected if item.instance == instance]
    return selected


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
    if provider == "serein" and instance == "primary":
        allowed = {"serein.gaury.dev", "addon.serein.gaury.dev"}
    if provider == "serein" and instance == "alternate":
        # The alternate credential may be generated by either official Serein
        # portal. Keep the host restricted to the explicit Serein allowlist.
        allowed = ALLOWED_HOSTS["serein"]
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or parsed.port not in (None, 443)
            or parsed.hostname.lower() not in allowed
            or not parsed.path.endswith("/manifest.json")):
        raise ValueError("upstream_manifest_url_rejected")
    base_path = parsed.path[:-len("/manifest.json")].rstrip("/")
    base = urllib.parse.urlunsplit(("https", parsed.netloc, base_path, "", ""))
    return Upstream(provider, instance, base, parsed.hostname.lower())


def _serein_shared_endpoint() -> bool:
    """Report equality only for two independently policy-validated URLs."""
    try:
        primary = _base_from_manifest(os.environ.get("SEREIN_ADDON_URL", ""), "serein", "primary")
        alternate = _base_from_manifest(os.environ.get("SEREIN_ALT_ADDON_URL", ""), "serein", "alternate")
        return primary.base_url == alternate.base_url
    except ValueError:
        return False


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
            upstream = _base_from_manifest(raw, provider, instance)
            # The two portal pages can issue the same private manifest URL.
            # Keep the primary identity and avoid probing/counting the same
            # upstream twice when both environment variables point to it.
            if any(
                existing.provider == upstream.provider
                and existing.base_url == upstream.base_url
                for existing in result
            ):
                continue
            result.append(upstream)
        except ValueError:
            # Bad configuration is excluded, without reflecting its secret value.
            continue
    return result


def _resolve_public_sockaddrs(host: str, port: int):
    """Resolve, validate, and return the exact socket addresses used to connect."""
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("upstream_dns_failed") from exc
    if not records:
        raise ValueError("upstream_dns_no_addresses")
    for family, _socktype, _proto, _canonname, sockaddr in records:
        address = sockaddr[0].split("%", 1)[0]
        try:
            if not ipaddress.ip_address(address).is_global:
                raise ValueError("non_public_dns_address_refused")
        except ValueError as exc:
            if str(exc) == "non_public_dns_address_refused":
                raise
            raise ValueError("upstream_dns_invalid_address") from exc
    return records


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a validated IP while preserving origin-host TLS SNI and checks."""
    def connect(self):
        records = _resolve_public_sockaddrs(self.host, self.port)
        last_error = None
        for family, socktype, proto, _canonname, sockaddr in records:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(self.timeout)
            try:
                # Use the exact sockaddr just validated; do not trigger another DNS lookup.
                sock.connect(sockaddr)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                last_error = exc
                sock.close()
        raise ValueError("upstream_connect_failed") from last_error


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PinnedHTTPSConnection, req)


def _redirect_diagnostic(url: str, exc: urllib.error.HTTPError) -> dict:
    """Classify a refused redirect without exposing any destination text."""
    result = {"status": exc.code, "destination": "invalid", "https": False}
    try:
        location = exc.headers.get("Location", "") if exc.headers else ""
        if not location or len(location) > 8192 or any(ord(c) < 32 for c in location):
            return result
        source = urllib.parse.urlsplit(url)
        target = urllib.parse.urlsplit(urllib.parse.urljoin(url, location))
        result["https"] = target.scheme == "https"
        if not target.hostname or target.username or target.password or target.port not in (None, 443):
            return result
        if target.hostname == source.hostname:
            result["destination"] = "same_host"
        elif any(source.hostname in hosts and target.hostname in hosts for hosts in ALLOWED_HOSTS.values()):
            result["destination"] = "approved_provider_host"
        else:
            result["destination"] = "unapproved_host"
    except (ValueError, TypeError):
        pass
    return result


class _RefusedRedirect(ValueError):
    def __init__(self, diagnostic: dict):
        super().__init__("upstream_redirect_refused")
        self.diagnostic = diagnostic


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get_json_sync(url: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _PinnedHTTPSHandler(context=ssl.create_default_context()),
        _NoRedirects(),
    )
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise ValueError(f"upstream_http_{response.status}")
            body = response.read(MAX_JSON_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            raise _RefusedRedirect(_redirect_diagnostic(url, exc)) from exc
        raise ValueError(f"upstream_http_{exc.code}") from exc
    except urllib.error.URLError as exc:
        # urllib wraps socket/TLS failures in URLError. Preserve only a
        # coarse diagnostic class; never expose the reason or remote details.
        reason = exc.reason
        if isinstance(reason, socket.gaierror):
            raise ValueError("upstream_dns_failed") from exc
        if isinstance(reason, ssl.SSLError):
            raise ValueError("upstream_tls_failed") from exc
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise TimeoutError("upstream_timeout") from exc
        if isinstance(reason, ConnectionError):
            raise ValueError("upstream_connect_failed") from exc
        raise ValueError("upstream_request_failed") from exc
    except ssl.SSLError as exc:
        raise ValueError("upstream_tls_failed") from exc
    except (TimeoutError, socket.timeout):
        raise
    except OSError as exc:
        if isinstance(exc, socket.gaierror):
            raise ValueError("upstream_dns_failed") from exc
        if isinstance(exc, ConnectionError):
            raise ValueError("upstream_connect_failed") from exc
        raise ValueError("upstream_request_failed") from exc
    if len(body) > MAX_JSON_BYTES:
        raise ValueError("upstream_response_too_large")
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("upstream_json_invalid") from exc
    if not isinstance(payload, dict):
        raise ValueError("upstream_json_root_invalid")
    return payload


async def _get_json(upstream: Upstream, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    if not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path:
        raise ValueError("invalid_upstream_path")
    url = upstream.base_url + path
    return await asyncio.wait_for(
        asyncio.to_thread(_get_json_sync, url, params),
        timeout=TIMEOUT_SECONDS + 1.0,
    )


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
    await _ensure_metrics_loaded()


def _deployment_revision() -> str | None:
    """Return only a validated Render Git revision, never arbitrary environment text."""
    revision = os.environ.get("RENDER_GIT_COMMIT", "")
    return revision.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", revision) else None


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "service": "MyAudioSources ReChord Gateway",
            "deploymentRevision": _deployment_revision()}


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
                 atmos: str = Query(default="", max_length=40),
                 provider: str = "",
                 instance: str = "",
                 candidate_limit: int = 30):
    candidate_limit = max(1, min(60, candidate_limit))
    query = q.strip()
    if provider and provider not in {"serein", "muzo"}:
        raise HTTPException(status_code=400, detail="Unsupported provider filter")
    if instance and (instance not in {"primary", "alternate"} or not provider):
        raise HTTPException(status_code=400, detail="An instance filter requires a supported provider")
    if provider == "muzo" and instance == "alternate":
        raise HTTPException(status_code=400, detail="Unsupported provider instance filter")
    if not query:
        return {"tracks": []}
    await _refresh_provider_database()
    await _ensure_metrics_loaded()
    upstreams = _filter_upstreams(_ranked_upstreams(configured_upstreams()), provider, instance)
    if not upstreams:
        raise HTTPException(status_code=503, detail="No providers are configured")
    tracks: list[dict[str, Any]] = []
    failures = 0
    for upstream in upstreams:
        if _is_provider_cooling_down(upstream):
            continue
        params = {"q": query}
        for key, value in (("title", title), ("artist", artist), ("quality", quality), ("atmos", atmos)):
            if value:
                params[key] = value
        started = time.perf_counter()
        try:
            payload = await _get_json(upstream, "/search", params)
            rows = payload.get("tracks", [])
            if not isinstance(rows, list):
                failures += 1
                await _record_provider_event(upstream, "search_error", (time.perf_counter() - started) * 1000)
                continue
            before_count = len(tracks)
            for row in rows[:candidate_limit]:
                if not isinstance(row, dict) or not isinstance(row.get("id"), (str, int)):
                    continue
                item = dict(row)
                item["id"] = _encode_track_id(upstream.provider, upstream.instance, str(row["id"]))
                # Force playback through our namespaced /stream route.
                item.pop("streamURL", None)
                tracks.append(item)
            # First provider with usable results wins; later providers are fallbacks.
            # This avoids spending Muzo search credits when an earlier source works.
            if len(tracks) > before_count:
                await _record_provider_event(upstream, "search_success", (time.perf_counter() - started) * 1000)
                break
            await _record_provider_event(upstream, "search_empty", (time.perf_counter() - started) * 1000)
        except (httpx.HTTPError, ValueError, OSError, KeyError, asyncio.TimeoutError) as exc:
            failures += 1
            await _record_provider_event(
                upstream, "search_error", (time.perf_counter() - started) * 1000,
                _safe_upstream_error_code(exc),
            )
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
    started = time.perf_counter()
    try:
        payload = await _get_json(upstream, f"/stream/{encoded_id}", params)
    except (httpx.HTTPError, ValueError, OSError, asyncio.TimeoutError) as exc:
        await _record_provider_event(
            upstream, "stream_error", (time.perf_counter() - started) * 1000,
            _safe_upstream_error_code(exc),
        )
        raise HTTPException(status_code=502, detail="The selected provider could not resolve this stream") from exc
    media_url = payload.get("url")
    if not isinstance(media_url, str) or not media_url.startswith("https://"):
        await _record_provider_event(upstream, "stream_error", (time.perf_counter() - started) * 1000, "provider_invalid_stream_response")
        raise HTTPException(status_code=404, detail="The provider returned no playable HTTPS stream")
    await _record_provider_event(upstream, "stream_success", (time.perf_counter() - started) * 1000)
    return JSONResponse(payload)


@app.get("/status")
async def status():
    """Safe health summary; no private URL paths, query strings or credentials are returned."""
    await _refresh_provider_database()
    await _ensure_metrics_loaded()
    rows = []
    for upstream in _ranked_upstreams(configured_upstreams()):
        try:
            manifest_data = await _get_json(upstream, "/manifest.json")
            rows.append({"provider": upstream.provider, "instance": upstream.instance,
                         "host": upstream.host, "manifest": "ok", "manifestErrorCode": None,
                         "name": str(manifest_data.get("name", ""))[:80]})
        except (httpx.HTTPError, ValueError, OSError, asyncio.TimeoutError) as exc:
            # Expose only a bounded diagnostic code. Never return exception text,
            # private manifest paths, response bodies, or credentials.
            rows.append({"provider": upstream.provider, "instance": upstream.instance,
                         "host": upstream.host, "manifest": "unavailable",
                         "manifestErrorCode": _safe_upstream_error_code(exc),
                         **({"redirectDiagnostic": exc.diagnostic} if isinstance(exc, _RefusedRedirect) else {})})
    database = getattr(app.state, "provider_database", _read_local_database())
    return {
        "deploymentRevision": _deployment_revision(),
        "providers": rows,
        "sereinSharedEndpoint": _serein_shared_endpoint(),
        "providerHealth": {
            _metric_key(upstream): {
                "state": "cooldown" if _is_provider_cooling_down(upstream) else
                         ("degraded" if int(getattr(app.state, "provider_metrics", {}).get("providers", {}).get(_metric_key(upstream), {}).get("consecutiveFailures", 0)) else "available"),
                "cooldownRemainingSeconds": max(0, int(float(getattr(app.state, "provider_metrics", {}).get("providers", {}).get(_metric_key(upstream), {}).get("cooldownUntil") or 0) - time.time())),
            } for upstream in configured_upstreams()
        },
        "providerMetrics": {
            key: {
                "searchAttempts": int(value.get("searchAttempts", 0)),
                "searchSuccesses": int(value.get("searchSuccesses", 0)),
                "searchEmpty": int(value.get("searchEmpty", 0)),
                "searchErrors": int(value.get("searchErrors", 0)),
                "streamAttempts": int(value.get("streamAttempts", 0)),
                "streamSuccesses": int(value.get("streamSuccesses", 0)),
                "streamErrors": int(value.get("streamErrors", 0)),
                "avgSearchResponseMs": value.get("avgSearchResponseMs"),
                "avgStreamResponseMs": value.get("avgStreamResponseMs"),
                "lastOutcome": value.get("lastOutcome"),
                "lastChecked": value.get("lastChecked"),
                "consecutiveFailures": int(value.get("consecutiveFailures", 0)),
                "cooldownUntil": value.get("cooldownUntil"),
                "cooldownRemainingSeconds": max(0, int(float(value.get("cooldownUntil") or 0) - time.time())),
                "cooldownCount": int(value.get("cooldownCount", 0)),
                "lastFailure": value.get("lastFailure"),
                "lastErrorCode": value.get("lastErrorCode"),
                "errorCodeCounts": {
                    code: int(count) for code, count in value.get("errorCodeCounts", {}).items()
                    if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", code)
                } if isinstance(value.get("errorCodeCounts", {}), dict) else {},
            } for key, value in getattr(app.state, "provider_metrics", {}).get("providers", {}).items()
        },
        "providerDatabase": {
            "source": getattr(app.state, "database_source", "local_seed"),
            "status": getattr(app.state, "database_status", "not_checked"),
            "recordCount": len(database.get("providers", [])),
            "lastLoadedAt": getattr(app.state, "database_loaded_at", None),
            "driveConfigured": _drive_is_configured(),
        },
    }

# Local desktop agent reporting is deliberately separate from ReChord routes.
AGENT_MAX_BODY_BYTES = 16 * 1024
AGENT_HEARTBEAT_STALE_SECONDS = 15 * 60


def _validated_agent_report(payload: Any) -> dict[str, Any]:
    """Validate and project a minimal, non-identifying local-agent heartbeat."""
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise HTTPException(status_code=400, detail="Invalid agent report schema")
    version = payload.get("agent_version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z.+_-]{1,32}", version):
        raise HTTPException(status_code=400, detail="Invalid agent version")
    status_value = payload.get("status")
    if status_value not in {"healthy", "warning", "critical"}:
        raise HTTPException(status_code=400, detail="Invalid agent status")
    timestamp = payload.get("timestamp_utc")
    if not isinstance(timestamp, str) or len(timestamp) > 40:
        raise HTTPException(status_code=400, detail="Invalid agent timestamp")
    try:
        parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if parsed_timestamp.tzinfo is None:
            raise ValueError("timezone_required")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid agent timestamp") from exc

    storage = payload.get("storage")
    if not isinstance(storage, dict):
        raise HTTPException(status_code=400, detail="Invalid storage report")
    safe_storage: dict[str, float] = {}
    for key in ("total_gib", "used_gib", "free_gib", "free_percent", "threshold_gib"):
        value = storage.get(key)
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or value < 0 or value > 1_000_000 or not math.isfinite(float(value))):
            raise HTTPException(status_code=400, detail="Invalid storage measurement")
        if value < 0 or value > 1_000_000:
            raise HTTPException(status_code=400, detail="Storage measurement out of range")
        safe_storage[key] = round(float(value), 3)

    folders = payload.get("required_directories", {})
    if not isinstance(folders, dict) or len(folders) > 32:
        raise HTTPException(status_code=400, detail="Invalid directory status")
    safe_folders: dict[str, bool] = {}
    for name, exists in folders.items():
        if (not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", name)
                or not isinstance(exists, bool)):
            raise HTTPException(status_code=400, detail="Invalid directory status")
        safe_folders[name] = exists

    warnings = payload.get("warnings", [])
    if not isinstance(warnings, list) or len(warnings) > 20 or any(
        not isinstance(item, str) or len(item) > 120 for item in warnings
    ):
        raise HTTPException(status_code=400, detail="Invalid warning list")
    return {
        "schema_version": 1,
        "agent_version": version,
        "timestamp_utc": parsed_timestamp.astimezone(timezone.utc).isoformat(),
        "status": status_value,
        "storage": safe_storage,
        "required_directories": safe_folders,
        "warnings": warnings,
        "network_enabled": False,
        "remote_command_execution": False,
    }


@app.post("/agent/heartbeat")
async def agent_heartbeat(request: Request):
    """Accept a bounded health-only report from the authenticated local agent."""
    expected_token = os.environ.get("AGENT_REPORT_TOKEN", "").strip()
    if not expected_token:
        raise HTTPException(status_code=503, detail="Agent reporting is not configured")
    supplied = request.headers.get("authorization", "")
    if not supplied.startswith("Bearer ") or not hmac.compare_digest(
        supplied[7:], expected_token
    ):
        raise HTTPException(status_code=401, detail="Unauthorized")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > AGENT_MAX_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Agent report too large")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid content length") from exc
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > AGENT_MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Agent report too large")
    try:
        payload = json.loads(bytes(body))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON report") from exc
    report = _validated_agent_report(payload)
    received_at = datetime.now(timezone.utc)
    # Keep only the latest projected report in process memory. No raw request,
    # machine name, path, credentials, media URL, or command is persisted.
    app.state.local_agent_report = report
    app.state.local_agent_received_at = received_at
    return {"accepted": True, "received_at": received_at.isoformat()}


@app.get("/agent/status")
async def agent_status():
    """Expose only a coarse, read-only heartbeat state; never the report contents."""
    received_at = getattr(app.state, "local_agent_received_at", None)
    if received_at is None:
        return {"state": "not_seen", "last_seen": None}
    age = max(0, int((datetime.now(timezone.utc) - received_at).total_seconds()))
    report = getattr(app.state, "local_agent_report", {})
    return {
        "state": "stale" if age > AGENT_HEARTBEAT_STALE_SECONDS else report.get("status", "unknown"),
        "last_seen": received_at.isoformat(),
        "age_seconds": age,
        "agent_version": report.get("agent_version"),
        "storage": {
            "free_gib": report.get("storage", {}).get("free_gib"),
            "free_percent": report.get("storage", {}).get("free_percent"),
        },
    }



# Discovery-only ReChord endpoints are isolated under /discovery. The existing
# root manifest/search/stream routes continue to serve the known-provider gateway.
from addon_server.discovery import router as discovery_router
app.include_router(discovery_router, prefix="/discovery")

# Read-only catalog restoration; no changes to Discovery or fallback routing.
from addon_server.catalog_runtime import install_catalog_runtime
install_catalog_runtime(app)


# Explicit opt-in integrated addon. Root and Discovery-only clients keep their
# existing route contracts and provider behavior.
from addon_server.unified import install_unified
unified_service = install_unified(app, search, stream, configured_upstreams)
