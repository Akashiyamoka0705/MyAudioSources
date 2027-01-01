"""Offline contract check against the verified original Linux dev15 ZIP.

Run: python -B -m scripts.catalog_replica_parity /path/to/agent-v04-linux-dev15.zip
Only executes the pinned archive in a private temporary directory. Synthetic
metadata and a mock HTTP opener; never opens a real connection or VM path.
"""
import argparse
from email.message import Message
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import MagicMock

from addon_server.audius_catalog import canonical_json, parse_snapshot, snapshot_bytes
from addon_server.catalog_replica_read import CatalogReplicaReader, SNAPSHOT_URL

ARCHIVE_SHA256 = "f9460ab147559c3dc6dc7cba26e3fe28bcc6f845760637d4445fc667f1c1d9b6"
DATE = "2026-01-01T00:00:00Z"
TOKEN = "fixture-catalog-" + "c" * 32


def sample_records():
    common = {"title": "Synthetic example", "artist": "Fixture", "state": "candidate", "updated_at": DATE}
    return [
        dict(common, source_id="wikimedia-commons", native_id="123", title="Synthetic Ω"),
        dict(common, source_id="audius", native_id="fixture-1"),
        dict(common, source_id="internet-archive", native_id="fixture_2"),
    ]


def fixture(revision=2, records=None):
    data = snapshot_bytes(sample_records() if records is None else records, revision, DATE)
    return data, {"revision": revision, "sha256": hashlib.sha256(data).hexdigest(),
                  "record_count": len(parse_snapshot(data)["records"]), "recovered_previous": False}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check(path, *, faults=False):
    if os.name != "posix":
        raise ValueError("posix_fixture_required")
    with Path(path).open("rb") as stream:
        archive = stream.read(1024 * 1024 + 1)
    require(len(archive) <= 1024 * 1024 and hashlib.sha256(archive).hexdigest() == ARCHIVE_SHA256,
            "archive_digest_mismatch")
    # A private copy avoids path replacement between hash check and import.
    with tempfile.TemporaryDirectory(prefix="mas-replica-parity-") as temp:
        root = Path(temp).resolve()
        package = root / "verified.zip"
        package.write_bytes(archive)
        modules = ("catalog_schema", "catalog_transport", "catalog_pipeline", "catalog_durable",
                   "catalog_replica", "catalog_sync", "catalog_checkpoint", "catalog_retry",
                   "catalog_acl", "catalog_security_gate", "catalog_transport_result",
                   "storage_security", "instance_lock", "catalog_scheduler")
        require(not any(name in sys.modules for name in modules), "client_module_already_loaded")
        sys.path.insert(0, str(package))
        try:
            schema, transport, pipeline, durable = (
                importlib.import_module(name) for name in modules[:4]
            )
            for module in (schema, transport, pipeline, durable):
                require(str(module.__file__).startswith(str(package) + "/"), "client_module_provenance")
            data, _ = fixture()
            require(schema.snapshot_bytes(sample_records(), 2, DATE) == data, "schema_byte_mismatch")
            require(schema.parse_snapshot(data) == parse_snapshot(data), "schema_parse_mismatch")
            bad = json.loads(data)
            bad["records"][0]["title"] = "https://example.invalid/secret"
            for invalid in (b" " + data, b'{"schema_version":1,"schema_version":1}', canonical_json(bad)):
                for parser in (schema.parse_snapshot, parse_snapshot):
                    try:
                        parser(invalid)
                    except ValueError:
                        pass
                    else:
                        raise ValueError("invalid_schema_accepted")
            require(transport.URL == SNAPSHOT_URL, "endpoint_contract_mismatch")
            reader = CatalogReplicaReader(catalog_token=TOKEN, windows_token=None, linux_token=None)
            replica = root / "replica"
            replica.mkdir(mode=0o700)

            def pull(revision, *, initialize=False, records=None):
                expected, meta = fixture(revision, records)
                status, headers, body = reader.read("Bearer " + TOKEN, latest=lambda: (expected, meta))
                opener = MagicMock()
                reply = opener.open.return_value.__enter__.return_value
                reply.status = status
                reply.headers = Message()
                for key, value in headers.items():
                    reply.headers[key] = value
                reply.read.return_value = body
                result = pipeline.replicate_durable_once(replica, TOKEN, opener=opener, initialize=initialize)
                req = opener.open.call_args.args[0]
                require(req.full_url == SNAPSHOT_URL and req.get_method() == "GET", "client_request_mismatch")
                reply.read.assert_called_once_with(transport.MAX_BYTES + 1)
                return result

            require(pull(2) == "local_snapshot_invalid", "implicit_initialization")
            require(pull(2, initialize=True) == "published", "explicit_initialization_failed")
            require(durable.read_consistent(replica, parser=schema.parse_snapshot) == data, "readback_failed")
            require(pull(2) == "unchanged", "equal_revision_failed")
            require(pull(1) == "rejected", "rollback_accepted")
            changed = sample_records()
            changed[0]["title"] = "Synthetic changed"
            require(pull(2, records=changed) == "rejected", "revision_conflict_accepted")
            require(durable.read_consistent(replica, parser=schema.parse_snapshot) == data, "trusted_snapshot_changed")
            require(pull(3) == "published", "newer_revision_failed")
            require(durable.read_consistent(replica, parser=schema.parse_snapshot) == fixture(3)[0], "newer_readback_failed")
            if faults:
                from scripts.catalog_replica_faults import exercise_faults
                exercise_faults(root, schema, pipeline, durable, reader)
        finally:
            sys.path.remove(str(package))
            for name in modules:
                sys.modules.pop(name, None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="Verified original Linux dev15 ZIP")
    parser.add_argument("--faults", action="store_true", help="Also run disposable client fault/recovery scenarios")
    args = parser.parse_args()
    try:
        check(args.archive, faults=args.faults)
    except (OSError, ValueError, AssertionError, ImportError):
        print("Replica parity FAILED; preserve archive and inspect offline fixtures.")
        return 1
    print("PASS: pinned dev15 schema, GET/digest, explicit initialization, revision conflict/rollback and readback")
    if args.faults:
        print("PASS: outage/retry, auth, rate limit, digest rejection, interrupted write, checkpoint corruption and cooldown")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
