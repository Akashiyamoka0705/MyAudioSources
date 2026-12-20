#!/usr/bin/env python3
"""Run the discovery-first track search and bounded stream qualification pipeline.

The discovery tier is searched first. Internet Archive remains last-resort only.
Known production provider fallbacks are intentionally not registered here.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import uuid
from pathlib import Path
from typing import Any

from audio_engine import (
    AudiusSourceAdapter,
    InternetArchiveSourceAdapter,
    MusicBrainzMetadataAdapter,
    SearchRequest,
    SourceRegistry,
    probe_media_url_async,
)
from audio_engine.media_range_probe import probe_media_range_async


class LimitedAdapter:
    """Keep a single unattended discovery run within a strict candidate budget."""
    def __init__(self, adapter: Any, limit: int = 5):
        self._adapter = adapter
        self.source_id = adapter.source_id
        self.source_name = adapter.source_name
        self.tier = adapter.tier
        self.enabled = getattr(adapter, "enabled", True)
        self.limit = max(1, min(int(limit), 5))

    async def search(self, request: SearchRequest):
        rows = await self._adapter.search(request)
        return list(rows[:self.limit]) if isinstance(rows, list) else []

    async def resolve(self, candidate):
        return await self._adapter.resolve(candidate)


async def probe_candidate(candidate):
    """Inspect a bounded media prefix and a small non-zero byte range."""
    result = await probe_media_url_async(candidate.stream_url)
    try:
        seek = await probe_media_range_async(candidate.stream_url)
        result["stream_probe"] = seek.get("status", "transport_unverified")
    except Exception as exc:
        result["stream_probe"] = "range_probe_error"
        result["range_probe_error"] = type(exc).__name__
    return result


async def run(args) -> dict:
    registry = SourceRegistry()
    registry.register(LimitedAdapter(AudiusSourceAdapter(), limit=args.max_candidates))
    # Archive is deliberately a last-resort source, not parallel to the primary
    # discovery tier. Its adapter independently enforces public item and license gates.
    registry.register(LimitedAdapter(InternetArchiveSourceAdapter(), limit=args.max_candidates))

    request = SearchRequest(
        query=args.query[:300],
        title=args.title[:300],
        artist=args.artist[:300],
        album=args.album[:300],
        duration_seconds=args.duration,
        isrc=args.isrc.upper()[:20],
    )
    metadata = MusicBrainzMetadataAdapter() if args.metadata_enrichment else None
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    trigger = "scheduled" if event == "schedule" else "live" if os.environ.get("GITHUB_ACTIONS") == "true" else "manual"
    run_id = ("github-" + os.environ.get("GITHUB_RUN_ID", "")) if os.environ.get("GITHUB_RUN_ID") else str(uuid.uuid4())
    return await registry.find_best_audio(
        request,
        probe_candidate=probe_candidate,
        metadata_enricher=metadata,
        report_trigger=trigger,
        report_run_id=run_id,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", required=True, help="Search phrase")
    parser.add_argument("--title", required=True, help="Expected recording title")
    parser.add_argument("--artist", required=True, help="Expected primary artist")
    parser.add_argument("--album", default="", help="Optional release-level tie-breaker")
    parser.add_argument("--duration", type=float, default=None, help="Expected duration in seconds")
    parser.add_argument("--isrc", default="", help="Optional expected ISRC")
    parser.add_argument("--max-candidates", type=int, default=5,
                        help="Maximum rows inspected per source (1-5)")
    parser.add_argument("--metadata-enrichment", action="store_true",
                        help="Opt in to MusicBrainz metadata corroboration (rate-limited)")
    parser.add_argument("--output", default="discovery-run-report.json",
                        help="Path for the sanitized discovery report")
    args = parser.parse_args()
    if args.duration is not None and args.duration <= 0:
        parser.error("--duration must be positive")
    args.max_candidates = max(1, min(args.max_candidates, 5))

    result = asyncio.run(run(args))
    report = result["discoveryReport"]
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Sanitized report written to: {output}")
    # A completed search with no qualified match is a valid pipeline outcome.
    # Monitoring should inspect pipelineStatus, not infer health from exit code.
    return 0 if result.get("status") in {"match_found", "no_verified_match"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
