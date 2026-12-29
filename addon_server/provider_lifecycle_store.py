"""Offline durable lifecycle state store; not wired into production.

Requires one durable local filesystem shared by all writers. Never create
or reset a missing database during normal operation.
"""
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from addon_server.provider_lifecycle import ProviderState, Incident, ProbeEvidence, suspension_event, transition

PROVIDERS = ("serein.primary", "serein.alternate", "muzo.primary", "han.primary")


class StateUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Record:
    provider: str
    state: ProviderState
    revision: int
    generation: int = 0
    reason: str = "initial"


def initialize(path: Path) -> None:
    """Explicit provisioning only; start suspended, Han operator-disabled."""
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE lifecycle (provider TEXT PRIMARY KEY, state TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision >= 0), generation INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT 'initial')")
        db.executemany("INSERT INTO lifecycle (provider,state,revision) VALUES (?, ?, 0)", [
            (p, (ProviderState.DISABLED if p == "han.primary" else ProviderState.SUSPENDED).value)
            for p in PROVIDERS])
        db.execute("CREATE TABLE evidence (provider TEXT NOT NULL, cycle INTEGER NOT NULL, incident TEXT NOT NULL, failures INTEGER NOT NULL, PRIMARY KEY(provider, cycle))")
        db.execute("CREATE TABLE recovery (provider TEXT PRIMARY KEY, generation INTEGER NOT NULL, not_before INTEGER NOT NULL, reserved INTEGER NOT NULL)")
        db.execute("PRAGMA user_version=4")


def _read(db):
    if db.execute("PRAGMA user_version").fetchone() != (4,):
        raise StateUnavailable("schema_invalid")
    rows = db.execute("SELECT provider,state,revision,generation,reason FROM lifecycle LIMIT 5").fetchall()
    if len(rows) != len(PROVIDERS) or {r[0] for r in rows} != set(PROVIDERS):
        raise StateUnavailable("records_invalid")
    result = {}
    for provider, state, revision, generation, reason in rows:
        if type(revision) is not int or revision < 0:
            raise StateUnavailable("revision_invalid")
        if type(generation) is not int or generation < 0 or reason not in {"initial", "operator_disable", "operator_enable", "confirmed_incident", "degraded_evidence", "authorized_recovery_due", "qualified_success", "recovery_failed", "configuration_changed"}:
            raise StateUnavailable("metadata_invalid")
        result[provider] = Record(provider, ProviderState(state), revision, generation, reason)
    evidence = db.execute("SELECT provider,cycle,incident,failures FROM evidence LIMIT 13").fetchall()
    counts = {}
    for provider, cycle, incident, failures in evidence:
        if (provider not in result or type(cycle) is not int or cycle < 0
                or type(failures) is not int or not 0 <= failures <= 100):
            raise StateUnavailable("evidence_invalid")
        Incident(incident)
        counts[provider] = counts.get(provider, 0) + 1
        if counts[provider] > 3:
            raise StateUnavailable("evidence_invalid")
    recovery = db.execute("SELECT provider,generation,not_before,reserved FROM recovery LIMIT 5").fetchall()
    reserved_providers = set()
    for provider, generation, not_before, reserved in recovery:
        if (provider not in result or type(generation) is not int
                or generation != result[provider].generation
                or type(not_before) is not int or not 0 <= not_before <= 253402300799
                or type(reserved) is not int or reserved not in (0, 1)
                or result[provider].state != (ProviderState.RECOVERING if reserved else ProviderState.SUSPENDED)):
            raise StateUnavailable("recovery_invalid")
        if reserved:
            reserved_providers.add(provider)
    if reserved_providers != {p for p, r in result.items() if r.state == ProviderState.RECOVERING}:
        raise StateUnavailable("recovery_invalid")
    return result


def read(path: Path) -> dict[str, Record]:
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN")
            return _read(db)
    except (sqlite3.Error, OSError, ValueError):
        raise StateUnavailable("storage_unavailable") from None


