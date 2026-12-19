# MyAudioSources

A source-agnostic audio discovery and delivery engine for ReChord and BitChord. It searches modular source adapters, evaluates recording identity and measured audio evidence, then falls back to curated providers only when broad discovery has no suitable verified match.

## Project status

The ReChord gateway is deployed and has user-confirmed Muzo search, stream-resolution, and playback tests. Provider discovery and publication remain safety-gated: a healthy manifest does not prove search, stream resolution, playback, compatibility, or audio quality.

## Goals

- Discover candidate providers from documented, attributable sources.
- Track ReChord and BitChord compatibility independently.
- Validate metadata and provenance before publication.
- Monitor declared HTTPS manifests without executing provider code.
- Keep changes reviewable, versioned, and reversible.
- Use Google Drive optionally for temporary discovery records and metrics, without making live playback depend on Drive.

## Repository layout

- catalog/providers.json — published provider catalog.
- database/provider-database.template.json — initial temporary provider database seed.
- schemas/provider-database.schema.json — temporary database record contract.
- audio_engine/core.py — provider-neutral candidate matching, evidence ranking, and staged fallback orchestration.
- audio_engine/registry.py — explicit registration of reviewed source adapters; no dynamic code loading.
- audio_engine/http_json_adapter.py — reusable, host-pinned JSON API adapter for reviewed connectors.
- audio_engine/audius.py — Audius public-catalog discovery adapter; gated/unlisted tracks excluded.
- schemas/http-json-source-adapter.schema.json — trusted configuration contract for compatible JSON APIs.
- audio_engine/media_probe.py — bounded media-byte inspection and FLAC STREAMINFO extraction.
- docs/AUDIO-SOURCE-ENGINE.md — source discovery, integrity, quality, and fallback architecture.
- addon_server/drive_store.py — optional Google Drive OAuth/JSON storage adapter.
- scripts/sync_drive_cache.py — optional scheduled snapshot sync to Google Drive.
- docs/DRIVE-STORAGE.md — Drive setup, retention and safety policy.
- schemas/provider.schema.json — published provider record contract.
- scripts/validate_catalog.py — deterministic catalog validation.
- scripts/audius_smoke_test.py — manual bounded Audius search/stream probe; no media downloads.
- scripts/healthcheck.py — conservative manifest availability check.
- .github/workflows/ — CI and scheduled maintenance.

## Local validation

Requires Python 3.11+.

```bash
python scripts/discover_candidates.py
python scripts/validate_catalog.py
python scripts/healthcheck.py --catalog catalog/providers.json
python -m unittest discover -s tests -v
```

## Google Drive temporary database

Drive is an optional persistence adapter for provider metadata, candidate snapshots, reports, and aggregate metrics. It does not store media, signed stream URLs, OAuth credentials, or private manifest URL values. Configure the GOOGLE_DRIVE_* environment variables only after following docs/DRIVE-STORAGE.md. Cleanup is dry-run by default. The scheduled discovery workflow can sync the seed provider database, candidate snapshots, and quality metrics to Drive when the four GOOGLE_DRIVE_* GitHub Actions secrets are configured. Render can separately use the same credentials for gateway-side persistence. Live search and playback do not depend on Drive.

## AI setup

Add GEMINI_API_KEY as a GitHub Actions repository secret. The scheduled discovery workflow uses Gemini to assess only public candidate metadata. If the secret is absent or the API is unavailable, deterministic discovery and validation continue. See docs/OPERATIONS.md for limits and privacy boundaries.

## Automation boundary

Automation may discover candidates and propose metadata updates. It does not run third-party provider code, access user credentials, or certify playback or lossless quality. Generated changes must pass deterministic validation before publication.

## Audio source engine foundation\n\nThe initial provider-neutral engine is in place. It defines a modular adapter contract, compares candidates using ISRC/title/artist/duration, and ranks only candidates with a stream URL plus measured transport or media evidence. Resolver-declared quality labels are kept separate from measured evidence. Live source adapters and the bounded media-byte verifier are the next implementation stages; this foundation is not yet wired into production playback.\n\n## ReChord gateway

A ReChord-compatible HTTP gateway is implemented in addon_server/. It exposes /manifest.json, /search, and /stream/{id}, with provider-isolated track IDs. Deployment instructions are in docs/RECHORD-GATEWAY.md.


- audio_engine/internet_archive.py — conservative Internet Archive public-audio fallback adapter; restricted items and unknown/non-permissive rights are excluded.
- scripts/internet_archive_smoke_test.py — manual bounded Internet Archive search and stream probe.
