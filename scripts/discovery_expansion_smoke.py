"""Deployment and metadata contract only. Never request a playback route."""
import json
import os
import re
import time
import unicodedata

import httpx

BASE = "https://myaudiosources-rechord.onrender.com"
QUERIES = ("still into you paramore", "paramore", "like jennie", "yellow coldplay", "brand new eyes")


def norm(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", str(value or "")).casefold()))


def expected_identity(query, row):
    title, artist, album = (norm(row.get(k)) for k in ("title", "artist", "album"))
    return {
        "still into you paramore": title == "still into you" and artist == "paramore",
        "paramore": artist == "paramore",
        "like jennie": title == "like jennie" and artist == "jennie",
        "yellow coldplay": title == "yellow" and artist == "coldplay",
        "brand new eyes": album == "brand new eyes" and artist == "paramore",
    }[query]


def check(client, expected_revision, *, attempts=18, sleep=time.sleep):
    """Return nonzero on deployment/contract failure, not on missing music."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_revision or ""):
        print(json.dumps({"deployment": "expected_revision_missing", "playback": "not_tested"}))
        return 1
    for attempt in range(attempts):
        try:
            health = client.get(BASE + "/healthz")
            health.raise_for_status()
            payload = health.json()
            if (isinstance(payload, dict) and payload.get("status") == "ok"
                    and payload.get("deploymentRevision") == expected_revision):
                break
        except (ValueError, httpx.HTTPError):
            pass
        if attempt + 1 < attempts:
            sleep(10)
    else:
        print(json.dumps({"deployment": "revision_not_verified", "playback": "not_tested"}))
        return 1
    try:
        manifest = client.get(BASE + "/discovery/manifest.json")
        manifest.raise_for_status()
        payload = manifest.json()
        if (not isinstance(payload, dict)
                or payload.get("id") != "org.myaudiosources.discovery"
                or payload.get("searchMetadata") is not True
                or not isinstance(payload.get("resources"), list)
                or not {"search", "stream"}.issubset(payload["resources"])):
            raise ValueError("invalid manifest contract")
    except (ValueError, httpx.HTTPError, TypeError):
        print(json.dumps({"deployment": "manifest_not_verified", "playback": "not_tested"}))
        return 1
    print(json.dumps({"deployment": "revision_verified", "revision": expected_revision,
                      "manifest": "ok", "playback": "not_tested"}), flush=True)
    failed = False
    for query in QUERIES:
        summary = {"query": query, "playback": "not_tested"}
        try:
            response = client.get(BASE + "/discovery/metadata/search", params={"q": query})
            summary["metadata_http"] = response.status_code
            response.raise_for_status()
            payload = response.json()
            rows = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(rows, list) or any(
                not isinstance(row, dict) or row.get("playable") is not False
                or row.get("metadataOnly") is not True
                for row in rows
            ):
                raise ValueError("invalid metadata contract")
            summary["metadata_count"] = len(rows)
            summary["metadata_expected_identity_count"] = sum(expected_identity(query, row) for row in rows)
            summary["metadata_other_identity_count"] = len(rows) - summary["metadata_expected_identity_count"]
            diagnostics = payload.get("sourceDiagnostics")
            if isinstance(diagnostics, dict):
                summary["metadata_source_status"] = {
                    key: value["status"] for key, value in diagnostics.items()
                    if key in ("itunes", "musicbrainz") and isinstance(value, dict)
                    and value.get("status") in ("available", "unavailable")
                }
            summary["metadata_contract"] = "ok"
        except (ValueError, httpx.HTTPError, TypeError) as exc:
            summary["metadata_contract"] = "failed"
            summary["errorType"] = type(exc).__name__
            failed = True
        print(json.dumps(summary), flush=True)
    return int(failed)


def main():
    with httpx.Client(timeout=40, follow_redirects=False) as client:
        return check(client, os.getenv("GITHUB_SHA", ""))


if __name__ == "__main__":
    raise SystemExit(main())
