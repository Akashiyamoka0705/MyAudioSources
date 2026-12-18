#!/usr/bin/env python3
"""Offline fixture validator for ReChord and BitChord add-on wire contracts.

This validates controlled JSON examples only. It does not contact providers,
execute add-on code, prove client compatibility, or verify actual media bytes.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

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
    require(isinstance(value, str) and len(value) <= 4096, f"{field} must be a bounded URL string")
    parsed = urlparse(value)
    require(parsed.scheme == "https" and bool(parsed.hostname), f"{field} must be absolute HTTPS")
    require(parsed.username is None and parsed.password is None, f"{field} must not contain URL credentials")
    require(not re.search(r"[\\r\\n\\x00]", value), f"{field} contains control characters")


def validate_manifest(client, data):
    for key in ("id", "name", "version"):
        require(isinstance(data.get(key), str) and data[key].strip(), f"manifest.{key} is required")
    resources = data.get("resources")
    require(isinstance(resources, list) and resources, "manifest.resources must be a non-empty array")
    require(set(resources) <= {"search", "stream"}, "manifest.resources contains unsupported fixture capability")
    if client == "rechord":
        require(data.get("bitchordAuth") is not True, "ReChord profile must remain attestation-free")
    settings = data.get("settings", [])
    require(isinstance(settings, list), "manifest.settings must be an array")
    for setting in settings:
        require(isinstance(setting, dict), "each setting must be an object")
        if setting.get("key") == "quality":
            options = setting.get("options")
            require(isinstance(options, list) and options, "quality setting options must be non-empty")
            values = [o.get("value") for o in options if isinstance(o, dict)]
            require(len(values) == len(options) and all(isinstance(v, str) and v for v in values),
                    "quality options must each have a non-empty string value")
            require(len(values) == len(set(values)), "quality option values must be unique")


def validate_search(data):
    tracks = data.get("tracks")
    require(isinstance(tracks, list), "search response must contain a tracks array")
    for index, track in enumerate(tracks):
        require(isinstance(track, dict), f"tracks[{index}] must be an object")
        require(isinstance(track.get("id"), str) and track["id"].strip(), f"tracks[{index}].id is required")
        require(isinstance(track.get("title"), str) and track["title"].strip(), f"tracks[{index}].title is required")
        if "duration" in track:
            require(isinstance(track["duration"], (int, float)) and not isinstance(track["duration"], bool)
                    and track["duration"] >= 0, f"tracks[{index}].duration must be non-negative seconds")
        for key in ("artworkURL", "streamURL"):
            if key in track and track[key]:
                https_url(track[key], f"tracks[{index}].{key}")


def validate_stream(data):
    https_url(data.get("url"), "stream.url")
    if "encrypted" in data:
        require(data["encrypted"] is False, "fixture stream must not be encrypted")
    for key in ("sampleRate", "bitDepth", "bitrate"):
        if key in data:
            require(isinstance(data[key], (int, float)) and not isinstance(data[key], bool)
                    and data[key] > 0, f"stream.{key} must be positive when supplied")
    for key in ("codec", "container", "format", "quality", "manifest"):
        if key in data:
            require(isinstance(data[key], str), f"stream.{key} must be a string")


def validate_client(client):
    manifest = load_fixture(client, "manifest")
    search = load_fixture(client, "search")
    stream = load_fixture(client, "stream")
    validate_manifest(client, manifest)
    validate_search(search)
    validate_stream(stream)
    return 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=(*CLIENTS, "all"), default="all")
    args = parser.parse_args()
    clients = CLIENTS if args.client == "all" else (args.client,)
    try:
        total = sum(validate_client(client) for client in clients)
    except ContractError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print(f"OK: validated {total} offline protocol fixture(s) across {', '.join(clients)}")
    print("NOTE: fixture validation is not live endpoint, playback, rights, or client certification.")


if __name__ == "__main__":
    main()
