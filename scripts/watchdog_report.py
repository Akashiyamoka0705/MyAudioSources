"""Bounded operational evidence only; no arbitrary text or external URLs."""
import hashlib
import json
import re

COMPONENTS = frozenset(("discovery_endpoint", "discovery_search", "provider_health",
                        "provider_validation", "catalog_ci", "drive", "recovery", "device"))
STATES = frozenset(("passed", "failed", "partial", "unverified", "pending", "recovered"))
MAX_BYTES = 65536


def _require(condition):
    if not condition:
        raise ValueError("Invalid watchdog report")


def _identifier(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def report_bytes(report):
    _require(isinstance(report, dict) and set(report) == {
        "schemaVersion", "auditId", "revision", "completeness", "findings"})
    _require(type(report["schemaVersion"]) is int and report["schemaVersion"] == 1)
    _require(_identifier(report["auditId"], r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}"))
    _require(_identifier(report["revision"], r"[a-f0-9]{40}"))
    _require(report["completeness"] in ("complete", "partial"))
    findings = report["findings"]
    _require(isinstance(findings, list) and 0 < len(findings) <= 100)
    for item in findings:
        _require(isinstance(item, dict) and set(item) == {
            "component", "state", "runIds", "issueNumbers"})
        _require(isinstance(item["component"], str) and item["component"] in COMPONENTS)
        _require(isinstance(item["state"], str) and item["state"] in STATES)
        for field in ("runIds", "issueNumbers"):
            values = item[field]
            _require(isinstance(values, list) and len(values) <= 100)
            _require(all(type(v) is int and 0 < v < 10**16 for v in values))
    data = (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    _require(len(data) <= MAX_BYTES)
    return data


def archive_digest(report):
    return hashlib.sha256(report_bytes(report)).hexdigest()
