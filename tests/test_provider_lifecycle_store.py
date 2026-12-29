import sqlite3
import tempfile
import unittest
from pathlib import Path

from addon_server.provider_lifecycle import ProviderState as S
from addon_server.provider_lifecycle_store import initialize, read, apply_event, StateUnavailable, schedule_recovery, reserve_recovery


class LifecycleStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state.sqlite"

    def test_missing_never_created(self):
        with self.assertRaises(StateUnavailable):
            read(self.path)
        with self.assertRaises(StateUnavailable):
            apply_event(self.path, "muzo.primary", 0, "qualified_success")
        self.assertFalse(self.path.exists())

    def test_initialization_and_reopen(self):
        initialize(self.path)
        self.assertEqual(read(self.path)["han.primary"].state, S.DISABLED)
        self.assertEqual(read(self.path)["muzo.primary"].state, S.SUSPENDED)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        r = reserve_recovery(self.path, "muzo.primary", 0, 100)
        self.assertEqual(r.state, S.RECOVERING)
        self.assertEqual(read(self.path)["muzo.primary"], r)
        with self.assertRaises(FileExistsError):
            initialize(self.path)

    def test_stale_writer_rejected(self):
        initialize(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        reserve_recovery(self.path, "muzo.primary", 0, 100)
        with self.assertRaises(StateUnavailable):
            apply_event(self.path, "muzo.primary", 0, "qualified_success")
        self.assertEqual(read(self.path)["muzo.primary"].state, S.RECOVERING)

    def test_invalid_record_fails_closed(self):
        initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM lifecycle WHERE provider='muzo.primary'")
        with self.assertRaises(StateUnavailable):
            read(self.path)
        with self.assertRaises(StateUnavailable):
            apply_event(self.path, "serein.primary", 0, "authorized_recovery_due")


    def test_probe_history_survives_reopen_and_suspends(self):
        from addon_server.provider_lifecycle import Incident, ProbeEvidence
        from addon_server.provider_lifecycle_store import record_probe
        initialize(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        r = reserve_recovery(self.path, "muzo.primary", 0, 100)
        r = apply_event(self.path, "muzo.primary", r.revision, "qualified_success")
        for cycle in range(1, 4):
            r = record_probe(self.path, "muzo.primary", r.revision,
                             ProbeEvidence(cycle, Incident.TRACK_UNAVAILABLE, 2), generation=0)
            self.assertEqual(read(self.path)["muzo.primary"], r)
            self.assertEqual(r.state, S.SUSPENDED if cycle == 3 else S.DEGRADED)
        with self.assertRaises(StateUnavailable):
            record_probe(self.path, "muzo.primary", r.revision,
                         ProbeEvidence(3, Incident.TRACK_UNAVAILABLE, 2), generation=0)

    def test_probe_history_bounded_and_instance_scoped(self):
        from addon_server.provider_lifecycle import Incident, ProbeEvidence
        from addon_server.provider_lifecycle_store import record_probe
        initialize(self.path)
        for cycle in range(1, 6):
            record_probe(self.path, "muzo.primary", cycle-1, ProbeEvidence(cycle, Incident.UPSTREAM_FAILURE), generation=0)
        record_probe(self.path, "serein.primary", 0, ProbeEvidence(1, Incident.HEALTHY), generation=0)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT cycle FROM evidence WHERE provider='muzo.primary' ORDER BY cycle").fetchall(), [(3,), (4,), (5,)])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM evidence WHERE provider='serein.primary'").fetchone(), (1,))


    def test_configuration_change_isolates_evidence(self):
        from addon_server.provider_lifecycle import Incident, ProbeEvidence
        from addon_server.provider_lifecycle_store import record_probe, configuration_changed
        initialize(self.path)
        r = record_probe(self.path, "muzo.primary", 0, ProbeEvidence(1, Incident.UPSTREAM_FAILURE), generation=0)
        r = configuration_changed(self.path, "muzo.primary", r.revision)
        self.assertEqual((r.state, r.generation, r.reason), (S.SUSPENDED, 1, "configuration_changed"))
        with self.assertRaises(StateUnavailable):
            record_probe(self.path, "muzo.primary", r.revision, ProbeEvidence(2, Incident.HEALTHY), generation=0)
        r = record_probe(self.path, "muzo.primary", r.revision, ProbeEvidence(1, Incident.HEALTHY), generation=1)
        self.assertEqual(r.state, S.SUSPENDED)
        self.assertEqual(read(self.path)["muzo.primary"], r)
        self.assertEqual(configuration_changed(self.path, "han.primary", 0).state, S.DISABLED)


    def test_recovery_reservation_is_persistent_and_single_use(self):
        initialize(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        with self.assertRaises(StateUnavailable):
            schedule_recovery(self.path, "muzo.primary", 0, 99)
        with self.assertRaises(StateUnavailable):
            reserve_recovery(self.path, "muzo.primary", 0, 99)
        with self.assertRaises(StateUnavailable):
            apply_event(self.path, "muzo.primary", 0, "authorized_recovery_due")
        r = reserve_recovery(self.path, "muzo.primary", 0, 100)
        self.assertEqual(read(self.path)["muzo.primary"], r)
        with self.assertRaises(StateUnavailable):
            reserve_recovery(self.path, "muzo.primary", r.revision, 101)
        r = apply_event(self.path, "muzo.primary", r.revision, "recovery_failed")
        schedule_recovery(self.path, "muzo.primary", r.revision, 200)
        with self.assertRaises(StateUnavailable):
            reserve_recovery(self.path, "muzo.primary", r.revision, 199)


    def test_interrupted_recovery_requires_new_schedule(self):
        from addon_server.provider_lifecycle_store import recover_interrupted
        initialize(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        r = reserve_recovery(self.path, "muzo.primary", 0, 100)
        r = recover_interrupted(self.path, "muzo.primary", r.revision)
        self.assertEqual(r.state, S.SUSPENDED)
        with self.assertRaises(StateUnavailable):
            reserve_recovery(self.path, "muzo.primary", r.revision, 200)
        with self.assertRaises(StateUnavailable):
            recover_interrupted(self.path, "muzo.primary", r.revision)

    def test_missing_reservation_and_corrupt_evidence_fail_closed(self):
        initialize(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        reserve_recovery(self.path, "muzo.primary", 0, 100)
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM recovery")
        with self.assertRaises(StateUnavailable):
            read(self.path)

    def test_invalid_evidence_rejected_on_read(self):
        initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO evidence VALUES ('muzo.primary',1,'unknown',-1)")
        with self.assertRaises(StateUnavailable):
            read(self.path)


    def test_checkpoint_rejects_rollback_and_same_revision_conflict(self):
        from dataclasses import replace
        from addon_server.provider_lifecycle_store import verify_checkpoint
        initialize(self.path)
        old = read(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        reserve_recovery(self.path, "muzo.primary", 0, 100)
        current = read(self.path)
        verify_checkpoint(current, old)
        with self.assertRaises(StateUnavailable):
            verify_checkpoint(old, current)
        altered = dict(current)
        altered["muzo.primary"] = replace(current["muzo.primary"], state=S.AVAILABLE)
        with self.assertRaises(StateUnavailable):
            verify_checkpoint(altered, current)

    def test_clock_discontinuities_fail_closed(self):
        from addon_server.provider_lifecycle_store import validate_clock
        validate_clock(100, 10, 110, 20, same_boot=True)
        for utc, mono, boot in ((99,20,True),(200,20,True),(110,9,True),(110,20,False)):
            with self.assertRaises(StateUnavailable):
                validate_clock(100,10,utc,mono,same_boot=boot)


    def test_routing_acceptance_requires_exact_checkpoint(self):
        from addon_server.provider_lifecycle_store import accepted_routing
        initialize(self.path)
        old = read(self.path)
        schedule_recovery(self.path, "serein.primary", 0, 100)
        r = reserve_recovery(self.path, "serein.primary", 0, 100)
        apply_event(self.path, "serein.primary", r.revision, "qualified_success")
        current = read(self.path)
        self.assertEqual(accepted_routing(self.path, current), ("serein.primary",))
        self.assertEqual(accepted_routing(self.path, old), ())
        self.assertEqual(accepted_routing(self.path, {}), ())
        self.path.unlink()
        self.assertEqual(accepted_routing(self.path, current), ())

    def test_routing_excludes_recovering_and_disabled(self):
        from addon_server.provider_lifecycle_store import accepted_routing
        initialize(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        reserve_recovery(self.path, "muzo.primary", 0, 100)
        self.assertEqual(accepted_routing(self.path, read(self.path)), ())


    def test_authenticated_checkpoint_rejects_tampering_and_stale_time(self):
        from dataclasses import replace
        from addon_server.provider_lifecycle_store import checkpoint_mac, authenticated_routing
        initialize(self.path)
        schedule_recovery(self.path, "serein.primary", 0, 100)
        r = reserve_recovery(self.path, "serein.primary", 0, 100)
        apply_event(self.path, "serein.primary", r.revision, "qualified_success")
        records = read(self.path)
        key = b"x" * 32  # synthetic test key only
        sig = checkpoint_mac(records, 100, key)
        self.assertEqual(authenticated_routing(self.path, records, 100, sig, key, now=120), ("serein.primary",))
        for now in (99, 161):
            self.assertEqual(authenticated_routing(self.path, records, 100, sig, key, now=now), ())
        self.assertEqual(authenticated_routing(self.path, records, 100, sig, b"y"*32, now=120), ())
        changed = dict(records)
        changed["muzo.primary"] = replace(records["muzo.primary"], state=S.AVAILABLE)
        self.assertEqual(authenticated_routing(self.path, changed, 100, sig, key, now=120), ())
        self.assertEqual(authenticated_routing(self.path, records, 101, sig, key, now=120), ())



class GuardedLifecycleTests(unittest.TestCase):
    def setUp(self):
        from addon_server import provider_lifecycle_store as store
        self.store = store
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state.sqlite"
        self.receipt = Path(self.temp.name) / "authority.sqlite"
        self.key = b"synthetic-offline-key-only" * 2
        initialize(self.path)
        schedule_recovery(self.path, "muzo.primary", 0, 100)
        self.packet = store.capture_checkpoint(self.path, 1, 100, self.key)
        store.initialize_checkpoint_authority(self.receipt, self.packet, self.key)
        self.anchor = store.ClockSample(100, 10, "boot-a")
        self.sample = store.ClockSample(110, 20, "boot-a")

    def reserve(self, packet=None, latest=None, sample=None, key=None):
        return self.store.guarded_reserve_recovery(
            self.path, "muzo.primary", 0, packet or self.packet,
            latest or self.store.latest_checkpoint(self.receipt, self.key),
            key or self.key, self.anchor, sample or self.sample)

    def test_guarded_reservation_is_single_use(self):
        result = self.reserve()
        self.assertEqual(result.state, S.RECOVERING)
        with self.assertRaises(StateUnavailable):
            self.reserve()
        self.assertEqual(read(self.path)["muzo.primary"], result)

    def test_untrusted_clock_blocks_without_mutation(self):
        for sample in (self.store.ClockSample(99, 20, "boot-a"),
                       self.store.ClockSample(110, 20, "boot-b"),
                       self.store.ClockSample(150, 20, "boot-a")):
            with self.assertRaisesRegex(StateUnavailable, "clock_untrusted"):
                self.reserve(sample=sample)
        self.assertEqual(read(self.path)["muzo.primary"].state, S.SUSPENDED)

    def test_full_snapshot_detects_changed_schedule_and_evidence(self):
        schedule_recovery(self.path, "muzo.primary", 0, 120)
        with self.assertRaisesRegex(StateUnavailable, "checkpoint_conflict"):
            self.reserve()
        current = self.store.capture_checkpoint(self.path, 2, 110, self.key)
        self.store.publish_checkpoint(self.receipt, current, self.packet, self.key)
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO evidence VALUES ('muzo.primary',1,'healthy',0)")
        with self.assertRaisesRegex(StateUnavailable, "checkpoint_conflict"):
            self.reserve(packet=current)

    def test_signature_mismatch_and_stale_age_block(self):
        from dataclasses import replace
        for packet, key, sample in (
            (replace(self.packet, signature="0"*64), self.key, self.sample),
            (self.packet, b"wrong-key"*4, self.sample),
            (self.packet, self.key, self.store.ClockSample(161, 71, "boot-a")),
        ):
            with self.assertRaises(StateUnavailable):
                self.reserve(packet=packet, key=key, sample=sample)
        self.assertEqual(read(self.path)["muzo.primary"].state, S.SUSPENDED)

    def test_receipt_cas_and_replay(self):
        current = self.store.capture_checkpoint(self.path, 2, 110, self.key)
        self.store.publish_checkpoint(self.receipt, current, self.packet, self.key)
        self.assertEqual(self.store.latest_checkpoint(self.receipt, self.key), current)
        with self.assertRaisesRegex(StateUnavailable, "authority_conflict"):
            self.store.publish_checkpoint(self.receipt, current, self.packet, self.key)
        with self.assertRaisesRegex(StateUnavailable, "checkpoint_stale"):
            self.reserve()
        self.assertEqual(self.reserve(packet=current).state, S.RECOVERING)

    def test_missing_authority_never_recreated(self):
        self.receipt.unlink()
        with self.assertRaises(StateUnavailable):
            self.store.latest_checkpoint(self.receipt, self.key)
        with self.assertRaises(StateUnavailable):
            self.store.publish_checkpoint(self.receipt, self.packet, self.packet, self.key)
        self.assertFalse(self.receipt.exists())

    def test_empty_authority_fails_closed(self):
        with sqlite3.connect(self.receipt) as db:
            db.execute("DELETE FROM receipt")
        with self.assertRaises(StateUnavailable):
            self.store.latest_checkpoint(self.receipt, self.key)
        with self.assertRaises(StateUnavailable):
            self.store.publish_checkpoint(self.receipt, self.packet, self.packet, self.key)

    def test_wire_roundtrip_and_bad_input(self):
        payload = self.store.encode_checkpoint(self.packet)
        self.assertEqual(self.store.decode_checkpoint(payload, self.key), self.packet)
        for bad in (b"["*513, b"{}", b"[]", b"not-json", payload.replace(b"100,", b"101,", 1)):
            with self.assertRaises(StateUnavailable):
                self.store.decode_checkpoint(bad, self.key)

    def test_route_only_exact_latest_qualified_state(self):
        r = self.reserve()
        apply_event(self.path, "muzo.primary", r.revision, "qualified_success")
        current = self.store.capture_checkpoint(self.path, 2, 110, self.key)
        self.store.publish_checkpoint(self.receipt, current, self.packet, self.key)
        route = self.store.guarded_routing
        self.assertEqual(route(self.path, current, current, self.key, self.anchor, self.sample), ("muzo.primary",))
        self.assertEqual(route(self.path, self.packet, current, self.key, self.anchor, self.sample), ())
        self.assertEqual(route(self.path, current, current, self.key, self.anchor,
                               self.store.ClockSample(110, 20, "boot-b")), ())
        self.path.unlink()
        self.assertEqual(route(self.path, current, current, self.key, self.anchor, self.sample), ())

    def test_no_recovery_before_due_or_han_disabled(self):
        schedule_recovery(self.path, "muzo.primary", 0, 120)
        current = self.store.capture_checkpoint(self.path, 2, 110, self.key)
        self.store.publish_checkpoint(self.receipt, current, self.packet, self.key)
        with self.assertRaisesRegex(StateUnavailable, "recovery_not_eligible"):
            self.reserve(packet=current)
        with self.assertRaisesRegex(StateUnavailable, "recovery_not_eligible"):
            self.store.guarded_reserve_recovery(self.path, "han.primary", 0,
                current, current, self.key, self.anchor, self.sample)

    def test_concurrent_reservation_has_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor

        def attempt():
            try:
                return self.reserve().state
            except StateUnavailable:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: attempt(), range(2)))
        self.assertEqual(results.count(S.RECOVERING), 1)
        self.assertEqual(results.count(None), 1)

    def test_authority_rejects_bad_signature_and_sequence_gap(self):
        from dataclasses import replace
        gap = self.store.capture_checkpoint(self.path, 3, 110, self.key)
        with self.assertRaises(StateUnavailable):
            self.store.publish_checkpoint(self.receipt, gap, self.packet, self.key)
        with self.assertRaises(StateUnavailable):
            self.store.publish_checkpoint(self.receipt,
                replace(self.packet, signature="0"*64), self.packet, self.key)
        self.assertEqual(self.store.latest_checkpoint(self.receipt, self.key), self.packet)



class AuthorityStoragePreflightTests(unittest.TestCase):
    def setUp(self):
        import sys
        import os
        if sys.platform != "linux" or os.geteuid() == 0:
            self.skipTest("requires non-root Linux")
        from addon_server.provider_lifecycle_store import authority_storage_preflight
        self.preflight = authority_storage_preflight
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def test_empty_directory_candidate_only_does_not_create_database(self):
        result = self.preflight(self.root, "state")
        self.assertEqual(result["status"], "candidate_path_passed")
        self.assertFalse(result["database_present"])
        for flag in ("database_opened", "files_written", "durability_verified",
                     "independence_verified", "production_ready"):
            self.assertFalse(result[flag])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_existing_database_not_opened_or_changed(self):
        path = self.root / "authority.sqlite"
        path.write_bytes(b"not a sqlite database")
        path.chmod(0o600)
        before = path.stat()
        result = self.preflight(self.root, "receipt")
        self.assertTrue(result["database_present"])
        self.assertFalse(result["database_opened"])
        self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(path.read_bytes(), b"not a sqlite database")

    def test_missing_root_and_symlink_rejected(self):
        with self.assertRaisesRegex(StateUnavailable, "authority_path_invalid"):
            self.preflight(self.root / "missing", "state")
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(StateUnavailable, "authority_path_invalid"):
            self.preflight(alias, "state")

    def test_open_directory_and_unsafe_file_rejected(self):
        self.root.chmod(0o755)
        with self.assertRaisesRegex(StateUnavailable, "authority_path_invalid"):
            self.preflight(self.root, "state")
        self.root.chmod(0o700)
        path = self.root / "state.sqlite"
        path.touch()
        path.chmod(0o644)
        with self.assertRaisesRegex(StateUnavailable, "authority_file_unsafe"):
            self.preflight(self.root, "state")

    def test_symlink_and_hardlink_files_rejected(self):
        import os
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / "elsewhere"
            target.touch(mode=0o600)
            path = self.root / "state.sqlite"
            path.symlink_to(target)
            with self.assertRaisesRegex(StateUnavailable, "authority_file_unsafe"):
                self.preflight(self.root, "state")
            path.unlink()
            os.link(target, path)
            with self.assertRaisesRegex(StateUnavailable, "authority_file_unsafe"):
                self.preflight(self.root, "state")

    def test_mixed_roles_and_orphan_sidecar_rejected(self):
        sidecar = self.root / "state.sqlite-wal"
        sidecar.touch(mode=0o600)
        with self.assertRaisesRegex(StateUnavailable, "authority_orphan_sidecar"):
            self.preflight(self.root, "state")
        with self.assertRaisesRegex(StateUnavailable, "authority_directory_not_dedicated"):
            self.preflight(self.root, "receipt")

    def test_cli_sanitizes_blocked_output(self):
        import contextlib
        import io
        import json
        from addon_server.provider_lifecycle_store import _preflight_main
        output = io.StringIO()
        path = self.root / "private-missing"
        with contextlib.redirect_stdout(output):
            code = _preflight_main(["--role", "state", "--root", str(path)])
        self.assertEqual(code, 2)
        result = json.loads(output.getvalue())
        self.assertEqual(result["reason"], "authority_path_invalid")
        self.assertFalse(result["production_ready"])
        self.assertNotIn(str(path), output.getvalue())

    def test_role_and_root_identity_blocked(self):
        from unittest.mock import patch
        with self.assertRaisesRegex(StateUnavailable, "authority_role_invalid"):
            self.preflight(self.root, "unknown")
        with patch("os.geteuid", return_value=0):
            with self.assertRaisesRegex(StateUnavailable, "authority_identity_invalid"):
                self.preflight(self.root, "state")

    def test_readonly_mount_blocks(self):
        import os
        from unittest.mock import patch
        from types import SimpleNamespace
        with patch("os.statvfs", return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
            with self.assertRaisesRegex(StateUnavailable, "authority_storage_readonly"):
                self.preflight(self.root, "state")


class AuthorityKeyClockTests(unittest.TestCase):
    setUp = AuthorityStoragePreflightTests.setUp
    def test_key_exact_private_file(self):
        from addon_server.provider_lifecycle_store import load_authority_key
        key = self.root / "checkpoint.key"
        key.write_bytes(b"x"*32)
        key.chmod(0o600)
        self.assertEqual(load_authority_key(key), b"x"*32)
        for mode in (0o644, 0o700):
            key.chmod(mode)
            with self.assertRaisesRegex(StateUnavailable, "authority_key_invalid"):
                load_authority_key(key)
        key.chmod(0o600)
        key.write_bytes(b"x"*33)
        with self.assertRaises(StateUnavailable):
            load_authority_key(key)

    def test_key_links_and_missing_rejected(self):
        import os
        from addon_server.provider_lifecycle_store import load_authority_key
        key = self.root / "checkpoint.key"
        target = self.root / "other"
        target.write_bytes(b"x"*32)
        target.chmod(0o600)
        with self.assertRaises(StateUnavailable):
            load_authority_key(key)
        key.symlink_to(target)
        with self.assertRaises(StateUnavailable):
            load_authority_key(key)
        key.unlink()
        os.link(target, key)
        with self.assertRaises(StateUnavailable):
            load_authority_key(key)

    def test_clock_sample_and_discontinuity(self):
        from unittest.mock import patch
        from addon_server.provider_lifecycle_store import sample_local_clock, _checked_time
        with patch("time.monotonic_ns", side_effect=[10**9, 10**9]):
            with patch("time.time_ns", return_value=100*10**9):
                anchor = sample_local_clock()
        self.assertEqual(_checked_time(anchor, anchor), 100)
        with patch("time.monotonic_ns", side_effect=[10**9, 3*10**9]):
            with self.assertRaisesRegex(StateUnavailable, "clock_untrusted"):
                sample_local_clock()


class ReceiptChallengeTests(unittest.TestCase):
    def test_fresh_challenge_and_replay(self):
        from addon_server import provider_lifecycle_store as store
        with tempfile.TemporaryDirectory() as root:
            state, receipt = Path(root)/"state.sqlite", Path(root)/"authority.sqlite"
            key = b"x"*32
            initialize(state)
            packet = store.capture_checkpoint(state, 1, 100, key)
            store.initialize_checkpoint_authority(receipt, packet, key)
            challenge = b"a"*32
            payload, signature = store.receipt_response(receipt, challenge, key)
            verify = store.verify_receipt_response
            self.assertEqual(verify(challenge, payload, signature, key, now=120), packet)
            for nonce, data, mac, secret, now in (
                (b"b"*32, payload, signature, key, 120),
                (challenge, payload+b" ", signature, key, 120),
                (challenge, payload, "0"*64, key, 120),
                (challenge, payload, signature, b"y"*32, 120),
                (challenge, payload, signature, key, 161),
                (challenge, payload, signature, key, 99),
            ):
                with self.assertRaises(StateUnavailable):
                    verify(nonce, data, mac, secret, now=now)
            receipt.unlink()
            with self.assertRaises(StateUnavailable):
                store.receipt_response(receipt, challenge, key)
            self.assertFalse(receipt.exists())


class SingleUseReceiptTests(unittest.TestCase):
    def test_single_use_and_expiry(self):
        from unittest.mock import patch
        from addon_server import provider_lifecycle_store as store
        with tempfile.TemporaryDirectory() as root:
            state, receipt = Path(root)/"state.sqlite", Path(root)/"authority.sqlite"
            key = b"x"*32
            initialize(state)
            packet = store.capture_checkpoint(state, 1, 100, key)
            store.initialize_checkpoint_authority(receipt, packet, key)
            sample = store.ClockSample(100, 10, "boot-a")
            with patch("time.monotonic_ns", return_value=10**9):
                challenge = store.ReceiptChallenge()
                payload, mac = store.receipt_response(receipt, challenge.challenge, key)
                self.assertEqual(challenge.accept(payload, mac, key, anchor=sample, sample=sample), packet)
                with self.assertRaisesRegex(StateUnavailable, "authority_challenge_used"):
                    challenge.accept(payload, mac, key, anchor=sample, sample=sample)
                failed = store.ReceiptChallenge()
                with self.assertRaises(StateUnavailable):
                    failed.accept(payload, mac, key, anchor=sample, sample=sample)
                with self.assertRaisesRegex(StateUnavailable, "authority_challenge_used"):
                    failed.accept(payload, mac, key, anchor=sample, sample=sample)
                expired = store.ReceiptChallenge()
                data, sig = store.receipt_response(receipt, expired.challenge, key)
            with patch("time.monotonic_ns", return_value=7*10**9):
                with self.assertRaisesRegex(StateUnavailable, "authority_challenge_expired"):
                    expired.accept(data, sig, key, anchor=sample, sample=sample)


class AuthorityOutageAcceptanceTests(unittest.TestCase):
    def test_state_rollback_and_interrupted_recovery(self):
        from addon_server import provider_lifecycle_store as store
        import shutil
        with tempfile.TemporaryDirectory() as root:
            state, receipt, backup = (Path(root)/name for name in
                                      ("state.sqlite", "authority.sqlite", "backup.sqlite"))
            key = b"x"*32
            initialize(state)
            schedule_recovery(state, "muzo.primary", 0, 100)
            shutil.copyfile(state, backup)
            first = store.capture_checkpoint(state, 1, 100, key)
            store.initialize_checkpoint_authority(receipt, first, key)
            clock = store.ClockSample(100, 10, "boot-a")
            reserved = store.guarded_reserve_recovery(state, "muzo.primary", 0,
                first, first, key, clock, clock)
            second = store.capture_checkpoint(state, 2, 100, key)
            store.publish_checkpoint(receipt, second, first, key)
            self.assertEqual(store.guarded_routing(state, second, second, key, clock, clock), ())
            # Disposable fixture: simulate restoring only the state database.
            shutil.copyfile(backup, state)
            latest = store.latest_checkpoint(receipt, key)
            with self.assertRaisesRegex(StateUnavailable, "checkpoint_conflict"):
                store.guarded_reserve_recovery(state, "muzo.primary", 0,
                    latest, latest, key, clock, clock)
            with self.assertRaisesRegex(StateUnavailable, "checkpoint_stale"):
                store.guarded_reserve_recovery(state, "muzo.primary", 0,
                    first, latest, key, clock, clock)

    def test_restart_and_authority_loss_block_dispatch(self):
        from addon_server import provider_lifecycle_store as store
        with tempfile.TemporaryDirectory() as root:
            state, receipt = Path(root)/"state.sqlite", Path(root)/"authority.sqlite"
            key = b"x"*32
            initialize(state)
            schedule_recovery(state, "muzo.primary", 0, 100)
            packet = store.capture_checkpoint(state, 1, 100, key)
            store.initialize_checkpoint_authority(receipt, packet, key)
            anchor = store.ClockSample(100, 10, "boot-a")
            reboot = store.ClockSample(101, 1, "boot-b")
            with self.assertRaisesRegex(StateUnavailable, "clock_untrusted"):
                store.guarded_reserve_recovery(state, "muzo.primary", 0,
                    packet, packet, key, anchor, reboot)
            receipt.unlink()
            with self.assertRaises(StateUnavailable):
                store.receipt_response(receipt, b"a"*32, key)
            self.assertEqual(store.guarded_routing(state, packet, None, key, anchor, anchor), ())
            self.assertEqual(read(state)["muzo.primary"].state, S.SUSPENDED)
            self.assertFalse(receipt.exists())


class GuardedCompletionTests(unittest.TestCase):
    def test_current_reservation_and_checkpoint_required(self):
        from dataclasses import replace
        from addon_server import provider_lifecycle_store as store
        from addon_server.provider_lifecycle import QualificationEvidence as E, Incident
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)/"state.sqlite"
            key = b"x"*32
            initialize(state)
            provider = "muzo.primary"
            schedule_recovery(state, provider, 0, 100)
            clock = store.ClockSample(100, 10, "boot-a")
            first = store.capture_checkpoint(state, 1, 100, key)
            reserved = store.guarded_reserve_recovery(state, provider, 0, first, first, key, clock, clock)
            second = store.capture_checkpoint(state, 2, 100, key)
            evidence = E(provider, reserved.generation, reserved.revision, True, True, True, True, True, True, True)
            def complete(value, packet=second):
                return store.guarded_complete_recovery(state, provider, reserved.revision,
                    value, Incident.HEALTHY, packet, second, key, clock, clock)
            for invalid in (replace(evidence, cycle=0), replace(evidence, generation=1),
                            replace(evidence, range_supported=False)):
                with self.assertRaisesRegex(StateUnavailable, "qualification_incomplete"):
                    complete(invalid)
            with self.assertRaises(StateUnavailable):
                complete(evidence, first)
            self.assertEqual(complete(evidence).state, S.AVAILABLE)
            self.assertEqual(store.guarded_routing(state, second, second, key, clock, clock), ())
            with self.assertRaises(StateUnavailable):
                complete(evidence)
            third = store.capture_checkpoint(state, 3, 100, key)
            self.assertIn(provider, store.guarded_routing(state, third, third, key, clock, clock))


class PersistentBackoffTests(unittest.TestCase):
    def test_failed_reservation_persists_delay_and_count(self):
        from addon_server import provider_lifecycle_store as store
        from addon_server.provider_lifecycle import Incident
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)/"state.sqlite"
            key = b"x"*32
            initialize(state)
            provider = "muzo.primary"
            schedule_recovery(state, provider, 0, 100)
            revision, now, sequence = 0, 100, 1
            for expected_delay in (7200, 14400):
                clock = store.ClockSample(now, now, "boot-a")
                packet = store.capture_checkpoint(state, sequence, now, key)
                reserved = store.guarded_reserve_recovery(state, provider, revision,
                    packet, packet, key, clock, clock)
                sequence += 1
                packet = store.capture_checkpoint(state, sequence, now, key)
                failed, plan = store.guarded_fail_recovery(state, provider, reserved.revision,
                    Incident.UPSTREAM_FAILURE, packet, packet, key, clock, clock, authorized=True)
                self.assertEqual(failed.state, S.SUSPENDED)
                self.assertEqual(plan.not_before, now+expected_delay)
                with self.assertRaises(StateUnavailable):
                    store.guarded_fail_recovery(state, provider, reserved.revision,
                        Incident.UPSTREAM_FAILURE, packet, packet, key, clock, clock, authorized=True)
                sequence += 1
                packet = store.capture_checkpoint(state, sequence, now, key)
                with self.assertRaises(StateUnavailable):
                    store.guarded_reserve_recovery(state, provider, failed.revision,
                        packet, packet, key, clock, clock)
                revision, now = failed.revision, plan.not_before


class RecoveryHoldTests(unittest.TestCase):
    def test_interrupted_reservation_blocks_legacy_schedule(self):
        from addon_server import provider_lifecycle_store as store
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)/"state.sqlite"
            initialize(state)
            provider = "muzo.primary"
            schedule_recovery(state, provider, 0, 100)
            reserved = store.reserve_recovery(state, provider, 0, 100)
            stopped = store.recover_interrupted(state, provider, reserved.revision)
            self.assertEqual(stopped.state, S.SUSPENDED)
            with self.assertRaisesRegex(StateUnavailable, "guarded_schedule_required"):
                schedule_recovery(state, provider, stopped.revision, 100)
            with self.assertRaises(StateUnavailable):
                store.reserve_recovery(state, provider, stopped.revision, 100)


class GuardedHoldReleaseTests(unittest.TestCase):
    def test_reviewed_hold_retains_backoff(self):
        from addon_server import provider_lifecycle_store as store
        from addon_server.provider_lifecycle import Incident
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)/"state.sqlite"
            initialize(state)
            provider = "muzo.primary"
            schedule_recovery(state, provider, 0, 100)
            reserved = store.reserve_recovery(state, provider, 0, 100)
            stopped = store.recover_interrupted(state, provider, reserved.revision)
            key = b"x"*32
            clock = store.ClockSample(100, 10, "boot-a")
            packet = store.capture_checkpoint(state, 1, 100, key)
            def release(incident, reviewed=True):
                return store.guarded_release_hold(state, provider, stopped.revision,
                    incident, packet, packet, key, clock, clock,
                    authorized=True, review_verified=reviewed)
            with self.assertRaises(StateUnavailable):
                release(Incident.ACCESS_DENIED)
            with self.assertRaises(StateUnavailable):
                release(Incident.UPSTREAM_FAILURE, False)
            self.assertEqual(release(Incident.UPSTREAM_FAILURE).not_before, 7300)
            with self.assertRaises(StateUnavailable):
                release(Incident.UPSTREAM_FAILURE)
            self.assertEqual(read(state)[provider].state, S.SUSPENDED)


