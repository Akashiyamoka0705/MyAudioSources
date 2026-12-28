"""Exact deployed revision + scoped public-domain qualification only."""
import json
import os
import re
import time

import httpx

BASE = "https://myaudiosources-rechord.onrender.com"
SCOPE = "commons-cc0-goldberg-aria-v1"
SAFE_FAILURES = frozenset({
    "native_file_mismatch", "recording_license_or_metadata_changed", "native_checksum_mismatch",
    "native_size_mismatch", "native_media_path_mismatch", "native_creator_mismatch",
    "scope_mismatch", "native_id_changed", "recording_identity_mismatch", "resolved_media_changed",
    "range_contract_mismatch", "range_body_too_large", "range_body_length_mismatch",
    "flac_or_duration_not_verified", "WikimediaError", "ConnectError", "ConnectTimeout",
    "ReadError", "ReadTimeout", "RemoteProtocolError", "HTTPStatusError", "TimeoutError",
})


def safe_reason(value):
    if isinstance(value, str) and (value in SAFE_FAILURES or re.fullmatch(r"range_http_[1-5][0-9]{2}", value)):
        return value
    return "unknown_fixture_failure"


def check(client, revision, *, attempts=18, sleep=time.sleep):
    if not re.fullmatch(r"[0-9a-f]{40}", revision or ""):
        return {"outcome": "failed", "failureCode": "expected_revision_missing"}
    for attempt in range(attempts):
        try:
            response = client.get(BASE + "/healthz")
            response.raise_for_status()
            health = response.json()
            if health.get("status") == "ok" and health.get("deploymentRevision") == revision:
                break
        except (ValueError, httpx.HTTPError, AttributeError):
            pass
        if attempt + 1 < attempts:
            sleep(10)
    else:
        return {"outcome": "failed", "failureCode": "revision_not_verified"}
    try:
        response = client.get(BASE + "/discovery/manifest.json")
        response.raise_for_status()
        manifest = response.json()
        if (manifest.get("id") != "org.myaudiosources.discovery"
                or manifest.get("searchMetadata") is not True
                or not {"search", "stream"}.issubset(manifest.get("resources", []))):
            return {"outcome": "failed", "failureCode": "manifest_contract_invalid"}
        response = client.get(BASE + "/discovery/qualification/cc0")
        payload = response.json()
        if response.status_code != 200:
            detail = payload.get("detail")
            summary = {"outcome": "failed", "failureCode": "scoped_fixture_http_" + str(response.status_code),
                       "revision": revision, "devicePlayback": "not_tested"}
            if isinstance(detail, dict) and detail.get("scope") == SCOPE:
                summary["fixtureFailureCode"] = safe_reason(detail.get("failureCode"))
                for key in ("nativeLookup", "resolution", "media", "range"):
                    if detail.get(key) in ("failed", "verified", "verified_flac", "range_supported", "not_tested"):
                        summary[key] = detail[key]
            return summary
        if (payload.get("scope") != SCOPE or payload.get("outcome") != "qualified_fixture"
                or payload.get("nativeLookup") != "verified" or payload.get("resolution") != "verified"
                or payload.get("media") != "verified_flac" or payload.get("range") != "range_supported"
                or payload.get("devicePlayback") != "not_tested"
                or any(type(payload.get(k)) is not int or payload[k] <= 0 for k in ("sampleRate","bitDepth","channels"))):
            return {"outcome": "failed", "failureCode": "fixture_contract_invalid"}
        return {**{key: payload[key] for key in ("scope","outcome","nativeLookup","resolution",
                   "media","range","sampleRate","bitDepth","channels","devicePlayback")}, "revision": revision}
    except (ValueError, httpx.HTTPError, AttributeError, TypeError):
        return {"outcome": "failed", "failureCode": "qualification_request_failed"}


def main():
    with httpx.Client(timeout=60, follow_redirects=False) as client:
        report = check(client, os.getenv("EXPECTED_DEPLOYMENT_REVISION", ""))
    print(json.dumps(report, sort_keys=True))
    return int(report.get("outcome") != "qualified_fixture")


if __name__ == "__main__":
    raise SystemExit(main())
