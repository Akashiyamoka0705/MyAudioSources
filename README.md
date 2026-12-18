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

## Automation boundary

Automation may discover candidates and propose metadata updates. This scaffold does not run third-party provider code, access user credentials, or certify playback or lossless quality. Add provider-specific integration tests and isolated execution before enabling any code-generation or repair pipeline.
