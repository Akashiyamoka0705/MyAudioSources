"""Read-only qualification of a known CC0 recording; never log media URLs."""
import asyncio
import json
from urllib.parse import urlsplit

from audio_engine.core import Candidate, SearchRequest
from audio_engine.search_diagnostics import classify_search_error
from audio_engine.wikimedia import WikimediaSourceAdapter, _record, _safe_media, _meta, _plain, CC0_URLS
from audio_engine.media_probe import probe_media_url_async
from audio_engine.media_range_probe import probe_media_range_async

FIXTURES=("File:Goldberg Variations BWV 988 01 Aria.flac","File:Fig Leaf Rag (SCOTT JOPLIN, 1908).flac")


STOP_REASONS = frozenset({"rate_limited", "access_denied", "upstream_unavailable", "local_budget"})


async def main():
    adapter=WikimediaSourceAdapter()
    verified=0
    for title in FIXTURES:
        rec=None
        stage="native_lookup"
        try:
            pages=await adapter._pages({"titles":title})
            rec=_record(pages[0]) if len(pages)==1 else None
            if not rec:
                page=pages[0] if len(pages)==1 else {}
                info=page.get("imageinfo",[{}])[0] if page.get("imageinfo") else {}
                meta=info.get("extmetadata",{})
                media=urlsplit(info.get("url") or "")
                # Public fixture metadata only, no URLs or arbitrary content.
                print(json.dumps({"fixture":title,"license_metadata":"not_qualified",
                    "ns":page.get("ns"),"pageid_present":bool(page.get("pageid")),
                    "mime":info.get("mime"),"mediatype":info.get("mediatype"),
                    "original_url_safe":_safe_media(info.get("url")),
                    "media_scheme":media.scheme,"media_host":media.hostname,
                    "media_path_prefix":media.path.rsplit("/",1)[0][:100],
                    "media_suffix_flac":media.path.lower().endswith(".flac"),
                    "media_query_present":bool(media.query),"media_query_timestamp":media.query.isdigit(),
                    "media_query_download_flag":media.query=="download=1",
                    "media_query_keys":[part.split("=",1)[0][:30] for part in media.query.split("&") if "=" in part],
                    "media_fragment_present":bool(media.fragment),
                    "license_url_exact":_meta(meta,"LicenseUrl") in CC0_URLS,
                    "license_short_name":_plain(_meta(meta,"LicenseShortName"))[:30],
                    "restrictions_type":type(_meta(meta,"Restrictions")).__name__,
                    "restrictions_empty":not bool(_meta(meta,"Restrictions")),
                    "creator_present":bool(_plain(_meta(meta,"Artist"))),
                    "title_present":bool(_plain(_meta(meta,"ObjectName")))}),flush=True)
                continue
            candidate=Candidate.from_mapping(rec,adapter.source_id,adapter.source_name,adapter.tier)
            stage="resolution"
            resolved=await adapter.resolve(candidate)
            stage="media_inspection"
            probe=await probe_media_url_async(resolved["url"])
            stage="transport_verification"
            seek=await probe_media_range_async(resolved["url"])
            stage="catalog_search"
            rows=await adapter.search(SearchRequest(rec["title"],browse=True,strict_identity=True))
            summary={"fixture":title,"license_metadata":"qualified","integrity":probe.get("integrity"),
                    "sample_rate":probe.get("sample_rate"),"bit_depth":probe.get("bit_depth"),
                    "range":seek.get("status"),"search_match":any(row["id"]==rec["id"] for row in rows)}
            print(json.dumps(summary),flush=True)
            verified+=int(summary["integrity"]=="verified_flac" and summary["range"]=="range_supported" and summary["search_match"])
        except Exception as exc:
            reason=classify_search_error(exc)
            print(json.dumps({"fixture":title,"stage":stage,"reason":reason}),flush=True)
            if reason in STOP_REASONS:
                break
    print(json.dumps({"verified_search_resolve_flac_range":verified}),flush=True)
    return 0 if verified else 1


if __name__=="__main__":
    raise SystemExit(asyncio.run(main()))
