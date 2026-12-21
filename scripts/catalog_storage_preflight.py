#!/usr/bin/env python3
"""Read-only catalog path preflight. No filesystem or cloud writes."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from addon_server.catalog_storage import StoragePreflightError, preflight

if __name__ == "__main__":
    try:
        print(json.dumps(preflight(), separators=(",", ":")))
    except StoragePreflightError as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, separators=(",", ":")))
        raise SystemExit(1)
