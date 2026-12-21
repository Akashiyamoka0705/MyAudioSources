#!/usr/bin/env python3
"""Private CLI and Actions entry point for versioned DOCX files."""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from addon_server.documentation_store import DocumentationStore, MAX_BYTES, validate_name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("check")
    upload = sub.add_parser("upload")
    upload.add_argument("file", type=Path)
    secret = sub.add_parser("upload-secret")
    secret.add_argument("name")
    download = sub.add_parser("download")
    download.add_argument("name")
    download.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        store = DocumentationStore()
        if args.operation == "check":
            store.check()
            result = {"status": "authenticated_root_verified"}
        elif args.operation == "upload":
            if args.file.stat().st_size > MAX_BYTES:
                raise ValueError("Document too large")
            result = store.save_docx(args.file.name, args.file.read_bytes())
        elif args.operation == "upload-secret":
            validate_name(args.name)
            first = os.environ.get("DOCX_BASE64_PART_1", "").strip()
            second = os.environ.get("DOCX_BASE64_PART_2", "").strip()
            if not first:
                raise ValueError("Missing private document payload")
            data = base64.b64decode(first + second, validate=True)
            result = store.save_docx(args.name, data)
        else:
            data = store.read_docx(args.name)
            # No overwrites, including symlinks.
            with args.output.open("xb") as handle:
                handle.write(data)
            result = {"status": "download_verified", "size": len(data)}
        print(json.dumps(result, separators=(",", ":")))
        return 0
    except Exception as exc:
        print(f"Documentation operation failed ({type(exc).__name__}); no credentials or document content logged.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
