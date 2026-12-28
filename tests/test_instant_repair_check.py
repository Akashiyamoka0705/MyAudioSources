import contextlib
import io
import unittest
from unittest.mock import patch
from scripts import instant_repair_check as repair


class RepairCheckTests(unittest.TestCase):
    def test_all_is_deduplicated_and_covers_every_domain(self):
        names = repair.selected("all")
        self.assertEqual(len(names), len(set(names)))
        for domain in repair.DOMAINS:
            self.assertTrue(set(repair.selected(domain)).issubset(names))

    def test_list_does_not_run_tests(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), patch.object(repair.unittest, "TestLoader") as loader:
            self.assertEqual(repair.main(["quota", "--list"]), 0)
        loader.assert_not_called()
        self.assertEqual(output.getvalue().splitlines(), list(repair.selected("quota")))

    def test_missing_module_fails_closed(self):
        with patch.object(repair, "selected", return_value=("not_a_test_module.py",)), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(repair.main(["quota"]), 2)

    def test_empty_module_fails_closed(self):
        with patch.object(repair.unittest.TestLoader, "discover", return_value=unittest.TestSuite()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(repair.main(["quota"]), 2)

    def test_failure_returns_nonzero(self):
        class Failure(unittest.TestCase):
            def runTest(self):
                self.fail("synthetic failure")
        with patch.object(repair.unittest.TestLoader, "discover", side_effect=lambda *a, **k: unittest.TestSuite([Failure()])), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(repair.main(["quota"]), 1)
