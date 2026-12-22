"""Retrieve archived report from receipt, or retire verified active copies.

Retirement runs in a separate job after archive receipts are committed to GitHub.
The Drive object is never modified or deleted.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

from scripts.watchdog_archive import WatchdogArchiveStore, archive_eligible
from scripts.watchdog_archive_active import ROOT, REPOSITORY, active_report
from scripts.watchdog_report import report_bytes

ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}")
MAX_RECEIPT = 200000


def read_receipt(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_RECEIPT:
        raise ValueError("Invalid receipt file")
    return json.loads(path.read_bytes())


def restore(root, store, audit_id):
    if not isinstance(audit_id, str) or not ID.fullmatch(audit_id):
        raise ValueError("Invalid audit ID")
    index = root / "archive-index"
    if index.is_symlink():
        raise ValueError("Invalid archive index")
    receipt = read_receipt(index / f"{audit_id}.json")
    if receipt.get("auditId") != audit_id:
        raise ValueError("Receipt ID mismatch")
    return store.retrieve(receipt)


def retire(root, store):
    active, index = root / "active", root / "archive-index"
    if active.is_symlink() or index.is_symlink():
        raise ValueError("Invalid active or index directory")
    failed = 0
    for path in sorted(active.glob("*.json")):
        if not ID.fullmatch(path.stem) or not (index / path.name).exists():
            continue
        try:
            report = active_report(path)
            if not archive_eligible(report):
                raise ValueError("Unresolved or partial report")
            data = report_bytes(report)
            if restore(root, store, report["auditId"]) != data:
                raise ValueError("Active report differs from archive")
            if path.is_symlink() or path.read_bytes() != data:
                raise ValueError("Active report changed")
            path.unlink()
            print("Retired verified active copy")
        except Exception:
            print("Retirement pending: active report or archive verification failed")
            failed += 1
    return failed


def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise SystemExit("Unexpected repository")
    if len(sys.argv) == 3 and sys.argv[1] == "retrieve":
        try:
            sys.stdout.buffer.write(restore(ROOT, WatchdogArchiveStore(), sys.argv[2]))
        except Exception:
            raise SystemExit("Archive retrieval failed")
    elif len(sys.argv) == 2 and sys.argv[1] == "retire":
        raise SystemExit(bool(retire(ROOT, WatchdogArchiveStore())))
    else:
        raise SystemExit("Usage: watchdog_restore retire | retrieve AUDIT_ID")


if __name__ == "__main__":
    main()
