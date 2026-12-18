# MyAudioSources

A curated, machine-validated provider catalog for ReChord and BitChord.

## Project status

This is the initial safety-first scaffold. The catalog is intentionally empty until providers have been independently verified. A healthy manifest endpoint does **not** prove that search, stream resolution, playback, compatibility, or audio quality claims work.

## Goals

- Discover candidate providers from documented, attributable sources.
- Track ReChord and BitChord compatibility independently.
- Validate metadata and provenance before publication.
- Monitor declared HTTPS manifests without executing provider code.
- Keep changes reviewable, versioned, and reversible.

## Repository layout

- \`catalog/providers.json\` — published provider catalog.
- \`schemas/provider.schema.json\` — provider record contract.
- \`scripts/validate_catalog.py\` — deterministic catalog validation.
- \`scripts/healthcheck.py\` — conservative manifest availability check.
- \`.github/workflows/\` — CI and scheduled maintenance.
- \`docs/OPERATIONS.md\` — security and operating model.

## Local validation

Requires Python 3.11+.

\`\`\`bash
python scripts/discover_candidates.py
python scripts/validate_catalog.py
python scripts/healthcheck.py --catalog catalog/providers.json
\`\`\`

## AI setup (optional)

Add a GitHub Actions repository secret named `GEMINI_API_KEY`. The scheduled discovery workflow uses Gemini 3.5 Flash-Lite to assess only public candidate metadata. If the secret is absent or the API is unavailable, AI triage is skipped or marked unavailable; deterministic discovery and validation continue. See [docs/OPERATIONS.md](docs/OPERATIONS.md) for limits and privacy boundaries.

## Automation boundary

Automation may discover candidates and propose metadata updates. This scaffold does not run third-party provider code, access user credentials, or certify playback or lossless quality. Add provider-specific integration tests and isolated execution before enabling any code-generation or repair pipeline.

## Offline protocol test harness

Run `python scripts/protocol_harness.py --client all` for fixture validation and `python scripts/protocol_harness.py --client rechord --http-smoke` for loopback-only HTTP checks. The harness never contacts public providers or executes add-on code. Passing tests are not proof of Kotlin-client compatibility or playback. See [docs/PROTOCOL-TESTING.md](docs/PROTOCOL-TESTING.md).


## Media transport fixture gate

Run `python scripts/media_transport.py --loopback-smoke` for controlled local byte-range, redirect, expiry/denial, unavailable-media, and invalid-range scenarios. The probe refuses non-loopback URLs and keeps fixture redirects on loopback. HTTP range support is not proof of actual player seeking or audio fidelity. See [docs/MEDIA-TRANSPORT-TESTING.md](docs/MEDIA-TRANSPORT-TESTING.md).


## Provider reliability and fallback simulation

Run `python -m unittest discover -s tests -p 'test_reliability_harness.py' -v` to test deterministic primary/backup selection, bounded retries, timeout and HTTP failure classes, cooldown expiry, and ReChord/BitChord state isolation. This is an offline policy simulation with synthetic outcomes; it has no network client and does not alter the provider catalog. See [docs/RELIABILITY-TESTING.md](docs/RELIABILITY-TESTING.md).


## Evidence-led candidate quality scoring

Run `python scripts/score_candidates.py` to generate `catalog/quality_scores.json`. ReChord and BitChord are assessed separately; unknown evidence stays unknown, security/license hard gates block candidates, and no provider is automatically ranked, approved, or published. Generic fixtures and synthetic tests do not count as provider-specific validation. See [docs/QUALITY-SCORING.md](docs/QUALITY-SCORING.md).


## Allowlisted provider endpoint validation

Live endpoint checks use only manually reviewed exact HTTPS hosts in `catalog/validation_targets.json`. Private Serein manifest URLs are supplied through the `SEREIN_ADDON_URL` GitHub Actions secret and are never written to the repository or report. Run `python scripts/provider_validator.py --live`. Redirects, private/non-global DNS, oversized responses and non-JSON bodies are refused. Returned media URLs are never fetched, and no add-on code is executed. See [docs/PROVIDER-VALIDATION.md](docs/PROVIDER-VALIDATION.md).


## ReChord gateway (deployment preview)

A ReChord-compatible HTTP gateway is implemented in `addon_server/`. It exposes `/manifest.json`, `/search`, and `/stream/{id}`, with provider-isolated track IDs and independent upstream availability. Deployment instructions and the Render Blueprint are in [docs/RECHORD-GATEWAY.md](docs/RECHORD-GATEWAY.md). The service is not publicly deployed yet; a Render service and runtime secrets must be configured before an installable URL exists.
