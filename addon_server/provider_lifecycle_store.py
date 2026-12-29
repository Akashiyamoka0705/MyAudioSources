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
        db.execute("CREATE TABLE recovery_failures (provider TEXT PRIMARY KEY, generation INTEGER NOT NULL, count INTEGER NOT NULL)")
        db.execute("PRAGMA user_version=5")


def _read(db):
    if db.execute("PRAGMA user_version").fetchone() != (5,):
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
    for provider, generation, count in db.execute("SELECT provider,generation,count FROM recovery_failures LIMIT 5"):
        if (provider not in result or type(generation) is not int
                or not 0 <= generation <= result[provider].generation
                or type(count) is not int or not 1 <= count <= 1000000):
            raise StateUnavailable("failure_count_invalid")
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
            if db.execute("SELECT 1 FROM recovery_failures WHERE provider=? AND generation=?", (provider,current.generation)).fetchone():
                raise StateUnavailable("guarded_schedule_required")
            row = db.execute("SELECT generation,not_before,reserved FROM recovery WHERE provider=?", (provider,)).fetchone()
            if row is not None:
                if row[0] != current.generation or row[2] != 0 or not_before < row[1]:
                    raise StateUnavailable("schedule_conflict")
            db.execute("INSERT OR REPLACE INTO recovery VALUES (?,?,?,0)", (provider,current.generation,not_before))
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def reserve_recovery(path: Path, provider: str, expected_revision: int, now: int) -> Record:
    """Offline low-level primitive; production must use a guarded supervisor."""
    return _reserve_recovery(path, provider, expected_revision, now)


def _reserve_recovery(path, provider, expected_revision, now, *, _accept=None):
    """Atomically consume eligibility and enter recovering; no network calls."""
    if (provider not in PROVIDERS or type(expected_revision) is not int
            or expected_revision < 0 or type(now) is not int or not 0 <= now <= 253402300799):
        raise StateUnavailable("invalid_schedule")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if _accept is not None:
                _accept_snapshot(db, *_accept, now)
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
            previous = db.execute("SELECT generation,count FROM recovery_failures WHERE provider=?", (provider,)).fetchone()
            count = min(1000000, 1 + (previous[1] if previous and previous[0] == current.generation else 0))
            db.execute("INSERT OR REPLACE INTO recovery_failures VALUES (?,?,?)", (provider,current.generation,count))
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



# P2-N6.6.3–4: offline, private authority contract. No network dispatch.
@dataclass(frozen=True)
class ClockSample:
    utc: int
    monotonic: int
    boot_id: str


def _checked_time(anchor: ClockSample, sample: ClockSample) -> int:
    if (not isinstance(anchor, ClockSample) or not isinstance(sample, ClockSample)
            or type(anchor.boot_id) is not str or not anchor.boot_id
            or type(sample.boot_id) is not str or anchor.boot_id != sample.boot_id):
        raise StateUnavailable("clock_untrusted")
    validate_clock(anchor.utc, anchor.monotonic, sample.utc, sample.monotonic,
                   same_boot=True)
    return sample.utc


def _snapshot_digest(db) -> str:
    """Bind every validated row, not just the routing revision."""
    import hashlib
    import json
    records = _read(db)
    payload = [
        [[p, records[p].state.value, records[p].revision,
          records[p].generation, records[p].reason] for p in PROVIDERS],
        db.execute("SELECT provider,cycle,incident,failures FROM evidence ORDER BY provider,cycle").fetchall(),
        db.execute("SELECT provider,generation,not_before,reserved FROM recovery ORDER BY provider").fetchall(),
        db.execute("SELECT provider,generation,count FROM recovery_failures ORDER BY provider").fetchall(),
    ]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Checkpoint:
    sequence: int
    issued_at: int
    digest: str
    signature: str


def _snapshot_mac(sequence, issued_at, digest, key):
    import hashlib
    import hmac
    if (type(sequence) is not int or not 1 <= sequence <= 2**63 - 1
            or type(issued_at) is not int or not 0 <= issued_at <= 253402300799
            or type(digest) is not str or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
            or type(key) is not bytes or len(key) < 32):
        raise StateUnavailable("checkpoint_invalid")
    message = f"myaudiosources-lifecycle-snapshot-v2:{sequence}:{issued_at}:{digest}"
    return hmac.new(key, message.encode("ascii"), hashlib.sha256).hexdigest()


