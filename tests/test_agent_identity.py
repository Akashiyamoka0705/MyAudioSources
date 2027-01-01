"""Synthetic, clock-controlled P5-N2.2.2 tests; no network or actual credentials."""
import copy
from datetime import datetime, timedelta, timezone
import json
import unittest

from addon_server.agent_identity import AgentIdentityError, AgentIdentityStore, MAX_BODY


NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
WINDOWS = "fixture-windows"
LINUX = "fixture-linux-" + "x" * 32


def report(when=NOW, version="0.1.0", **extra):
    return {
        "schema_version": 1, "agent_version": version, "timestamp_utc": when.isoformat(),
        "status": "healthy",
        "storage": {"total_gib": 150, "used_gib": 0.1, "free_gib": 149.9,
                    "free_percent": 99.9, "threshold_gib": 15},
        "required_directories": {"agent": True}, "warnings": [], **extra,
    }


def body(payload):
    return json.dumps(payload).encode()


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.store = AgentIdentityStore(windows_token=WINDOWS, linux_token=LINUX)

    def accept(self, scope="windows", token=WINDOWS, payload=None, now=NOW):
        return self.store.accept(scope, "Bearer " + token, body(report() if payload is None else payload), now=now)

    def test_unknown_scope(self):
        with self.assertRaisesRegex(AgentIdentityError, "^unknown_scope$"):
            self.accept("other")

    def test_missing_credentials_are_disabled_independently(self):
        self.store = AgentIdentityStore(windows_token=WINDOWS)
        with self.assertRaisesRegex(AgentIdentityError, "^reporting_disabled$"):
            self.accept("linux", LINUX)
        self.assertTrue(self.accept()["accepted"])
        self.store = AgentIdentityStore()
        with self.assertRaisesRegex(AgentIdentityError, "^reporting_disabled$"):
            self.accept()

    def test_shared_credential_fails_closed(self):
        with self.assertRaisesRegex(AgentIdentityError, "^shared_credential$"):
            AgentIdentityStore(windows_token=LINUX, linux_token=LINUX)

    def test_invalid_config(self):
        for token in ("", "short", "a" * 513, "a" * 32 + " "):
            with self.subTest(token_length=len(token)), self.assertRaisesRegex(AgentIdentityError, "^invalid_credential$"):
                AgentIdentityStore(linux_token=token)

    def test_missing_wrong_malformed_and_cross_tokens(self):
        for scope, authorization in (
            ("windows", ""), ("windows", "Bearer " + LINUX),
            ("linux", "Bearer " + WINDOWS), ("linux", "Bearer wrong"),
            ("linux", "Bearer \u00e9"), ("linux", "Basic " + LINUX),
        ):
            with self.subTest(scope=scope), self.assertRaisesRegex(AgentIdentityError, "^unauthorized$"):
                self.store.accept(scope, authorization, body(report()), now=NOW)
        for scope in ("linux", "windows"):
            self.assertEqual(self.store.status(scope, now=NOW)["state"], "not_seen")

    def test_independent_status_and_ignored_payload_identity(self):
        self.accept()
        before = self.store.status("windows", now=NOW)
        self.accept("linux", LINUX, report(version="0.4.0-linux-dev15", agent_id="windows", path="/private"))
        self.assertEqual(self.store.status("windows", now=NOW), before)
        self.assertEqual(self.store.status("linux", now=NOW)["agent_version"], "0.4.0-linux-dev15")

    def test_legacy_response_shape_and_projection(self):
        self.assertEqual(self.store.status("windows", now=NOW), {"state": "not_seen", "last_seen": None})
        self.assertEqual(self.accept(payload=report(warnings=["private"], path="/private")),
                         {"accepted": True, "received_at": NOW.isoformat()})
        self.assertEqual(self.store.status("windows", now=NOW), {
            "state": "healthy", "last_seen": NOW.isoformat(), "age_seconds": 0,
            "agent_version": "0.1.0", "storage": {"free_gib": 149.9, "free_percent": 99.9},
        })
        returned = self.store.status("windows", now=NOW)
        returned["storage"]["free_gib"] = 0
        self.assertEqual(self.store.status("windows", now=NOW)["storage"]["free_gib"], 149.9)

    def test_invalid_report_preserves_existing(self):
        self.accept()
        before = self.store.status("windows", now=NOW)
        variants = [
            report(schema_version=True), report(schema_version=2), report(status=[]),
            report(timestamp_utc="bad"), report(timestamp_utc="2027-01-01T12:00:00"),
            report(agent_version="bad version"), report(required_directories={"agent": 1}),
            report(warnings=[1]), report(storage=None),
        ]
        for value in (True, -1, float("inf"), float("nan"), 1_000_001):
            payload = copy.deepcopy(report())
            payload["storage"]["free_gib"] = value
            variants.append(payload)
        for payload in variants:
            with self.assertRaisesRegex(AgentIdentityError, "^invalid_report$"):
                self.accept(payload=payload)
        self.assertEqual(self.store.status("windows", now=NOW), before)

    def test_body_bounds_duplicate_and_invalid_json(self):
        for value, reason in (
            (b"", "invalid_body_size"), (b"x" * (MAX_BODY + 1), "invalid_body_size"),
            (b"{", "invalid_report"), (b"\xff", "invalid_report"),
            (b'{"schema_version":1,"schema_version":1}', "invalid_report"),
            (b'{"ignored":NaN}', "invalid_report"),
        ):
            with self.assertRaisesRegex(AgentIdentityError, "^" + reason + "$"):
                self.store.accept("windows", "Bearer " + WINDOWS, value, now=NOW)

    def test_freshness_and_replay_protection(self):
        for seconds in (-901, 301):
            with self.assertRaisesRegex(AgentIdentityError, "^report_time_out_of_bounds$"):
                self.accept(payload=report(NOW + timedelta(seconds=seconds)))
        self.accept()
        for seconds in (-1, 0):
            with self.assertRaisesRegex(AgentIdentityError, "^replayed_or_out_of_order$"):
                self.accept(payload=report(NOW + timedelta(seconds=seconds)))
        self.accept(payload=report(NOW + timedelta(seconds=1)), now=NOW + timedelta(seconds=1))
        self.assertEqual(self.store.status("windows", now=NOW + timedelta(seconds=1))["state"], "healthy")

    def test_stale_independent_of_other_agent(self):
        self.accept()
        later = NOW + timedelta(seconds=901)
        self.accept("linux", LINUX, report(later), now=later)
        self.assertEqual(self.store.status("windows", now=later)["state"], "stale")
        self.assertEqual(self.store.status("linux", now=later)["state"], "healthy")

    def test_source_age_and_clock_regression(self):
        self.accept(payload=report(NOW - timedelta(seconds=899)))
        self.assertEqual(self.store.status("windows", now=NOW + timedelta(seconds=2))["state"], "stale")
        self.assertEqual(self.store.status("windows", now=NOW - timedelta(seconds=1))["state"], "stale")

    def test_new_instance_has_no_persisted_reports(self):
        self.accept()
        self.store = AgentIdentityStore(windows_token=WINDOWS, linux_token=LINUX)
        self.assertEqual(self.store.status("windows", now=NOW)["state"], "not_seen")
