"""POSIX file fixtures only; different native identities tested in P5-N2.2.6.3."""
from datetime import timedelta
import configparser
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from scripts import agent_offline_handoff as handoff
from test_agent_relay import NOW, report, encode


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state"
        self.spool = Path(self.tmp.name) / "spool"
        self.state.mkdir()
        self.state.chmod(0o750)
        self.spool.mkdir()
        self.spool.chmod(0o2750)
        self.uid, self.gid = os.geteuid(), os.getegid()
        self.sfd = os.open(self.state, os.O_DIRECTORY)
        self.pfd = os.open(self.spool, os.O_DIRECTORY)
        self.addCleanup(os.close, self.sfd)
        self.addCleanup(os.close, self.pfd)
        self.source = self.state / handoff.STATUS
        self.target = self.spool / handoff.REPORT
        self.write(encode(report(token="secret", path="/private", catalog_sync={"secret": True})))

    def write(self, raw):
        self.source.write_bytes(raw)
        self.source.chmod(0o600)

    def export(self, now=NOW):
        handoff.export_health(self.sfd, self.pfd, agent_uid=self.uid, agent_gid=self.gid,
                              relay_gid=self.gid, now=now)

    def read(self, now=NOW):
        return handoff.read_handoff(self.pfd, agent_uid=self.uid, relay_gid=self.gid, now=now)

    def test_projection_and_mode(self):
        self.export()
        raw = self.read()
        self.assertEqual(set(json.loads(raw)), {"schema_version", "agent_version", "status", "storage", "timestamp_utc"})
        self.assertEqual(set(json.loads(raw)["storage"]), {"total_gib", "used_gib", "free_gib", "free_percent", "threshold_gib"})
        self.assertNotIn(b"secret", raw)
        self.assertNotIn(b"private", raw)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o640)
        self.assertEqual(self.target.stat().st_nlink, 1)
        self.assertEqual(json.loads(raw)["timestamp_utc"], NOW.isoformat())

    def test_source_preserved_and_replace_is_atomic(self):
        before = self.source.read_bytes()
        self.export()
        self.assertEqual(self.source.read_bytes(), before)
        with self.target.open("rb") as old:
            self.write(encode(report(NOW + timedelta(seconds=1), status="warning")))
            self.export()
            self.assertEqual(json.loads(old.read())["status"], "healthy")
        self.assertEqual(json.loads(self.read())["status"], "warning")
        self.assertEqual(list(self.spool.iterdir()), [self.target])

    def test_validation_failure_preserves_previous(self):
        self.export()
        before = self.read()
        for raw in (b"", b"{", b"x" * (handoff.MAX_BODY + 1),
                    b'{"schema_version":1,"schema_version":1}',
                    encode(report(agent_version="0.3.0")),
                    encode(report(NOW - timedelta(seconds=901))),
                    encode(report(NOW + timedelta(seconds=301)))):
            self.write(raw)
            with self.subTest(raw=raw[:20]), self.assertRaises(handoff.HandoffError):
                self.export()
            self.assertEqual(self.target.read_bytes(), before)

    def test_reader_stale_and_future_rejected(self):
        self.export()
        for now in (NOW + timedelta(seconds=901), NOW - timedelta(seconds=301)):
            with self.assertRaisesRegex(handoff.HandoffError, "stale_report"):
                self.read(now)

    def test_reader_rejects_private_extra_fields_and_noncanonical(self):
        self.export()
        before = self.read()
        for raw in (before + b" ", encode(report()), b"{}"):
            self.target.write_bytes(raw)
            with self.assertRaises(handoff.HandoffError):
                self.read()

    def test_source_mode_rejected(self):
        self.source.chmod(0o644)
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_file"):
            self.export()
        self.assertFalse(self.target.exists())

    def test_source_symlink_rejected(self):
        other = self.state / "other"
        self.source.rename(other)
        self.source.symlink_to(other)
        with self.assertRaises(OSError):
            self.export()
        self.assertFalse(self.target.exists())

    def test_source_hardlink_rejected(self):
        os.link(self.source, self.state / "other")
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_file"):
            self.export()

    def test_fifo_rejected_without_blocking(self):
        self.source.unlink()
        os.mkfifo(self.source, 0o600)
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_file"):
            self.export()

    def test_target_symlink_blocks_export_and_read(self):
        original = self.source.read_bytes()
        self.target.symlink_to(self.source)
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_file"):
            self.export()
        with self.assertRaises(OSError):
            self.read()
        self.assertEqual(self.source.read_bytes(), original)

    def test_target_hardlink_and_mode_rejected(self):
        self.export()
        self.target.chmod(0o644)
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_file"):
            self.read()
        self.target.chmod(0o640)
        os.link(self.target, self.spool / "other")
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_file"):
            self.read()
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_file"):
            self.export()

    def test_directory_modes_rejected(self):
        self.state.chmod(0o770)
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_directory"):
            self.export()
        self.state.chmod(0o750)
        self.spool.chmod(0o2770)
        for fn in (self.export, self.read):
            with self.assertRaisesRegex(handoff.HandoffError, "unsafe_directory"):
                fn()

    def test_wrong_owner_or_group_rejected(self):
        for uid, gid in ((self.uid + 1, self.gid), (self.uid, self.gid + 1)):
            with self.assertRaisesRegex(handoff.HandoffError, "unsafe_directory"):
                handoff.read_handoff(self.pfd, agent_uid=uid, relay_gid=gid, now=NOW)

    def test_failed_replace_cleans_temp_and_preserves_old(self):
        self.export()
        before = self.read()
        with patch.object(handoff.os, "replace", side_effect=OSError("private")):
            with self.assertRaises(OSError):
                self.export()
        self.assertEqual(self.read(), before)
        self.assertEqual(list(self.spool.iterdir()), [self.target])

    def test_fixed_directory_traversal_blocks_untrusted_ancestors(self):
        with self.assertRaisesRegex(handoff.HandoffError, "unsafe_directory"):
            with handoff._fixed_directory("/tmp", self.uid, self.gid, 0o750):
                self.fail("unexpected access")

    def test_fixed_directory_never_follows_symlink(self):
        link = self.state / "link"
        link.symlink_to(self.spool, target_is_directory=True)
        # Bypass only the ancestor ownership check for this unprivileged fixture.
        with patch.object(handoff, "_check_dir"), self.assertRaises(OSError):
            with handoff._fixed_directory(str(link), self.uid, self.gid, 0o2750):
                self.fail("followed symlink")

    def test_missing_source_or_handoff_fails_closed(self):
        with self.assertRaises(FileNotFoundError):
            self.read()
        self.source.unlink()
        with self.assertRaises(FileNotFoundError):
            self.export()


