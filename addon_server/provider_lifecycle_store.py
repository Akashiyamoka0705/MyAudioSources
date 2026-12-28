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
