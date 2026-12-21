"""Read-only qualification of a known CC0 recording; never log media URLs."""
import asyncio
import json

from audio_engine.core import Candidate, SearchRequest
from audio_engine.wikimedia import WikimediaSourceAdapter, _record
from audio_engine.media_probe import probe_media_url_async
from audio_engine.media_range_probe import probe_media_range_async

FIXTURES=("File:Goldberg Variations BWV 988 01 Aria.flac","File:Fig Leaf Rag (SCOTT JOPLIN, 1908).flac")


async def main():
    adapter=WikimediaSourceAdapter()
    verified=0
    for title in FIXTURES:
        rec=None
        try:
            pages=await adapter._pages({"titles":title})
            rec=_record(pages[0]) if len(pages)==1 else None
            if not rec:
                print(json.dumps({"fixture":title,"license_metadata":"not_qualified"}),flush=True)
                continue
            candidate=Candidate.from_mapping(rec,adapter.source_id,adapter.source_name,adapter.tier)
            resolved=await adapter.resolve(candidate)
            probe=await probe_media_url_async(resolved["url"])
            seek=await probe_media_range_async(resolved["url"])
            rows=await adapter.search(SearchRequest(rec["title"],browse=True,strict_identity=True))
            summary={"fixture":title,"license_metadata":"qualified","integrity":probe.get("integrity"),
                    "sample_rate":probe.get("sample_rate"),"bit_depth":probe.get("bit_depth"),
                    "range":seek.get("status"),"search_match":any(row["id"]==rec["id"] for row in rows)}
            print(json.dumps(summary),flush=True)
            verified+=int(summary["integrity"]=="verified_flac" and summary["range"]=="range_supported" and summary["search_match"])
        except Exception as exc:
            print(json.dumps({"fixture":title,"stage":"qualification","error_type":type(exc).__name__}),flush=True)
    print(json.dumps({"verified_search_resolve_flac_range":verified}),flush=True)
    return 0 if verified else 1


if __name__=="__main__":
    raise SystemExit(asyncio.run(main()))
