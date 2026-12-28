"""Exact deployed revision + scoped public-domain qualification only."""
import argparse
import json
import os
import re
import time

import httpx

from addon_server import discovery_control as control
from addon_server.discovery_fixture import FixtureRejected, validate_range_headers
from audio_engine.media_probe import inspect_media_prefix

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


def verify_deployment(client, revision, *, attempts=18, sleep=time.sleep):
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
    except (ValueError, httpx.HTTPError, AttributeError, TypeError):
        return {"outcome": "failed", "failureCode": "manifest_request_failed"}
    return None


def check(client, revision, *, attempts=18, sleep=time.sleep):
    failure = verify_deployment(client, revision, attempts=attempts, sleep=sleep)
    if failure:
        return failure
    try:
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


def _control_range(client, start, length):
    end = start + length - 1
    with client.stream("GET", BASE + "/discovery/qualification/control/media",
                       headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"},
                       follow_redirects=False) as response:
        validate_range_headers(response.status_code, response.headers, start, length, control.SIZE)
        data = bytearray()
        for chunk in response.iter_raw(chunk_size=64):
            data.extend(chunk)
            if len(data) > length:
                raise FixtureRejected("range_body_too_large")
        if len(data) != length:
            raise FixtureRejected("range_body_length_mismatch")
        if data != control.DATA[start:end + 1]:
            raise FixtureRejected("control_bytes_changed")
        return bytes(data)


def check_control(client, revision, *, attempts=18, sleep=time.sleep):
    report = {"scope": control.SCOPE, "outcome": "failed", "revision": revision,
              "nativeLookup": "not_tested", "resolution": "not_tested",
              "media": "not_tested", "range": "not_tested", "devicePlayback": "not_tested"}
    failure = verify_deployment(client, revision, attempts=attempts, sleep=sleep)
    if failure:
        report.pop("revision", None)
        return {**report, **failure}
    stage = "resolution"
    try:
        response = client.get(BASE + "/discovery/qualification/control")
        if response.status_code != 200:
            raise FixtureRejected("control_metadata_http_" + str(response.status_code))
        if response.json() != control.METADATA:
            raise FixtureRejected("control_metadata_changed")
        report[stage] = "verified"
        stage = "media"
        media = inspect_media_prefix(_control_range(client, *control.PREFIX))
        if (media.get("integrity"), media.get("sample_rate"), media.get("bit_depth"),
                media.get("channels"), media.get("total_samples")) != (
                    "verified_flac", 44100, 16, 2, 176400):
            raise FixtureRejected("flac_or_duration_not_verified")
        report.update(media="verified_flac", sampleRate=44100, bitDepth=16, channels=2)
        stage = "range"
        _control_range(client, *control.SEEK)
        report.update(range="range_supported", outcome="qualified_control")
    except FixtureRejected as exc:
        report.update({stage: "failed", "failureCode": str(exc)})
    except (ValueError, httpx.HTTPError, AttributeError, TypeError) as exc:
        report.update({stage: "failed", "failureCode": safe_reason(type(exc).__name__)})
    return report


def classify_report(report, *, controlled=False):
    # Classify observed symptoms without claiming an upstream root cause.
    report = dict(report)
    report.setdefault("scope", control.SCOPE if controlled else SCOPE)
    report.setdefault("devicePlayback", "not_tested")
    if report.get("outcome") in {"qualified_fixture", "qualified_control"}:
        return report
    code = report.get("fixtureFailureCode", report.get("failureCode"))
    stage = next((key for key in ("nativeLookup", "resolution", "media", "range")
                  if report.get(key) == "failed"), "unknown")
    if code in {"expected_revision_missing", "revision_not_verified"}:
        stage, category = "deployment", "revision_not_verified"
    elif code in {"manifest_contract_invalid", "manifest_request_failed"}:
        stage, category = "manifest", "manifest_failure"
    elif code in {"range_http_401", "range_http_403"}:
        category = "access_denied"
    elif code == "range_http_429":
        category = "rate_limited"
    elif isinstance(code, str) and re.fullmatch(r"range_http_5[0-9]{2}", code):
        category = "http_service_error"
    elif code in {"range_contract_mismatch", "range_body_too_large", "range_body_length_mismatch", "range_http_200", "range_http_416"}:
        category = "range_contract"
    elif code in {"native_file_mismatch", "recording_license_or_metadata_changed", "native_checksum_mismatch",
                  "native_size_mismatch", "native_media_path_mismatch", "native_creator_mismatch",
                  "scope_mismatch", "native_id_changed", "recording_identity_mismatch", "resolved_media_changed"}:
        category = "identity_or_scope"
    elif code in {"control_metadata_changed", "control_bytes_changed", "flac_or_duration_not_verified"}:
        category = "fixture_integrity"
    elif code in {"ConnectError", "ConnectTimeout", "ReadError", "ReadTimeout", "RemoteProtocolError", "TimeoutError"}:
        category = "transport_failure"
    else:
        category = "unclassified"
    return {**report, "failureStage": stage, "failureClass": category}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controlled-only", action="store_true")
    args = parser.parse_args()
    with httpx.Client(timeout=60, follow_redirects=False) as client:
        runner = check_control if args.controlled_only else check
        report = runner(client, os.getenv("EXPECTED_DEPLOYMENT_REVISION", ""))
    report = classify_report(report, controlled=args.controlled_only)
    print(json.dumps(report, sort_keys=True))
    return int(report.get("outcome") not in {"qualified_fixture", "qualified_control"})


if __name__ == "__main__":
    raise SystemExit(main())
