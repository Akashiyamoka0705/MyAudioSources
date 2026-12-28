"""Offline quota reservation primitive. Not wired to any provider.

Requires a pre-provisioned durable SQLite database on a single shared local
filesystem. Never silently creates a replacement database during reservation.
"""
import sqlite3
from contextlib import closing
import time
from pathlib import Path

WINDOW = 86400
LIMIT = 90


def initialize(path: Path) -> None:
    # Explicit provisioning only; never reset an existing ledger.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS reservations (stamp INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS clock (id INTEGER PRIMARY KEY CHECK(id=1), stamp INTEGER NOT NULL)")
        db.execute("INSERT OR IGNORE INTO clock VALUES (1, 0)")


def reserve(path: Path) -> bool:
    """Charge before an attempted request; no refund on ambiguous outcomes."""
    try:
        now = int(time.time())
        uri = path.resolve().as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT stamp FROM clock WHERE id=1").fetchone()
            if row is None or type(row[0]) is not int or row[0] < 0 or now < row[0]:
                return False
            invalid = db.execute("SELECT COUNT(*) FROM reservations WHERE typeof(stamp) != 'integer' OR stamp < 0 OR stamp > ?", (row[0],)).fetchone()[0]
            if invalid:
                return False
            db.execute("UPDATE clock SET stamp=? WHERE id=1", (now,))
            db.execute("DELETE FROM reservations WHERE stamp <= ?", (now - WINDOW,))
            count = db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
            if count >= LIMIT:
                return False
            db.execute("INSERT INTO reservations VALUES (?)", (now,))
        return True
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        return False
