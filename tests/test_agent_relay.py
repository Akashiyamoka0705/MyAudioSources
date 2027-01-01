"""No network: fixed-clock fixtures, trusted injected mock transport only."""
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import Mock

from addon_server.agent_identity import AgentIdentityError, AgentIdentityStore, MAX_BODY
from addon_server.agent_relay import (
    APPROVED_VERSION, LINUX_HEARTBEAT_URL, MAX_RECEIPT_BYTES, relay_once,
)

NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
TOKEN = "fixture-linux-" + "x" * 32
WINDOWS = "fixture-windows-" + "y" * 32


def report(when=NOW, **extra):
    return {
        "schema_version": 1, "agent_version": APPROVED_VERSION,
        "timestamp_utc": when.isoformat(), "status": "healthy",
        "storage": {"total_gib": 98, "used_gib": 5, "free_gib": 93, "free_percent": 94.9,
                    "threshold_gib": 15, "private_path": "/private"},
        "required_directories": {"agent": True}, "warnings": ["private warning"],
        "network_enabled": False, "remote_command_execution": False, **extra,
    }


def encode(value):
    return json.dumps(value).encode()


def receipt(when=NOW):
    return encode({"accepted": True, "received_at": when.isoformat()})


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.transport = Mock(return_value=(200, receipt()))

    def run_relay(self, raw=None, token=TOKEN, enabled=True):
        return relay_once(encode(report()) if raw is None else raw, token, now=NOW,
                          transport=self.transport, enabled=enabled)

    def test_default_disabled_before_read_or_transport(self):
        self.assertEqual(relay_once(None, None, now=None, transport=self.transport), "disabled")
        self.assertEqual(self.run_relay(enabled=1), "disabled")
        self.transport.assert_not_called()

    def test_invalid_credentials(self):
        for token in (None, "", "short", "a" * 32 + "\n", "a" * 513):
            self.assertEqual(self.run_relay(token=token), "credential_unavailable")
        self.transport.assert_not_called()

    def test_fixed_destination_and_sanitized_projection(self):
        raw = encode(report(url="https://invalid.test/", agent_id="windows",
                            token="private", path="/unrelated", catalog_sync={"secret": "private"}))
        self.assertEqual(self.run_relay(raw), "delivered")
        self.transport.assert_called_once()
        args = self.transport.call_args.kwargs
        self.assertEqual(args["method"], "POST")
        self.assertEqual(args["url"], LINUX_HEARTBEAT_URL)
        self.assertNotEqual(args["url"].split("/")[-2:], ["agent", "heartbeat"])
        self.assertEqual(args["headers"], {"Authorization": "Bearer " + TOKEN,
                                           "Content-Type": "application/json", "Accept": "application/json"})
        self.assertIs(args["follow_redirects"], False)
        self.assertEqual(args["timeout"], 10)
        self.assertEqual(args["max_response_bytes"], MAX_RECEIPT_BYTES)
        projected = json.loads(args["body"])
        self.assertEqual(set(projected), {"schema_version", "agent_version", "timestamp_utc", "status", "storage"})
        self.assertEqual(set(projected["storage"]), {"total_gib", "used_gib", "free_gib", "free_percent", "threshold_gib"})
        self.assertNotIn(b"private", args["body"])
        self.assertNotIn(TOKEN.encode(), args["body"])

    def test_invalid_and_oversize_reports_prevent_transport(self):
        for raw in (b"", b"x" * (MAX_BODY + 1), b"{", b'{"schema_version":1,"schema_version":1}',
                    encode(report(schema_version=True)), encode(report(status=[]))):
            self.assertEqual(self.run_relay(raw), "invalid_report")
        self.transport.assert_not_called()

    def test_stale_or_future_report_does_not_refresh_source_timestamp(self):
        for seconds in (-901, 301):
            self.assertEqual(self.run_relay(encode(report(NOW + timedelta(seconds=seconds)))), "stale_report")
        self.transport.assert_not_called()
        old = NOW - timedelta(seconds=100)
        self.assertEqual(self.run_relay(encode(report(old))), "delivered")
        self.assertEqual(json.loads(self.transport.call_args.kwargs["body"])["timestamp_utc"], old.isoformat())

    def test_unapproved_version(self):
        self.assertEqual(self.run_relay(encode(report(agent_version="0.3.0"))), "unapproved_version")
        self.transport.assert_not_called()

    def test_failure_classification_never_retries(self):
        for code, reason in ((401,"authentication_failed"), (403,"authentication_failed"),
                             (404,"endpoint_unavailable"), (409,"report_conflict"), (429,"rate_limited"),
                             (301,"redirect_rejected"), (307,"redirect_rejected"), (503,"endpoint_unavailable"),
                             (408,"endpoint_unavailable"), (400,"response_rejected"), (204,"response_rejected"),
                             (True,"response_rejected")):
            with self.subTest(code=code):
                self.transport.reset_mock()
                self.transport.return_value = (code, b"private")
                self.assertEqual(self.run_relay(), reason)
                self.transport.assert_called_once()

    def test_transport_exception_is_sanitized(self):
        self.transport.side_effect = TimeoutError("private token or path")
        self.assertEqual(self.run_relay(), "transport_failed")
        self.transport.assert_called_once()

    def test_bad_receipts(self):
        for raw in (b"", b"x" * (MAX_RECEIPT_BYTES + 1), b"{", b"[]",
                    b'{"accepted":true,"accepted":true,"received_at":"2027-01-01T12:00:00Z"}',
                    encode({"accepted": 1, "received_at": NOW.isoformat()}),
                    encode({"accepted": True, "received_at": "2027-01-01T12:00:00"}),
                    receipt(NOW - timedelta(seconds=901)), receipt(NOW + timedelta(seconds=301)),
                    encode({"accepted": True, "received_at": NOW.isoformat(), "command": "ignored"})):
            self.transport.return_value = (200, raw)
            self.assertEqual(self.run_relay(), "receipt_rejected")

    def test_end_to_end_mock_identity_and_windows_independence(self):
        store = AgentIdentityStore(windows_token=WINDOWS, linux_token=TOKEN)
        store.accept("windows", "Bearer " + WINDOWS, encode(report(agent_version="0.3.0")), now=NOW)
        before = store.status("windows", now=NOW)

        def adapter(**args):
            self.assertEqual(args["url"], LINUX_HEARTBEAT_URL)
            try:
                result = store.accept("linux", args["headers"]["Authorization"], args["body"], now=NOW)
            except AgentIdentityError as exc:
                return (401 if str(exc) == "unauthorized" else 409), b""
            return 200, encode(result)

        self.transport.side_effect = adapter
        self.assertEqual(self.run_relay(token=WINDOWS), "authentication_failed")
        self.assertEqual(store.status("linux", now=NOW)["state"], "not_seen")
        self.assertEqual(self.run_relay(), "delivered")
        self.assertEqual(store.status("windows", now=NOW), before)
        self.assertEqual(store.status("linux", now=NOW)["agent_version"], APPROVED_VERSION)
        # Identity store rejects duplicate; conflict is not a delivery.
        self.assertEqual(self.run_relay(), "report_conflict")
        self.assertEqual(store.status("windows", now=NOW), before)
