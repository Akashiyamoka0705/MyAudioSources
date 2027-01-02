"""Bounded operational evidence only; no arbitrary text or external URLs."""
import hashlib
import json
import re
from datetime import datetime

COMPONENTS = frozenset(("discovery_endpoint", "discovery_search", "provider_health",
                        "provider_validation", "catalog_ci", "drive", "recovery", "device"))
STATES = frozenset(("passed", "failed", "partial", "unverified", "pending", "recovered"))
MAX_BYTES = 65536


def _require(condition):
    if not condition:
        raise ValueError("Invalid watchdog report")


def _identifier(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


CONCLUSIONS = ("success", "failure", "cancelled", "skipped", "timed_out",
               "action_required", "neutral", "stale", "startup_failure", "pending", "unknown")
REASONS = ("no_match", "upstream_outage", "rate_limit", "authentication", "policy",
           "parser", "identity", "resolver", "media_transport", "missing_telemetry",
           "schedule_gap", "internal_test", "configuration", "unknown", "none")
ACTIONS = ("none", "retry_once", "inspect", "test", "safe_pr", "user_intervention",
           "monitor", "transferred", "resolved")
STAGES = ("candidate_discovery", "eligibility_screening", "static_inspection",
          "adapter_qualification", "catalog_search", "recording_identity",
          "stream_resolution", "media_probe", "range_transport", "rechord_contract",
          "registry_promotion", "device_playback")
REQUIRED_WORKFLOWS = frozenset(("provider-health-check.yml", "live-serein-provider-probe.yml",
    "daily-provider-health-report.yml", "discovery.yml", "maintenance.yml",
    "provider-validation.yml", "gateway-smoke.yml", "jiosaavn-monitor.yml",
    "lossless-bridge-monitor.yml", "ci.yml", "immediate-failure-recovery.yml"))


def _count(value):
    return type(value) is int and 0 <= value < 10**16


def _utc(value):
    if not _identifier(value, r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        return True
    except ValueError:
        return False


def _ids(values):
    return isinstance(values, list) and len(values) <= 100 and all(
        _count(v) and v > 0 for v in values)


def _checkpoint(report):
    cp = report["checkpoint"]
    _require(isinstance(cp, dict) and set(cp) == {
        "completedAt", "previousCompletedAt", "workflowLedger", "openEscalations", "discoveryStages"})
    _require(_utc(cp["completedAt"]))
    previous = cp["previousCompletedAt"]
    _require(previous is None or (_utc(previous) and previous <= cp["completedAt"]))
    _require(_ids(cp["openEscalations"]))
    ledger = cp["workflowLedger"]
    _require(isinstance(ledger, list) and len(ledger) <= 100)
    names = set()
    for row in ledger:
        _require(isinstance(row, dict) and set(row) == {"workflow", "latestRunId",
            "latestRunAt", "latestConclusion", "newRuns", "expected", "observed", "missed"})
        name = row["workflow"]
        _require(_identifier(name, r"[a-z0-9][a-z0-9_-]{0,79}\.ya?ml") and name not in names)
        names.add(name)
        _require(row["latestRunId"] is None or (_count(row["latestRunId"]) and row["latestRunId"] > 0))
        _require(row["latestRunAt"] is None or _utc(row["latestRunAt"]))
        _require((row["latestRunId"] is None) == (row["latestRunAt"] is None))
        _require(row["latestConclusion"] in CONCLUSIONS)
        for field in ("newRuns", "expected", "observed", "missed"):
            _require(row[field] is None or _count(row[field]))
        if row["missed"] is not None:
            _require(row["expected"] is not None and row["missed"] <= row["expected"])
    stages = cp["discoveryStages"]
    _require(isinstance(stages, list) and len(stages) <= len(STAGES))
    seen = set()
    for stage in stages:
        _require(isinstance(stage, dict) and set(stage) == {
            "stage", "state", "attempted", "passed", "failed", "runIds", "reason"})
        name = stage["stage"]
        _require(name in STAGES and name not in seen)
        seen.add(name)
        _require(stage["state"] in STATES and stage["reason"] in REASONS and _ids(stage["runIds"]))
        for field in ("attempted", "passed", "failed"):
            _require(stage[field] is None or _count(stage[field]))
        if all(stage[k] is not None for k in ("attempted", "passed", "failed")):
            _require(stage["passed"] + stage["failed"] <= stage["attempted"])
    if report["completeness"] == "complete":
        _require(REQUIRED_WORKFLOWS <= names and seen == set(STAGES))
        _require({item["component"] for item in report["findings"]} == COMPONENTS)


def report_bytes(report):
    _require(isinstance(report, dict) and type(report.get("schemaVersion")) is int)
    version = report["schemaVersion"]
    _require(version in (1, 2))
    required = {"schemaVersion", "auditId", "revision", "completeness", "findings"}
    _require(set(report) == (required | {"checkpoint"} if version == 2 else required))

    _require(_identifier(report["auditId"], r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}"))
    _require(_identifier(report["revision"], r"[a-f0-9]{40}"))
    _require(report["completeness"] in ("complete", "partial"))
    findings = report["findings"]
    _require(isinstance(findings, list) and 0 < len(findings) <= 100)
    for item in findings:
        fields = {"component", "state", "runIds", "issueNumbers"}
        _require(isinstance(item, dict) and set(item) == (
            fields | {"reason", "action", "jobIds", "attempt"} if version == 2 else fields))
        if version == 2:
            _require(item["reason"] in REASONS and item["action"] in ACTIONS and _ids(item["jobIds"]))
            _require(item["attempt"] is None or (_count(item["attempt"]) and item["attempt"] > 0))
        _require(isinstance(item["component"], str) and item["component"] in COMPONENTS)
        _require(isinstance(item["state"], str) and item["state"] in STATES)
        for field in ("runIds", "issueNumbers"):
            values = item[field]
            _require(isinstance(values, list) and len(values) <= 100)
            _require(all(type(v) is int and 0 < v < 10**16 for v in values))
    if version == 2:
        _checkpoint(report)
    data = (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    _require(len(data) <= MAX_BYTES)
    return data


def archive_digest(report):
    return hashlib.sha256(report_bytes(report)).hexdigest()


def archive_readiness_reasons(report):
    """Offline review hints only; never authorize upload or retirement.

    Structural validity does not establish provenance or issue handoff.
    Unknown schedule counts may be legitimate for event-only workflows.
    """
    report_bytes(report)
    reasons = set()
    if report["completeness"] != "complete":
        reasons.add("partial_audit")
    if report["schemaVersion"] != 2:
        return tuple(sorted(reasons | {"legacy_schema_review"}))
    for row in report["checkpoint"]["workflowLedger"]:
        if row["workflow"] in REQUIRED_WORKFLOWS and row["newRuns"] is None:
            reasons.add("workflow_history_unknown")
    for stage in report["checkpoint"]["discoveryStages"]:
        if stage["reason"] == "missing_telemetry" or any(
                stage[k] is None for k in ("attempted", "passed", "failed")):
            reasons.add("stage_evidence_review")
        if stage["state"] in ("passed", "recovered") and (
                not stage["runIds"] or not stage["passed"]):
            reasons.add("stage_success_unsubstantiated")
    for item in report["findings"]:
        if item["reason"] == "missing_telemetry":
            reasons.add("finding_evidence_review")
        if item["state"] not in ("passed", "recovered") and not item["issueNumbers"]:
            reasons.add("issue_handoff_missing")
        if item["state"] in ("passed", "recovered") and not item["runIds"]:
            reasons.add("finding_success_unsubstantiated")
    return tuple(sorted(reasons))


def partial_report_from_evidence(evidence, audit_id, revision):
    """Build a preliminary checkpoint, not a completed audit or issue handoff.

    The caller must verify snapshot provenance and revision. Rolling-window
    counts are not audit-delta counts; leave them unknown until reconciliation.
    """
    _require(isinstance(evidence, dict)
             and type(evidence.get("schemaVersion")) is int
             and evidence["schemaVersion"] == 1
             and evidence.get("kind") == "rolling-window-evidence-not-full-audit")
    start, end = evidence.get("windowStart"), evidence.get("windowEnd")
    _require(_utc(start) and _utc(end) and start < end)
    _require(_identifier(audit_id, r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}")
             and audit_id.startswith(end.replace("-", "").replace(":", "") + "-"))
    # No way to represent an unknown issue inventory in schema v2.
    _require(evidence.get("issueInventoryComplete") is True)
    escalations = evidence.get("openEscalations")
    _require(_ids(escalations) and len(set(escalations)) == len(escalations))
    rows = evidence.get("workflowLedger")
    _require(isinstance(rows, list) and len(rows) <= 100)
    ledger = []
    for row in rows:
        _require(isinstance(row, dict) and all(
            key in row for key in ("workflow", "latestRunId", "latestRunAt", "latestConclusion")))
        at = row["latestRunAt"]
        _require(at is None or (_utc(at) and start <= at <= end))
        ledger.append({**{key: row[key] for key in
                         ("workflow", "latestRunId", "latestRunAt", "latestConclusion")},
                       "newRuns": None, "expected": None, "observed": None, "missed": None})
    report = {"schemaVersion": 2, "auditId": audit_id, "revision": revision,
              "completeness": "partial",
              "findings": [{"component": component, "state": "unverified",
                            "runIds": [], "issueNumbers": [], "jobIds": [],
                            "attempt": None, "reason": "missing_telemetry", "action": "inspect"}
                           for component in sorted(COMPONENTS)],
              "checkpoint": {"completedAt": end, "previousCompletedAt": None,
                             "workflowLedger": sorted(ledger, key=lambda row: str(row["workflow"])),
                             "openEscalations": sorted(escalations), "discoveryStages": []}}
    report_bytes(report)
    return report


def main():
    """Offline conversion only: no network, Git writes or archive operations."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Build a canonical partial watchdog checkpoint")
    parser.add_argument("evidence", help="Verified rolling evidence JSON")
    parser.add_argument("audit_id", help="Snapshot UTC timestamp and unique 12-hex suffix")
    parser.add_argument("revision", help="Verified evidence collector commit SHA")
    args = parser.parse_args()
    try:
        with open(args.evidence, "rb") as stream:
            raw = stream.read(1024 * 1024 + 1)
        _require(len(raw) <= 1024 * 1024)
        report = partial_report_from_evidence(json.loads(raw), args.audit_id, args.revision)
        data = report_bytes(report)
    except (OSError, ValueError, TypeError, KeyError):
        parser.exit(2, "Invalid or incomplete checkpoint input; preserve evidence for review.\n")
    sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
