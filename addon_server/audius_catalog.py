"""Internal source-reference catalog (not the external Audius service).

Only the trusted discovery/verification pipeline may write records. No public
ingestion endpoint exists. Stored rows are leads, never playable URLs.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .catalog_storage import catalog_path, validate_root

SCHEMA_VERSION = 1
MAX_RECORDS = 10000
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024
SOURCES = {"audius", "internet-archive", "wikimedia-commons"}
STATES = {"candidate", "server_qualified", "playback_confirmed", "quarantined"}
INTEGRITIES = {"unverified", "verified_flac", "verified_lossy", "valid_media_container"}
TRANSPORT = {"unverified", "range_supported", "range_ignored"}
IDENTITIES = {"unverified", "isrc_exact", "metadata_matched"}
CODECS = {"", "flac", "mp3", "aac", "opus", "vorbis", "alac", "pcm", "unknown"}
REQUIRED = {"source_id", "native_id", "title", "artist", "state", "updated_at"}
OPTIONAL = {
    "album", "version", "isrc", "duration_seconds", "identity", "permitted_access",
    "integrity", "range_support", "codec", "sample_rate", "bit_depth", "channels",
    "frame_bitrate_kbps", "server_verified_at", "last_playback_at",
    "playback_success_count", "failure_count",
}
DEFAULTS = {"album": "", "version": "", "isrc": "", "duration_seconds": None,
            "identity": "unverified", "permitted_access": False, "integrity": "unverified",
            "range_support": "unverified", "codec": "", "sample_rate": None,
            "bit_depth": None, "channels": None, "frame_bitrate_kbps": None,
            "server_verified_at": None, "last_playback_at": None,
            "playback_success_count": 0, "failure_count": 0}

class CatalogError(ValueError):
    pass


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        raise CatalogError("Expected UTC timestamp with seconds")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise CatalogError("Invalid UTC timestamp") from exc


def now_text():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value, limit, *, nonempty=False):
    if not isinstance(value, str) or len(value) > limit or (nonempty and not value.strip()):
        raise CatalogError("Invalid catalog text")
    if any(unicodedata.category(ch) in {"Cc", "Cs"} for ch in value):
        raise CatalogError("Control character rejected")
    if re.search(r"(?i)(?:https?://|file://|bearer\s|access_token\s*=|refresh_token\s*=|[?&]token=)", value):
        raise CatalogError("URL or credential-shaped catalog text rejected")
    return value.strip()


def _integer(value, low, high, *, optional=False):
    if optional and value is None:
        return None
    if type(value) is not int or not low <= value <= high:
        raise CatalogError("Invalid measured numeric field")
    return value


def normalize_record(raw):
    if not isinstance(raw, dict) or not REQUIRED <= raw.keys() or not raw.keys() <= REQUIRED | OPTIONAL:
        raise CatalogError("Unknown or missing catalog field")
    row = {**DEFAULTS, **raw}
    if not isinstance(row["source_id"], str) or row["source_id"] not in SOURCES or not isinstance(row["native_id"], str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", row["native_id"]
    ):
        raise CatalogError("Unsupported source or invalid stable reference")
    if row["source_id"] == "wikimedia-commons" and not re.fullmatch(r"[1-9][0-9]{0,15}", row["native_id"]):
        raise CatalogError("Invalid Commons file page ID")
    for field, maxlen in (("title", 300), ("artist", 300), ("album", 300), ("version", 100)):
        row[field] = _text(row[field], maxlen, nonempty=field in {"title", "artist"})
    if not isinstance(row["isrc"], str) or (row["isrc"] and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", row["isrc"])):
        raise CatalogError("Invalid ISRC")
    for field, allowed in (("state", STATES), ("identity", IDENTITIES), ("integrity", INTEGRITIES),
                           ("range_support", TRANSPORT), ("codec", CODECS)):
        if not isinstance(row[field], str) or row[field] not in allowed:
            raise CatalogError("Unsupported catalog evidence")
    if row["identity"] == "isrc_exact" and not row["isrc"]:
        raise CatalogError("ISRC evidence missing")
    if type(row["permitted_access"]) is not bool:
        raise CatalogError("Invalid access evidence")
    for key, low, high in (("duration_seconds", 1, 86400), ("sample_rate", 1, 768000),
                           ("bit_depth", 1, 64), ("channels", 1, 32), ("frame_bitrate_kbps", 1, 10000)):
        _integer(row[key], low, high, optional=True)
    for key in ("playback_success_count", "failure_count"):
        _integer(row[key], 0, 1000000)
    update = parse_time(row["updated_at"])
    if update > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise CatalogError("Future record timestamp")
    for key in ("server_verified_at", "last_playback_at"):
        if row[key] is not None and parse_time(row[key]) > update:
            raise CatalogError("Evidence timestamp exceeds update timestamp")
    if row["codec"] == "flac" and row["integrity"] != "verified_flac":
        raise CatalogError("Unverified FLAC claim")
    if row["integrity"] == "verified_flac" and (row["codec"] != "flac" or not all(
            row[x] for x in ("sample_rate", "bit_depth", "channels"))):
        raise CatalogError("FLAC evidence incomplete")
    if row["integrity"] == "verified_lossy" and (row["codec"] != "mp3" or not row["frame_bitrate_kbps"] or not row["sample_rate"]):
        raise CatalogError("Lossy frame evidence incomplete")
    if row["state"] in {"server_qualified", "playback_confirmed"}:
        if not (row["permitted_access"] and row["identity"] != "unverified"
                and row["integrity"] != "unverified" and row["server_verified_at"]):
            raise CatalogError("Missing source qualification evidence")
    if bool(row["last_playback_at"]) != bool(row["playback_success_count"]):
        raise CatalogError("Inconsistent playback history")
    if row["last_playback_at"] and not row["server_verified_at"]:
        raise CatalogError("Playback requires prior server evidence")
    if row["state"] == "playback_confirmed" and not row["last_playback_at"]:
        raise CatalogError("Actual playback evidence required")
    # A later server recheck may occur after an earlier actual playback.
    return row


def _tokens(value):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold(), flags=re.UNICODE)


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def snapshot_bytes(records, revision, created_at=None):
    _integer(revision, 1, 999999999)
    created_at = created_at or now_text()
    created = parse_time(created_at)
    if created > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise CatalogError("Future snapshot timestamp")
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise CatalogError("Snapshot record limit exceeded")
    normalized = [normalize_record(row) for row in records]
    normalized.sort(key=lambda r: (r["source_id"], r["native_id"]))
    keys = {(r["source_id"], r["native_id"]) for r in normalized}
    if len(keys) != len(normalized):
        raise CatalogError("Duplicate stable source reference")
    if any(parse_time(r["updated_at"]) > created for r in normalized):
        raise CatalogError("Snapshot precedes record evidence")
    payload = canonical_json({"schema_version": SCHEMA_VERSION, "revision": revision,
                              "created_at": created_at, "records": normalized})
    if len(payload) > MAX_SNAPSHOT_BYTES:
        raise CatalogError("Snapshot byte limit exceeded")
    return payload


def parse_snapshot(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_SNAPSHOT_BYTES:
        raise CatalogError("Invalid snapshot byte length")
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise CatalogError("Duplicate JSON key")
            result[k] = v
        return result
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise CatalogError("Invalid snapshot JSON") from exc
    if not isinstance(value, dict) or set(value) != {"schema_version", "revision", "created_at", "records"}:
        raise CatalogError("Invalid snapshot structure")
    if type(value["schema_version"]) is not int or value["schema_version"] != SCHEMA_VERSION:
        raise CatalogError("Unsupported snapshot schema")
    if snapshot_bytes(value["records"], value["revision"], value["created_at"]) != data:
        raise CatalogError("Noncanonical snapshot")
    return value


def checksum(data):
    return hashlib.sha256(data).hexdigest()


class AudiusCatalog:
    """SQLite index in a pre-provisioned private filesystem directory."""
    def __init__(self, root: Path):
        self.root = validate_root(root)
        for sidecar in ("audius-catalog.sqlite3-wal", "audius-catalog.sqlite3-shm", "audius-catalog.sqlite3-journal"):
            catalog_path(root, sidecar)
        self.path = catalog_path(root, "audius-catalog.sqlite3")
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        self.conn = sqlite3.connect(catalog_path(root, "audius-catalog.sqlite3"), timeout=5)
        try:
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.execute("PRAGMA trusted_schema=OFF")
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise CatalogError("Unsupported local schema version")
            if version == 0:
                if self.conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]:
                    raise CatalogError("Unexpected existing database")
                self.conn.executescript("""
                    BEGIN;
                    CREATE TABLE records(
                        source_id TEXT NOT NULL, native_id TEXT NOT NULL,
                        isrc TEXT NOT NULL, state TEXT NOT NULL, verified_at TEXT,
                        updated_at TEXT NOT NULL, record_json TEXT NOT NULL,
                        PRIMARY KEY(source_id,native_id));
                    CREATE INDEX records_isrc ON records(isrc);
                    CREATE TABLE search_tokens(
                        token TEXT NOT NULL, source_id TEXT NOT NULL, native_id TEXT NOT NULL,
                        PRIMARY KEY(token,source_id,native_id),
                        FOREIGN KEY(source_id,native_id) REFERENCES records(source_id,native_id) ON DELETE CASCADE);
                    CREATE INDEX search_tokens_record ON search_tokens(source_id,native_id);
                    CREATE TABLE snapshot_state(revision INTEGER NOT NULL, checksum TEXT NOT NULL);
                    PRAGMA user_version=1;
                    COMMIT;
                """)
            if self.conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise CatalogError("Local SQLite integrity check failed")
        except Exception:
            self.conn.close()
            raise

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _insert(self, row):
        key = row["source_id"], row["native_id"]
        self.conn.execute("""INSERT INTO records VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(source_id,native_id) DO UPDATE SET
            isrc=excluded.isrc, state=excluded.state, verified_at=excluded.verified_at,
            updated_at=excluded.updated_at, record_json=excluded.record_json""",
            (*key, row["isrc"], row["state"], row["server_verified_at"], row["updated_at"],
             canonical_json(row).decode("utf-8")))
        self.conn.execute("DELETE FROM search_tokens WHERE source_id=? AND native_id=?", key)
        tokens = set(_tokens(" ".join(row[k] for k in ("title", "artist", "album", "version"))))
        self.conn.executemany("INSERT INTO search_tokens VALUES(?,?,?)", [(t, *key) for t in sorted(tokens)])

    def upsert(self, raw):
        row = normalize_record(raw)
        with self.conn:
            previous = self.conn.execute("SELECT record_json FROM records WHERE source_id=? AND native_id=?",
                                         (row["source_id"], row["native_id"])).fetchone()
            if previous:
                old = json.loads(previous[0])
                if row["updated_at"] < old["updated_at"] or (
                    row["updated_at"] == old["updated_at"] and row != old
                ):
                    raise CatalogError("Stale or conflicting source update")
                if row["playback_success_count"] < old["playback_success_count"] or (
                    old["last_playback_at"] and (row["last_playback_at"] is None or
                    row["last_playback_at"] < old["last_playback_at"])
                ):
                    raise CatalogError("Playback evidence cannot be silently erased")
            elif self.count() >= MAX_RECORDS:
                raise CatalogError("Catalog record limit reached")
            self._insert(row)
            # A local change is not a verified remote snapshot.
            self.conn.execute("DELETE FROM snapshot_state")

    def count(self):
        return self.conn.execute("SELECT count(*) FROM records").fetchone()[0]

    def records(self):
        return [normalize_record(json.loads(r[0])) for r in self.conn.execute(
            "SELECT record_json FROM records ORDER BY source_id,native_id")]

    def search(self, query, *, limit=25, max_age_days=7):
        if not isinstance(query, str) or len(query) > 300:
            raise CatalogError("Search query invalid")
        _integer(limit, 1, 100)
        _integer(max_age_days, 1, 90)
        terms = sorted(set(_tokens(query)))
        if not terms or len(terms) > 12:
            return []
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        placeholders = ",".join("?" for _ in terms)
        rows = self.conn.execute(f"""SELECT r.record_json FROM records r JOIN
             (SELECT source_id,native_id FROM search_tokens WHERE token IN ({placeholders})
              GROUP BY source_id,native_id HAVING count(*)=?) t
             USING(source_id,native_id)
             WHERE state IN ('server_qualified','playback_confirmed') AND verified_at>=?
             ORDER BY CASE state WHEN 'playback_confirmed' THEN 0 ELSE 1 END, verified_at DESC,
             source_id,native_id LIMIT ?""", (*terms, len(terms), cutoff, limit))
        return [normalize_record(json.loads(row[0])) for row in rows]

    def restore(self, data, expected_sha):
        if checksum(data) != expected_sha:
            raise CatalogError("Snapshot checksum mismatch")
        snapshot = parse_snapshot(data)
        current = self.conn.execute("SELECT revision,checksum FROM snapshot_state").fetchone()
        if current and (current[0] > snapshot["revision"] or
                        current[0] == snapshot["revision"] and current[1] != expected_sha):
            raise CatalogError("Refusing rollback or conflicting revision in active index")
        if not current and self.count():
            raise CatalogError("Refusing to replace unpublished local records")
        with self.conn:
            self.conn.execute("DELETE FROM records")
            for row in snapshot["records"]:
                self._insert(row)
            self.conn.execute("DELETE FROM snapshot_state")
            self.conn.execute("INSERT INTO snapshot_state VALUES(?,?)",
                              (snapshot["revision"], expected_sha))
        return {"revision": snapshot["revision"], "record_count": self.count(), "sha256": expected_sha}
