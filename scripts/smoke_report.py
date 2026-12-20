"""Shared sanitized report runner for manual public-source smoke tests."""
from __future__ import annotations

from typing import Any

from audio_engine.core import Candidate, SearchRequest, match_score
from audio_engine.media_probe import probe_media_url_async
from audio_engine.media_range_probe import probe_media_range_async

PROBE_FIELDS = (
    "integrity", "detected_codec", "detected_container", "bytes_inspected",
    "stream_probe", "http_status", "content_type", "sample_rate", "channels", "bit_depth",
)


async def run_smoke_report(
    adapter: Any, query: str, source: str, *, title: str = "", artist: str = "",
    duration_seconds: float | None = None, isrc: str = "",
) -> tuple[dict[str, Any], int]:
    """Probe a small candidate set; identity is evaluated only with explicit title+artist."""
    identity_evaluated = bool(title.strip() and artist.strip())
    request = SearchRequest(
        query=query, title=title.strip(), artist=artist.strip(),
        duration_seconds=duration_seconds, isrc=isrc.strip().upper(),
    )
    report: dict[str, Any] = {
        "schema_version": 3, "source": source, "query": query,
        "status": "searching", "identity_evaluated": identity_evaluated,
        "identity_qualified_count": 0, "identity_rejected_count": 0,
        "search_count": 0, "candidate_count": 0, "resolved_count": 0,
        "probe_count": 0, "probe_failures": 0, "resolve_failures": 0,
        "seek_probe_count": 0, "seek_supported_count": 0,
        "seek_ignored_count": 0, "seek_unavailable_count": 0,
        "seek_probe_failures": 0, "results": [],
    }
    try:
        rows = await adapter.search(request)
    except Exception as exc:
        report.update({"status": "search_error", "failure_type": type(exc).__name__})
        return report, 2

    report["search_count"] = len(rows) if isinstance(rows, list) else 0
    if not isinstance(rows, list):
        rows = []
    for row in rows[:5]:
        candidate = Candidate.from_mapping(row, adapter.source_id, adapter.source_name, adapter.tier)
        item: dict[str, Any] = {
            "title": candidate.title, "artist": candidate.artist,
            "track_id": candidate.track_id, "status": "candidate",
        }
        if source == "audius":
            item["duration_seconds"] = candidate.duration_seconds
        report["candidate_count"] += 1

        if identity_evaluated:
            score, identity = match_score(request, candidate)
            qualified = score >= 0.78 and identity.get("identity") not in {
                "version_mismatch", "isrc_mismatch", "isrc_metadata_conflict",
            }
            item["identity"] = {
                "status": "qualified" if qualified else "rejected",
                "score": round(score, 3),
                "reason": identity.get("identity", "below_match_threshold"),
                "reasons": identity.get("reasons", []),
            }
            if qualified:
                report["identity_qualified_count"] += 1
            else:
                report["identity_rejected_count"] += 1
        else:
            item["identity"] = {"status": "not_evaluated",
                                "reason": "explicit_title_and_artist_required"}

        try:
            resolved = await adapter.resolve(candidate)
            if not isinstance(resolved, dict) or not isinstance(resolved.get("url"), str):
                raise ValueError("invalid_resolver_result")
            report["resolved_count"] += 1
        except Exception as exc:
            report["resolve_failures"] += 1
            item.update({"status": "resolve_error", "failure_stage": "resolve",
                         "failure_type": type(exc).__name__})
            report["results"].append(item)
            continue

        report["probe_count"] += 1
        try:
            probe = await probe_media_url_async(resolved["url"])
            item["probe"] = {key: probe.get(key) for key in PROBE_FIELDS}
            item["declared_codec"] = resolved.get("codec")
            evidence = resolved.get("evidence")
            if isinstance(evidence, dict):
                item["access_class"] = evidence.get("access_class")
                item["file_origin"] = evidence.get("file_origin")
            item["status"] = "probe_complete"
            item["stream_reachable"] = True
        except Exception as exc:
            report["probe_failures"] += 1
            item.update({"status": "probe_error", "failure_stage": "probe",
                         "failure_type": type(exc).__name__, "stream_reachable": False})
            report["results"].append(item)
            continue

        report["seek_probe_count"] += 1
        try:
            seek = await probe_media_range_async(resolved["url"])
            item["seek_probe"] = seek
            if seek["status"] == "range_supported":
                report["seek_supported_count"] += 1
            elif seek["status"] == "range_ignored":
                report["seek_ignored_count"] += 1
            else:
                report["seek_unavailable_count"] += 1
        except Exception as exc:
            report["seek_probe_failures"] += 1
            item["seek_probe"] = {"status": "probe_error",
                                  "failure_type": type(exc).__name__}
        report["results"].append(item)

    reachable = sum(1 for item in report["results"] if item.get("stream_reachable"))
    report["reachable_count"] = reachable
    report["status"] = (
        "identity_and_transport_qualified"
        if reachable and identity_evaluated and report["identity_qualified_count"]
        else "transport_only_identity_unverified"
        if reachable
        else "no_candidates" if not report["candidate_count"]
        else "no_reachable_streams"
    )
    report["qualification_scope"] = (
        "explicit_title_artist_identity_plus_bounded_media_probe_and_nonzero_range"
        if identity_evaluated
        else "bounded_media_probe_and_nonzero_range_identity_not_evaluated"
    )
    # Even an identity-qualified bounded probe is not a real player/seek test.
    return report, 0 if reachable else 2
