"""Controlled synthetic Drive archive probe (not an audit or active report)."""
import hashlib
import os

from scripts.watchdog_archive import WatchdogArchiveStore

PROBE_ID = "probe-v1"
PROBE_BYTES = b'{"kind":"watchdog-drive-smoke","schemaVersion":1}\n'
REPOSITORY = "Akashiyamoka0705/MyAudioSources"


def run_probe(writer, reader):
    expected = {"auditId": PROBE_ID, "sha256": hashlib.sha256(PROBE_BYTES).hexdigest(),
                "bytes": len(PROBE_BYTES), "verified": True}
    if writer._archive_payload(PROBE_ID, PROBE_BYTES) != expected:
        raise RuntimeError("Probe write verification failed")
    # New client, new OAuth session and read-only lookup; no fallback upload.
    if reader._verify_payload(PROBE_ID, PROBE_BYTES) != expected:
        raise RuntimeError("Probe independent retrieval failed")
    return expected


def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise SystemExit("Unexpected repository")
    try:
        receipt = run_probe(WatchdogArchiveStore(), WatchdogArchiveStore())
    except Exception:
        # Never print token, configured folder ID, API URLs or raw exception.
        raise SystemExit("Watchdog Drive probe failed; check existing OAuth configuration and archive folder access")
    print("Watchdog Drive probe verified: immutable upload and independent retrieval")
    print(f"SHA-256: {receipt['sha256']}; bytes: {receipt['bytes']}")


if __name__ == "__main__":
    main()
