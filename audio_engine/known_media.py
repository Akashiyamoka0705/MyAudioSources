"""Independent, bounded evidence for already resolved authorized provider streams."""
from __future__ import annotations

import asyncio
from .core import Candidate, SearchRequest, media_qualification
from .media_probe import probe_media_url_async, probe_dash_manifest_segments
from .media_range_probe import probe_media_range_async


async def verify_known_media(url, identity, payload):
    """Return only safe evidence. Never persist URLs or decrypt protected audio."""
    if payload.get("encrypted") or payload.get("drm"):
        return {"status":"unverified","reason":"protected_stream"}
    try:
        async with asyncio.timeout(16):
            probe=await probe_media_url_async(url)
            content_type=str(probe.get("content_type","")).casefold()
            if content_type=="application/dash+xml" or probe.get("manifest_structure_status")=="parsed":
                dash=await asyncio.to_thread(probe_dash_manifest_segments,url)
                init=dash.get("initialization",{}).get("audio_init",{})
                media=dash.get("media",{})
                seek=dash.get("media_nonzero_range",{})
                transport=dash.get("status")=="segments_probed" and seek.get("range_supported") is True
                if transport and media.get("fragment_prefix") is True and init.get("codec") in {"flac","eac3"}:
                    return {"status":"header_verified","transport":"segment_range_supported",**init}
                return {"status":"transport_only" if transport else "unverified",
                        "reason":"dash_codec_not_confirmed","transport":"segment_range_supported" if transport else "unverified"}
            # Direct FLAC and MP3/AAC use existing bounded codec inspection.
            integrity=probe.get("integrity")
            codec=probe.get("detected_codec")
            if integrity=="verified_flac" and codec=="flac":
                quality="LOSSLESS"
            elif integrity=="verified_lossy" and codec=="mp3":
                quality="LOSSY"
            elif probe.get("aac_adts_verified_headers")==2 and codec=="aac":
                quality="LOSSY"
            else:
                return {"status":"unverified","reason":"unsupported_media_header"}
            item=Candidate("known","Known","known","reference",identity.title,identity.artist,
                           duration_seconds=identity.duration_seconds)
            qualification=media_qualification(item,probe)
            if qualification.get("status")=="rejected":
                return {"status":"rejected","reason":qualification.get("reason","media_qualification_rejected")}
            result={"status":"header_verified","codec":codec,"quality":quality,
                    "evidence":"direct_media_header","durationVerification":qualification["status"]}
            for key in ("sample_rate","bit_depth","channels"):
                if type(probe.get(key)) is int:
                    result[key]=probe[key]
            try:
                seek=await probe_media_range_async(url)
                result["transport"]=seek.get("status","unverified")
            except Exception:
                result["transport"]="unverified"
            return result
    except Exception:
        return {"status":"unverified","reason":"probe_unavailable"}
