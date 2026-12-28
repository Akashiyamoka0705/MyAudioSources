# Offline protocol test harness

## Purpose and safety boundary

The harness validates controlled JSON fixtures for ReChord and BitChord independently. Its HTTP integration test binds only to loopback (127.0.0.1), serves local canned responses, and never contacts public provider endpoints. It does not run add-on code, fetch media, or make provider requests.

It is a **contract test**, not a certification of the Android client's Kotlin implementation. Client-specific expected behavior is transcribed from the current ReChord source and should be re-audited when that source changes.

## Source-grounded ReChord profile

The current ReChord implementation was inspected in:

- `app/src/main/java/com/music/bitchord/data/sources/addon/AddonClient.kt`
- `app/src/main/java/com/music/bitchord/data/sources/addon/AddonModels.kt`
- `app/src/main/java/com/music/bitchord/data/sources/AddonSource.kt`
- `app/src/test/java/com/music/bitchord/SourcesTest.kt`

The upstream-sync policy states that ReChord keeps an attestation-free `AddonSource.kt` and capability-checked structured metadata in `AddonClient.kt`: https://github.com/dabestakoh/ReChord/blob/main/docs/UPSTREAM-SYNC-POLICY.md.

The fixture profile now reflects these confirmed behaviors:

- `/manifest.json` is a best-effort description. Missing or empty `resources` is inconclusive; ReChord probes `/search`. When resources are declared, `search` is required; `stream` is not, because a search row may contain `streamURL`.
- Search is `GET /search?q=...`. `title` and `artist` hints are sent only when manifest `searchMetadata` is boolean true, each trimmed and limited to 200 characters. The query parameter is `q`, not `query`.
- Rows may carry `artworkURL` or `albumArtworkURL`, optional numeric `duration` in seconds, `audioModes`, `audioMode`, `atmos`, and a direct `streamURL`. Rows with blank IDs or titles are filtered before being offered.
- Stream lookup is `GET /stream/{id}`, with the ID encoded as a single path segment. A stream answer can use aliases including `codec/fileCodec`, `container/containerFormat`, `manifest/mediaType`, `quality/streamQuality/audioQuality`, and `mimeType`.
- `encrypted` accepts a boolean or string. False/none means unencrypted; other values are rejected by the stream model.
- Legacy `bitchordAuth` fields do not cause ReChord to send device-attestation headers. Custom add-ons may still return ordinary 401/403 access denials.
- A missing URL in a stream response is a miss; `error` may carry diagnostic text.

These facts are reflected in fixtures and negative/positive tests. The Python harness deliberately does not claim to implement every Kotlin parser nuance.

## P1-N4 / P1-N5 source review

See [client delivery and ranking decision](P1-SEARCH-DELIVERY-AND-RANKING.md)
for the current one-response client contract, bounded browse behavior,
permitted metadata-source review and deferred popularity integration gates.
No new pagination or popularity fields are exposed in the add-on protocol.

## BitChord profile

BitChord is kept as a separate target. Its public add-on guide documents a manifest, search response with a `tracks` array, and stream resolution endpoint: https://bitchord.kushagrasingh.in/docs. The current BitChord client model also confirms:

- `resources` is decoded as an array of strings; unknown labels are ignored rather than treated as executable capabilities.
- An empty resource list is inconclusive/playable; if resources are declared, `search` must be present. A `stream` declaration is not mandatory because a track row may carry `streamURL`.
- Settings are read from the separate top-level `settings` array. A `settings` string inside `resources` is redundant/mislabelled, but the client tolerates it. The validator now mirrors that behavior instead of rejecting the whole manifest.
- The fixture validator still checks that resource entries are non-empty strings and that a non-empty declared resource set includes `search`.

ReChord-specific exceptions must not silently become assumptions about BitChord.

## Run locally

```bash
python scripts/protocol_harness.py --client all
python scripts/protocol_harness.py --client rechord --http-smoke
python -m unittest discover -s tests -v
```

## Controlled HTTP smoke test

The loopback-only server verifies:

- GET methods and JSON Accept headers.
- Search query encoding, including non-ASCII and reserved characters.
- Optional title/artist hints.
- Track IDs encoded as one path segment.
- No legacy BitChord device-attestation headers are sent.

The smoke test validates the expected wire contract and URL-building behavior in this harness; it does not instrument the Android OkHttp client.

## Not yet certified

- Live endpoint behavior, redirects, auth configuration, timeouts, retry/backoff and rate limiting against real providers.
- Actual Kotlin parser behavior under instrumented tests in the ReChord Android project.
- Stream URL fallback and real media-host behavior under expiry, HTTP Range, redirects, and byte-range responses.
- Playback, codec truth, measured lossless/Hi-Res fidelity, rights, or source ranking/fallback.

## Promotion rule

Passing fixtures and loopback tests do not approve a provider. A provider remains unpublished until source provenance, license, security, live manifest/search/stream behavior, client compatibility, rights, and any quality claims are independently checked.
