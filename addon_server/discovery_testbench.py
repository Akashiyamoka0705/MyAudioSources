"""One CC0 non-musical IETF testbench recording, manually qualified only."""
import json
import threading
import time

import httpx
from fastapi import APIRouter, HTTPException, Request

from audio_engine.media_probe import inspect_media_prefix
from .discovery_fixture import FixtureRejected, USER_AGENT, _range

SCOPE = "ietf-flac-testbench-spoken-3ch-v1"
COMMIT = "aa7b0c6cf32994c106ae517a08134c28a96ff5b2"
TREE = "b67c4b7737bc8157137757249e4e8ec49429bab0"
PATH = "subset/38 - 3 channels (3.0).flac"
SIZE = 63893
ENTRIES = {
    "README.txt": ("7fc6c9996b78a08b1e7c39d9652ae51d032075c6", 3297),
    "LICENSE.txt": ("0e259d42c996742e9e3cba14c677129b2c1b6311", 7048),
    "subset/README.txt": ("4cb97ce578f6e0bd4339b3eb1ac3a6498254ef1e", 5863),
    PATH: ("bf75b7ea5ef0546206593345fda604973458f48a", SIZE),
}
API = "https://api.github.com/repos/ietf-wg-cellar/flac-test-files/git/"
RAW = ("https://raw.githubusercontent.com/ietf-wg-cellar/flac-test-files/" +
       COMMIT + "/subset/38%20-%203%20channels%20%283.0%29.flac")
router = APIRouter()
_lock = threading.Lock()
_next_at = 0.0


async def _metadata(client, path):
    if path not in ("commits/" + COMMIT, "trees/" + TREE + "?recursive=1"):
        raise FixtureRejected("scope_mismatch")
    async with client.stream("GET", API + path,
                             headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
                             follow_redirects=False) as response:
        if response.status_code != 200:
            raise FixtureRejected("metadata_http_" + str(response.status_code))
        data = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=4096):
            data.extend(chunk)
            if len(data) > 131072:
                raise FixtureRejected("metadata_too_large")
        return json.loads(data)


def _validate_tree(value):
    if value.get("sha") != TREE or value.get("truncated") is not False:
        raise FixtureRejected("testbench_tree_mismatch")
    rows = value.get("tree")
    if not isinstance(rows, list):
        raise FixtureRejected("testbench_tree_mismatch")
    for path, (sha, size) in ENTRIES.items():
        matched = [row for row in rows if isinstance(row, dict) and row.get("path") == path]
        if len(matched) != 1 or any(matched[0].get(k) != v for k, v in
                {"sha": sha, "size": size, "type": "blob", "mode": "100644"}.items()):
            raise FixtureRejected("testbench_pin_mismatch")


async def qualify_testbench(client=None):
    report = {"scope": SCOPE, "outcome": "failed", "nativeLookup": "not_tested",
              "resolution": "not_tested", "media": "not_tested", "range": "not_tested",
              "devicePlayback": "not_tested"}
    own = client is None
    client = client or httpx.AsyncClient(timeout=12, trust_env=False, follow_redirects=False)
    stage = "nativeLookup"
    try:
        commit = await _metadata(client, "commits/" + COMMIT)
        if commit.get("sha") != COMMIT or commit.get("tree", {}).get("sha") != TREE:
            raise FixtureRejected("testbench_commit_mismatch")
        _validate_tree(await _metadata(client, "trees/" + TREE + "?recursive=1"))
        report[stage] = "verified"
        # Resolution is the immutable path verified in the pinned tree, not general catalog discovery.
        stage = "resolution"
        report[stage] = "verified"
        stage = "media"
        media = inspect_media_prefix(await _range(client, RAW, 0, 4096, size=SIZE))
        rate, bits, channels, samples = (media.get("sample_rate"), media.get("bit_depth"),
                                         media.get("channels"), media.get("total_samples"))
        if (media.get("integrity") != "verified_flac" or channels != 3
                or type(rate) is not int or not 1 <= rate <= 655350
                or type(bits) is not int or not 4 <= bits <= 32
                or type(samples) is not int or samples <= 0):
            raise FixtureRejected("testbench_flac_not_verified")
        report.update(media="verified_flac", sampleRate=rate, bitDepth=bits, channels=channels,
                      durationVerification="not_independently_verified")
        stage = "range"
        await _range(client, RAW, 16384, 4096, size=SIZE)
        report.update(range="range_supported", outcome="qualified_external_testbench")
    except FixtureRejected as exc:
        report.update({stage: "failed", "failureCode": str(exc)})
    except Exception as exc:
        report.update({stage: "failed", "failureCode": type(exc).__name__})
    finally:
        if own:
            await client.aclose()
    return report


@router.get("/qualification/testbench")
async def qualification_testbench(request: Request):
    global _next_at
    if request.query_params:
        raise HTTPException(400, detail="Fixture does not accept query parameters")
    now = time.monotonic()
    with _lock:
        if now < _next_at:
            raise HTTPException(429, detail="Fixture cooldown active")
        _next_at = now + 300
    report = await qualify_testbench()
    if report["outcome"] != "qualified_external_testbench":
        raise HTTPException(503, detail=report)
    return report