class IdentityTests(unittest.TestCase):
    def identity(self, role, uid, gid, groups, shared=False):
        agent = MagicMock(pw_uid=986, pw_gid=986)
        relay = MagicMock(pw_uid=985, pw_gid=986 if shared else 985)
        with patch.object(handoff.pwd, "getpwnam", side_effect=[agent, relay]), \
                patch.object(handoff.grp, "getgrnam", side_effect=[MagicMock(gr_gid=986), MagicMock(gr_gid=relay.pw_gid)]), \
                patch.object(handoff.os, "geteuid", return_value=uid), \
                patch.object(handoff.os, "getegid", return_value=gid), \
                patch.object(handoff.os, "getgroups", return_value=groups):
            return handoff._identities(role)

    def test_distinct_expected_accounts(self):
        self.identity("export", 986, 986, [986])
        self.identity("check", 985, 985, [985])

    def test_root_cross_account_extra_group_and_shared_group_rejected(self):
        for role, uid, gid, groups, shared in (
                ("export", 0, 0, [0], False),
                ("check", 986, 986, [986], False),
                ("export", 986, 986, [985, 986], False),
                ("export", 986, 986, [986], True)):
            with self.assertRaises(handoff.HandoffError):
                self.identity(role, uid, gid, groups, shared)

    def test_fixed_paths_and_no_cli_override(self):
        self.assertEqual(handoff.STATE, "/srv/myaudiosources/state")
        self.assertEqual(handoff.SPOOL, "/run/myaudiosources-handoff/spool")
        with patch.object(handoff, "_identities") as lookup:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                handoff.main(["export", "--root", "/tmp"])
            lookup.assert_not_called()

    def test_unit_contract(self):
        doc = (Path(__file__).resolve().parents[1] / "docs/P5-OFFLINE-HEALTH-HANDOFF.md").read_text()
        units = [part.split("```", 1)[0] for part in doc.split("```ini\n")[1:]]
        self.assertEqual(len(units), 2)
        for unit, role, user in zip(units, ("export", "check"), (handoff.AGENT, handoff.RELAY)):
            cfg = configparser.ConfigParser(interpolation=None)
            cfg.read_string(unit)
            s = cfg["Service"]
            self.assertEqual(s["User"], user)
            self.assertEqual(s["Group"], user)
            self.assertEqual(s["Type"], "oneshot")
            self.assertEqual(s["PrivateNetwork"], "yes")
            self.assertEqual(s["RestrictAddressFamilies"], "AF_UNIX")
            self.assertEqual(s["ProtectSystem"], "strict")
            self.assertEqual(s["NoNewPrivileges"], "yes")
            self.assertEqual(s["CapabilityBoundingSet"], "")
            self.assertEqual(s["ExecStart"], "/usr/bin/python3 -B -E -s -m scripts.agent_offline_handoff " + role)
            self.assertNotIn("Install", cfg)
            self.assertNotIn("LoadCredential", s)
            self.assertEqual(s["Restart"], "no")
            if role == "export":
                self.assertEqual(s["ReadWritePaths"], handoff.SPOOL)
            else:
                self.assertNotIn("ReadWritePaths", s)
                self.assertEqual(s["InaccessiblePaths"], "/srv/myaudiosources")
