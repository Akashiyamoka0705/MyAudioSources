#!/usr/bin/env python3
"""Sanitized live smoke test for the isolated ReChord discovery endpoint."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from urllib.parse import urlsplit

import httpx

from audio_engine.search_diagnostics import public_source_search


DEFAULT_BASE_URL = "https://myaudiosources-rechord.onrender.com"


async def check(args) -> dict:
    base = args.base_url.rstrip("/")
    report = {
        "manifest": "not_checked",
        "search": "not_checked",
        "qualifiedResults": 0,
        "stream": "not_tested",
        "outcome": "failed",
    }
    timeout = httpx.Timeout(90.0, connect=20.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            response = await client.get(base + "/discovery/manifest.json")
            response.raise_for_status()
            manifest = response.json()
        except Exception:
            report["failureCode"] = "discovery_manifest_unavailable"
            return report
        if (manifest.get("id") != "org.myaudiosources.discovery"
                or "search" not in manifest.get("resources", [])
                or "stream" not in manifest.get("resources", [])
                or manifest.get("searchMetadata") is not True):
            report["manifest"] = "invalid"
            report["failureCode"] = "discovery_manifest_contract_invalid"
            return report
        report["manifest"] = "ok"

        try:
            response = await client.get(
                base + "/discovery/search",
                params=({"q": args.query} if getattr(args, "query_only", False)
                        else {"q": args.query, "title": args.title, "artist": args.artist}),
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            report["search"] = "http_error"
            report["searchHttpStatus"] = exc.response.status_code
            report["failureCode"] = "discovery_search_http_error"
            try:
                error_payload = exc.response.json()
                detail = error_payload.get("detail") if isinstance(error_payload, dict) else None
                if isinstance(detail, dict):
                    report["detailCode"] = detail.get("code")
                    report["errorType"] = detail.get("errorType")
                    report["pipelineStatus"] = detail.get("pipelineStatus")
                    report["sourceSearch"] = public_source_search(detail.get("sourceSearch"))
                    report["stageDiagnostics"] = {
                        key: detail[key] for key in (
                            "catalogSearch", "streamResolution", "mediaInspection", "transportVerification"
                        ) if key in detail
                    }
            except (ValueError, TypeError):
                pass
            return report
        except httpx.RequestError as exc:
            report["search"] = "transport_error"
            report["failureCode"] = "discovery_search_transport_error"
            report["errorType"] = type(exc).__name__
            return report
        except Exception as exc:
            report["search"] = "invalid_response"
            report["failureCode"] = "discovery_search_invalid_response"
            report["errorType"] = type(exc).__name__
            return report

        tracks = payload.get("tracks", []) if isinstance(payload, dict) else []
        if not isinstance(tracks, list):
            report["search"] = "invalid"
            report["failureCode"] = "discovery_search_contract_invalid"
            return report
        report["search"] = "ok"
        report["qualifiedResults"] = len(tracks)
        if not tracks:
            report["outcome"] = "no_qualified_match"
            return report

        expected_page = getattr(args, "expected_source_page", None)
        first = tracks[0]
        if expected_page is not None:
            first = next((row for row in tracks if isinstance(row, dict)
                          and row.get("sourcePage") == expected_page), None)
            if first is None:
                report["failureCode"] = "positive_fixture_not_returned"
                return report
        token = first.get("id") if isinstance(first, dict) else None
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
            report["failureCode"] = "discovery_track_id_invalid"
            return report
        try:
            response = await client.get(base + "/discovery/stream/" + token)
            response.raise_for_status()
            stream = response.json()
        except Exception:
            report["stream"] = "unavailable"
            report["failureCode"] = "discovery_stream_unavailable"
            return report

        if expected_page is not None and (not isinstance(stream, dict)
                                         or stream.get("sourcePage") != expected_page):
            report["stream"] = "invalid"
            report["failureCode"] = "positive_fixture_source_changed"
            return report
        url = stream.get("url") if isinstance(stream, dict) else None
        parsed = urlsplit(url) if isinstance(url, str) else None
        if (not parsed or parsed.scheme != "https" or not parsed.hostname
                or parsed.username or parsed.password):
            report["stream"] = "invalid"
            report["failureCode"] = "discovery_stream_url_invalid"
            return report
        report["stream"] = "ok"
        report["format"] = str(stream.get("format", "unknown"))[:40]
        report["audioQuality"] = str(stream.get("audioQuality", "UNKNOWN"))[:20]
        if getattr(args, "verify_media", False):
            from audio_engine.media_probe import probe_media_url_async
            from audio_engine.media_range_probe import probe_media_range_async
            try:
                media = await probe_media_url_async(url)
                report["mediaEvidence"] = {
                    key: media.get(key) for key in
                    ("integrity", "sample_rate", "bit_depth", "channels")
                }
                if (media.get("integrity") != "verified_flac"
                        or not 1 <= (media.get("sample_rate") or 0) <= 655350
                        or not 4 <= (media.get("bit_depth") or 0) <= 32
                        or not 1 <= (media.get("channels") or 0) <= 8):
                    report["failureCode"] = "positive_media_not_verified_flac"
                    return report
                seek = await probe_media_range_async(url)
                report["rangeEvidence"] = seek.get("status")
                if seek.get("status") != "range_supported":
                    report["failureCode"] = "positive_media_range_unverified"
                    return report
            except Exception as exc:
                report["failureCode"] = "positive_media_probe_failed"
                report["errorType"] = type(exc).__name__
                return report
        report["outcome"] = "qualified_stream"
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("MYAUDIOSOURCES_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--query", default="Yellow Coldplay")
    parser.add_argument("--title", default="Yellow")
    parser.add_argument("--artist", default="Coldplay")
    parser.add_argument("--require-qualified-stream", action="store_true",
                        help="Fail unless a qualified stream route is returned; use an authorized known recording.")
    args = parser.parse_args()
    result = asyncio.run(check(args))
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.require_qualified_stream and result.get("outcome") != "qualified_stream":
        return 1
    return 1 if result.get("outcome") == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())

