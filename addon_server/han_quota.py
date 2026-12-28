"""Offline quota ledger; not registered with any provider.

Use one durable SQLite file on one Linux host and monotonic clock namespace.
No runtime code creates, resets or repairs a missing ledger.
"""
import hashlib
import os
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

WINDOW = 86400
LIMIT = 90
WINDOW_NS = WINDOW * 1_000_000_000
VERSION = 2
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")


@dataclass(frozen=True)
class QuotaStatus:
    reason: str
    remaining: int = 0


class InvalidLedger(ValueError):
    pass


class InvalidClock(ValueError):
    pass


def _clock() -> tuple[str, int]:
    # No wall-clock timestamp can release capacity. Linux monotonic time is
    # common to processes sharing the same clock namespace on one boot.
    try:
        return str(UUID(BOOT_ID.read_text().strip())), time.monotonic_ns()
    except (OSError, ValueError) as exc:
        raise InvalidClock from exc


def _digest(boot: str, mono: int, stamp: int, stamps: list[int]) -> str:
    fields = [boot, str(mono), str(stamp), *map(str, stamps)]
    return hashlib.sha256(",".join(fields).encode("ascii")).hexdigest()


def _read(db: sqlite3.Connection, boot: str, mono: int) -> tuple[int, list[int]]:
    if db.execute("PRAGMA user_version").fetchone() != (VERSION,):
        raise InvalidLedger
    rows = db.execute("SELECT id, boot, mono, stamp, digest FROM clock").fetchall()
    if len(rows) != 1:
        raise InvalidLedger
    ident, old_boot, old_mono, stamp, digest = rows[0]
    if (ident != 1 or not isinstance(old_boot, str)
            or type(old_mono) is not int or old_mono < 0
            or type(stamp) is not int or stamp < 0):
        raise InvalidLedger
    try:
        if str(UUID(old_boot)) != old_boot:
            raise InvalidLedger
    except ValueError as exc:
        raise InvalidLedger from exc

    records = [row[0] for row in db.execute(
        "SELECT stamp FROM reservations ORDER BY stamp LIMIT ?", (LIMIT + 1,))]
    if (len(records) > LIMIT
            or any(type(value) is not int or not 0 <= value <= stamp for value in records)
            or _digest(old_boot, old_mono, stamp, records) != digest):
        raise InvalidLedger

    if type(mono) is not int or mono < 0:
        raise InvalidClock
    if boot == old_boot:
        if mono < old_mono:
            raise InvalidClock
        stamp += mono - old_mono
    # A reboot credits zero unknown time. Future reservations on this new
    # boot can advance the logical clock normally, including during cooldown.
    return stamp, [value for value in records if value > stamp - WINDOW_NS]


def initialize(path: Path) -> None:
    """Explicit one-time provisioning. Never overwrite an existing ledger."""
    boot, mono = _clock()
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if status(path).reason not in ("ready", "exhausted"):
            raise InvalidLedger("Existing quota file is not usable; preserve it")
        return
    os.close(fd)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE reservations (stamp INTEGER NOT NULL)")
        db.execute("CREATE TABLE clock (id INTEGER PRIMARY KEY CHECK(id=1), boot TEXT NOT NULL, mono INTEGER NOT NULL, stamp INTEGER NOT NULL, digest TEXT NOT NULL)")
        db.execute("INSERT INTO clock VALUES (1, ?, ?, 0, ?)", (boot, mono, _digest(boot, mono, 0, [])))
        db.execute(f"PRAGMA user_version={VERSION}")


def _operate(path: Path, charge: bool) -> QuotaStatus:
    try:
        mode = "rw" if charge else "ro"
        uri = path.resolve().as_uri() + "?mode=" + mode
        with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE" if charge else "BEGIN")
            # Sample under the write lock: a queued worker cannot appear
            # to move the clock backward merely because it waited.
            boot, mono = _clock()
            stamp, records = _read(db, boot, mono)
            remaining = LIMIT - len(records)
            if charge:
                # Re-anchor even when exhausted, so reboot recovery progresses.
                db.execute("DELETE FROM reservations WHERE stamp <= ?", (stamp - WINDOW_NS,))
                if remaining:
                    db.execute("INSERT INTO reservations VALUES (?)", (stamp,))
                    records.append(stamp)
                db.execute("UPDATE clock SET boot=?, mono=?, stamp=?, digest=? WHERE id=1",
                           (boot, mono, stamp, _digest(boot, mono, stamp, records)))
        return QuotaStatus("reserved" if charge and remaining else
                           "ready" if remaining else "exhausted",
                           remaining - 1 if charge and remaining else remaining)
    except InvalidClock:
        return QuotaStatus("clock_unavailable")
    except InvalidLedger:
        return QuotaStatus("ledger_invalid")
    except sqlite3.DatabaseError as exc:
        try:
            if not path.exists():
                return QuotaStatus("missing")
        except OSError:
            return QuotaStatus("storage_unavailable")
        code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_READONLY,
                    sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_IOERR, sqlite3.SQLITE_FULL,
                    sqlite3.SQLITE_PERM):
            return QuotaStatus("storage_unavailable")
        return QuotaStatus("ledger_invalid")
    except (OSError, ValueError, OverflowError):
        return QuotaStatus("storage_unavailable")


def reserve_result(path: Path) -> QuotaStatus:
    """Charge before an attempt. Never refund ambiguous outcomes."""
    return _operate(path, charge=True)


def reserve(path: Path) -> bool:
    return reserve_result(path).reason == "reserved"


def status(path: Path) -> QuotaStatus:
    """Read-only sanitized diagnosis; never consumes or resets capacity."""
    return _operate(path, charge=False)
