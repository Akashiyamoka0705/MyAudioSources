#!/usr/bin/env python3
"""Store sanitized MyAudioSources discovery snapshots in the app's Drive folder.

No media, signed URLs, private provider endpoint values, or OAuth credentials are
written. Drive is optional: absent credentials skip the sync; transient API errors
warn and leave GitHub Actions discovery artifacts intact.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from addon_server.drive_store import GoogleDriveStore  # noqa: E402

REQUIRED = (
    "GOOGLE_DRIVE_CLIENT_ID",
    "GOOGLE_DRIVE_CLIENT_SECRET",
    "GOOGLE_DRIVE_REFRESH_TOKEN",
    "GOOGLE_DRIVE_FOLDER_ID",
)


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    present = [bool(os.environ.get(key, "").strip()) for key in REQUIRED]
    if not any(present):
        print("Google Drive sync skipped: optional credentials are not configured.")
        return 0
    if not all(present):
        print("WARNING: Google Drive sync skipped: configuration is incomplete; no values were logged.")
        return 0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        provider_db = load_json(ROOT / "database" / "provider-database.template.json", {})
        candidates = load_json(ROOT / "catalog" / "candidates.json", {"schemaVersion": 1, "candidates": []})
        quality = load_json(ROOT / "catalog" / "quality_scores.json", None)
        inspections = load_json(ROOT / "catalog" / "source_inspections.json", None)
        assessments = load_json(ROOT / "catalog" / "ai_assessments.json", None)

        # Persist only catalog-safe metadata. Provider endpoint values are represented
        # by environment-variable references in the seed DB, never literal URLs.
        report = {
            "schemaVersion": 1,
            "createdAt": now,
            "candidateCount": len(candidates.get("candidates", [])),
            "qualityScoreCount": len(quality.get("scores", [])) if isinstance(quality, dict) else 0,
            "inspectionRecordCount": len(inspections.get("inspections", [])) if isinstance(inspections, dict) else 0,
            "aiAssessmentCount": len(assessments.get("assessments", [])) if isinstance(assessments, dict) else 0,
            "source": "github-actions-daily-discovery",
        }

        store = GoogleDriveStore()
        store.save_json("providers.json", provider_db, category="database")
        store.save_json("last_known_good.json", provider_db, category="backup")
        store.save_json("candidates-latest.json", candidates, category="candidate")
        store.save_json(f"candidates-{stamp}.json", candidates, category="candidate")
        if quality is not None:
            store.save_json("quality-scores-latest.json", quality, category="metrics")
        if inspections is not None:
            store.save_json("source-inspections-latest.json", inspections, category="metrics")
        if assessments is not None:
            store.save_json("ai-assessments-latest.json", assessments, category="metrics")
        store.save_json(f"discovery-report-{stamp}.json", report, category="report")

        cleanup = store.cleanup_if_needed(dry_run=True)
        print(json.dumps({
            "status": "synced",
            "candidateCount": report["candidateCount"],
            "cleanupDryRun": cleanup.get("triggered", False),
            "eligibleForCleanup": len(cleanup.get("deleted", [])),
            "deletionPerformed": False,
        }, separators=(",", ":")))
        return 0
    except Exception as exc:
        # Do not leak request headers, tokens, OAuth responses, or credential values.
        print(f"WARNING: Google Drive sync failed ({type(exc).__name__}); GitHub discovery artifacts remain available.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