def capture_checkpoint(path: Path, sequence: int, issued_at: int, key: bytes) -> Checkpoint:
    """Trusted issuer only; capture a consistent read transaction."""
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN")
            digest = _snapshot_digest(db)
            return Checkpoint(sequence, issued_at, digest,
                              _snapshot_mac(sequence, issued_at, digest, key))
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


def _verify_packet(packet: Checkpoint, key: bytes) -> None:
    import hmac
    if not isinstance(packet, Checkpoint) or type(packet.signature) is not str:
        raise StateUnavailable("checkpoint_invalid")
    expected = _snapshot_mac(packet.sequence, packet.issued_at, packet.digest, key)
    if (len(packet.signature) != 64 or not packet.signature.isascii()
            or not hmac.compare_digest(expected, packet.signature)):
        raise StateUnavailable("checkpoint_invalid")


def _accept_snapshot(db, packet, latest, key, now):
    _verify_packet(packet, key)
    if (not isinstance(latest, Checkpoint) or packet != latest
            or not 0 <= now - packet.issued_at <= 60):
        raise StateUnavailable("checkpoint_stale")
    if _snapshot_digest(db) != packet.digest:
        raise StateUnavailable("checkpoint_conflict")


def guarded_routing(path: Path, packet: Checkpoint, latest: Checkpoint,
                    key: bytes, anchor: ClockSample, sample: ClockSample) -> tuple[str, ...]:
    """Offline consumer: latest must come from independent trusted authority."""
    from addon_server.provider_lifecycle import normal_routing_allowed
    try:
        now = _checked_time(anchor, sample)
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN")
            _accept_snapshot(db, packet, latest, key, now)
            records = _read(db)
            return tuple(p for p in PROVIDERS if normal_routing_allowed(records[p].state))
    except (StateUnavailable, sqlite3.Error, OSError, ValueError, OverflowError, TypeError):
        return ()


def guarded_reserve_recovery(path: Path, provider: str, expected_revision: int,
                             packet: Checkpoint, latest: Checkpoint, key: bytes,
                             anchor: ClockSample, sample: ClockSample) -> Record:
    """Verify full snapshot and consume eligibility under the same write lock.

    Offline only, with a trusted single supervisor supplying current time and
    latest independent receipt. No network request or automatic qualification.
    """
    now = _checked_time(anchor, sample)
    return _reserve_recovery(path, provider, expected_revision, now,
                            _accept=(packet, latest, key))


def initialize_checkpoint_authority(path: Path, packet: Checkpoint, key: bytes) -> None:
    """Explicit provisioning on independent trusted durable storage only."""
    _verify_packet(packet, key)
    if packet.sequence != 1:
        raise StateUnavailable("authority_conflict")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE receipt (slot INTEGER PRIMARY KEY CHECK(slot=1), sequence INTEGER NOT NULL, issued_at INTEGER NOT NULL, digest TEXT NOT NULL, signature TEXT NOT NULL)")
        db.execute("INSERT INTO receipt VALUES (1,?,?,?,?)",
                   (packet.sequence, packet.issued_at, packet.digest, packet.signature))
        db.execute("PRAGMA user_version=1")


def _latest_receipt(db, key):
    if db.execute("PRAGMA user_version").fetchone() != (1,):
        raise StateUnavailable("authority_invalid")
    rows = db.execute("SELECT sequence,issued_at,digest,signature FROM receipt LIMIT 2").fetchall()
    if len(rows) != 1:
        raise StateUnavailable("authority_invalid")
    packet = Checkpoint(*rows[0])
    _verify_packet(packet, key)
    return packet


def publish_checkpoint(path: Path, packet: Checkpoint, previous: Checkpoint,
                       key: bytes) -> None:
    """Single trusted issuer only; atomic CAS, no silent reset or overwrite.

    Separate store is a receipt primitive, not proof of physical independence.
    Issuer must reject rollback of the source before signing a new sequence.
    """
    _verify_packet(packet, key)
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = _latest_receipt(db, key)
            if (current != previous or packet.sequence != current.sequence + 1
                    or packet.issued_at < current.issued_at):
                raise StateUnavailable("authority_conflict")
            db.execute("INSERT OR REPLACE INTO receipt VALUES (1,?,?,?,?)",
                       (packet.sequence, packet.issued_at, packet.digest, packet.signature))
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("authority_unavailable") from None


