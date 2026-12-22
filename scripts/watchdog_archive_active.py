"""Archive eligible active reports and write verified receipts; never delete reports."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

from scripts.watchdog_report import MAX_BYTES, report_bytes
from scripts.watchdog_archive import ArchiveError, WatchdogArchiveStore, archive_eligible

ROOT = Path("watchdog/reports")
REPOSITORY = "Akashiyamoka0705/MyAudioSources"


def active_report(path):
    if path.is_symlink() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Invalid active report file")
    report = json.loads(path.read_bytes())
    data = report_bytes(report)
    if path.name != f"{report['auditId']}.json" or path.read_bytes() != data:
        raise ValueError("Active report must have canonical bytes and matching filename")
    return report


def verified_open_issues(report, lookup):
    # A number alone is not evidence of handoff. Require a specific audit marker
    # in the open issue body; never copy the issue text into the archive.
    result = set()
    marker = f"Watchdog audit: {report['auditId']}"
    for item in report["findings"]:
        if item["state"] in ("passed", "recovered"):
            continue
        for number in item["issueNumbers"]:
            issue = lookup(number)
            if (issue.get("number") == number and issue.get("state") == "open"
                    and "pull_request" not in issue
                    and marker in (issue.get("body") or "").splitlines()):
                result.add(number)
    return result


def issue_lookup(number):
    if type(number) is not int or not 0 < number < 10**16:
        raise ValueError("Invalid issue reference")
    output = subprocess.run(["gh", "api", f"repos/{REPOSITORY}/issues/{number}"],
                            check=True, capture_output=True, timeout=30).stdout
    return json.loads(output)


def process(root, store, lookup):
    active = root / "active"
    index = root / "archive-index"
    if active.is_symlink() or index.is_symlink():
        raise ValueError("Unexpected archive directory link")
    index.mkdir(parents=True, exist_ok=True)
    failed = 0
    for path in sorted(active.glob("*.json")):
        if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}\.json", path.name):
            failed += 1
            continue
        try:
            report = active_report(path)
            if not archive_eligible(report):
                print("Archive pending: incomplete or untracked audit")
                continue
            receipt_path = index / path.name
            if receipt_path.is_symlink():
                raise ValueError("Unexpected archive receipt link")
            if receipt_path.exists():
                # Do not treat an existing receipt as proof of a new upload,
                # or overwrite it. Later removal is a separate verified action.
                continue
            verified = verified_open_issues(report, lookup)
            receipt = store.archive(report, verified_open_issues=verified)
            receipt["revision"] = report["revision"]
            receipt["issueNumbers"] = sorted({n for i in report["findings"] for n in i["issueNumbers"]})
            with receipt_path.open("x", encoding="utf-8") as handle:
                handle.write(json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n")
            print("Archive verified")
        except Exception:
            # Network exceptions may contain secret-bearing URLs or response
            # details; do not publish those in Actions logs.
            print("Archive pending: validation, issue verification or Drive operation failed")
            failed += 1
    return failed


def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise SystemExit("Unexpected repository")
    raise SystemExit(bool(process(ROOT, WatchdogArchiveStore(), issue_lookup)))


if __name__ == "__main__":
    main()
