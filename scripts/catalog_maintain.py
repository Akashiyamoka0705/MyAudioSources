"""Single-writer server qualification for reviewed CC0 recording references.

No public ingestion, no arbitrary URLs, no audio bytes in snapshots. Actual
device playback is not inferred from transport evidence.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone, timedelta

from addon_server.audius_catalog import normalize_record, parse_snapshot, snapshot_bytes, now_text, parse_time
from addon_server.catalog_snapshot_store import CatalogSnapshotStore
from audio_engine.core import Candidate, SearchRequest, match_score, media_qualification
from audio_engine.wikimedia import WikimediaSourceAdapter
from audio_engine.search_diagnostics import classify_search_error
from audio_engine.openverse import OpenverseCatalog, OpenverseError
from audio_engine.commons_index_leads import cc0_commons_leads
from audio_engine.media_probe import probe_media_url_async
from audio_engine.media_range_probe import probe_media_range_async

# Only the exact, previously qualified original recording. No catalog-wide
# scraping and no unreviewed commercial recordings.
SEEDS = {"28518178": "File:Goldberg Variations BWV 988 01 Aria.flac"}
MAX_RECHECK = 5
RECHECK_DAYS = 3
# Fixed public-domain-composition search topics, not user activity. The
# recording itself still requires explicit CC0 evidence on its native page.
DISCOVERY_QUERIES = ("Goldberg Variations", "Scott Joplin")
MAX_NEW = 2
MAX_AUTO_RECORDS = 12
STOP_REASONS = frozenset({"rate_limited", "access_denied", "upstream_unavailable", "local_budget"})


async def qualify(reference, expected_file, adapter, media_probe, range_probe, previous=None, lead=None):
    current = await asyncio.wait_for(adapter.lookup_public_track(reference), 8)
    file_title = current.get("file_title")
    if (current.get("id") != reference or not isinstance(file_title, str)
            or not file_title.startswith("File:") or not file_title.lower().endswith(".flac")
            or (expected_file is not None and file_title != expected_file)):
        return None
    item = Candidate.from_mapping(current, adapter.source_id, adapter.source_name, adapter.tier)
    if not item.title or not item.artist:
        return None
    for identity in (previous, lead):
        if identity:
            request = SearchRequest(identity["title"], title=identity["title"],
                                    artist=identity["artist"], strict_identity=True)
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
    for identity in (previous, lead):
        if identity:
            old = identity.get("duration_seconds", identity.get("duration"))
            if type(old) in (int,float) and old > 0 and abs(measured-old)>max(3,min(8,old*.02)):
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


async def maintain(store, *, adapter=None, lead_catalog=None, media_probe=probe_media_url_async, range_probe=probe_media_range_async):
    result=store.bootstrap()
    data, receipt=result
    if receipt["recovered_previous"]:
        raise RuntimeError("Refusing write after recovery of earlier revision")
    snapshot=parse_snapshot(data)
    rows={(row["source_id"],row["native_id"]):row for row in snapshot["records"]}
    cutoff=datetime.now(timezone.utc)-timedelta(days=RECHECK_DAYS)
    attempted=updated=skipped=0
    stop_reason=None
    recheck_reasons, discovery_search_reasons, discovery_rejection_reasons = {}, {}, {}

    def count_reason(target, reason):
        target[reason] = target.get(reason, 0) + 1
    adapter=adapter or WikimediaSourceAdapter()
    if adapter.source_id != "wikimedia-commons":
        raise RuntimeError("Only Wikimedia Commons qualifies for this writer")
    # Keep refreshed records in rotation, oldest first, retaining the reviewed
    # seed priority. No other provider may enter this writer.
    known = [(row["native_id"], None) for key, row in sorted(
        rows.items(), key=lambda entry: entry[1]["server_verified_at"] or "")
        if key[0]=="wikimedia-commons" and key[1] not in SEEDS]
    for reference, expected_file in list(SEEDS.items()) + known:
        if attempted >= MAX_RECHECK:
            break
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
        except Exception as exc:
            row=None  # transient upstream errors never overwrite known-good data
            reason=classify_search_error(exc)
            count_reason(recheck_reasons,reason)
            if reason in STOP_REASONS:
                stop_reason=reason
                break
        else:
            if row is None:
                count_reason(recheck_reasons,"qualification_rejected")
        if row is not None and row!=previous:
            rows[key]=row
            updated+=1
    # Reserve a bounded budget for new candidates only after scheduled
    # rechecks. Search queries are fixed/admin-owned; never supplied by users.
    discovery_attempted=discovery_added=discovery_rejected=discovery_search_errors=0
    seen=set(rows)
    discovery_source = "openverse_index" if lead_catalog is not None else "commons_search"
    discovery_status = "not_attempted"
    # In the private job, an independent index supplies the fixed topic.
    # Only one Openverse request per invocation (anonymous pacing budget).
    # If any native recheck failed, do not issue further optional requests.
    queries = ((DISCOVERY_QUERIES[datetime.now(timezone.utc).date().toordinal()%len(DISCOVERY_QUERIES)],)
               if lead_catalog is not None else DISCOVERY_QUERIES)
    if stop_reason is None and len(rows)<MAX_AUTO_RECORDS and attempted<MAX_RECHECK and (lead_catalog is None or attempted==updated):
        for query in queries:
            if (discovery_attempted>=MAX_NEW or attempted+discovery_attempted>=MAX_RECHECK
                    or len(rows)>=MAX_AUTO_RECORDS):
                break
            request=SearchRequest(query,browse=True,strict_identity=True)
            try:
                operation=(cc0_commons_leads(lead_catalog,adapter,request)
                           if lead_catalog is not None else adapter.search(request))
                leads=await asyncio.wait_for(operation,12 if lead_catalog is not None else 8)
            except OpenverseError as exc:
                discovery_search_errors+=1
                allowed={"openverse_local_budget","openverse_http_403","openverse_http_429",
                         "openverse_http_503","openverse_http_error","openverse_timeout",
                         "openverse_request_failed","openverse_invalid_response","openverse_payload_too_large"}
                discovery_status=str(exc) if str(exc) in allowed else "index_error"
                reason=classify_search_error(exc)
                count_reason(discovery_search_reasons,reason)
                if reason in STOP_REASONS:
                    stop_reason=reason
                break
            except Exception as exc:
                discovery_search_errors+=1
                reason=classify_search_error(exc)
                count_reason(discovery_search_reasons,reason)
                if reason in STOP_REASONS:
                    stop_reason=reason
                discovery_status="primary_lookup_failed" if lead_catalog is not None else "search_failed"
                if lead_catalog is not None or stop_reason is not None:
                    break
                continue
            if not isinstance(leads,list):
                discovery_search_errors+=1
                count_reason(discovery_search_reasons,"invalid_response")
                discovery_status="invalid_leads"
                continue
            discovery_status="leads_found" if leads else "no_qualified_leads"
            for lead in leads[:MAX_RECHECK]:
                if (discovery_attempted>=MAX_NEW or attempted+discovery_attempted>=MAX_RECHECK
                        or len(rows)>=MAX_AUTO_RECORDS):
                    break
                if not isinstance(lead,dict):
                    continue
                reference=lead.get("id")
                if not isinstance(reference,str) or not re.fullmatch(r"[1-9][0-9]{0,15}",reference):
                    continue
                key=("wikimedia-commons",reference)
                if key in seen:
                    continue
                seen.add(key)
                item=Candidate.from_mapping(lead,adapter.source_id,adapter.source_name,adapter.tier)
                if not item.title or not item.artist or match_score(request,item)[0]<.78:
                    continue
                discovery_attempted+=1
                try:
                    row=await qualify(reference,None,adapter,media_probe,range_probe,lead=lead)
                except Exception as exc:
                    row=None
                    reason=classify_search_error(exc)
                    count_reason(discovery_rejection_reasons,reason)
                    if reason in STOP_REASONS:
                        stop_reason=reason
                    if lead_catalog is not None or stop_reason is not None:
                        discovery_rejected+=1
                        discovery_status="primary_qualification_failed"
                        break
                else:
                    if row is None:
                        count_reason(discovery_rejection_reasons,"qualification_rejected")
                if row is None:
                    discovery_rejected+=1
                    continue
                rows[key]=row
                discovery_added+=1
                updated+=1
            if stop_reason is not None:
                break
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
            "unqualified":attempted-(updated-discovery_added),
            "discovery_attempted":discovery_attempted,"discovery_added":discovery_added,
            "discovery_rejected":discovery_rejected,"discovery_search_errors":discovery_search_errors,
            "discovery_source":discovery_source,"discovery_status":discovery_status,
            "stop_reason":stop_reason,
            "recheck_reasons":recheck_reasons,
            "discovery_search_reasons":discovery_search_reasons,
            "discovery_rejection_reasons":discovery_rejection_reasons}


def main():
    store=CatalogSnapshotStore()
    try:
        result=asyncio.run(maintain(store,lead_catalog=OpenverseCatalog()))
        print(json.dumps(result))
        # A failed initial seed is visible to the watchdog; no false pass.
        return int(result["unqualified"] > 0 or result["stop_reason"] is not None)
    except Exception as exc:
        print(json.dumps({"state":"failed","error_type":type(exc).__name__}))
        return 1
    finally:
        store.client.close()


if __name__=="__main__":
    raise SystemExit(main())
