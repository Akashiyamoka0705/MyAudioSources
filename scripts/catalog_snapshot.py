"""Authorized private Drive initialization and cold-restore validation."""
import argparse
import json
import tempfile
from pathlib import Path

from addon_server.audius_catalog import AudiusCatalog
from addon_server.catalog_snapshot_store import CatalogSnapshotStore


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("bootstrap-verify", "restore-verify"))
    args = parser.parse_args()
    store = CatalogSnapshotStore()
    try:
        result = store.bootstrap() if args.operation == "bootstrap-verify" else store.latest()
        if not result:
            raise RuntimeError("Snapshot not initialized")
        data, receipt = result
        with tempfile.TemporaryDirectory(prefix="myaudiosources-catalog-") as path:
            with AudiusCatalog(Path(path).resolve()) as catalog:
                actual = catalog.restore(data, receipt["sha256"])
            with AudiusCatalog(Path(path).resolve()) as reopened:
                if reopened.count() != receipt["record_count"] or actual["revision"] != receipt["revision"]:
                    raise RuntimeError("Cold restore mismatch")
        print(json.dumps({"state": "recovered_previous" if receipt["recovered_previous"] else "verified", "revision": receipt["revision"],
                          "record_count": receipt["record_count"],
                          "recovered_previous": receipt["recovered_previous"]}))
    except Exception as exc:
        # Never log raw OAuth/HTTP exceptions or file metadata.
        print(json.dumps({"state": "failed", "error_type": type(exc).__name__}))
        return 1
    finally:
        store.client.close()
    return 1 if receipt["recovered_previous"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
