import contextlib
import io
from fnmatch import fnmatchcase
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import instant_repair_check as repair


class RepairCheckTests(unittest.TestCase):
    def test_all_is_deduplicated_and_covers_every_domain(self):
        names = repair.selected("all")
        self.assertEqual(len(names), len(set(names)))
        for domain in repair.DOMAINS:
            self.assertTrue(set(repair.selected(domain)).issubset(names))

    def test_discovery_includes_catalog_recovery_and_deployment_gate(self):
        self.assertIn("test_catalog_discovery_recovery.py", repair.selected("discovery"))
        self.assertIn("test_discovery_deployment_smoke.py", repair.selected("discovery"))

    def test_phase_one_search_and_storage_modules_are_selected(self):
        self.assertTrue({
            "test_intent_gateway_integration.py",
            "test_discovery_search_expansion.py",
            "test_query_intent.py",
            "test_search_transport.py",
            "test_catalog_discovery_recovery.py",
        }.issubset(repair.selected("discovery")))
        self.assertTrue({
            "test_catalog_snapshot_store.py",
            "test_catalog_periodic_recovery.py",
            "test_catalog_refresh_health.py",
        }.issubset(repair.selected("storage")))

    def test_agent_identity_is_in_storage_domain(self):
        self.assertIn("test_agent_identity.py", repair.selected("storage"))
        self.assertIn("test_agent_relay.py", repair.selected("storage"))
        self.assertIn("test_catalog_replica_read.py", repair.selected("storage"))
        self.assertIn("test_agent_integration_recovery.py", repair.selected("storage"))
        self.assertIn("test_agent_offline_handoff.py", repair.selected("storage"))
        self.assertIn("test_agent_http_contract.py", repair.selected("storage"))
        self.assertIn("test_local_agent_heartbeat.py", repair.selected("storage"))

    def test_p1_n6_qualification_modules_selected(self):
        self.assertTrue({
            "test_recording_qualification.py",
            "test_compressed_recording_media.py",
            "test_media_probe.py",
            "test_media_range_probe.py",
            "test_media_transport.py",
            "test_recording_dedup.py",
        }.issubset(repair.selected("discovery")))

    def test_p2_unified_and_provider_modules_selected(self):
        self.assertTrue({"test_unified_gateway.py", "test_ordered_provider_fallback.py",
                         "test_provider_cooldown.py"}.issubset(repair.selected("provider")))

    def test_watchdog_covers_report_archive_retrieval_and_runner(self):
        self.assertTrue({
            "test_watchdog_report.py",
            "test_watchdog_archive.py",
            "test_watchdog_restore.py",
            "test_watchdog_drive_probe.py",
            "test_instant_repair_check.py",
        }.issubset(repair.selected("watchdog")))

    def test_repair_changes_trigger_both_offline_workflows(self):
        root = Path(__file__).resolve().parents[1]
        # Each workflow uses simple positive directory globs or literal paths.
        # The same paths must activate PR and post-merge runs.
        required = {
            "scripts/instant_repair_check.py",
            "addon_server/provider_lifecycle.py",
            "audio_engine/media_probe.py",
            "protocol/contract.json",
            "catalog/provider.json",
            "schemas/report.json",
            "render.yaml",
            ".github/workflows/instant-repair-check.yml",
            ".github/workflows/immediate-failure-recovery.yml",
            ".github/workflows/watchdog-report-archive.yml",
            ".github/workflows/watchdog-report-retrieve.yml",
            *(f"tests/{name}" for name in repair.selected("all")),
        }
        for filename in ("instant-repair-check.yml", "ci.yml"):
            workflow = (root / ".github/workflows" / filename).read_text()
            patterns = {}
            for event in ("pull_request", "push"):
                block = workflow.split(f"  {event}:\n", 1)[1]
                block = re.split(r"^  \S", block, maxsplit=1, flags=re.M)[0]
                patterns[event] = re.findall(r'^      - "([^"]+)"$', block, flags=re.M)
                with self.subTest(workflow=filename, event=event):
                    self.assertTrue(patterns[event])
                    self.assertFalse(any(p.startswith("!") for p in patterns[event]))
                    missing = [path for path in sorted(required)
                               if not any(fnmatchcase(path, p) for p in patterns[event])]
                    self.assertEqual(missing, [])
            self.assertEqual(patterns["pull_request"], patterns["push"])
            self.assertNotIn("  schedule:", workflow)
            self.assertNotIn("secrets.", workflow)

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

    def test_watchdog_repair_handoff_references_editable_main_runbook(self):
        root = Path(__file__).resolve().parents[1]
        escalation = (root / ".github/workflows/immediate-failure-recovery.yml").read_text()
        self.assertIn("      - Instant repair checks\n", escalation)
        self.assertIn("/blob/main/docs/INSTANT-REPAIR-RUNBOOK.md", escalation)
        self.assertIn("runbook revision, domain, offline regression results", escalation)
        self.assertIn("run_attempt == 1", escalation)
        self.assertIn("run_attempt >= 2", escalation)
        self.assertTrue((root / "docs/INSTANT-REPAIR-RUNBOOK.md").is_file())
        self.assertIn("docs/INSTANT-REPAIR-RUNBOOK.md", (root / "AGENTS.md").read_text())

    def test_manual_workflow_choices_match_domain_map(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/instant-repair-check.yml").read_text()
        choices = next(line for line in workflow.splitlines() if "options: [" in line)
        values = choices.split("[", 1)[1].split("]", 1)[0].split(",")
        self.assertEqual([value.strip() for value in values], ["all", *repair.DOMAINS])
