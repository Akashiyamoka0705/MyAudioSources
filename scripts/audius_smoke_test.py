"""Controlled live Audius discovery/stream smoke test; prints no signed URLs."""
from __future__ import annotations

import argparse
import asyncio
import json

from audio_engine.audius import AudiusSourceAdapter
from smoke_report import run_smoke_report


async def run(query: str) -> int:
    report, exit_code = await run_smoke_report(AudiusSourceAdapter(), query, "audius")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default="Audius", help="Track or artist search phrase")
    return asyncio.run(run(parser.parse_args().query))


if __name__ == "__main__":
    raise SystemExit(main())
