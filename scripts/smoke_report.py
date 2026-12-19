"""Shared sanitized report runner for manual public-source smoke tests."""
from __future__ import annotations

import asyncio
from typing import Any

from audio_engine.core import Candidate, SearchRequest
from audio_engine.media_probe import probe_media_url_async


PROBE_FIELDS = (
    "integrity", "detected_codec", "detected_container", "bytes_inspected",
    "stream_probe", "http_status", "content_type", "sample_rate", "channels", "bit_depth",
)


async def run_smoke_report(adapter: Any, query: str, source: str) -> tuple[dict[str, Any], int]:
    report: dict[str, Any] = {
        "schema_version": 1,
        "source": source,
        "query": query,
        "status": "searching",
        "search_count": 0,
        "candidate_count": 0,
        "resolved_count": 0,
        "probe_count": 0,
        "probe_failures": 0,
        "resolve_failures": 0,
        "results": [],
    }
    try:
        rows = await adapter.search(SearchRequest(query=query))
    except Exception as exc:
        report.update({"status": "search_error", "failure_type": type(exc).__name__})
        return report, 2

    report["search_count"] = len(rows) if isinstance(rows, list) else 0
    if not isinstance(rows, list):
        rows = []
    for row in rows[:5]:
        candidate = Candidate.from_mapping(row, adapter.source_id, adapter.source_name, adapter.tier)
        item: dict[str, Any] = {
            "title": candidate.title,
            "artist": candidate.artist,
            "track_id": candidate.track_id,
            "status": "candidate",
        }
        if source == "audius":
            item["duration_seconds"] = candidate.duration_seconds
        report["candidate_count"] += 1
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

    reachable = sum(1 for item in report["results"] if item.get("stream_reachable"))
    report["reachable_count"] = reachable
    report["status"] = "probe_complete" if reachable else (
        "no_candidates" if not report["candidate_count"] else "no_reachable_streams"
    )
    # A smoke test proves endpoint reachability only, not recording identity,
    # full-file integrity, licensing beyond source metadata, or playback quality.
    report["qualification_scope"] = "bounded_probe_only"
    return report, 0 if reachable else 2