def latest_checkpoint(path: Path, key: bytes) -> Checkpoint:
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN")
            return _latest_receipt(db, key)
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("authority_unavailable") from None


def encode_checkpoint(packet: Checkpoint) -> bytes:
    """Fixed, credential-free wire format; authentication is separate."""
    import json
    return json.dumps([packet.sequence, packet.issued_at, packet.digest, packet.signature],
                      separators=(",", ":")).encode("ascii")


def decode_checkpoint(payload: bytes, key: bytes) -> Checkpoint:
    """Bound and authenticate an untrusted wire message; no transport opened."""
    import json
    if type(payload) is not bytes or len(payload) > 512:
        raise StateUnavailable("checkpoint_invalid")
    try:
        fields = json.loads(payload)
        if type(fields) is not list or len(fields) != 4:
            raise StateUnavailable("checkpoint_invalid")
        packet = Checkpoint(*fields)
        _verify_packet(packet, key)
        return packet
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise StateUnavailable("checkpoint_invalid") from None



# P2-N6.7.1: read-only preflight for a candidate Linux authority host.
AUTHORITY_FILES = {"state": "state.sqlite", "receipt": "authority.sqlite"}


def authority_storage_preflight(root: Path, role: str) -> dict:
    """Inspect a dedicated directory as the actual non-root service identity.

    No database opens, writes, key reads or network calls. This is only a path
    and permission check, not a test of mount durability or host independence.
    """
    import stat
    import sys
    from addon_server.catalog_storage import validate_root, StoragePreflightError

    if type(role) is not str or role not in AUTHORITY_FILES:
        raise StateUnavailable("authority_role_invalid")
    if sys.platform != "linux" or os.geteuid() == 0:
        raise StateUnavailable("authority_identity_invalid")
    name = AUTHORITY_FILES[role]
    allowed = {name, name + "-journal", name + "-wal", name + "-shm"}
    try:
        validate_root(root)
        if (not os.access(root, os.R_OK | os.W_OK | os.X_OK)
                or os.statvfs(root).f_flag & os.ST_RDONLY):
            raise StateUnavailable("authority_storage_readonly")
        found = set()
        with os.scandir(root) as entries:
            for entry in entries:
                if entry.name not in allowed:
                    raise StateUnavailable("authority_directory_not_dedicated")
                info = entry.stat(follow_symlinks=False)
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or info.st_uid != os.geteuid() or info.st_mode & 0o077):
                    raise StateUnavailable("authority_file_unsafe")
                found.add(entry.name)
        if found and name not in found:
            raise StateUnavailable("authority_orphan_sidecar")
        return {
            "status": "candidate_path_passed",
            "role": role,
            "database_present": name in found,
            "database_opened": False,
            "files_written": False,
            "durability_verified": False,
            "independence_verified": False,
            "production_ready": False,
        }
    except (StoragePreflightError, OSError, ValueError, TypeError):
        raise StateUnavailable("authority_path_invalid") from None


def _preflight_main(argv=None) -> int:
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Read-only Linux lifecycle authority preflight")
    parser.add_argument("--role", required=True, choices=tuple(AUTHORITY_FILES))
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = authority_storage_preflight(args.root, args.role)
    except StateUnavailable as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc),
                          "production_ready": False}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0



# P2-N6.7.2: private key loader and local clock sampling (offline only).
def load_authority_key(path: Path) -> bytes:
    """Read exactly 32 raw bytes from an existing private Linux key file."""
    import stat
    import sys
    from addon_server.catalog_storage import validate_root, StoragePreflightError
    if sys.platform != "linux" or os.geteuid() == 0:
        raise StateUnavailable("authority_identity_invalid")
    try:
        if not path.is_absolute() or path.name != "checkpoint.key":
            raise StateUnavailable("authority_key_invalid")
        validate_root(path.parent)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) not in (0o400, 0o600)
                    or info.st_size != 32):
                raise StateUnavailable("authority_key_invalid")
            key = os.read(fd, 33)
            if len(key) != 32 or os.read(fd, 1):
                raise StateUnavailable("authority_key_invalid")
            return key
        finally:
            os.close(fd)
    except (StoragePreflightError, OSError, ValueError, TypeError, AttributeError):
        raise StateUnavailable("authority_key_invalid") from None


