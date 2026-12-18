#!/usr/bin/env python3
"""Deterministic validation for provider and discovery candidate catalogs."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog" / "providers.json"
CANDIDATES = ROOT / "catalog" / "candidates.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
ALLOWED_COMPAT = {"bitchord", "rechord"}
ALLOWED_STATUS = {"candidate", "active", "degraded", "disabled"}

def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)

def https_url(value, label):
    parsed = urlparse(value or "")
    if parsed.scheme != "https" or not parsed.netloc:
        fail(f"{label} must be an absolute HTTPS URL")

def load_json(path, label):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        fail(f"cannot read {label}: {exc}")

def validate_providers():
    data = load_json(CATALOG, "provider catalog")
    if data.get("schemaVersion") != 1 or not isinstance(data.get("providers"), list):
        fail("provider catalog must contain schemaVersion 1 and a providers array")
    seen = set()
    for index, item in enumerate(data["providers"]):
        where = f"providers[{index}]"
        required = ("id", "name", "type", "manifestUrl", "compatibility", "provenance", "status")
        for key in required:
            if key not in item:
                fail(f"{where} missing {key}")
        pid = item["id"]
        if not isinstance(pid, str) or not ID_RE.fullmatch(pid):
            fail(f"{where}.id has invalid format")
        if pid in seen:
            fail(f"duplicate provider id: {pid}")
        seen.add(pid)
        if item["type"] not in {"community", "original"}:
            fail(f"{where}.type is invalid")
        if item["status"] not in ALLOWED_STATUS:
            fail(f"{where}.status is invalid")
        if not isinstance(item["compatibility"], list) or not item["compatibility"]:
            fail(f"{where}.compatibility must be a non-empty array")
        if not set(item["compatibility"]) <= ALLOWED_COMPAT:
            fail(f"{where}.compatibility contains an unsupported client")
        https_url(item["manifestUrl"], f"{where}.manifestUrl")
        provenance = item["provenance"]
        if not isinstance(provenance, dict) or not provenance.get("projectUrl") or not provenance.get("license"):
            fail(f"{where}.provenance requires projectUrl and license")
        https_url(provenance["projectUrl"], f"{where}.provenance.projectUrl")
        for claim in item.get("qualityClaims", []):
            if not isinstance(claim, str) or not claim.strip():
                fail(f"{where}.qualityClaims contains an empty claim")
    return len(seen)

def validate_candidates():
    data = load_json(CANDIDATES, "candidate catalog")
    if data.get("schemaVersion") != 1 or not isinstance(data.get("candidates"), list):
        fail("candidate catalog must contain schemaVersion 1 and a candidates array")
    seen = set()
    for index, item in enumerate(data["candidates"]):
        where = f"candidates[{index}]"
        full_name = item.get("fullName")
        if not isinstance(full_name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
            fail(f"{where}.fullName is invalid")
        key = full_name.lower()
        if key in seen:
            fail(f"duplicate candidate: {full_name}")
        seen.add(key)
        url = item.get("repositoryUrl", "")
        https_url(url, f"{where}.repositoryUrl")
        if not url.startswith("https://github.com/"):
            fail(f"{where}.repositoryUrl must point to github.com")
        if item.get("status") != "unreviewed":
            fail(f"{where}.status must remain unreviewed until manual validation")
        if not isinstance(item.get("matchedQueries"), list):
            fail(f"{where}.matchedQueries must be an array")
    return len(seen)

def main():
    provider_count = validate_providers()
    candidate_count = validate_candidates()
    print(f"OK: validated {provider_count} provider record(s) and {candidate_count} unreviewed candidate(s)")

if __name__ == "__main__":
    main()
