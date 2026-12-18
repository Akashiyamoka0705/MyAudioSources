#!/usr/bin/env python3
"""Validate explicitly allowlisted provider endpoints without executing add-on code.

Only configured HTTPS endpoints are contacted. Redirects are refused, response
sizes/timeouts are bounded, DNS results must be globally routable, and returned
media URLs are inspected but never fetched.
"""
import argparse
import ipaddress
import json
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "catalog" / "validation_targets.json"
OUTPUT = ROOT / "catalog" / "validation_results.json"
MAX_BYTES = 512 * 1024
TIMEOUT = 8
USER_AGENT = "MyAudioSources-ProviderValidator/1.0"
CLIENTS = ("rechord", "bitchord")


class ValidationError(ValueError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValidationError("redirect_refused")


def validate_target(target):
    if not isinstance(target, dict):
        raise ValidationError("target_must_be_object")
    required = ("candidate", "client", "baseUrl", "allowedHost")
    if any(not isinstance(target.get(k), str) or not target[k].strip() for k in required):
        raise ValidationError("missing_required_target_field")
    if target["client"] not in CLIENTS:
        raise ValidationError("unsupported_client")
    parsed = urllib.parse.urlsplit(target["baseUrl"])
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment):
        raise ValidationError("base_url_must_be_plain_https_origin_or_path")
    if parsed.hostname.lower() != target["allowedHost"].lower():
        raise ValidationError("host_must_exactly_match_allowlist")
    if parsed.port not in (None, 443):
        raise ValidationError("nonstandard_port_refused")
    for key, default in (("manifestPath", "/manifest.json"), ("searchPath", "/search")):
        path = target.get(key, default)
        if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path:
            raise ValidationError("invalid_endpoint_path")
    track_id = target.get("streamTrackId")
    if track_id is not None and (not isinstance(track_id, str) or not track_id or len(track_id) > 300):
        raise ValidationError("invalid_stream_track_id")
    return parsed


def assert_public_dns(host):
    try:
        records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValidationError("dns_resolution_failed") from exc
    addresses = {row[4][0] for row in records}
    if not addresses:
        raise ValidationError("dns_no_addresses")
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if not ip.is_global:
            raise ValidationError("non_public_dns_address_refused")


def fetch_json(url, opener=None):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValidationError("request_url_must_be_https_without_credentials")
    assert_public_dns(parsed.hostname)
    opener = opener or urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }, method="GET")
    try:
        response = opener.open(request, timeout=TIMEOUT)
        with response:
            if response.status != 200:
                raise ValidationError("unexpected_http_status")
            content_type = response.headers.get("Content-Type", "").lower()
            if "application/json" not in content_type:
                raise ValidationError("response_not_json_content_type")
            raw = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise ValidationError("redirect_refused") from exc
        raise ValidationError(f"http_{exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValidationError("network_or_timeout") from exc
    if len(raw) > MAX_BYTES:
        raise ValidationError("response_too_large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError("invalid_json") from exc
    if not isinstance(payload, dict):
        raise ValidationError("json_root_must_be_object")
    return payload


def join_endpoint(base, path):
    return base.rstrip("/") + path


def validate_one(target, fetcher=fetch_json):
    from scripts.protocol_harness import (
        ContractError, build_search_url, build_stream_url,
        validate_manifest, validate_search, validate_stream,
    )
    result = {"candidate": target.get("candidate"), "client": target.get("client"),
              "status": "failed", "checks": {}, "evidence": [],
              "notice": "Live endpoint validation only; no playback, rights, or audio-fidelity certification."}
    try:
        parsed = validate_target(target)
        host = parsed.hostname
        # Keep endpoint origin fixed to the exact reviewed host and HTTPS port.
        base = target["baseUrl"].rstrip("/")
        manifest_path = target.get("manifestPath", "/manifest.json")
        search_path = target.get("searchPath", "/search")
        manifest_url = join_endpoint(base, manifest_path)
        manifest = fetcher(manifest_url)
        validate_manifest(target["client"], manifest)
        result["checks"]["manifest"] = "passed"
        result["evidence"].append({"kind": "manifest", "url": manifest_url, "httpStatus": 200})

        query = "MyAudioSources validation probe"
        search_url = build_search_url(base, query)
        # Honor a configured non-default path without accepting an arbitrary URL.
        search_url = base + search_path + "?" + urllib.parse.urlencode({"q": query})
        search = fetcher(search_url)
        validate_search(search)
        result["checks"]["search"] = "passed"
        result["evidence"].append({"kind": "search", "url": search_url, "trackCount": len(search.get("tracks", []))})

        track_id = target.get("streamTrackId")
        if track_id:
            stream_url = build_stream_url(base, track_id)
            stream = fetcher(stream_url)
            validate_stream(stream)
            result["checks"]["stream"] = "passed" if stream.get("url") else "miss"
            result["evidence"].append({"kind": "stream_resolution", "url": stream_url,
                                       "resolved": bool(stream.get("url")),
                                       "mediaUrlFetched": False})
        else:
            result["checks"]["stream"] = "not_configured"
        # A stream URL is data from an untrusted response. Never dereference it.
        result["status"] = ("passed" if result["checks"]["stream"] == "passed"
                            else "partial" if result["checks"]["stream"] == "not_configured"
                            else "failed")
    except (ValidationError, ContractError, OSError, ValueError) as exc:
        result["error"] = str(exc)[:120]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="contact only explicitly allowlisted targets")
    args = parser.parse_args()
    try:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        if config.get("schemaVersion") != 1 or not isinstance(config.get("targets"), list):
            raise ValidationError("invalid_validation_targets_schema")
        targets = config["targets"]
        if len(targets) > 20:
            raise ValidationError("target_limit_exceeded")
        for target in targets:
            validate_target(target)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    results = [validate_one(t) for t in targets] if args.live else []
    report = {"schemaVersion": 1, "generatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
              "mode": "live" if args.live else "configuration_only",
              "configuredTargetCount": len(targets), "results": results,
              "notice": "Only exact allowlisted HTTPS hosts are contacted. Redirects and private/non-global DNS are refused. Returned media URLs are never fetched. Passing checks do not prove playback, rights, reliability, or lossless/Hi-Res fidelity."}
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    passed = sum(r["status"] == "passed" for r in results)
    print(f"Validation report written: {len(results)} target(s), {passed} fully passed. No add-on code executed.")
    if any(r["status"] == "failed" for r in results):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