class IntegratedRecoveryAcceptanceTests(unittest.TestCase):
    def test_failure_hold_review_and_qualified_return(self):
        from addon_server import provider_lifecycle_store as store
        from addon_server.provider_lifecycle import Incident, QualificationEvidence
        with tempfile.TemporaryDirectory() as root:
            state, receipt = Path(root)/"state.sqlite", Path(root)/"authority.sqlite"
            key = b"x"*32
            provider = "muzo.primary"
            initialize(state)
            schedule_recovery(state, provider, 0, 100)
            packet = store.capture_checkpoint(state, 1, 100, key)
            store.initialize_checkpoint_authority(receipt, packet, key)
            def publish(now):
                previous = store.latest_checkpoint(receipt, key)
                new = store.capture_checkpoint(state, previous.sequence+1, now, key)
                store.publish_checkpoint(receipt, new, previous, key)
                return store.latest_checkpoint(receipt, key)
            clock = store.ClockSample(100, 100, "boot-a")
            reserved = store.guarded_reserve_recovery(state, provider, 0,
                packet, packet, key, clock, clock)
            packet = publish(100)
            failed, plan = store.guarded_fail_recovery(state, provider, reserved.revision,
                Incident.ACCESS_DENIED, packet, packet, key, clock, clock, authorized=True)
            self.assertIsNone(plan.not_before)
            packet = publish(100)
            self.assertNotIn(provider, store.guarded_routing(state, packet, packet, key, clock, clock))
            with self.assertRaises(StateUnavailable):
                store.guarded_release_hold(state, provider, failed.revision,
                    Incident.ACCESS_DENIED, packet, packet, key, clock, clock,
                    authorized=True, review_verified=True)
            plan = store.guarded_release_hold(state, provider, failed.revision,
                Incident.UPSTREAM_FAILURE, packet, packet, key, clock, clock,
                authorized=True, review_verified=True)
            packet = publish(100)
            with self.assertRaises(StateUnavailable):
                store.guarded_reserve_recovery(state, provider, failed.revision,
                    packet, packet, key, clock, clock)
            now = plan.not_before
            sample = store.ClockSample(now, now, "boot-a")
            packet = publish(now)
            reserved = store.guarded_reserve_recovery(state, provider, failed.revision,
                packet, packet, key, clock, sample)
            packet = publish(now)
            evidence = QualificationEvidence(provider, reserved.generation, reserved.revision,
                True, True, True, True, True, True, True)
            store.guarded_complete_recovery(state, provider, reserved.revision,
                evidence, Incident.HEALTHY, packet, packet, key, clock, sample)
            self.assertNotIn(provider, store.guarded_routing(state, packet, packet, key, clock, sample))
            packet = publish(now)
            self.assertEqual(store.guarded_routing(state, packet, packet, key, clock, sample), (provider,))
