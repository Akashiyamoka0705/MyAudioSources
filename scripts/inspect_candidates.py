#!/usr/bin/env python3
"""Bounded, static inspection of public candidate repositories.

Only GitHub metadata and a small allowlist of text files are fetched. No source
code is executed, cloned, installed, or sent to an AI provider.
"""
import base64
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUT_PATH = ROOT / "catalog" / "candidates.json"
OUTPUT_PATH = ROOT / "catalog" / "source_inspections.json"
API_ROOT = "https://api.github.com/repos"
TIMEOUT_SECONDS = 15
MAX_RESPONSE_BYTES = 1_500_000
MAX_FILE_BYTES = 180_000
MAX_REPOSITORIES = 20
INDEPENDENT_RESERVE = 5
MAX_FILES_PER_REPOSITORY = 6
USER_AGENT = "MyAudioSources-StaticInspector/1.0"


def request_json(url, token):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("GitHub response exceeded size limit")
    return json.loads(raw.decode("utf-8"))


def fetch_text_file(full_name, path, branch, token):
    encoded_path = urllib.parse.quote(path, safe="/")
    ref = urllib.parse.quote(branch, safe="")
    payload = request_json(f"{API_ROOT}/{full_name}/contents/{encoded_path}?ref={ref}", token)
    if payload.get("encoding") != "base64" or not isinstance(payload.get("content"), str):
        raise ValueError("file content was not returned as base64")
    raw = base64.b64decode(payload["content"], validate=False)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("file exceeded inspection size limit")
    return raw.decode("utf-8", errors="replace")


def analyze_repository(full_name, license_spdx_id, paths, contents):
    all_text = "\n".join(contents.values())
    source_text = "\n".join(
        value for path, value in contents.items()
        if path.lower().endswith((".js", ".mjs", ".cjs", ".ts", ".py")) and "test" not in Path(path).parts and "tests" not in Path(path).parts and not Path(path).name.lower().startswith("test")
    )
    lower_paths = [path.lower() for path in paths]
    findings = []
    risk = "review"

    has_license_file = any(
        Path(path).name.lower() in {"license", "license.md", "license.txt", "copying"}
        for path in lower_paths
    )
    if not license_spdx_id and not has_license_file:
        findings.append({
            "code": "license_not_found",
            "severity": "elevated",
            "detail": "No repository license identifier or common LICENSE file was found.",
        })

    has_tests = any(
        "test" in Path(path).parts or "tests" in Path(path).parts
        or Path(path).name.lower().startswith("test")
        for path in lower_paths
    )
    if not has_tests:
        findings.append({
            "code": "tests_not_found",
            "severity": "review",
            "detail": "No obvious test file or test directory was found in the repository tree.",
        })

    has_manifest = any(Path(path).name.lower() == "manifest.json" for path in lower_paths)
    has_manifest = has_manifest or bool(re.search(r"manifest(?:\.json)?", all_text, re.IGNORECASE))
    if not has_manifest:
        findings.append({
            "code": "manifest_evidence_not_found",
            "severity": "review",
            "detail": "No manifest file or obvious manifest route reference was found in inspected text.",
        })

    if re.search(r"body\.url|payload\.url|data\.url", source_text, re.IGNORECASE) and re.search(
        r"authorization.{0,80}bearer|bearer.{0,80}(?:KEY|TOKEN)", source_text, re.IGNORECASE | re.DOTALL
    ):
        findings.append({
            "code": "credential_forwarding_to_dynamic_url",
            "severity": "critical",
            "detail": "Inspected source appears to send a bearer credential while fetching a URL obtained from an API response; require strict HTTPS host allowlisting before any use.",
        })

    if re.search(r"(?:access-restricted-item|private).{0,100}==\s*[\"']true[\"']", source_text, re.IGNORECASE | re.DOTALL):
        findings.append({
            "code": "string_only_access_restriction_check",
            "severity": "elevated",
            "detail": "An access restriction appears to be checked only against the string 'true'; verify boolean and string representations are both handled.",
        })

    if re.search(r"preview", all_text, re.IGNORECASE) and re.search(r"\bmp3\b", all_text, re.IGNORECASE):
        findings.append({
            "code": "preview_audio_only_signal",
            "severity": "review",
            "detail": "Inspected text indicates preview MP3 playback; do not classify it as full-track or lossless service.",
        })

    if re.search(r"\b(?:eval|exec)\s*\(|child_process", source_text, re.IGNORECASE):
        findings.append({
            "code": "dynamic_execution_primitive",
            "severity": "elevated",
            "detail": "A dynamic execution primitive or child-process API was found; inspect its exact use before deployment.",
        })

    if not findings:
        findings.append({
            "code": "no_static_flags",
            "severity": "review",
            "detail": "No configured static indicators were found; this is not a security or compatibility certification.",
        })

    severities = {item["severity"] for item in findings}
    if "critical" in severities:
        risk = "critical"
    elif "elevated" in severities:
        risk = "elevated"
    return {
        "fullName": full_name,
        "inspectionStatus": "completed",
        "riskLevel": risk,
        "licenseSpdxId": license_spdx_id or None,
        "fileCountInspected": len(contents),
        "repositoryFileCount": len(paths),
        "hasTests": has_tests,
        "hasManifestEvidence": has_manifest,
        "findings": findings,
        "reviewState": "not_approved",
    }