def apply_event(path: Path, provider: str, expected_revision: int, event: str) -> Record:
    """Atomic compare-and-set; stale writers cannot overwrite newer state."""
    from addon_server.provider_lifecycle import transition
    if event == "authorized_recovery_due":
        raise StateUnavailable("use_recovery_reservation")
    if provider not in PROVIDERS or type(expected_revision) is not int or expected_revision < 0:
        raise StateUnavailable("invalid_request")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = _read(db)[provider]
            if current.revision != expected_revision:
                raise StateUnavailable("revision_conflict")
            state = transition(current.state, event)
            if state == current.state:
                return current
            revision = current.revision + 1
            db.execute("UPDATE lifecycle SET state=?, revision=?, reason=? WHERE provider=?", (state.value, revision, event, provider))
            if current.state == ProviderState.RECOVERING or state == ProviderState.DISABLED:
                db.execute("DELETE FROM recovery WHERE provider=?", (provider,))
            return Record(provider, state, revision, current.generation, event)
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def record_probe(path: Path, provider: str, expected_revision: int, evidence: ProbeEvidence, *, generation: int) -> Record:
    """Persist one trusted cycle and its state transition in one transaction.

    Only the future authorized collector may supply evidence. Cycle IDs must
    increase across restarts; configuration changes require a separate gate.
    """
    if (provider not in PROVIDERS or type(expected_revision) is not int
            or expected_revision < 0 or type(generation) is not int or generation < 0 or type(evidence.cycle) is not int
            or evidence.cycle < 0 or not isinstance(evidence.incident, Incident)
            or type(evidence.fresh_distinct_track_failures) is not int
            or not 0 <= evidence.fresh_distinct_track_failures <= 100):
        raise StateUnavailable("invalid_evidence")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = _read(db)[provider]
            if current.revision != expected_revision:
                raise StateUnavailable("revision_conflict")
            if current.generation != generation:
                raise StateUnavailable("generation_conflict")
            rows = db.execute("SELECT cycle,incident,failures FROM evidence WHERE provider=? ORDER BY cycle DESC LIMIT 3", (provider,)).fetchall()
            if rows and evidence.cycle <= rows[0][0]:
                raise StateUnavailable("cycle_conflict")
            history = tuple(ProbeEvidence(c, Incident(i), n) for c,i,n in reversed(rows))
            event = suspension_event(history + (evidence,))
            state = transition(current.state, event)
            revision = current.revision + 1
            db.execute("INSERT INTO evidence VALUES (?,?,?,?)", (provider,evidence.cycle,evidence.incident.value,evidence.fresh_distinct_track_failures))
            db.execute("DELETE FROM evidence WHERE provider=? AND cycle NOT IN (SELECT cycle FROM evidence WHERE provider=? ORDER BY cycle DESC LIMIT 3)", (provider,provider))
            if current.state == ProviderState.RECOVERING and state != current.state:
                db.execute("DELETE FROM recovery WHERE provider=?", (provider,))
            reason = event if state != current.state else current.reason
            db.execute("UPDATE lifecycle SET state=?, revision=?, reason=? WHERE provider=?", (state.value,revision,reason,provider))
            return Record(provider,state,revision,current.generation,reason)
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def configuration_changed(path: Path, provider: str, expected_revision: int) -> Record:
    """Trusted operator event only; never automatically enables a provider."""
    if provider not in PROVIDERS or type(expected_revision) is not int or expected_revision < 0:
        raise StateUnavailable("invalid_request")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = _read(db)[provider]
            if current.revision != expected_revision:
                raise StateUnavailable("revision_conflict")
            state = ProviderState.DISABLED if current.state == ProviderState.DISABLED else ProviderState.SUSPENDED
            result = Record(provider, state, current.revision + 1, current.generation + 1, "configuration_changed")
            db.execute("DELETE FROM evidence WHERE provider=?", (provider,))
            db.execute("DELETE FROM recovery WHERE provider=?", (provider,))
            db.execute("UPDATE lifecycle SET state=?,revision=?,generation=?,reason=? WHERE provider=?",
                       (state.value,result.revision,result.generation,result.reason,provider))
            return result
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def schedule_recovery(path: Path, provider: str, expected_revision: int, not_before: int) -> None:
    """Persist an explicit eligibility time; never shorten an existing delay.

    UTC seconds are supplied by a trusted scheduler. Clock validation and
    actual qualification dispatch are separate integration gates.
    """
    if (provider not in PROVIDERS or type(expected_revision) is not int
            or expected_revision < 0 or type(not_before) is not int
            or not 0 <= not_before <= 253402300799):
        raise StateUnavailable("invalid_schedule")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = _read(db)[provider]
            if current.revision != expected_revision or current.state != ProviderState.SUSPENDED:
                raise StateUnavailable("schedule_conflict")
            row = db.execute("SELECT generation,not_before,reserved FROM recovery WHERE provider=?", (provider,)).fetchone()
            if row is not None:
                if row[0] != current.generation or row[2] != 0 or not_before < row[1]:
                    raise StateUnavailable("schedule_conflict")
            db.execute("INSERT OR REPLACE INTO recovery VALUES (?,?,?,0)", (provider,current.generation,not_before))
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def reserve_recovery(path: Path, provider: str, expected_revision: int, now: int) -> Record:
    """Atomically consume eligibility and enter recovering; no network calls."""
    if (provider not in PROVIDERS or type(expected_revision) is not int
            or expected_revision < 0 or type(now) is not int or not 0 <= now <= 253402300799):
        raise StateUnavailable("invalid_schedule")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = _read(db)[provider]
            row = db.execute("SELECT generation,not_before,reserved FROM recovery WHERE provider=?", (provider,)).fetchone()
            if (current.revision != expected_revision or current.state != ProviderState.SUSPENDED
                    or row is None or row[0] != current.generation or row[2] != 0
                    or type(row[1]) is not int or not 0 <= row[1] <= now):
                raise StateUnavailable("recovery_not_eligible")
            result = Record(provider, ProviderState.RECOVERING, current.revision+1, current.generation, "authorized_recovery_due")
            db.execute("UPDATE recovery SET reserved=1 WHERE provider=?", (provider,))
            db.execute("UPDATE lifecycle SET state=?,revision=?,reason=? WHERE provider=?", (result.state.value,result.revision,result.reason,provider))
            return result
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def recover_interrupted(path: Path, provider: str, expected_revision: int) -> Record:
    """Trusted supervisor only, after confirming the prior worker has stopped.

    Never retry or restore availability from an interrupted reservation.
    A new explicit recovery schedule is required.
    """
    if provider not in PROVIDERS or type(expected_revision) is not int or expected_revision < 0:
        raise StateUnavailable("invalid_request")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = _read(db)[provider]
            if current.revision != expected_revision or current.state != ProviderState.RECOVERING:
                raise StateUnavailable("recovery_conflict")
            result = Record(provider, ProviderState.SUSPENDED, current.revision+1, current.generation, "recovery_failed")
            db.execute("DELETE FROM recovery WHERE provider=?", (provider,))
            db.execute("UPDATE lifecycle SET state=?,revision=?,reason=? WHERE provider=?",
                       (result.state.value,result.revision,result.reason,provider))
            return result
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def verify_checkpoint(records: dict[str, Record], trusted: dict[str, Record]) -> None:
    """Compare with an independently retained trusted checkpoint.

    The caller must authenticate the checkpoint and ensure it is current.
    A checkpoint stored only beside the database cannot detect joint rollback.
    """
    if set(records) != set(PROVIDERS) or set(trusted) != set(PROVIDERS):
        raise StateUnavailable("checkpoint_invalid")
    for provider in PROVIDERS:
        current, previous = records[provider], trusted[provider]
        if (current.provider != provider or previous.provider != provider
                or current.revision < previous.revision
                or current.generation < previous.generation
                or (current.revision == previous.revision and current != previous)):
            raise StateUnavailable("checkpoint_conflict")


