#!/usr/bin/env python3
"""Offline contract and controlled HTTP smoke tests for ReChord/BitChord add-ons.

The HTTP server is a local test fixture. No public provider is contacted and no
third-party add-on code is loaded or executed.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "protocol" / "fixtures"
CLIENTS = ("bitchord", "rechord")


class ContractError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ContractError(message)


def load_fixture(client, name):
    path = FIXTURES / client / f"{name}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"{client}/{name}.json: {exc}") from exc
    require(isinstance(data, dict), f"{client}/{name}.json must contain a JSON object")
    return data


def https_url(value, field):
    require(isinstance(value, str) and 0 < len(value) <= 4096, f"{field} must be a bounded URL string")
    parsed = urlparse(value)
    require(parsed.scheme == "https" and bool(parsed.hostname), f"{field} must be absolute HTTPS")
    require(parsed.username is None and parsed.password is None, f"{field} must not contain URL credentials")
    require(not re.search(r"[\r\n\x00]", value), f"{field} contains control characters")


def validate_manifest(client, data):
    for key in ("id", "name", "version"):
        require(isinstance(data.get(key), str) and data[key].strip(), f"manifest.{key} is required")
    resources = data.get("resources")
    require(isinstance(resources, list), "manifest.resources must be an array")
    require(all(isinstance(x, str) and x.strip() for x in resources),
            "manifest.resources must contain non-empty strings")
    # Both clients treat resources as descriptive strings, not executable
    # capabilities. Unknown labels are ignored by BitChord; settings are read
    # from the separate top-level manifest.settings array. When resources are
    # declared, search is the only required capability. Empty resources remain
    # inconclusive/playable, and a row may carry streamURL without /stream.
    if resources:
        require(any(x.lower() == "search" for x in resources),
                f"{client} rejects a declared resource set without search")
    settings = data.get("settings", [])
    require(isinstance(settings, list), "manifest.settings must be an array")
    for setting in settings:
        require(isinstance(setting, dict), "each setting must be an object")
        if setting.get("key") == "quality":
            options = setting.get("options")
            require(isinstance(options, list), "quality setting options must be an array")
            values = [o.get("value") for o in options if isinstance(o, dict)]
            require(len(values) == len(options), "quality options must be objects")
            require(all(isinstance(v, (str, int, float, bool)) for v in values),
                    "quality option values must be primitive query values")
    # ReChord deliberately ignores legacy BitChord attestation flags.
    # Their presence must not be interpreted as proof or as a request to send
    # device proof headers.


def validate_search(data):
    tracks = data.get("tracks", [])
    require(isinstance(tracks, list), "search response tracks must be an array")
    for index, track in enumerate(tracks):
        require(isinstance(track, dict), f"tracks[{index}] must be an object")
        require(isinstance(track.get("id", ""), str), f"tracks[{index}].id must be a string")
        require(isinstance(track.get("title", ""), str), f"tracks[{index}].title must be a string")
        for key in ("artist", "album", "format", "audioQuality", "audioMode"):
            if key in track:
                require(isinstance(track[key], str), f"tracks[{index}].{key} must be a string")
        if "duration" in track and track["duration"] is not None:
            require(isinstance(track["duration"], (int, float)) and not isinstance(track["duration"], bool),
                    f"tracks[{index}].duration must be numeric seconds")
        if "audioModes" in track:
            require(isinstance(track["audioModes"], list) and all(isinstance(x, str) for x in track["audioModes"]),
                    f"tracks[{index}].audioModes must be an array of strings")
        if "atmos" in track:
            require(isinstance(track["atmos"], bool), f"tracks[{index}].atmos must be boolean")
        for key in ("artworkURL", "albumArtworkURL", "streamURL"):
            if track.get(key):
                https_url(track[key], f"tracks[{index}].{key}")


def validate_stream(data):
    # ReChord's parser permits optional metadata and an absent URL to represent
    # a miss, but a present URL must be safe and absolute HTTPS.
    if data.get("url"):
        https_url(data["url"], "stream.url")
    if "encrypted" in data:
        value = data["encrypted"]
        if isinstance(value, bool):
            require(value is False, "encrypted stream is not accepted")
        elif isinstance(value, str):
            require(value.strip().lower() in ("", "false", "none"), "encrypted stream is not accepted")
        else:
            raise ContractError("stream.encrypted must be boolean or string")
    for key in ("sampleRate", "bitDepth", "bitrate"):
        if key in data and data[key] is not None:
            require(isinstance(data[key], (int, float)) and not isinstance(data[key], bool),
                    f"stream.{key} must be numeric")
    for key in ("format", "quality", "streamQuality", "audioQuality", "codec", "fileCodec",
                "container", "containerFormat", "manifest", "mediaType", "mimeType", "audioMode", "error"):
        if key in data and data[key] is not None:
            require(isinstance(data[key], str), f"stream.{key} must be a string")
    if "audioModes" in data:
        require(isinstance(data["audioModes"], list) and all(isinstance(x, str) for x in data["audioModes"]),
                "stream.audioModes must be an array of strings")


def validate_client(client):
    manifest = load_fixture(client, "manifest")
    search = load_fixture(client, "search")
    stream = load_fixture(client, "stream")
    validate_manifest(client, manifest)
    validate_search(search)
    validate_stream(stream)
    return 3


def build_search_url(base, query, title=None, artist=None, metadata_enabled=False):
    params = {"q": query}
    if metadata_enabled:
        if title and len(title.strip()) <= 200:
            params["title"] = title.strip()
        if artist and len(artist.strip()) <= 200:
            params["artist"] = artist.strip()
    return base.rstrip("/") + "/search?" + urlencode(params)


def build_stream_url(base, track_id):
    # Quote as one path segment: embedded slash/question mark cannot rewrite route.
    return base.rstrip("/") + "/stream/" + quote(track_id, safe="")


class _FixtureHandler(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        type(self).seen.append((self.command, self.path, self.headers.get("Accept"),
                                self.headers.get("X-BitChord-Token"), self.headers.get("X-BitChord-Proof")))
        parsed = urlparse(self.path)
        if parsed.path == "/manifest.json":
            body = {"id": "fixture", "name": "Local Fixture", "version": "1", "resources": ["search"]}
        elif parsed.path == "/search":
            body = {"tracks": [{"id": "track/one?x", "title": "Fixture", "artist": "Artist"}]}
        elif parsed.path == "/stream/track%2Fone%3Fx":
            body = {"url": "https://media.example.invalid/fixture.flac", "codec": "flac"}
        else:
            self.send_error(404)
            return
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_args):
        pass


def run_http_smoke():
    _FixtureHandler.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        for path in ("/manifest.json", build_search_url(base, "Beyoncé + You", "Beyoncé + You", "AC/DC", True)[len(base):],
                     build_stream_url(base, "track/one?x")[len(base):]):
            request = Request(base + path, headers={"Accept": "application/json", "User-Agent": "MyAudioSources-fixture"})
            with urlopen(request, timeout=3) as response:
                require(response.status == 200, f"local fixture returned HTTP {response.status}")
                json.loads(response.read())
        seen = _FixtureHandler.seen
        require(len(seen) == 3, "expected exactly three local GET requests")
        require(all(row[0] == "GET" for row in seen), "all add-on protocol calls must use GET")
        require(all(row[2] == "application/json" for row in seen), "Accept header must request JSON")
        require(all(row[3] is None and row[4] is None for row in seen),
                "ReChord must not send legacy device-attestation headers")
        search_query = parse_qs(urlparse(seen[1][1]).query)
        require(search_query.get("q") == ["Beyoncé + You"], "search query must survive URL encoding")
        require(search_query.get("title") == ["Beyoncé + You"] and search_query.get("artist") == ["AC/DC"],
                "metadata-enabled search hints must survive URL encoding")
        require(seen[2][1] == "/stream/track%2Fone%3Fx", "track ID must be encoded as one path segment")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    return 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=(*CLIENTS, "all"), default="all")
    parser.add_argument("--http-smoke", action="store_true", help="run a loopback-only HTTP fixture test")
    args = parser.parse_args()
    clients = CLIENTS if args.client == "all" else (args.client,)
    try:
        total = sum(validate_client(client) for client in clients)
        http_count = run_http_smoke() if args.http_smoke else 0
    except (ContractError, OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print(f"OK: validated {total} JSON fixtures across {', '.join(clients)}")
    if args.http_smoke:
        print(f"OK: {http_count} loopback HTTP requests; GET, JSON accept, URL encoding and no attestation headers")
    print("NOTE: fixture checks do not certify a live provider, the Kotlin implementation, playback, rights, or audio fidelity.")


if __name__ == "__main__":
    main()
