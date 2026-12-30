"""Offline safety checks for scoped and generic failure escalation."""
import json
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


class GenericEscalationTests(unittest.TestCase):
    TITLE = "[OpenAI intervention needed] Catalog validation failed after automatic retry"
    MARKER = "Persistent failure: 123 / attempt 2"

    def exercise(self, *, issues=None, body="", comments=None, state="open",
                 fail="", attempt="2", author="github-actions[bot]"):
        workflow = WORKFLOW.read_text().split("\n  scoped-fixture-escalation:", 1)[0]
        command = "\n".join(
            line[10:] for line in workflow.rsplit("        run: |\n", 1)[1].splitlines()
        )
        command = command.replace("$" + "{{ github.event.workflow_run.run_attempt }}", attempt)
        if issues is None:
            issues = [{"number": 92, "title": self.TITLE}]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gh = root / "gh"
            gh.write_text("""#!/bin/bash
set -eu
printf '%s\\n' "$*" >> "$CALLS"
case "$1 $2" in
  'api --paginate')
    case "$3" in
      */comments*) [[ "$FAIL" != comments ]] || exit 3; printf '%s\\n' "$COMMENTS";;
      *) [[ "$FAIL" != list ]] || exit 3; printf '%s\\n' "$ISSUES";;
    esac;;
  'api repos/owner/repo/issues/92')
    [[ "$FAIL" != issue ]] || exit 3; printf '%s\\n' "$ISSUE";;
  'issue list') [[ "$FAIL" != list ]] || exit 3; printf '%s\n' "$ISSUES" | jq -r '.[0].number // empty';;
  'issue comment'|'issue create') ;;
  *) exit 4;;
esac
""")
            gh.chmod(0o755)
            calls = root / "calls"
            env = {**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}",
                   "CALLS": str(calls), "FAIL": fail, "GH_REPO": "owner/repo",
                   "ISSUES": json.dumps(issues),
                   "ISSUE": json.dumps({"state": state, "title": self.TITLE,
                                        "body": body, "user": {"login": author}}),
                   "COMMENTS": json.dumps(comments or []),
                   "RUN_ID": "123", "RUN_ATTEMPT": attempt, "COMMIT_SHA": "a" * 40,
                   "RUN_URL": "https://github.com/owner/repo/actions/runs/123",
                   "WORKFLOW_NAME": "Catalog validation", "BRANCH_NAME": "main",
                   "ACTOR": "owner"}
            result = subprocess.run(["bash", "-c", command], env=env,
                                    capture_output=True, text=True)
            return result.returncode, calls.read_text() if calls.exists() else ""

    def test_new_failure_creates_marked_issue(self):
        status, calls = self.exercise(issues=[])
        self.assertEqual(status, 0)
        self.assertEqual(calls.count("issue create"), 1)
        self.assertIn(self.MARKER, calls)

    def test_distinct_failure_comments_on_exact_open_issue(self):
        status, calls = self.exercise(comments=[
            {"body": "Persistent failure: 123 / attempt 3", "user": {"login": "github-actions[bot]"}}
        ])
        self.assertEqual(status, 0)
        self.assertEqual(calls.count("issue comment 92"), 1)
        self.assertIn(self.MARKER, calls)

    def test_bot_body_or_comment_replay_does_not_write(self):
        for options in ({"body": self.MARKER}, {"comments": [
                {"body": self.MARKER, "user": {"login": "github-actions[bot]"}}]}):
            with self.subTest(options=options):
                status, calls = self.exercise(**options)
                self.assertEqual(status, 0)
                self.assertNotIn("issue comment", calls)
                self.assertNotIn("issue create", calls)

    def test_nonbot_or_substring_marker_does_not_hide_failure(self):
        status, calls = self.exercise(body=self.MARKER, author="someone", comments=[
            {"body": self.MARKER, "user": {"login": "someone"}},
            {"body": self.MARKER + "0", "user": {"login": "github-actions[bot]"}}
        ])
        self.assertEqual(status, 0)
        self.assertIn("issue comment 92", calls)

    def test_nonexact_title_and_pull_request_not_reused(self):
        status, calls = self.exercise(issues=[
            {"number": 91, "title": self.TITLE + " extra"},
            {"number": 93, "title": self.TITLE, "pull_request": {}}
        ])
        self.assertEqual(status, 0)
        self.assertIn("issue create", calls)
        self.assertNotIn("issue comment", calls)

    def test_ambiguous_or_unreadable_or_closed_fails_closed(self):
        for options in ({"issues": [{"number": 91, "title": self.TITLE}, {"number": 92, "title": self.TITLE}]},
                        {"fail": "list"}, {"fail": "issue"}, {"fail": "comments"},
                        {"state": "closed"}, {"attempt": "1"}):
            with self.subTest(options=options):
                status, calls = self.exercise(**options)
                self.assertNotEqual(status, 0)
                self.assertNotIn("issue comment", calls)
                self.assertNotIn("issue create", calls)
