"""Single-writer server qualification for reviewed CC0 recording references.

No public ingestion, no arbitrary URLs, no audio bytes in snapshots. Actual
device playback is not inferred from transport evidence.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone, timedelta

from addon_server.audius_catalog import normalize_record, parse_snapshot, snapshot_bytes, now_text, parse_time
from addon_server.catalog_snapshot_store import CatalogSnapshotStore
from audio_engine.core import Candidate, SearchRequest, match_score, media_qualification
from audio_engine.wikimedia import WikimediaSourceAdapter
from audio_engine.media_probe import probe_media_url_async
from audio_engine.media_range_probe import probe_media_range_async

# Only the exact, previously qualified original recording. No catalog-wide
# scraping and no unreviewed commercial recordings.
SEEDS = {"28518178": "File:Goldberg Variations BWV 988 01 Aria.flac"}
MAX_RECHECK = 5
RECHECK_DAYS = 3


async def qualify(reference, expected_file, adapter, media_probe, range_probe, previous=None):
    current = await asyncio.wait_for(adapter.lookup_public_track(reference), 8)
    if current.get("id") != reference or current.get("file_title") != expected_file:
        return None
    item = Candidate.from_mapping(current, adapter.source_id, adapter.source_name, adapter.tier)
    if not item.title or not item.artist:
        return None
    if previous:
        request = SearchRequest(previous["title"], title=previous["title"], artist=previous["artist"], strict_identity=True)
        if match_score(request,item)[0] < .78:
            return None
    resolved = await asyncio.wait_for(adapter.resolve(item), 8)
    evidence = resolved.get("evidence") or {}
    if evidence.get("access_class") != "cc0_recording":
        return None
    probe = await asyncio.wait_for(media_probe(resolved["url"]), 10)
    if probe.get("integrity") != "verified_flac" or probe.get("detected_codec") != "flac":
        return None
    qualification = media_qualification(item,probe,evidence)
    if qualification["status"] == "rejected":
        return None
    measured = qualification.get("measuredDurationSeconds")
    if type(measured) not in (int,float) or not 1 <= measured <= 86400:
        return None
    if previous and previous["duration_seconds"] is not None:
        old = previous["duration_seconds"]
        if abs(measured-old)>max(3,min(8,old*.02)):
            return None
    seek=await asyncio.wait_for(range_probe(resolved["url"]),10)
    if seek.get("status") != "range_supported":
        return None
    stamp=now_text()
    return normalize_record(dict(source_id="wikimedia-commons",native_id=reference,
        title=item.title,artist=item.artist,duration_seconds=round(measured),
        state="playback_confirmed" if previous and previous["state"]=="playback_confirmed" else "server_qualified",
        identity="metadata_matched",permitted_access=True,integrity="verified_flac",
        codec="flac",sample_rate=probe["sample_rate"],bit_depth=probe["bit_depth"],channels=probe["channels"],
        range_support="range_supported",updated_at=stamp,server_verified_at=stamp,
        last_playback_at=previous["last_playback_at"] if previous else None,
        playback_success_count=previous["playback_success_count"] if previous else 0,
        failure_count=previous["failure_count"] if previous else 0))


async def maintain(store, *, adapter=None, media_probe=probe_media_url_async, range_probe=probe_media_range_async):
    result=store.bootstrap()
    data, receipt=result
    if receipt["recovered_previous"]:
        raise RuntimeError("Refusing write after recovery of earlier revision")
    snapshot=parse_snapshot(data)
    rows={(row["source_id"],row["native_id"]):row for row in snapshot["records"]}
    cutoff=datetime.now(timezone.utc)-timedelta(days=RECHECK_DAYS)
    attempted=updated=skipped=0
    adapter=adapter or WikimediaSourceAdapter()
    for reference, expected_file in list(SEEDS.items())[:MAX_RECHECK]:
        key=("wikimedia-commons",reference)
        previous=rows.get(key)
        if previous and previous["state"]=="quarantined":
            skipped+=1
            continue
        if previous and previous["server_verified_at"] and parse_time(previous["server_verified_at"])>=cutoff:
            skipped+=1
            continue
        attempted+=1
        try:
            row=await qualify(reference,expected_file,adapter,media_probe,range_probe,previous)
        except Exception:
            row=None  # transient upstream errors never overwrite known-good data
        if row is not None and row!=previous:
            rows[key]=row
            updated+=1
    revision=receipt["revision"]
    if updated:
        new=snapshot_bytes(list(rows.values()),revision+1)
        published=store.publish(new)
        actual, confirmed=store.latest()
        if actual!=new or confirmed["recovered_previous"] or published["revision"]!=revision+1:
            raise RuntimeError("Post-publication verification failed")
        revision=confirmed["revision"]
    return {"state":"verified","revision":revision,"record_count":len(rows),
            "attempted":attempted,"updated":updated,"skipped":skipped,
            "unqualified":attempted-updated}


def main():
    store=CatalogSnapshotStore()
    try:
        result=asyncio.run(maintain(store))
        print(json.dumps(result))
        # A failed initial seed is visible to the watchdog; no false pass.
        return int(result["unqualified"] > 0)
    except Exception as exc:
        print(json.dumps({"state":"failed","error_type":type(exc).__name__}))
        return 1
    finally:
        store.client.close()


if __name__=="__main__":
    raise SystemExit(main())
