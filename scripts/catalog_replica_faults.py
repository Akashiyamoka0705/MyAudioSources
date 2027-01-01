"""Extended fault fixtures used only by the verified dev15 parity runner.

All roots and clients are created by the pinned-archive runner; no CLI or
actual connection, real credentials, actual catalog or user paths.
"""
from datetime import datetime, timedelta, timezone
from email.message import Message
import importlib
from threading import Event
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError, URLError

from scripts.catalog_replica_parity import TOKEN, SNAPSHOT_URL, fixture, require


def _opener(reader, revision, *, corrupt_digest=False):
    data, meta = fixture(revision)
    code, headers, body = reader.read("Bearer " + TOKEN, latest=lambda: (data, meta))
    opener = MagicMock()
    response = opener.open.return_value.__enter__.return_value
    response.status = code
    response.headers = Message()
    for key, value in headers.items():
        response.headers[key] = "0" * 64 if corrupt_digest and key == "X-Catalog-SHA256" else value
    response.read.return_value = body
    return opener


def _http_error(code, delay=None):
    headers = Message()
    if delay is not None:
        headers["Retry-After"] = str(delay)
    return HTTPError(SNAPSHOT_URL, code, "fixture", headers, None)


def exercise_faults(root, schema, pipeline, durable, reader):
    """Run only inside verified archive's private fixture directory."""
    # Separate POSIX disposable root for failure injection, not production data.
    replica = root / "fault-replica"
    replica.mkdir(mode=0o700)

    def pull(revision, **kwargs):
        return pipeline.replicate_durable_once(replica, TOKEN, opener=_opener(reader, revision), **kwargs)

    def read():
        return durable.read_consistent(replica, parser=schema.parse_snapshot)

    def protected_bytes():
        return tuple((replica / name).read_bytes() for name in
                     ("snapshot.json", "checkpoint.json", "initialized.json"))

    def blocked_read():
        try:
            read()
        except ValueError:
            return
        raise ValueError("inconsistent_read_accepted")

    require(pull(2, initialize=True) == "published", "fault_fixture_bootstrap")
    baseline = protected_bytes()

    # Three transient transport attempts, deterministic backoff, no mutation.
    opener, sleep = MagicMock(), Mock()
    opener.open.side_effect = URLError("fixture")
    require(pipeline.replicate_durable_with_retry(replica, TOKEN, opener=opener, sleep=sleep)
            == "unavailable", "outage_classification")
    require(opener.open.call_count == 3 and [c.args for c in sleep.call_args_list] == [(1,), (2,)],
            "outage_retry_bound")
    require(protected_bytes() == baseline, "outage_modified_state")

    # A cancellation before an attempt never makes a request.
    opener.reset_mock()
    stop = Event()
    stop.set()
    require(pipeline.replicate_durable_with_retry(replica, TOKEN, opener=opener, stop=stop)
            == "cancelled" and not opener.open.called, "cancel_failed")

    # Permanent errors and explicit cooldowns stop after one attempt.
    for code, delay, outcome in ((401, None, "authentication_failed"), (403, None, "authentication_failed"),
                                 (404, None, "rejected"), (302, None, "rejected"),
                                 (429, 1200, "rate_limited"), (503, 1800, "unavailable")):
        opener, sleep = MagicMock(), Mock()
        error = _http_error(code, delay)
        opener.open.side_effect = error
        try:
            result = pipeline.replicate_durable_with_retry(replica, TOKEN, opener=opener, sleep=sleep)
            if delay is None:
                require(result == outcome, "permanent_failure_classification")
            else:
                require(result.outcome == outcome and result.retry_after_seconds == delay,
                        "retry_after_classification")
            require(opener.open.call_count == 1 and not sleep.called, "unexpected_retry")
            require(protected_bytes() == baseline, "rejected_fetch_modified_state")
        finally:
            error.close()

    opener, sleep = _opener(reader, 3, corrupt_digest=True), Mock()
    require(pipeline.replicate_durable_with_retry(replica, TOKEN, opener=opener, sleep=sleep)
            == "rejected", "wrong_digest_accepted")
    require(opener.open.call_count == 1 and not sleep.called and protected_bytes() == baseline,
            "invalid_digest_retried_or_mutated")

    # Checkpoint-first publication: injected failure after advancing checkpoint.
    replace = durable._replace

    def interrupt(path, payload):
        if path.name == "snapshot.json":
            raise OSError("fixture interrupted snapshot")
        replace(path, payload)

    opener, sleep = _opener(reader, 3), Mock()
    with patch.object(durable, "_replace", side_effect=interrupt):
        require(pipeline.replicate_durable_with_retry(replica, TOKEN, opener=opener, sleep=sleep)
                == "write_failed", "interrupted_write_classification")
    require(opener.open.call_count == 1 and not sleep.called, "local_write_retried")
    require((replica / "snapshot.json").read_bytes() == baseline[0], "old_snapshot_bytes_lost")
    advanced = (replica / "checkpoint.json").read_bytes()
    require(advanced != baseline[1], "checkpoint_not_advanced")
    blocked_read()
    require(pull(2) == "rejected", "interrupted_rollback_accepted")
    require((replica / "checkpoint.json").read_bytes() == advanced, "checkpoint_rolled_back")
    require(pull(3) == "published" and read() == fixture(3)[0], "matching_recovery_failed")

    # Corrupt snapshot recovers only against the matching trusted checkpoint.
    (replica / "snapshot.json").write_bytes(b"synthetic corruption")
    blocked_read()
    require(pull(2) == "rejected", "corruption_rollback_accepted")
    require(pull(3) == "published" and read() == fixture(3)[0], "corruption_recovery_failed")

    # Deliberate corruption only in this fixture; do not repair a missing/invalid floor.
    checkpoint = replica / "checkpoint.json"
    checkpoint.write_bytes(b"synthetic corruption")
    require(pull(4, initialize=True) == "local_snapshot_invalid", "corrupt_checkpoint_accepted")
    require(checkpoint.read_bytes() == b"synthetic corruption", "corrupt_checkpoint_overwritten")
    checkpoint.unlink()
    require(pull(4, initialize=True) == "local_snapshot_invalid" and not checkpoint.exists(),
            "missing_checkpoint_reinitialized")
    blocked_read()

    # Scheduler cooldown and status recovery use fixed clocks, never real sleep.
    scheduler = importlib.import_module("catalog_scheduler")
    result_type = importlib.import_module("catalog_transport_result").TransportResult
    sched_root = root / "scheduler"
    sched_root.mkdir(mode=0o700)
    instant = datetime(2026, 1, 1, tzinfo=timezone.utc)
    seconds = [0]
    utc = lambda: (instant + timedelta(seconds=seconds[0])).isoformat()
    clock = lambda: seconds[0]
    first = scheduler.Scheduler(sched_root, TOKEN, interval=60, utc=utc, clock=clock)
    with patch.object(scheduler, "replicate_durable_with_retry",
                      side_effect=["published", result_type("rate_limited", 1200), "unchanged"]) as cycle:
        require(first.tick() == "published", "scheduler_initial_success")
        seconds[0] = 60
        require(first.tick() == "rate_limited", "scheduler_rate_limit")
        last = first.health()["last_success_at"]
        require(last == instant.isoformat(), "failure_replaced_success")
        # Reconstruct scheduler to test persisted cooldown across restart.
        restarted = scheduler.Scheduler(sched_root, TOKEN, interval=60, utc=utc, clock=clock)
        seconds[0] = 120
        require(restarted.tick() == "cooldown" and cycle.call_count == 2, "restart_bypassed_cooldown")
        require(restarted.health()["cooldown_remaining_seconds"] == 1140, "cooldown_duration_mismatch")
        seconds[0] = 1260
        require(restarted.tick() == "unchanged" and restarted.health()["consecutive_failures"] == 0,
                "scheduler_recovery_failed")
        (sched_root / "sync-status.json").write_bytes(b"synthetic status corruption")
        seconds[0] = 1320
        require(restarted.tick() == "status_unavailable" and cycle.call_count == 3,
                "invalid_status_triggered_fetch")
