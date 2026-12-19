"""Controlled live Audius discovery/stream smoke test; prints no signed URLs."""
from __future__ import annotations

import argparse
import asyncio
import json
import os

from audio_engine.audius import AudiusSourceAdapter
from audio_engine.core import Candidate, SearchRequest
from audio_engine.media_probe import probe_media_url_async


async def run(query: str) -> int:
    adapter = AudiusSourceAdapter()
    rows = await adapter.search(SearchRequest(query=query))
    report = {"source": "audius", "query": query, "search_count": len(rows), "results": []}
    for row in rows[:5]:
        candidate = Candidate.from_mapping(row, adapter.source_id, adapter.source_name, adapter.tier)
        item = {"title": candidate.title, "artist": candidate.artist,
                "duration_seconds": candidate.duration_seconds,
                "declared_codec": candidate.declared_codec or row.get("codec")}
        try:
            resolved = await adapter.resolve(candidate)
            probe = await probe_media_url_async(resolved["url"])
            item["probe"] = {key: probe.get(key) for key in (
                "integrity", "detected_codec", "detected_container", "bytes_inspected",
                "stream_probe", "http_status", "content_type", "sample_rate", "channels", "bit_depth"
            )}
            item["stream_reachable"] = True
        except Exception as exc:
            item["stream_reachable"] = False
            item["error"] = type(exc).__name__
        report["results"].append(item)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if any(item["stream_reachable"] for item in report["results"]) else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default="Audius", help="Track or artist search phrase")
    args = parser.parse_args()
    return asyncio.run(run(args.query))


if __name__ == "__main__":
    raise SystemExit(main())
