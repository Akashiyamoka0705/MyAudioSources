"""Offline safety checks for routing scoped media failures to issue #6."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/immediate-failure-recovery.yml"


class ScopedFixtureEscalationTests(unittest.TestCase):
    def setUp(self):
        self.workflow = WORKFLOW.read_text()
        self.generic, self.scoped = self.workflow.split("\n  scoped-fixture-escalation:", 1)
        self.command = "\n".join(
            line[10:] for line in self.scoped.split("        run: |\n", 1)[1].splitlines()
        )

    def test_excluded_from_retry_and_scoped_to_trusted_main(self):
        self.assertIn("      - Discovery ReChord endpoint smoke test\n", self.generic)
        self.assertIn("name != 'Discovery ReChord endpoint smoke test'", self.generic)
        self.assertIn("path != '.github/workflows/discovery-rechord-endpoint-smoke.yml'", self.generic)
        self.assertIn("name == 'Discovery ReChord endpoint smoke test'", self.scoped)
        self.assertIn("path == '.github/workflows/discovery-rechord-endpoint-smoke.yml'", self.scoped)
        self.assertIn("head_branch == 'main'", self.scoped)
        self.assertIn("head_repository.full_name == github.repository", self.scoped)
        self.assertIn("conclusion == 'failure'", self.scoped)
        self.assertNotIn("rerun-failed-jobs", self.scoped)
        self.assertNotIn("actions: write", self.scoped)

    def exercise(self, *, state="OPEN", comments="", valid=True, read_error=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gh = root / "gh"
            gh.write_text("""#!/bin/bash
set -eu
printf '%s\\n' "$*" >> "$CALLS"
case "$1 $2" in
  'issue view') printf '%s\\n' "$ISSUE_STATE";;
  'api --paginate') [[ "$READ_ERROR" == 0 ]] || exit 3; printf '%s\\n' "$COMMENTS";;
  'issue comment') ;;
  *) exit 4;;
esac
""")
            gh.chmod(0o755)
            calls = root / "calls"
            env = {**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}",
                   "CALLS": str(calls), "ISSUE_STATE": state, "COMMENTS": comments,
                   "READ_ERROR": str(int(read_error)), "GH_REPO": "owner/repo",
                   "RUN_ID": "123" if valid else "invalid", "RUN_ATTEMPT": "1",
                   "COMMIT_SHA": "a" * 40}
            result = subprocess.run(["bash", "-c", self.command], env=env,
                                    capture_output=True, text=True)
            return result.returncode, calls.read_text() if calls.exists() else ""

    def test_new_failure_posts_once(self):
        status, calls = self.exercise()
        self.assertEqual(status, 0)
        self.assertEqual(calls.count("issue comment 6"), 1)
        self.assertIn("Scoped fixture failure: 123 / attempt 1", calls)

    def test_existing_marker_does_not_repeat(self):
        status, calls = self.exercise(comments="prior comment\nScoped fixture failure: 123 / attempt 1\nother")
        self.assertEqual(status, 0)
        self.assertNotIn("issue comment", calls)

    def test_closed_issue_or_unreadable_comments_fail_closed(self):
        for options in ({"state": "CLOSED"}, {"read_error": True}):
            with self.subTest(options=options):
                status, calls = self.exercise(**options)
                self.assertNotEqual(status, 0)
                self.assertNotIn("issue comment", calls)

    def test_invalid_metadata_makes_no_calls(self):
        status, calls = self.exercise(valid=False)
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, "")
