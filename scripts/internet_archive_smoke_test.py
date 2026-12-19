"""Manual Internet Archive search and bounded media probe; no full downloads."""
from __future__ import annotations
import argparse
import asyncio
import json

from audio_engine.core import Candidate, SearchRequest
from audio_engine.internet_archive import InternetArchiveSourceAdapter
from audio_engine.media_probe import probe_media_url_async


async def run(query: str) -> int:
    adapter = InternetArchiveSourceAdapter()
    rows = await adapter.search(SearchRequest(query=query))
    report = {"source": "internet-archive", "query": query, "search_count": len(rows), "results": []}
    for row in rows[:5]:
        candidate = Candidate.from_mapping(row, adapter.source_id, adapter.source_name, adapter.tier)
        item = {"title": candidate.title, "artist": candidate.artist, "identifier": candidate.track_id}
        try:
            resolved = await adapter.resolve(candidate)
            probe = await probe_media_url_async(resolved["url"])
            item["probe"] = {key: probe.get(key) for key in (
                "integrity", "detected_codec", "detected_container", "bytes_inspected",
                "stream_probe", "http_status", "content_type", "sample_rate", "channels", "bit_depth"
            )}
            item["declared_codec"] = resolved.get("codec")
            item["stream_reachable"] = True
        except Exception as exc:
            item["stream_reachable"] = False
            item["error"] = type(exc).__name__
        report["results"].append(item)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if any(x["stream_reachable"] for x in report["results"]) else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default="public domain music", help="Track or artist search phrase")
    return asyncio.run(run(parser.parse_args().query))


if __name__ == "__main__":
    raise SystemExit(main())
