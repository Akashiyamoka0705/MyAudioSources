#!/usr/bin/env python3
"""Safe live reachability probe for BitChord's native JioSaavn source.

Checks public search and song-details JSON endpoints only. It never decrypts,
logs, downloads, or dereferences the encrypted media URL.
"""
import ipaddress, json, socket, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "catalog" / "jiosaavn_status.json"
HOST = "www.jiosaavn.com"
API_URL = "https://www.jiosaavn.com/api.php"
QUERY = "Yellow Coldplay"
TIMEOUT = 8
MAX_BYTES = 512 * 1024

class ProbeError(ValueError):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProbeError("redirect_refused")

def check_public_dns():
    try:
        records = socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ProbeError("dns_resolution_failed") from exc
    addresses = {row[4][0] for row in records}
    if not addresses:
        raise ProbeError("dns_no_addresses")
    for address in addresses:
        if not ipaddress.ip_address(address.split("%", 1)[0]).is_global:
            raise ProbeError("non_public_dns_address_refused")

def fetch_json(params, opener=None):
    check_public_dns()
    url = API_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "MyAudioSources-JioSaavnMonitor/1.0",
    }, method="GET")
    opener = opener or urllib.request.build_opener(NoRedirect())
    try:
        response = opener.open(request, timeout=TIMEOUT)
        with response:
            if response.status != 200:
                raise ProbeError("unexpected_http_status")
            # JioSaavn's API may serve JSON with a non-JSON Content-Type.
            # The body is still bounded and must parse as JSON below.
            raw = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise ProbeError("redirect_refused") from exc
        raise ProbeError(f"http_{exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProbeError("network_or_timeout") from exc
    if len(raw) > MAX_BYTES:
        raise ProbeError("response_too_large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProbeError("invalid_json") from exc
    if not isinstance(payload, (dict, list)):
        raise ProbeError("unexpected_json_root")
    return payload

def artist_names(song):
    info = song.get("more_info") or {}
    artist_map = info.get("artistMap") or {}
    primary = artist_map.get("primary_artists") or []
    return ", ".join(a.get("name", "") for a in primary if isinstance(a, dict) and a.get("name"))

def detail_song(payload, requested_id):
    if isinstance(payload, dict):
        songs = payload.get("songs")
        if isinstance(songs, list) and songs and isinstance(songs[0], dict):
            return songs[0]
        keyed = payload.get(requested_id)
        if isinstance(keyed, dict):
            return keyed
        for value in payload.values():
            if isinstance(value, dict) and (value.get("id") == requested_id or value.get("more_info")):
                return value
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload[0]
    return None

def monitor(fetcher=fetch_json):
    report = {
        "checkedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "service": "JioSaavn", "host": HOST, "query": QUERY,
        "status": "unknown", "checks": {},
        "notice": "API reachability and metadata check only; no decryption, media download, playback, or audio-quality certification."
    }
    try:
        search = fetcher({
            "__call": "search.getResults", "_format": "json", "_marker": "0",
            "api_version": "4", "ctx": "android", "q": QUERY, "p": "1", "n": "10",
        })
        results = search.get("results", []) if isinstance(search, dict) else []
        if not isinstance(results, list):
            raise ProbeError("search_results_not_array")
        match = next((row for row in results
                      if isinstance(row, dict)
                      and row.get("title", "").strip().casefold() == "yellow"
                      and "coldplay" in artist_names(row).casefold()), None)
        if match is None:
            report["checks"]["search"] = "no_exact_match"
            report["searchResultCount"] = len(results)
            report["status"] = "degraded"
            return report
        song_id = match.get("id")
        if not isinstance(song_id, str) or not song_id:
            raise ProbeError("matched_track_missing_id")
        report["checks"]["search"] = "passed"
        report["searchResultCount"] = len(results)
        report["matchedTrack"] = {
            "id": song_id, "title": match.get("title", "")[:160],
            "artist": artist_names(match)[:160],
            "album": ((match.get("more_info") or {}).get("album") or "")[:160],
        }
        details = fetcher({
            "__call": "song.getDetails", "_format": "json", "_marker": "0",
            "api_version": "4", "ctx": "android", "pids": song_id,
        })
        detail = detail_song(details, song_id)
        if not isinstance(detail, dict):
            raise ProbeError("song_details_missing")
        more = detail.get("more_info") or {}
        encrypted_url = more.get("encrypted_media_url")
        if not isinstance(encrypted_url, str) or not encrypted_url.strip():
            raise ProbeError("encrypted_media_url_missing")
        report["checks"]["song_details"] = "passed"
        report["streamMetadata"] = {
            "encryptedMediaUrlPresent": True,
            "supports320": str(more.get("320kbps", "")).casefold() == "true",
        }
        report["status"] = "up"
    except ProbeError as exc:
        report["error"] = str(exc)
        report["status"] = "down" if str(exc).startswith(("http_5", "network", "dns_")) else "degraded"
        report["checks"].setdefault("request", "failed")
    except (TypeError, AttributeError, ValueError):
        report["error"] = "unexpected_response_shape"
        report["status"] = "degraded"
        report["checks"].setdefault("response", "failed")
    return report

def main():
    result = monitor()
    OUTPUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"JioSaavn status: {result['status']}")
    for key, value in result.get("checks", {}).items():
        print(f"- {key}: {value}")
    if result.get("error"):
        print(f"- reason: {result['error']}")
    print("Encrypted media URL and response bodies are never written to the report.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
