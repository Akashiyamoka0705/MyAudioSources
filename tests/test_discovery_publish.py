"""Offline regression tests for candidate metadata publishing."""
import pathlib
import subprocess
import tempfile
import unittest
import os

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/discovery.yml").read_text()

class DiscoveryPublishTests(unittest.TestCase):
    def test_branch_isolation(self):
        self.assertIn("branches: [main]", WORKFLOW)
        self.assertIn("if: github.ref == 'refs/heads/main'", WORKFLOW)
        self.assertIn("git checkout -B main origin/main", WORKFLOW)
        self.assertNotIn("git push --force", WORKFLOW)

    def exercise(self, failure):
        start = WORKFLOW.index("            for attempt in 1 2; do")
        end = WORKFLOW.index("            done", start) + len("            done")
        script = WORKFLOW[start:end]
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            log = root / "calls"
            git = root / "git"
            git.write_text("""#!/bin/sh
echo "$*" >> "$CALLS"
case "$1" in
  rebase) if [ "$FAILURE" = conflict ] && [ "$2" != --abort ]; then exit 1; fi ;;
  push) if [ "$FAILURE" = exhausted ]; then exit 1; fi
        if [ "$FAILURE" = retry ] && [ ! -f "$CALLS.once" ]; then touch "$CALLS.once"; exit 1; fi ;;
esac
exit 0
""")
            validator = root / "python"
            validator.write_text('#!/bin/sh\necho validate >> "$CALLS"\n[ "$FAILURE" != invalid ]\n')
            git.chmod(0o755)
            validator.chmod(0o755)
            env = dict(os.environ, PATH=str(root)+os.pathsep+os.environ["PATH"], CALLS=str(log), FAILURE=failure)
            result = subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True)
            return result.returncode, log.read_text().splitlines()

    def test_retry(self):
        code, calls = self.exercise("retry")
        self.assertEqual(code, 0)
        self.assertEqual(calls, ["fetch origin main", "rebase origin/main", "validate", "push origin HEAD:refs/heads/main"] * 2)

    def test_exhaustion(self):
        code, calls = self.exercise("exhausted")
        self.assertNotEqual(code, 0)
        self.assertEqual(calls.count("push origin HEAD:refs/heads/main"), 2)

    def test_conflict(self):
        code, calls = self.exercise("conflict")
        self.assertNotEqual(code, 0)
        self.assertEqual(calls, ["fetch origin main", "rebase origin/main", "rebase --abort"])

    def test_invalid_catalog(self):
        code, calls = self.exercise("invalid")
        self.assertNotEqual(code, 0)
        self.assertEqual(calls, ["fetch origin main", "rebase origin/main", "validate"])