def validate_clock(previous_utc: int, previous_monotonic: int,
                   now_utc: int, now_monotonic: int, *, same_boot: bool) -> None:
    """Reject discontinuities; no automatic clock trust across reboot.

    Inputs are trusted integer seconds from the same host. An independent
    trusted time requalification is required after a reboot.
    """
    values = (previous_utc, previous_monotonic, now_utc, now_monotonic)
    if (same_boot is not True or any(type(v) is not int or v < 0 for v in values)
            or now_utc < previous_utc or now_monotonic < previous_monotonic
            or abs((now_utc - previous_utc) - (now_monotonic - previous_monotonic)) > 5):
        raise StateUnavailable("clock_untrusted")


def accepted_routing(path: Path, trusted: dict[str, Record]) -> tuple[str, ...]:
    """Offline acceptance boundary, not a production authorization service.

    Caller must independently authenticate a fresh authoritative checkpoint.
    Require exact agreement, including revisions; newer local state is not
    automatically trusted. No provider is returned on storage failure.
    """
    from addon_server.provider_lifecycle import normal_routing_allowed
    try:
        records = read(path)
        verify_checkpoint(records, trusted)
        if records != trusted:
            return ()
        return tuple(p for p in PROVIDERS if normal_routing_allowed(records[p].state))
    except (StateUnavailable, TypeError, AttributeError, KeyError):
        return ()


def checkpoint_mac(records: dict[str, Record], issued_at: int, key: bytes) -> str:
    """Canonical HMAC for a trusted private authority, not a public endpoint."""
    import hashlib
    import hmac
    import json
    if (type(key) is not bytes or len(key) < 32 or type(issued_at) is not int
            or issued_at < 0 or set(records) != set(PROVIDERS)):
        raise StateUnavailable("checkpoint_invalid")
    payload = ["myaudiosources-lifecycle-v1", issued_at,
               [[p, records[p].state.value, records[p].revision,
                 records[p].generation, records[p].reason] for p in PROVIDERS]]
    if any(records[p].provider != p for p in PROVIDERS):
        raise StateUnavailable("checkpoint_invalid")
    return hmac.new(key, json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode(), hashlib.sha256).hexdigest()


def authenticated_routing(path: Path, records: dict[str, Record], issued_at: int,
                          signature: str, key: bytes, *, now: int) -> tuple[str, ...]:
    """Offline verification; caller must establish trusted time and key custody.

    Freshness limits replay exposure but cannot establish latest publication.
    Production requires independent freshness/sequence authority.
    """
    import hmac
    try:
        if (type(now) is not int or type(issued_at) is not int
                or not 0 <= now - issued_at <= 60
                or type(signature) is not str or len(signature) != 64):
            return ()
        if not hmac.compare_digest(checkpoint_mac(records, issued_at, key), signature):
            return ()
        return accepted_routing(path, records)
    except (StateUnavailable, TypeError, ValueError, AttributeError, KeyError):
        return ()
