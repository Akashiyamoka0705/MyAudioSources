# Offline protocol test harness

## Purpose

The harness validates controlled JSON fixtures for ReChord and BitChord independently. It is a deterministic contract-shape gate, not a live integration test. It does not contact provider URLs, run add-on code, fetch media, or certify playback, rights, or audio fidelity.

## Current protocol evidence

- **BitChord:** the official add-on guide documents a public manifest, `GET /search?q=...` returning a `tracks` array, and `GET /stream/{id}` returning an absolute playable URL plus optional codec/container/quality metadata. Requests are GET. See https://bitchord.kushagrasingh.in/docs.
- **ReChord:** the ReChord upstream-sync policy explicitly preserves an attestation-free `AddonSource.kt` and capability-checked structured metadata in `AddonClient.kt`. This is a separate client profile. The exact ReChord parser contract must be confirmed against its current source and tests before claiming full compatibility. See https://github.com/dabestakoh/ReChord/blob/main/docs/UPSTREAM-SYNC-POLICY.md.

The fixtures currently exercise the conservative shared wire baseline (manifest identity/resources, search tracks, stream URL/metadata). ReChord's fixture explicitly rejects a requirement for BitChord hardware attestation. These fixtures do **not** assert that every BitChord manifest field or every ReChord structured metadata field is identical.

## Run locally

```bash
python scripts/protocol_harness.py --client all
python scripts/protocol_harness.py --client bitchord
python scripts/protocol_harness.py --client rechord
python -m unittest discover -s tests -v
```

## Validated properties

- Manifest identity fields and declared search/stream resources.
- Quality option structure when a quality setting is present.
- Search response contains a tracks array; each track has a non-empty ID and title.
- Optional duration is a non-negative numeric number of seconds.
- Artwork, fallback stream, and resolved media URLs are absolute HTTPS URLs without embedded credentials.
- Stream technical metadata uses expected primitive types; numeric audio properties must be positive.
- Encrypted stream fixtures are rejected.
- ReChord profile remains attestation-free.

## Not yet tested

- Live HTTP status codes, redirects, timeouts, content types, caching, or authentication exchange.
- Client-specific query parameters and exact parser behavior from current ReChord source.
- Stream resolution for real tracks, actual playback, codec truth, lossless/Hi-Res fidelity, content rights, or source ordering/fallback.
- HTTP byte-range support. Range support is an optional media-host capability, not something a JSON fixture can prove; it needs a controlled HTTP server test before being advertised.

## Promotion rule

A passing fixture suite only means the fixture conforms to this conservative baseline. A provider remains unpublished until source provenance, license, security, live manifest/search/stream behavior, both client profiles, rights, and any quality claims are independently checked.