def safe_error_category(exc):
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 404:
            return "repository_or_file_not_found"
        if exc.code == 403 or exc.code == 429:
            return "github_rate_limit_or_permission"
        if exc.code >= 500:
            return "github_service_error"
        return f"http_{exc.code}"
    if isinstance(exc, (TimeoutError, urllib.error.URLError)):
        return "network_or_timeout"
    return "invalid_repository_response"


def choose_files(paths):
    priority_names = {
        "readme.md": 0, "readme": 0, "license": 1, "license.md": 1,
        "license.txt": 1, "copying": 1, "manifest.json": 2,
        "package.json": 3, "requirements.txt": 3, "server.js": 4,
        "server.py": 4, "index.js": 4, "app.py": 4, "main.py": 4,
        "test.mjs": 5, "cargo.toml": 3, "dockerfile": 3,
    }
    selected = []
    for path in paths:
        base = Path(path).name.lower()
        suffix = Path(path).suffix.lower()
        if base in priority_names:
            selected.append(path)
        elif suffix in {".js", ".mjs", ".cjs", ".ts", ".py", ".rs"} and len(Path(path).parts) <= 3:
            selected.append(path)
    def priority(path):
        base = Path(path).name.lower()
        if base in priority_names:
            return priority_names[base]
        if "test" in path.lower():
            return 5
        return 4
    selected.sort(key=lambda p: (priority(p), len(p), p.lower()))
    return selected[:MAX_FILES_PER_REPOSITORY]


def select_repositories(candidates):
    addons = [item for item in candidates if isinstance(item, dict)
              and item.get("triageEligibility") == "eligible"]
    independent = [item for item in candidates if isinstance(item, dict)
                   and item.get("triageEligibility") != "eligible"
                   and item.get("independentReview") == "metadata_lead"]
    reserved = independent[:INDEPENDENT_RESERVE]
    return addons[:MAX_REPOSITORIES - len(reserved)] + reserved


def independent_evidence(contents):
    """Documentation signals only; never establish rights or stream validity."""
    docs = "\n".join(value for path, value in contents.items()
                     if Path(path).name.lower() in {"readme", "readme.md", "readme.txt"})
    patterns = {
        "searchMentioned": r"\b(?:search|catalog)\b",
        "apiMentioned": r"\b(?:api|endpoint)\b",
        "rightsMentioned": r"\b(?:creative commons|public domain|open[ -]licen[cs]ed|cc0|cc[ -]by)\b",
        "accessConditionsMentioned": r"\b(?:authentication|api key|rate limit|quota|terms)\b",
        "previewMentioned": r"\bpreview\b",
        "losslessMentioned": r"\b(?:flac|lossless|wav)\b",
    }
    return {**{key: bool(re.search(pattern, docs, re.IGNORECASE))
               for key, pattern in patterns.items()},
            "authorization": "unverified", "playback": "unverified"}


