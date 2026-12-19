"""Manual Internet Archive search and bounded media probe; no full downloads."""
from __future__ import annotations

import argparse
import asyncio
import json

from audio_engine.internet_archive import InternetArchiveSourceAdapter
from smoke_report import run_smoke_report


async def run(query: str) -> int:
    report, exit_code = await run_smoke_report(
        InternetArchiveSourceAdapter(), query, "internet-archive"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default="public domain music",
                        help="Track, artist, or recording to search")
    return asyncio.run(run(parser.parse_args().query))


if __name__ == "__main__":
    raise SystemExit(main())
