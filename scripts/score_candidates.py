#!/usr/bin/env python3
"""Evidence-led candidate scoring. Offline only; never approves or publishes providers."""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "catalog" / "candidates.json"
INSPECTIONS = ROOT / "catalog" / "source_inspections.json"
ASSESSMENTS = ROOT / "catalog" / "ai_assessments.json"
OUTPUT = ROOT / "catalog" / "quality_scores.json"
CLIENTS = ("rechord", "bitchord")
WEIGHTS = {"license": 15, "tests": 10, "manifest": 15, "inspection": 10,
           "ai_relevance": 10, "protocol": 15, "search_stream": 15, "transport": 10}
SEVERITY_BLOCK = {"critical", "elevated"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def index(items):
    return {x.get("fullName"): x for x in items if isinstance(x, dict) and x.get("fullName")}


def score_candidate(candidate, inspection=None, assessment=None, protocol=None, runtime=None):
    inspection, assessment = inspection or {}, assessment or {}
    protocol, runtime = protocol or {}, runtime or {}
    findings = inspection.get("findings", [])
    severities = {f.get("severity") for f in findings if isinstance(f, dict)}
    reasons = []
    if "critical" in severities: reasons.append("critical_static_finding")
    if "elevated" in severities: reasons.append("elevated_static_finding")
    license_known = bool(inspection.get("licenseSpdxId") or candidate.get("licenseSpdxId"))
    license_missing = inspection.get("inspectionStatus") == "completed" and not license_known
    if license_missing: reasons.append("license_not_verified")
    blocked = bool(severities & SEVERITY_BLOCK) or license_missing
    targets = set(candidate.get("clientTargets", []))
    results = []
    for client in CLIENTS:
        if client not in targets:
            results.append({"client": client, "status": "not_targeted", "score": None,
                            "coveragePercent": 0, "confidence": "none", "rankEligible": False,
                            "dimensions": {}, "blockReasons": []})
            continue
        earned = observed = 0
        dimensions = {}
        def evidence(name, weight, state, points=0, detail=""):
            nonlocal earned, observed
            if state != "unknown":
                observed += weight
                earned += points
            dimensions[name] = {"state": state, "weight": weight, "points": points, "detail": detail}

        license_ok = bool(inspection.get("licenseSpdxId") or candidate.get("licenseSpdxId"))
        evidence("license", WEIGHTS["license"], "verified_in_metadata" if license_ok else "unknown",
                 WEIGHTS["license"] if license_ok else 0, "License identifier/static evidence only.")
        tests = inspection.get("hasTests")
        evidence("tests", WEIGHTS["tests"], "present" if tests is True else ("absent" if tests is False else "unknown"),
                 WEIGHTS["tests"] if tests is True else 0, "Test files detected; test quality is not established.")
        manifest = inspection.get("hasManifestEvidence")
        evidence("manifest", WEIGHTS["manifest"], "present" if manifest is True else ("absent" if manifest is False else "unknown"),
                 WEIGHTS["manifest"] if manifest is True else 0, "Static manifest evidence, not endpoint health.")
        inspected = inspection.get("inspectionStatus") == "completed"
        evidence("inspection", WEIGHTS["inspection"], "completed" if inspected else "unknown",
                 WEIGHTS["inspection"] if inspected else 0, "Bounded static inspection only.")
        relevance = assessment.get("relevance")
        rel_state = relevance if relevance in ("relevant", "uncertain", "irrelevant") else "unknown"
        evidence("ai_relevance", WEIGHTS["ai_relevance"], rel_state,
                 WEIGHTS["ai_relevance"] if relevance == "relevant" else 0,
                 "AI triage is a routing hint, never compatibility proof.")
        for key, weight, ledger in (("protocol", WEIGHTS["protocol"], protocol),
                                    ("search_stream", WEIGHTS["search_stream"], runtime),
                                    ("transport", WEIGHTS["transport"], runtime)):
            item = ledger.get(client, {}) if isinstance(ledger, dict) else {}
            state = item.get("status", "unknown") if isinstance(item, dict) else "unknown"
            valid = state in ("passed", "failed") and bool(item.get("evidenceRef"))
            evidence(key, weight, state if valid else "unknown",
                     weight if valid and state == "passed" else 0,
                     "Requires provider/client-specific evidence reference; generic fixtures do not qualify.")
        coverage = round(observed)
        provisional = round(earned / observed * 100, 1) if observed else None
        blocked_here = blocked or relevance == "irrelevant"
        if relevance == "irrelevant": reasons_here = reasons + ["ai_marked_irrelevant"]
        else: reasons_here = list(reasons)
        enough = (coverage >= 60 and dimensions["protocol"]["state"] == "passed"
                  and dimensions["search_stream"]["state"] == "passed")
        status = "blocked" if blocked_here else ("evidence_ready_for_manual_review" if enough else "insufficient_evidence")
        results.append({"client": client, "status": status,
                        "score": provisional if enough and not blocked_here else None,
                        "provisionalEvidenceScore": provisional, "coveragePercent": coverage,
                        "confidence": "high" if enough and not blocked_here else ("low" if coverage else "none"),
                        "rankEligible": False, "blockReasons": reasons_here, "dimensions": dimensions})
    return results


def build_report(candidates, inspections, assessments):
    ins, ai = index(inspections.get("inspections", [])), index(assessments.get("assessments", []))
    entries = []
    for candidate in candidates:
        name = candidate.get("fullName")
        entries.append({"fullName": name, "repositoryUrl": candidate.get("repositoryUrl"),
                        "clientAssessments": score_candidate(candidate, ins.get(name), ai.get(name)),
                        "reviewState": "not_approved"})
    return {"schemaVersion": 1, "generatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "method": {"weights": WEIGHTS,
                       "policy": "Unknown evidence is not a pass. No final score until provider-specific protocol and search/stream evidence exist. Critical/elevated findings or missing license block ranking."},
            "entries": entries,
            "notice": "Evidence triage only. No live provider requests, code execution, playback certification, rights determination, approval, or publication."}


def main():
    candidates = load(CANDIDATES).get("candidates", [])
    report = build_report(candidates, load(INSPECTIONS), load(ASSESSMENTS))
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(report['entries'])} candidate quality assessments; no candidate ranked or approved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
