"""Offline durable lifecycle state store; not wired into production.

Requires one durable local filesystem shared by all writers. Never create
or reset a missing database during normal operation.
"""
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from addon_server.provider_lifecycle import ProviderState

PROVIDERS = ("serein.primary", "serein.alternate", "muzo.primary", "han.primary")


class StateUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Record:
    provider: str
    state: ProviderState
    revision: int


def initialize(path: Path) -> None:
    """Explicit provisioning only; start suspended, Han operator-disabled."""
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE lifecycle (provider TEXT PRIMARY KEY, state TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision >= 0))")
        db.executemany("INSERT INTO lifecycle VALUES (?, ?, 0)", [
            (p, (ProviderState.DISABLED if p == "han.primary" else ProviderState.SUSPENDED).value)
            for p in PROVIDERS])
        db.execute("PRAGMA user_version=1")


def _read(db):
    if db.execute("PRAGMA user_version").fetchone() != (1,):
        raise StateUnavailable("schema_invalid")
    rows = db.execute("SELECT provider,state,revision FROM lifecycle LIMIT 5").fetchall()
    if len(rows) != len(PROVIDERS) or {r[0] for r in rows} != set(PROVIDERS):
        raise StateUnavailable("records_invalid")
    result = {}
    for provider, state, revision in rows:
        if type(revision) is not int or revision < 0:
            raise StateUnavailable("revision_invalid")
        result[provider] = Record(provider, ProviderState(state), revision)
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
            db.execute("UPDATE lifecycle SET state=?, revision=? WHERE provider=?", (state.value, revision, provider))
            return Record(provider, state, revision)
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None
