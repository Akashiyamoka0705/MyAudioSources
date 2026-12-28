# MyAudioSources

MyAudioSources is a source-agnostic audio discovery and delivery project for ReChord and BitChord. It separates provider discovery, recording-identity checks, media evidence, stream delivery, and fallback policy.

## Current status

- The ReChord-compatible gateway is deployed at the configured Render service.
- The current production gateway proxies the existing Serein and Muzo add-ons using provider- and instance-scoped track IDs. Serein remains ahead of Muzo; Muzo remains the last curated fallback.
- The gateway does not execute upstream add-on code or download audio. It resolves provider streams and returns the provider's stream metadata.
- Upstream HTTPS requests are restricted to configured hosts, DNS-validated at connection time, pinned to the validated destination IP, checked using the original TLS hostname, and protected by response-size and timeout limits.
- The discovery engine has separate metadata enrichment, candidate identity checks, evidence ranking, diagnostics, and an explicit adapter registry. It is not yet the production playback route.
- A real ReChord playback/seek test has passed for one Serein alternate stream. This is a single-track/device qualification, not a universal compatibility or lossless guarantee.
- Audius and Internet Archive remain experimental and are not enabled in the production provider registry.

A passing manifest or CI run is not proof of a working stream. Provider qualification requires identity checks, stream resolution, bounded media inspection, and real-app playback testing where applicable.

## Maintenance and repair

Start with the [Instant-first repair runbook](docs/INSTANT-REPAIR-RUNBOOK.md) for escalation triage, targeted offline regression checks, rollback and verification. Existing specialist guides are indexed there.

## Architecture

- `audio_engine/core.py` — candidate identity, version checks, media-evidence ranking, and staged discovery.
- `audio_engine/metadata.py` — metadata-enrichment protocol and MusicBrainz adapter.
- `audio_engine/registry.py` — explicit registration of reviewed source adapters; no dynamic code loading.
- `audio_engine/http_json_adapter.py` — reusable HTTPS JSON adapter for reviewed connectors.
- `audio_engine/media_probe.py` — bounded media-prefix inspection and FLAC STREAMINFO parsing.
- `audio_engine/media_range_probe.py` — bounded non-zero byte-range verification.
- `audio_engine/audius.py` — experimental public-catalog discovery adapter.
- `audio_engine/internet_archive.py` — experimental Internet Archive adapter with conservative rights-metadata filtering.
- `addon_server/app.py` — ReChord-compatible gateway and provider proxy.
- `addon_server/drive_store.py` — optional Google Drive JSON persistence for metadata, reports, and aggregate metrics.
- `catalog/providers.json` — published provider catalog.
- `database/provider-database.template.json` — local seed for the temporary provider database.
- `schemas/` — catalog, database, and adapter configuration contracts.
- `scripts/` — catalog validation, discovery, provider checks, and bounded smoke tests.
- `.github/workflows/` — CI, scheduled monitoring, and manual qualification workflows.

## Local validation

Requires Python 3.11+.

```bash
pip install -r addon_server/requirements.txt
python -m py_compile scripts/*.py addon_server/*.py audio_engine/*.py tests/*.py
python -m unittest discover -s tests -v
python scripts/score_candidates.py
python scripts/provider_validator.py
python scripts/validate_catalog.py
```

GitHub Actions runs these checks on relevant repository changes. Live provider workflows are separate and can fail when an upstream is temporarily unavailable.

## ReChord gateway deployment

Deployment instructions and runtime configuration are in [docs/RECHORD-GATEWAY.md](docs/RECHORD-GATEWAY.md). The Render Blueprint is `render.yaml`.

Runtime provider manifest URLs must be supplied through Render environment variables:
- `SEREIN_ADDON_URL`
- `SEREIN_ALT_ADDON_URL` (optional)
- `MUZO_ADDON_URL`

Never commit private manifest URLs, API keys, OAuth credentials, signed media URLs, or other secrets.

The gateway exposes:
- `/healthz` — process health.
- `/manifest.json` — ReChord add-on manifest.
- `/search` — search through configured providers; optional `provider=serein|muzo` isolates diagnostics.
- `/stream/{track_id}` — resolve the exact provider instance encoded in a search result.
- `/status` — sanitized provider, database, and aggregate health information.
- `/agent/heartbeat` — optional authenticated local-agent health ingestion.
- `/agent/status` — coarse read-only local-agent heartbeat status.

## Optional Google Drive persistence

Drive stores provider metadata, temporary discovery records, reports, and aggregate metrics only. It must not store media, signed stream URLs, private manifest URL values, or OAuth credentials. Live playback does not depend on Drive. See [docs/DRIVE-STORAGE.md](docs/DRIVE-STORAGE.md).

## Safety and quality boundaries

- Do not bypass DRM, authentication, anti-bot controls, geographic restrictions, subscription requirements, or other access restrictions.
- Do not scrape or repurpose catalog services in ways their terms prohibit, and do not use restricted catalogs as general ML training data.
- Provider-declared codec, sample rate, bit depth, bitrate, and quality labels are claims until independently verified.
- A FLAC header/STREAMINFO check does not prove full-file integrity or lossless provenance.
- Bounded byte-range support is transport evidence, not proof of accurate timeline seeking.
- Experimental providers stay out of production until identity, legal/use eligibility, reliability, and ReChord compatibility gates are satisfied.
- Keep the working production fallback order stable unless a provider has passed the required qualification gates.

## Project roadmap

See [docs/DISCOVERY-ENGINE-ROADMAP.md](docs/DISCOVERY-ENGINE-ROADMAP.md) for completed milestones, known integration gaps, source eligibility, and release gates. See [docs/PUBLIC-RELEASE-CHECKLIST.md](docs/PUBLIC-RELEASE-CHECKLIST.md) for the automated and manual conditions that must be satisfied before public beta. Real-device ReChord playback evidence is recorded using [the playback qualification procedure](docs/RECHORD-PLAYBACK-QUALIFICATION.md) and [the manual evidence template](reports/manual-rechord-playback-template.json).
