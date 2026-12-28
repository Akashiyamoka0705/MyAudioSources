"""Production-only diagnostic for ONE reviewed, public-domain recording.

No user-supplied search, URL, fallback or redirects; two bounded media ranges.
This is not a ReChord playback endpoint or general discovery promotion.
"""
from urllib.parse import unquote, urlsplit

import httpx

from audio_engine.core import Candidate, SearchRequest, match_score, media_qualification
from audio_engine.media_probe import inspect_media_prefix
from audio_engine.wikimedia import WikimediaSourceAdapter, USER_AGENT, _record

TITLE = "File:Goldberg Variations BWV 988 01 Aria.flac"
SHA1 = "d7714c9de3ac6f091741fb097a7981aeec63ec49"
SIZE = 81737255
DURATION = 299.52
SCOPE = "commons-cc0-goldberg-aria-v1"


class FixtureRejected(ValueError):
    pass


def _pinned_page(pages):
    if len(pages) != 1 or pages[0].get("title") != TITLE:
        raise FixtureRejected("native_file_mismatch")
    page = pages[0]
    row = _record(page)
    if row is None:
        raise FixtureRejected("recording_license_or_metadata_changed")
    info = page["imageinfo"][0]
    digest = info.get("sha1")
    # MediaWiki imageinfo commonly supplies SHA-1 in base 36, not hexadecimal.
    if not isinstance(digest, str) or not (digest.lower() == SHA1 or
            (len(digest) <= 31 and digest.isascii() and digest.isalnum()
             and int(digest, 36) == int(SHA1, 16))):
        raise FixtureRejected("native_checksum_mismatch")
    if info.get("size") != SIZE:
        raise FixtureRejected("native_size_mismatch")
    parsed = urlsplit(row["_media"])
    if (unquote(parsed.path.rsplit("/", 1)[-1]).replace("_", " ") != TITLE[5:]
            or parsed.hostname != "upload.wikimedia.org"):
        raise FixtureRejected("native_media_path_mismatch")
    if "ishizaka" not in row["artist"].casefold():
        raise FixtureRejected("native_creator_mismatch")
    return row


class PinnedFixtureAdapter(WikimediaSourceAdapter):
    """Reject any other lookup before contacting the source."""
    native_id = None

    async def _pages(self, params):
        if params != {"titles": TITLE} and (self.native_id is None
                or params != {"pageids": self.native_id}):
            raise FixtureRejected("scope_mismatch")
        pages = await super()._pages({**params, "iiprop": "url|mime|mediatype|size|sha1|extmetadata"})
        row = _pinned_page(pages)
        if self.native_id is not None and row["id"] != self.native_id:
            raise FixtureRejected("native_id_changed")
        self.native_id = row["id"]
        return pages


def validate_range_headers(status, headers, start, length, size):
    end = start + length - 1
    if status != 206:
        raise FixtureRejected("range_http_" + str(status))
    if (headers.get("Content-Range") != f"bytes {start}-{end}/{size}"
            or headers.get("Content-Encoding", "identity").lower() != "identity"
            or headers.get("Content-Length", str(length)) != str(length)):
        raise FixtureRejected("range_contract_mismatch")


async def _range(client, url, start, length, *, size=SIZE):
    """Only exact 206 responses; never follow redirects or read a full file."""
    end = start + length - 1
    async with client.stream("GET", url, headers={"Range": f"bytes={start}-{end}",
            "Accept-Encoding": "identity", "User-Agent": USER_AGENT},
            follow_redirects=False) as response:
        validate_range_headers(response.status_code, response.headers, start, length, size)
        data = bytearray()
        async for chunk in response.aiter_raw(chunk_size=4096):
            data.extend(chunk)
            if len(data) > length:
                raise FixtureRejected("range_body_too_large")
        if len(data) != length:
            raise FixtureRejected("range_body_length_mismatch")
        return bytes(data)


async def qualify_fixture(adapter=None, client=None):
    """Separate native lookup, fresh resolution, FLAC evidence and seek evidence."""
    report = {"scope": SCOPE, "outcome": "failed", "nativeLookup": "not_tested",
              "resolution": "not_tested", "media": "not_tested", "range": "not_tested",
              "devicePlayback": "not_tested"}
    adapter = adapter or PinnedFixtureAdapter()
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=12, trust_env=False, follow_redirects=False)
    stage = "nativeLookup"
    try:
        pages = await adapter._pages({"titles": TITLE})
        row = _pinned_page(pages)
        # Use exact native label as a strict browse request; no full-text search.
        row["file_title"] = TITLE
        candidate = Candidate.from_mapping(row, adapter.source_id, adapter.source_name, adapter.tier)
        request = SearchRequest(TITLE[5:-5], browse=True, strict_identity=True)
        if match_score(request, candidate)[0] < .78:
            raise FixtureRejected("recording_identity_mismatch")
        candidate.duration_seconds = DURATION
        report[stage] = "verified"
        stage = "resolution"
        resolved = await adapter.resolve(candidate)
        # Inherited resolver re-fetches via the pinned adapter; compare the original URL too.
        if resolved.get("url") != row["_media"]:
            raise FixtureRejected("resolved_media_changed")
        report[stage] = "verified"
        stage = "media"
        prefix = await _range(client, resolved["url"], 0, 65536)
        media = inspect_media_prefix(prefix)
        evidence = media_qualification(candidate, media, resolved.get("evidence"))
        if media.get("integrity") != "verified_flac" or evidence.get("status") != "duration_matched":
            raise FixtureRejected("flac_or_duration_not_verified")
        report.update({"media": "verified_flac", "sampleRate": media["sample_rate"],
                       "bitDepth": media["bit_depth"], "channels": media["channels"]})
        stage = "range"
        await _range(client, resolved["url"], 1048576, 16384)
        report.update({"range": "range_supported", "outcome": "qualified_fixture"})
    except FixtureRejected as exc:
        report[stage] = "failed"
        report["failureCode"] = str(exc)
    except Exception as exc:
        report[stage] = "failed"
        report["failureCode"] = type(exc).__name__
    finally:
        if own_client:
            await client.aclose()
    return report
