"""Privacy-safe reports for runtime track discovery and stream qualification."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Sequence


from .search_diagnostics import public_source_search

TIERS = ("discovery", "curated", "last_resort")


def _stage(status: str, inputs: int = 0, passed: int = 0, rejected: int = 0,
           failed: int = 0, reason_counts: Mapping[str, int] | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "status": status,
        "inputCount": max(0, int(inputs)),
        "passedCount": max(0, int(passed)),
        "rejectedCount": max(0, int(rejected)),
        "failedCount": max(0, int(failed)),
    }
    if reason_counts:
        row["reasonCounts"] = {
            str(key): max(0, int(value))
            for key, value in sorted(reason_counts.items())
            if value and len(str(key)) <= 80
        }
    return row


def _diagnostics(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = result.get("sourceDiagnostics", [])
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def build_discovery_run_report(
    result: Mapping[str, Any],
    *,
    run_id: str,
    trigger: str = "manual",
    generated_at: datetime | None = None,
    configured_sources: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """Build a schema-v1 report from find_best_audio output.

    The report intentionally omits user query text, track metadata, stream URLs,
    raw exceptions, and resolver payloads. Stages not performed by the runtime
    search engine are explicitly marked not_tested rather than passed.
    """
    if trigger not in {"scheduled", "manual", "live", "recovery"}:
        raise ValueError("invalid_trigger")
    if not isinstance(run_id, str) or not run_id.strip() or len(run_id) > 128:
        raise ValueError("invalid_run_id")

    diagnostics = _diagnostics(result)
    by_tier = {tier: [row for row in diagnostics if row.get("tier") == tier] for tier in TIERS}
    source_tiers = {}
    for tier, rows in by_tier.items():
        qualified = [row for row in rows if int(row.get("eligibleCount", 0) or 0) > 0]
        configured_ids = configured_sources.get(tier, ()) if isinstance(configured_sources, Mapping) else ()
        configured_ids = [str(value)[:80] for value in configured_ids if isinstance(value, str) and value]
        attempted_ids = {str(row.get("sourceId", ""))[:80] for row in rows if row.get("sourceId")}
        source_tiers[tier] = {
            "configuredSources": len(set(configured_ids)) if configured_sources is not None else len(rows),
            "attemptedSources": len(rows),
            "qualifiedSources": len(qualified),
            "sourceIds": sorted(set(configured_ids) | attempted_ids),
        }

    candidate_count = sum(max(0, int(row.get("candidateCount", 0) or 0)) for row in diagnostics)
    resolved_count = sum(max(0, int(row.get("resolvedCount", 0) or 0)) for row in diagnostics)
    resolve_failures = sum(max(0, int(row.get("resolveFailures", 0) or 0)) for row in diagnostics)
    probe_count = sum(max(0, int(row.get("probeCount", 0) or 0)) for row in diagnostics)
    probe_failures = sum(max(0, int(row.get("probeFailures", 0) or 0)) for row in diagnostics)
    identity_passed = sum(max(0, int(row.get("identityQualifiedCount", 0) or 0)) for row in diagnostics)
    identity_rejected = sum(max(0, int(row.get("identityRejectedCount", 0) or 0)) for row in diagnostics)
    quality_inputs = sum(max(0, int(row.get("qualityEvidenceCount", 0) or 0)) for row in diagnostics)
    quality_passed = sum(max(0, int(row.get("qualityQualifiedCount", 0) or 0)) for row in diagnostics)
    quality_rejected = sum(max(0, int(row.get("qualityRejectedCount", 0) or 0)) for row in diagnostics)
    range_supported = sum(max(0, int(row.get("rangeSupportedCount", 0) or 0)) for row in diagnostics)
    range_ignored = sum(max(0, int(row.get("rangeIgnoredCount", 0) or 0)) for row in diagnostics)
    search_errors = sum(row.get("status") == "search_error" for row in diagnostics)
    search_successes = len(diagnostics) - search_errors

    reasons: dict[str, int] = {}
    for row in diagnostics:
        rejected = row.get("rejectedReasons", {})
        if isinstance(rejected, dict):
            for key, value in rejected.items():
                if isinstance(key, str) and key.replace("_", "").isalnum() and isinstance(value, int) and value > 0:
                    reasons[key[:80]] = reasons.get(key[:80], 0) + value

    search_status = ("partial" if search_errors and search_successes else
                     "passed" if search_successes else "failed" if search_errors else "no_candidates")
    identity_status = "passed" if identity_passed else ("rejected" if identity_rejected else "no_candidates")
    resolution_status = "passed" if resolved_count else ("failed" if resolve_failures else "no_candidates")
    media_passed = max(0, probe_count - probe_failures)
    media_status = "passed" if media_passed else ("failed" if probe_failures else "not_tested")
    quality_status = "passed" if quality_passed else ("rejected" if quality_rejected else "no_candidates")

    range_unverified = sum(max(0, int(row.get("rangeUnverifiedCount", 0) or 0)) for row in diagnostics)
    transport_count = range_supported + range_ignored + range_unverified
    transport_status = (
        "passed" if range_supported
        else "rejected" if range_ignored
        else "failed" if range_unverified
        else "not_tested"
    )

    stages = {
        "candidate_discovery": _stage("not_tested"),
        "policy_screening": _stage("not_tested"),
        "static_adapter_review": _stage("not_tested"),
        "connector_qualification": _stage("not_tested"),
        "catalog_search": _stage(search_status, len(diagnostics), search_successes, 0, search_errors),
        "recording_identity": _stage(identity_status, candidate_count, identity_passed, identity_rejected, 0,
                                     {key: reasons.get(key, 0) for key in ("identity_below_threshold", "metadata_conflict", "metadata_ambiguous")}),
        "stream_resolution": _stage(resolution_status, candidate_count, resolved_count,
                                     max(0, candidate_count - resolved_count - resolve_failures), resolve_failures),
        "media_inspection": _stage(media_status, probe_count, media_passed, 0, probe_failures),
        "quality_evidence": _stage(quality_status, quality_inputs, quality_passed,
                                   quality_rejected, 0,
                                   {key: reasons[key] for key in ("media_unverified", "media_qualification_rejected")
                                    if reasons.get(key, 0)} or None),
        "transport_verification": _stage(
            transport_status, transport_count, range_supported, range_ignored, range_unverified,
        ),
        "rechord_compatibility": _stage("not_tested"),
    }

    status = result.get("status")
    if status == "match_found":
        pipeline_status = "completed_with_qualified_sources"
    elif status == "no_verified_match":
        configured_total = sum(item["configuredSources"] for item in source_tiers.values())
        if not diagnostics and configured_total == 0:
            pipeline_status = "blocked"
        elif search_errors and not search_successes:
            pipeline_status = "failed"
        elif search_errors or resolve_failures or probe_failures or range_unverified:
            pipeline_status = "partial"
        else:
            pipeline_status = "completed_without_qualified_sources"
    else:
        pipeline_status = "partial"
    timestamp = generated_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    provider_health = {"status": "not_checked", "checkedInstances": 0}
    selected_candidate = result.get("selected")
    selected_source_id = getattr(selected_candidate, "source_id", None)
    report = {
        "schemaVersion": 1,
        "runId": run_id,
        "generatedAtUtc": timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "trigger": trigger,
        "pipelineStatus": pipeline_status,
        "sourceTiers": source_tiers,
        "sourceSearch": public_source_search(diagnostics),
        "stages": stages,
        "providerHealth": provider_health,
        "promotion": {"decision": "not_evaluated"},
    }
    if isinstance(selected_source_id, str) and selected_source_id:
        report["selectedSourceId"] = selected_source_id[:80]
    return report

