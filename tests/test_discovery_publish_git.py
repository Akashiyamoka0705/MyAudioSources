"""Exercise the actual publish loop against disposable Git repositories."""
import os
import pathlib
import subprocess
import tempfile
import unittest

WORKFLOW = (pathlib.Path(__file__).resolve().parents[1] / ".github/workflows/discovery.yml").read_text()

class DiscoveryPublishGitTests(unittest.TestCase):
    def test_concurrent_push_and_conflict(self):
        for conflict in (False, True):
            with self.subTest(conflict=conflict), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                remote = root / "remote.git"
                a, b = root / "a", root / "b"
                env = dict(os.environ, GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                           GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")
                def git(cwd, *args):
                    return subprocess.check_output(["git", *args], cwd=cwd, env=env, stderr=subprocess.STDOUT, text=True).strip()
                git(root, "init", "--bare", "--initial-branch=main", str(remote))
                git(root, "clone", str(remote), str(a))
                (a / "catalog.txt").write_text("base\n")
                git(a, "add", ".")
                git(a, "commit", "-m", "base")
                git(a, "push", "origin", "main")
                git(root, "clone", str(remote), str(b))
                (a / "catalog.txt").write_text("local\n")
                git(a, "commit", "-am", "local")
                target = b / ("catalog.txt" if conflict else "other.txt")
                target.write_text("concurrent\n")
                git(b, "add", ".")
                git(b, "commit", "-m", "concurrent")
                # Inject a real concurrent push immediately before the first push.
                # For the conflict case, publish before the loop starts.
                if conflict:
                    git(b, "push", "origin", "main")
                start = WORKFLOW.index("            for attempt in 1 2; do")
                end = WORKFLOW.index("            done", start) + len("            done")
                script = WORKFLOW[start:end]
                validator = a / "scripts"
                validator.mkdir()
                (validator / "validate_catalog.py").write_text("pass\n")
                if not conflict:
                    script = script.replace("if git push origin HEAD:refs/heads/main; then",
                        'if [ "$attempt" -eq 1 ]; then git -C "$OTHER" push origin main; fi\n              if git push origin HEAD:refs/heads/main; then')
                result = subprocess.run(["bash", "-e", "-c", script], cwd=a,
                                        env=dict(env, OTHER=str(b)), capture_output=True, text=True)
                if conflict:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(git(root, "--git-dir", str(remote), "show", "main:catalog.txt"), "concurrent")
                    self.assertFalse((a / ".git/rebase-merge").exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(git(root, "--git-dir", str(remote), "show", "main:catalog.txt"), "local")
                    self.assertEqual(git(root, "--git-dir", str(remote), "show", "main:other.txt"), "concurrent")
                    self.assertIn("rejected", result.stderr)
