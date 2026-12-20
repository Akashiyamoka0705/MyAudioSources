"""Manual Internet Archive search and bounded media probe; no full downloads."""
from __future__ import annotations

import argparse
import asyncio
import json

from audio_engine.internet_archive import InternetArchiveSourceAdapter
from smoke_report import run_smoke_report


async def run(query: str, title: str = "", artist: str = "",
              duration: float | None = None, isrc: str = "") -> int:
    report, exit_code = await run_smoke_report(
        InternetArchiveSourceAdapter(), query, "internet-archive", title=title,
        artist=artist, duration_seconds=duration, isrc=isrc,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default="public domain music", help="Search phrase")
    parser.add_argument("--title", default="", help="Exact requested recording title for identity checks")
    parser.add_argument("--artist", default="", help="Expected primary artist; required with --title")
    parser.add_argument("--duration", type=float, default=None, help="Expected duration in seconds")
    parser.add_argument("--isrc", default="", help="Expected ISRC")
    args = parser.parse_args()
    return asyncio.run(run(args.query, args.title, args.artist, args.duration, args.isrc))


if __name__ == "__main__":
    raise SystemExit(main())
