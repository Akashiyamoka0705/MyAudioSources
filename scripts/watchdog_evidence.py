"""Bounded, model-free GitHub Actions evidence for the daily watchdog.

This is a rolling 24-hour inventory, not a full audit or conclusive schedule-gap
assessment. The Instant watchdog must inspect failures, artifacts and the delta
between this snapshot and its actual audit time.
"""
from __future__ import annotations

from .catalog_health_probe import collect as collect_catalog_health

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess

REPO = "Akashiyamoka0705/MyAudioSources"
PREFIX = "[OpenAI intervention needed]"
MAX_PAGES = 40
WORKFLOW = re.compile(r"\.github/workflows/([a-z0-9][a-z0-9_-]{0,79}\.ya?ml)")
CONCLUSIONS = {"success", "failure", "cancelled", "skipped", "timed_out",
               "action_required", "neutral", "stale", "startup_failure"}
FAILURES = {"failure", "timed_out", "action_required", "startup_failure"}


def timestamp(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def utc(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def gh(path):
    proc = subprocess.run(["gh", "api", "repos/" + REPO + "/" + path],
                          capture_output=True, check=True, timeout=30)
    return json.loads(proc.stdout)


def pages(fetch, endpoint, key=None, stop=None):
    rows, seen = [], set()
    for page in range(1, MAX_PAGES + 1):
        sep = "&" if "?" in endpoint else "?"
        result = fetch(f"{endpoint}{sep}per_page=100&page={page}")
        items = result[key] if key else result
        if not isinstance(items, list) or any(not isinstance(x, dict) for x in items):
            raise ValueError("Invalid GitHub page")
        for item in items:
            identity = item.get("id")
            if type(identity) is not int or identity in seen:
                # A changing pagination window may duplicate/omit records.
                return rows, False
            seen.add(identity)
            rows.append(item)
        if stop and stop(rows):
            return rows, True
        if len(items) < 100:
            return rows, True
    return rows, False


def run_window(fetch, start, end):
    def covered(rows):
        dates = [timestamp(row["created_at"]) for row in rows]
        return bool(dates) and dates == sorted(dates, reverse=True) and dates[-1] < start

    rows, complete = pages(fetch, "actions/runs", "workflow_runs", covered)
    dates = [timestamp(row["created_at"]) for row in rows]
    complete = complete and dates == sorted(dates, reverse=True)
    return [r for r in rows if start < timestamp(r["created_at"]) <= end], complete


def cron_values(field, low, high):
    values = set()
    for part in field.split(","):
        match = re.fullmatch(r"(\*|[0-9]+(?:-[0-9]+)?)(?:/([0-9]+))?", part)
        if not match:
            raise ValueError("Unsupported cron expression")
        base, step = match[1], int(match[2] or 1)
        if base == "*":
            left, right = low, high
        elif "-" in base:
            left, right = map(int, base.split("-"))
        else:
            left = right = int(base)
            if match[2]:
                raise ValueError("Unsupported cron step")
        if not low <= left <= right <= high or not 1 <= step <= high-low+1:
            raise ValueError("Invalid cron expression")
        values.update(range(left, right+1, step))
    return values


def schedule_profile(specs, start, end):
    """Return expected UTC ticks and grace minutes; unknown syntax is null."""
    if not specs:
        return None, None
    pairs = set()
    for spec in specs:
        if not isinstance(spec, dict) or spec.get("timezone") not in (None, "UTC", "Etc/UTC"):
            return None, None
        fields = str(spec.get("cron", "")).split()
        if len(fields) != 5 or fields[2:] != ["*", "*", "*"]:
            return None, None
        try:
            pairs.update((h, m) for h in cron_values(fields[1], 0, 23)
                         for m in cron_values(fields[0], 0, 59))
        except ValueError:
            return None, None
    ticks = []
    point = start.replace(second=0, microsecond=0)
    while point <= end:
        if point > start and (point.hour, point.minute) in pairs:
            ticks.append(point)
        point += timedelta(minutes=1)
    minute_offsets = sorted(h*60+m for h, m in pairs)
    gaps = [b-a for a, b in zip(minute_offsets, minute_offsets[1:])]
    gaps.append(1440 + minute_offsets[0] - minute_offsets[-1])
    # Conservative: two intervals for frequent schedules, at least two hours
    # for less frequent schedules (not a proof of missing execution).
    interval = max(gaps)
    grace = 2*interval if interval <= 30 else min(2*interval, 120)
    return ticks, grace


def expected_ticks(specs, start, end):
    """Support the repository\'s daily/hourly UTC schedules; unknown syntax is null."""
    ticks, grace = schedule_profile(specs, start, end)
    if ticks is None:
        return None, None
    matured = sum(t <= end - timedelta(minutes=grace) for t in ticks)
    return len(ticks), matured


def schedules(path):
    # Parse the checked-out trusted workflow YAML; do not execute workflow code.
    proc = subprocess.run(["ruby", "-r", "yaml", "-r", "json", "-e",
        'd=YAML.safe_load_file(ARGV[0], aliases: true); o=d["on"] || d[true]; '
        'puts JSON.generate(o.is_a?(Hash) ? (o["schedule"] || []) : [])', path],
        capture_output=True, check=True, timeout=10)
    data = json.loads(proc.stdout)
    if not isinstance(data, list):
        raise ValueError("Invalid schedule")
    return data


def first_attempt(row):
    attempt = row.get("run_attempt")
    return type(attempt) is int and attempt == 1


def provider_cadence(rows, start, end, grace_minutes):
    """Bounded observed-run evidence, not a mapping to individual cron ticks."""
    scheduled = sorted((r for r in rows if r.get("event") == "schedule"),
                       key=lambda r: (r["created_at"], r["id"]))
    dates = [timestamp(r["created_at"]) for r in scheduled]
    gaps = []
    threshold = grace_minutes * 60
    spans = []
    for index, row in enumerate(scheduled):
        if index:
            seconds = int((dates[index] - dates[index-1]).total_seconds())
            if seconds > threshold:
                gaps.append({"fromRunId": scheduled[index-1]["id"],
                             "toRunId": row["id"],
                             "fromAt": scheduled[index-1]["created_at"],
                             "toAt": row["created_at"], "seconds": seconds})
        if first_attempt(row) and row.get("status") == "completed":
            try:
                updated = timestamp(row["updated_at"])
                if dates[index] <= updated <= end:
                    spans.append(int((updated - dates[index]).total_seconds()))
            except (KeyError, TypeError, ValueError):
                pass
    statuses = {"completed", "queued", "in_progress", "waiting", "requested", "pending"}
    status_counts = Counter(r.get("status") if r.get("status") in statuses else "unknown"
                            for r in scheduled)
    conclusions = Counter(r.get("conclusion") if r.get("conclusion") in CONCLUSIONS else
                          "pending" if r.get("status") != "completed" else "unknown"
                          for r in scheduled)
    latest_age = int((end-dates[-1]).total_seconds()) if dates else None
    if not dates:
        delivery = "no_scheduled_runs"
    elif latest_age > threshold:
        delivery = "stale_latest_run"
    elif gaps:
        delivery = "interarrival_gaps_observed"
    else:
        delivery = "no_interarrival_gap_observed"
    # Only first-attempt successful scheduled runs with valid completion
    # timestamps establish freshness. A retry can update an old run record.
    success_times = []
    start_delays = []
    for row, created in zip(scheduled, dates):
        if not first_attempt(row):
            continue
        try:
            started = timestamp(row["run_started_at"])
            if created <= started <= end:
                start_delays.append(int((started-created).total_seconds()))
        except (KeyError, TypeError, ValueError):
            pass
        if row.get("status") == "completed" and row.get("conclusion") == "success":
            try:
                completed = timestamp(row["updated_at"])
                if created <= completed <= end:
                    success_times.append(completed)
            except (KeyError, TypeError, ValueError):
                pass
    success_age = int((end-max(success_times)).total_seconds()) if success_times else None
    freshness = ("unverified" if success_age is None else
                 "stale" if success_age > threshold else "fresh")
    # Advisory only: never infer provider availability from schedule delivery.
    actions = []
    if freshness != "fresh":
        actions.append("review_monitoring_freshness")
    if delivery != "no_interarrival_gap_observed":
        actions.append("review_schedule_delivery")
    if any(r.get("conclusion") in FAILURES for r in scheduled):
        actions.append("inspect_failed_run")
    # Boundary intervals are censored; do not treat them as interarrival gaps.
    return {"deliveryState": delivery,
            "successfulCheckFreshness": freshness,
            "lastSuccessfulCheckAgeSeconds": success_age,
            "firstAttemptStartDelaySamples": len(start_delays),
            "maxFirstAttemptStartDelaySeconds": max(start_delays, default=None),
            "monitoringActions": actions,
            "scheduledRunCount": len(scheduled),
            "nonScheduledRunCount": len(rows) - len(scheduled),
            "scheduledStatusCounts": dict(sorted(status_counts.items())),
            "scheduledConclusionCounts": dict(sorted(conclusions.items())),
            "retriedRunCount": sum(type(r.get("run_attempt")) is int and
                                   r["run_attempt"] > 1 for r in scheduled),
            "unknownAttemptCount": sum(type(r.get("run_attempt")) is not int or
                                       r["run_attempt"] < 1 for r in scheduled),
            "gapThresholdSeconds": threshold,
            "interarrivalGapCountAboveThreshold": len(gaps),
            "longestInterarrivalSeconds": max(
                (int((b-a).total_seconds()) for a, b in zip(dates, dates[1:])),
                default=None),
            "longestGaps": sorted(gaps, key=lambda g: (-g["seconds"], g["fromAt"]))[:5],
            "startToFirstSeconds": int((dates[0]-start).total_seconds()) if dates else None,
            "lastToEndSeconds": latest_age,
            "firstAttemptCompletedSpanSamples": len(spans),
            "maxFirstAttemptCreatedToUpdatedSeconds": max(spans, default=None)}


def build(fetch, read_schedules, end):
    start = end - timedelta(hours=24)
    runs, history_complete = run_window(fetch, start, end)
    workflows, workflows_complete = pages(fetch, "actions/workflows", "workflows")
    issues, issues_complete = pages(fetch, "issues?state=open")
    escalations = sorted({x["number"] for x in issues if "pull_request" not in x
                          and str(x.get("title", "")).startswith(PREFIX)
                          and type(x.get("number")) is int and x["number"] > 0})
    by_workflow = {}
    failed = []
    for r in runs:
        workflow_id = r["workflow_id"]
        by_workflow.setdefault(workflow_id, []).append(r)
        if r.get("conclusion") in FAILURES and type(r.get("id")) is int:
            failed.append({"runId": r["id"], "workflowId": workflow_id,
                           "attempt": r.get("run_attempt"), "conclusion": r["conclusion"]})
    ledger = []
    provider_health_cadence = None
    for w in workflows:
        matched = WORKFLOW.fullmatch(str(w.get("path", "")))
        if not matched:
            workflows_complete = False
            continue
        rows = by_workflow.get(w["id"], [])
        scheduled = [r for r in rows if r.get("event") == "schedule"]
        latest = max(scheduled, key=lambda r: r["created_at"], default=None)
        expected, matured, observed, missed = None, None, None, None
        if w.get("state") == "active" and history_complete:
            try:
                specs = read_schedules(w["path"])
                expected, matured = expected_ticks(specs, start, end)
                if matched[1] == "provider-health-check.yml" and expected is not None:
                    _, grace = schedule_profile(specs, start, end)
                    provider_health_cadence = provider_cadence(rows, start, end, grace)
                    provider_health_cadence["expectedTicks"] = expected
                    provider_health_cadence["maturedTicks"] = matured
                    provider_health_cadence["provisionalMaturedRunDeficit"] = max(0, matured - len(scheduled))
                    if matured > len(scheduled):
                        provider_health_cadence["monitoringActions"].append("review_schedule_deficit")
            except Exception:
                pass
            observed = len(scheduled)
            if matured is not None:
                missed = max(0, matured - observed)
        conclusion = latest.get("conclusion") if latest else None
        ledger.append({"workflow": matched[1], "latestRunId": latest["id"] if latest else None,
                       "latestRunAt": latest["created_at"] if latest else None,
                       "latestConclusion": conclusion if conclusion in CONCLUSIONS else
                           "pending" if latest and latest.get("status") != "completed" else "unknown",
                       "newRuns": len(rows) if history_complete else None, "expected": expected,
                       "observed": observed, "missed": missed})
    states = Counter(r.get("conclusion") if r.get("conclusion") in CONCLUSIONS else
                     "pending" if r.get("status") != "completed" else "unknown" for r in runs)
    return {"schemaVersion": 1, "kind": "rolling-window-evidence-not-full-audit",
            "windowStart": utc(start), "windowEnd": utc(end),
            "historyComplete": history_complete, "workflowInventoryComplete": workflows_complete,
            "issueInventoryComplete": issues_complete, "openEscalations": escalations,
            "workflowLedger": sorted(ledger, key=lambda r: r["workflow"]),
            "providerHealthCadence": provider_health_cadence if workflows_complete else None,
            "runCounts": dict(sorted(states.items())), "failedRunCount": len(failed),
            "failedRuns": failed[:100]}


def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPO:
        raise SystemExit("Unexpected repository")
    try:
        evidence = build(gh, schedules, datetime.now(timezone.utc).replace(microsecond=0))
        evidence['catalogHealth'] = collect_catalog_health()
        data = json.dumps(evidence, sort_keys=True, separators=(",", ":")) + "\n"
        Path("watchdog-evidence.json").write_text(data, encoding="utf-8")
        print(data.strip())
    except Exception:
        raise SystemExit("Watchdog evidence collection failed; inspect read-only API availability")


if __name__ == "__main__":
    main()