def main():
    if __package__:
        from .independent_qualification import qualification_for_candidate
    else:
        from independent_qualification import qualification_for_candidate
    parser = argparse.ArgumentParser()
    parser.add_argument("--reviewed-evidence", type=Path)
    parser.add_argument("--adapter-revision")
    args = parser.parse_args()
    records = {}
    if args.reviewed_evidence:
        with args.reviewed_evidence.open("rb") as handle:
            raw = handle.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError("review evidence exceeds size limit")
        records = json.loads(raw)
        if not isinstance(records, dict):
            raise ValueError("invalid review evidence mapping")
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    catalog = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    candidates = catalog.get("candidates", [])
    eligible = select_repositories(candidates)

    inspections = []
    partial = False
    for candidate in eligible:
        full_name = candidate.get("fullName", "")
        branch = candidate.get("defaultBranch") or "main"
        license_id = candidate.get("licenseSpdxId")
        try:
            if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
                raise ValueError("invalid repository name")
            tree = request_json(
                f"{API_ROOT}/{full_name}/git/trees/{urllib.parse.quote(branch, safe='')}?recursive=1",
                token,
            )
            entries = tree.get("tree", [])
            paths = [
                item["path"] for item in entries
                if isinstance(item, dict) and item.get("type") == "blob" and isinstance(item.get("path"), str)
            ]
            selected = choose_files(paths)
            contents = {}
            inspection_partial = bool(tree.get("truncated"))
            for path in selected:
                try:
                    contents[path] = fetch_text_file(full_name, path, branch, token)
                except Exception:
                    partial = True
                    inspection_partial = True
            result = analyze_repository(full_name, license_id, paths, contents)
            if candidate.get("triageEligibility") != "eligible":
                result["inspectionKind"] = "independent_metadata"
                result["independentEvidence"] = independent_evidence(contents)
                if inspection_partial or not contents:
                    result["inspectionStatus"] = "partial"
            if tree.get("truncated"):
                result["findings"].append({
                    "code": "repository_tree_truncated",
                    "severity": "review",
                    "detail": "GitHub returned a truncated repository tree; inspection may be incomplete.",
                })
                partial = True
            inspections.append(result)
        except Exception as exc:
            partial = True
            inspections.append({
                "fullName": full_name,
                "inspectionStatus": "unavailable",
                "riskLevel": "unknown",
                "licenseSpdxId": license_id or None,
                "fileCountInspected": 0,
                "repositoryFileCount": 0,
                "hasTests": False,
                "hasManifestEvidence": False,
                "findings": [{
                    "code": "inspection_unavailable",
                    "severity": "review",
                    "detail": safe_error_category(exc),
                }],
                "reviewState": "not_approved",
            })

    independent_names = {item.get("fullName") for item in eligible
                         if item.get("triageEligibility") != "eligible"}
    for result in inspections:
        if result.get("fullName") in independent_names:
            result["inspectionKind"] = "independent_metadata"
            qualification = qualification_for_candidate(
                result["fullName"], records, args.adapter_revision)
            if result.get("inspectionStatus") != "completed":
                qualification = {"state": "blocked", "reasons": ["inspection_unavailable"]}
            result["qualificationState"] = qualification["state"]
            result["qualificationReasons"] = qualification["reasons"]
    payload = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "partial" if partial else "completed",
        "inspectedCount": len(inspections),
        "inspections": inspections,
        "notice": "Static text inspection only. No code was executed and no candidate was approved.",
    }
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Static inspection completed for {len(inspections)} eligible candidate(s); no code was executed or provider approved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
