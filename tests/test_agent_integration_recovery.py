"""Cross-component offline failure containment; no external I/O."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
import json
import unittest

from addon_server.agent_identity import AgentIdentityError, AgentIdentityStore
from addon_server.agent_relay import APPROVED_VERSION, relay_once
from addon_server.catalog_replica_read import CatalogReplicaReader
from scripts.catalog_replica_parity import fixture, TOKEN

NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
WINDOWS = "fixture-windows-" + "w" * 32
LINUX = "fixture-linux-" + "l" * 32


def report(when, version):
    return json.dumps({"schema_version": 1, "agent_version": version,
                       "timestamp_utc": when.isoformat(), "status": "healthy",
                       "storage": {"total_gib": 98, "used_gib": 5, "free_gib": 93,
                                   "free_percent": 94.9, "threshold_gib": 15}}).encode()


class IntegrationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.identity = AgentIdentityStore(windows_token=WINDOWS, linux_token=LINUX)
        self.reader = CatalogReplicaReader(catalog_token=TOKEN, windows_token=WINDOWS, linux_token=LINUX)
        self.identity.accept("windows", "Bearer " + WINDOWS, report(NOW, "0.3.0"), now=NOW)
        self.identity.accept("linux", "Bearer " + LINUX, report(NOW, APPROVED_VERSION), now=NOW)
        self.latest = Mock(return_value=fixture())

    def test_all_three_credentials_are_independent(self):
        later = NOW + timedelta(seconds=1)
        for wrong in (WINDOWS, LINUX):
            self.assertEqual(self.reader.read("Bearer " + wrong, latest=self.latest)[0], 401)
        self.latest.assert_not_called()
        for scope in ("windows", "linux"):
            with self.assertRaisesRegex(AgentIdentityError, "^unauthorized$"):
                self.identity.accept(scope, "Bearer " + TOKEN, report(later, APPROVED_VERSION), now=later)
        self.assertEqual(self.reader.read("Bearer " + TOKEN, latest=self.latest)[0], 200)

    def test_catalog_outage_preserves_both_health_slots(self):
        before = [self.identity.status(scope, now=NOW) for scope in ("windows", "linux")]
        self.latest.side_effect = OSError("private")
        self.assertEqual(self.reader.read("Bearer " + TOKEN, latest=self.latest), (503, {"Cache-Control": "no-store"}, b""))
        self.assertEqual([self.identity.status(scope, now=NOW) for scope in ("windows", "linux")], before)

    def test_reporting_failures_preserve_status_and_catalog_access(self):
        later = NOW + timedelta(seconds=60)
        before = [self.identity.status(scope, now=later) for scope in ("windows", "linux")]
        for code, expected in ((401, "authentication_failed"), (429, "rate_limited"),
                               (503, "endpoint_unavailable"), (302, "redirect_rejected")):
            transport = Mock(return_value=(code, b"private"))
            self.assertEqual(relay_once(report(later, APPROVED_VERSION), LINUX, now=later,
                                        transport=transport, enabled=True), expected)
            transport.assert_called_once()
        self.assertEqual([self.identity.status(scope, now=later) for scope in ("windows", "linux")], before)
        self.assertEqual(self.reader.read("Bearer " + TOKEN, latest=self.latest)[0], 200)

    def test_recovery_does_not_refresh_windows_or_replay_linux(self):
        later = NOW + timedelta(seconds=901)

        def deliver(**args):
            try:
                value = self.identity.accept("linux", args["headers"]["Authorization"], args["body"], now=later)
            except AgentIdentityError:
                return 409, b""
            return 200, json.dumps(value).encode()

        self.assertEqual(relay_once(report(NOW, APPROVED_VERSION), LINUX, now=later,
                                    transport=Mock(side_effect=AssertionError), enabled=True), "stale_report")
        self.assertEqual(relay_once(report(later, APPROVED_VERSION), LINUX, now=later,
                                    transport=deliver, enabled=True), "delivered")
        self.assertEqual(self.identity.status("windows", now=later)["state"], "stale")
        self.assertEqual(self.identity.status("linux", now=later)["state"], "healthy")
        self.assertEqual(relay_once(report(later, APPROVED_VERSION), LINUX, now=later,
                                    transport=deliver, enabled=True), "report_conflict")

    def test_known_recovered_snapshot_does_not_become_latest(self):
        data, meta = fixture()
        self.latest.return_value = (data, dict(meta, recovered_previous=True))
        self.assertEqual(self.reader.read("Bearer " + TOKEN, latest=self.latest)[0], 503)
        self.latest.return_value = fixture(3)
        self.assertEqual(self.reader.read("Bearer " + TOKEN, latest=self.latest)[0], 200)
