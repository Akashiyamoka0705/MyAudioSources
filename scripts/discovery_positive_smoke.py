"""One bounded positive gateway probe using current CC0 fixture metadata."""
import asyncio
import json
from argparse import Namespace

from audio_engine.wikimedia import WikimediaSourceAdapter, _record
from scripts.wikimedia_flac_smoke import FIXTURES
from scripts.discovery_gateway_smoke import check, DEFAULT_BASE_URL


async def main():
    adapter = WikimediaSourceAdapter()
    try:
        pages = await adapter._pages({"titles": FIXTURES[0]})
        record = _record(pages[0]) if len(pages) == 1 else None
        if not record:
            print(json.dumps({"outcome": "fixture_not_qualified"}))
            return 1
        expected_page = "https://commons.wikimedia.org/?curid=" + record["id"]
        result = await check(Namespace(
            base_url=DEFAULT_BASE_URL,
            query=record["title"],
            title=record["title"],
            artist=record["artist"],
            verify_media=True,
            expected_source_page=expected_page,
        ))
        print(json.dumps({key: result[key] for key in (
            "manifest", "search", "qualifiedResults", "stream", "outcome",
            "mediaEvidence", "rangeEvidence", "failureCode", "errorType",
            "searchHttpStatus", "detailCode", "pipelineStatus",
            "sourceSearch", "stageDiagnostics"
        ) if key in result}, sort_keys=True))
        if result.get("outcome") != "qualified_stream":
            return 1
        query_result = await check(Namespace(
            base_url=DEFAULT_BASE_URL,
            query="Goldberg Variations BWV 988 Aria",
            query_only=True,
            verify_media=True,
            expected_source_page=expected_page,
        ))
        print(json.dumps({"mode": "query_only", **{key: query_result[key] for key in (
            "manifest", "search", "qualifiedResults", "stream", "outcome",
            "mediaEvidence", "rangeEvidence", "failureCode", "errorType",
            "searchHttpStatus", "detailCode", "pipelineStatus",
            "sourceSearch", "stageDiagnostics"
        ) if key in query_result}}, sort_keys=True))
        return 0 if query_result.get("outcome") == "qualified_stream" else 1
    except Exception as exc:
        print(json.dumps({"outcome": "probe_failed", "errorType": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