def sample_local_clock() -> ClockSample:
    """Local observation only; never establishes independent time trust."""
    import time
    import uuid
    import sys
    if sys.platform != "linux":
        raise StateUnavailable("clock_untrusted")
    try:
        boot = str(uuid.UUID(Path("/proc/sys/kernel/random/boot_id").read_text().strip()))
        before = time.monotonic_ns()
        utc = time.time_ns()
        after = time.monotonic_ns()
        if before < 0 or after < before or after - before > 1_000_000_000 or utc < 0:
            raise StateUnavailable("clock_untrusted")
        return ClockSample(utc // 1_000_000_000, before // 1_000_000_000, boot)
    except (OSError, ValueError, OverflowError):
        raise StateUnavailable("clock_untrusted") from None



# P2-N6.7.3: offline challenge-bound latest receipt response.
def receipt_response(path: Path, challenge: bytes, key: bytes) -> tuple[bytes, str]:
    """Private authority reads its latest receipt; no network listener."""
    packet = latest_checkpoint(path, key)
    payload = encode_checkpoint(packet)
    return payload, _receipt_response_mac(challenge, payload, key)


def _receipt_response_mac(challenge: bytes, payload: bytes, key: bytes) -> str:
    import hashlib
    import hmac
    if (type(challenge) is not bytes or len(challenge) != 32
            or type(payload) is not bytes or len(payload) > 512
            or type(key) is not bytes or len(key) < 32):
        raise StateUnavailable("authority_invalid")
    return hmac.new(key, b"myaudiosources-receipt-response-v1:" + challenge + payload,
                    hashlib.sha256).hexdigest()


def verify_receipt_response(challenge: bytes, payload: bytes, signature: str,
                            key: bytes, *, now: int) -> Checkpoint:
    """Caller must generate a fresh random challenge per request and consume once.

    Authenticates response, not transport or physical independence. Trusted
    clock, key custody and single-writer publication are separate gates.
    """
    import hmac
    expected = _receipt_response_mac(challenge, payload, key)
    if (type(signature) is not str or len(signature) != 64
            or not signature.isascii() or not hmac.compare_digest(expected, signature)):
        raise StateUnavailable("authority_invalid")
    packet = decode_checkpoint(payload, key)
    if type(now) is not int or not 0 <= now - packet.issued_at <= 60:
        raise StateUnavailable("checkpoint_stale")
    return packet



class ReceiptChallenge:
    """Single-use, process-local challenge; no network or automatic retries."""
    def __init__(self):
        import secrets
        import time
        import threading
        self.challenge = secrets.token_bytes(32)
        self._started = time.monotonic_ns()
        self._lock = threading.Lock()
        self._used = False

    def accept(self, payload: bytes, signature: str, key: bytes, *,
               anchor: ClockSample, sample: ClockSample) -> Checkpoint:
        import time
        with self._lock:
            if self._used:
                raise StateUnavailable("authority_challenge_used")
            self._used = True
            elapsed = time.monotonic_ns() - self._started
            if not 0 <= elapsed <= 5_000_000_000:
                raise StateUnavailable("authority_challenge_expired")
            now = _checked_time(anchor, sample)
            return verify_receipt_response(self.challenge, payload, signature, key, now=now)



def guarded_complete_recovery(path, provider, expected_revision, evidence, incident,
                              packet, latest, key, anchor, sample):
    """Offline trusted-supervisor primitive; reservation revision is cycle ID.

    Caller must authenticate fresh qualification provenance. Never expose this
    function as a public endpoint. Publish a new checkpoint before routing.
    """
    from addon_server.provider_lifecycle import recovery_outcome, RecoveryOutcome
    now = _checked_time(anchor, sample)
    if provider not in PROVIDERS or type(expected_revision) is not int or expected_revision < 0:
        raise StateUnavailable("invalid_request")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _accept_snapshot(db, packet, latest, key, now)
            current = _read(db)[provider]
            row = db.execute("SELECT generation,reserved FROM recovery WHERE provider=?", (provider,)).fetchone()
            if (current.state != ProviderState.RECOVERING or current.revision != expected_revision
                    or row != (current.generation, 1)):
                raise StateUnavailable("recovery_not_eligible")
            if recovery_outcome(evidence, provider=provider, generation=current.generation,
                                cycle=expected_revision, incident=incident) is not RecoveryOutcome.QUALIFIED:
                raise StateUnavailable("qualification_incomplete")
            # Preserve the last probe cycle as a replay high-water mark while
            # clearing the previous failure streak.
            db.execute("DELETE FROM evidence WHERE provider=? AND cycle NOT IN (SELECT MAX(cycle) FROM evidence WHERE provider=?)", (provider,provider))
            db.execute("UPDATE evidence SET incident=?,failures=0 WHERE provider=?", (Incident.HEALTHY.value,provider))
            db.execute("DELETE FROM recovery WHERE provider=?", (provider,))
            db.execute("DELETE FROM recovery_failures WHERE provider=?", (provider,))
            result = Record(provider, ProviderState.AVAILABLE, current.revision+1,
                            current.generation, "qualified_success")
            db.execute("UPDATE lifecycle SET state=?,revision=?,reason=? WHERE provider=?",
                       (result.state.value,result.revision,result.reason,provider))
            return result
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None



def guarded_fail_recovery(path, provider, expected_revision, incident,
                          packet, latest, key, anchor, sample, *,
                          authorized=False, retry_after_seconds=None):
    """Persist one failed reservation and its next eligible time atomically."""
    from addon_server.provider_lifecycle import plan_recovery
    now = _checked_time(anchor, sample)
    if (provider not in PROVIDERS or type(expected_revision) is not int
            or expected_revision < 0 or not isinstance(incident, Incident)
            or incident is Incident.HEALTHY):
        raise StateUnavailable("invalid_request")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _accept_snapshot(db, packet, latest, key, now)
            current = _read(db)[provider]
            row = db.execute("SELECT generation,reserved FROM recovery WHERE provider=?", (provider,)).fetchone()
            if (current.state != ProviderState.RECOVERING or current.revision != expected_revision
                    or row != (current.generation, 1)):
                raise StateUnavailable("recovery_not_eligible")
            previous = db.execute("SELECT generation,count FROM recovery_failures WHERE provider=?", (provider,)).fetchone()
            count = min(1000000, 1 + (previous[1] if previous and previous[0] == current.generation else 0))
            plan = plan_recovery(ProviderState.SUSPENDED, incident, now=now,
                                 failed_cycles=count, authorized=authorized,
                                 retry_after_seconds=retry_after_seconds)
            db.execute("INSERT OR REPLACE INTO recovery_failures VALUES (?,?,?)", (provider,current.generation,count))
            db.execute("DELETE FROM recovery WHERE provider=?", (provider,))
            if plan.not_before is not None:
                db.execute("INSERT INTO recovery VALUES (?,?,?,0)", (provider,current.generation,plan.not_before))
            result = Record(provider, ProviderState.SUSPENDED, current.revision+1,
                            current.generation, "recovery_failed")
            db.execute("UPDATE lifecycle SET state=?,revision=?,reason=? WHERE provider=?",
                       (result.state.value,result.revision,result.reason,provider))
            return result, plan
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None



def guarded_release_hold(path, provider, expected_revision, incident,
                         packet, latest, key, anchor, sample, *,
                         authorized=False, review_verified=False,
                         retry_after_seconds=None):
    """Trusted supervisor only: schedule after independently verified review.

    Never shorten an existing schedule or restore availability directly.
    A reviewed incident must be current, not a relabeling of denied access.
    """
    from addon_server.provider_lifecycle import plan_recovery
    now = _checked_time(anchor, sample)
    if (provider not in PROVIDERS or type(expected_revision) is not int
            or expected_revision < 0 or authorized is not True or review_verified is not True):
        raise StateUnavailable("hold_review_required")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _accept_snapshot(db, packet, latest, key, now)
            current = _read(db)[provider]
            failure = db.execute("SELECT generation,count FROM recovery_failures WHERE provider=?", (provider,)).fetchone()
            if (current.state != ProviderState.SUSPENDED or current.revision != expected_revision
                    or failure is None or failure[0] != current.generation):
                raise StateUnavailable("hold_not_eligible")
            plan = plan_recovery(current.state, incident, now=now, failed_cycles=failure[1],
                                 authorized=authorized, retry_after_seconds=retry_after_seconds)
            if plan.not_before is None:
                raise StateUnavailable("hold_review_required")
            existing = db.execute("SELECT not_before FROM recovery WHERE provider=?", (provider,)).fetchone()
            if existing is not None:
                raise StateUnavailable("schedule_already_present")
            db.execute("INSERT INTO recovery VALUES (?,?,?,0)", (provider,current.generation,plan.not_before))
            return plan
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        raise StateUnavailable("storage_unavailable") from None


if __name__ == "__main__":
    raise SystemExit(_preflight_main())
