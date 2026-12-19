# Audio source engine

## Product direction
MyAudioSources is a source-agnostic audio discovery and delivery engine, not a fixed list of provider integrations. The provider catalog is a curated fallback and compatibility registry, not the discovery universe.

## Search and selection order
1. Discovery adapters search independently reviewed, dynamic source connectors.
2. Candidate verification resolves each result and performs bounded media checks before selection.
3. Curated adapters (currently Serein and Muzo) are queried only when discovery has no suitable verified match.
4. Last-resort adapters may include YouTube Music and, only if a legitimate full-track playback route exists, Spotify.

A stage advances only when it has no candidate meeting both the identity threshold and minimum streaming-evidence threshold. Identity confidence is a hard eligibility gate (default match score 0.78, with contradictory valid ISRCs and metadata conflicts rejected). Among identity-qualified candidates, measured media evidence ranks first, HTTP Range/seek capability breaks ties, then identity score, duration availability, and stable source identifiers. Range support is a transport advantage, not proof of better codec quality; a verified stream that ignores Range remains eligible, but cannot be assumed to support seeking. Provider-declared codec, quality, sample rate, bit depth, file extension, and marketing labels are claims—not measurements.

## Candidate identity
When both sides provide valid ISRCs, reject a direct mismatch; an exact ISRC is strong evidence but still check for severe title, artist, duration, or version contradictions. Otherwise compare normalized title and artist, with duration as a disambiguation signal. Never select solely by similar title. Ambiguous matches should remain unresolved.

## Integrity and quality evidence
- verified_flac: FLAC container and STREAMINFO read from actual media bytes.
- verified_lossy: a supported lossy codec/container identified from actual bytes.
- valid_media_container: container signature known, codec/quality details unknown.
- range_supported: bounded HTTP byte-range behavior works; transport evidence only.
- stream_url_unverified: resolver returned a URL, but media bytes were not inspected.

FLAC bit depth and sample rate may be reported only when extracted from STREAMINFO. A FLAC header does not prove the whole file is uncorrupted or genuinely lossless; it may be transcoded. Full integrity requires bounded decode/check or trusted provenance. Sustained playback and seeking require client-level tests.

## Adapter boundary
Adapters are separate reviewed modules implementing search(request) and resolve(candidate). `audio_engine/registry.py` registers these adapters explicitly in-process; it never imports module names from configuration or executes downloaded code. Adapter searches, resolutions and probes have bounded timeouts, and each adapter is capped at 20 results per request. The engine does not load arbitrary repository code, infer executable endpoints from README files, or forward credentials to dynamic URLs. New adapters are added as reviewed code updates. Discovery can recommend candidates, but cannot auto-install or activate them.

## Spotify and YouTube Music
Spotify metadata/search access is not equivalent to a full-track stream. Spotify is eligible only if a legitimate supported playback integration returns playable audio under applicable account/platform terms. Preview clips do not qualify as full-track matches. YouTube Music is last resort and undergoes the same identity, transport, and media-byte checks.

## Current implementation boundary
audio_engine/core.py provides provider-neutral request/candidate models, matching, evidence ranking, and staged fallback orchestration. audio_engine/media_probe.py adds a bounded HTTPS range probe that reads at most 64 KiB, rejects non-public hosts and unsafe redirects, pins each HTTPS connection to the exact public IP address validated at connect time (preserving hostname TLS verification/SNI), disables environment proxies, and identifies media signatures/FLAC STREAMINFO from actual bytes. This is basic payload evidence, not a full-file checksum/decode or proof of source provenance. The system still needs reviewed live source adapters before it can perform broad live discovery. Integrate with the ReChord gateway only after those layers pass CI and controlled live tests.


## Generic HTTP/JSON adapter

`audio_engine/http_json_adapter.py` provides a reusable adapter for documented APIs that expose a conventional JSON search endpoint and a separate track-resolution endpoint. A trusted application config supplies exact API and media host allowlists, endpoint paths, query parameter names, response JSON paths, and field mappings. API credentials are referenced only by environment-variable name and are attached only to API requests; they are never forwarded to the resolved media host.

The adapter rejects non-HTTPS endpoints, credentials embedded in URLs, unapproved hosts, absolute or traversal endpoint paths, and redirects. It caps search results at 20 and streamed JSON responses at 1 MiB. Media URLs returned by a resolver must match the configured media-host allowlist, then still pass the separate bounded media probe. The config contract is documented in `schemas/http-json-source-adapter.schema.json`.

This generic adapter is intentionally not a universal scraper. APIs with unusual authentication, pagination, signed-request schemes, anti-abuse controls, or non-JSON protocols need a dedicated reviewed adapter. Do not use it to bypass access controls or to guess undocumented endpoints. No live source is configured by this module yet; adding one requires public API documentation, terms/authorization review, endpoint allowlisting, tests, and controlled playback validation.


## Audius discovery adapter

`audio_engine/audius.py` implements a dedicated connector for Audius' documented REST API. It searches `GET /v1/tracks/search`, maps track/artist/duration/ISRC metadata, excludes tracks explicitly marked stream-gated or unlisted, and resolves public tracks through the documented `GET /v1/tracks/{track_id}/stream` endpoint. An optional `AUDIUS_API_KEY` environment variable is supported for API rate limits; read-only endpoints are documented as usable without credentials.

Audius' public stream endpoint is documented as MP3. It is a discovery/standard-stream source, not a lossless source. The adapter's codec label is declared metadata only; the engine still needs a successful bounded media probe. The adapter does not sign gated requests, perform OAuth on a user's behalf, or bypass access controls. A manual smoke test is available with `python scripts/audius_smoke_test.py --query "artist or track"`; it prints metadata and bounded probe results, never signed URLs. The adapter is not registered in production or the ReChord gateway yet.


## Internet Archive last-resort adapter

`audio_engine/internet_archive.py` uses the public Advanced Search API for audio items and the public Item Metadata Read API for file inspection. It selects only an accessible original audio file, prefers an original FLAC when available, and builds the canonical `https://archive.org/download/{identifier}/{filename}` URL. The common bounded media probe still has to verify the actual returned bytes.

Rights and access are conservative gates: restricted/private items are rejected, and automatic playback is limited to metadata explicitly identifying a small allowlist of public-domain, CC0, CC BY, or CC BY-SA licenses. Unknown rights and noncommercial-only licenses are rejected. Metadata is uploader-supplied and is not a legal guarantee; callers remain responsible for respecting item terms and applicable law. The adapter does not use account cookies, bypass borrow/checkout controls, or download full files.

The adapter is classified as `last_resort` and is not registered in production. A manual smoke workflow is available at `.github/workflows/manual-internet-archive-smoke-test.yml`; it searches and probes at most five candidates, reads no more than the media probe's bounded prefix, and uploads a sanitized short-lived report. A passing smoke test demonstrates API/file reachability and basic media signatures only—not sustained playback, complete integrity, or production readiness.


## Metadata enrichment (not a playback source)

`audio_engine/metadata.py` defines a separate metadata-only enrichment contract and a MusicBrainz recording adapter. The adapter supports recording search and ISRC lookup, maps artist/release/duration/ISRC metadata, uses a descriptive User-Agent, caps responses/results, rejects redirects, and uses a process-wide asynchronous request gate to serialize all adapter instances to no more than one request per second per event loop. It returns `MetadataRecord` objects with no stream URL or media-quality claim. MusicBrainz use is subject to its API rate limits and service terms; the current public service is free for non-commercial use, while commercial use requires the applicable plan. This adapter is not registered as an audio provider and cannot trigger playback.


## Optional metadata enrichment during candidate evaluation

`find_best_audio(..., metadata_enricher=...)` can accept a metadata-only adapter such as `MusicBrainzMetadataAdapter`. After resolving and probing source candidates, the engine enriches a bounded shortlist (up to five candidates per source) using ISRC lookup where available or a title/artist recording query otherwise. Metadata failures are recorded as `unavailable` and do not take down playback discovery. A contradictory metadata result is recorded and makes that candidate ineligible; metadata enrichment never changes its stream URL or provider-declared media fields.

The corroboration helper prefers matching ISRCs but checks for gross title/artist/duration contradictions. It also avoids silently matching live, remix, remaster, acoustic, instrumental, demo, karaoke, radio-edit, extended, sped-up, slowed, mono/stereo, orchestral, a cappella, and clean/explicit variants to a different version. When an album is supplied, it records whether MusicBrainz lists an exact release-title match and captures the matching release ID, release-group ID, date, country, status, and media formats. A missing release title is not treated as a recording mismatch: compilations, regional editions, and incomplete catalog coverage can legitimately differ. This is deliberately conservative: ambiguous metadata is not a reason to substitute a recording.

`CachedMetadataEnricher` provides a bounded process-local LRU/TTL cache keyed by metadata source, lookup type, normalized query, and result limit. Positive results expire after seven days; empty results after fifteen minutes. It stores only metadata records in memory—no stream URLs, credentials, or media bytes. Reuse one cache wrapper instance across searches to benefit from caching. Concurrent identical lookups are coalesced into one in-flight request, preventing parallel candidate checks from stampeding the metadata API. This is deliberately not a persistent cross-worker cache. The adapter now shares a process-wide request gate across all adapter instances in one worker process and event loop. MusicBrainz requires no more than one request per second per application and a meaningful User-Agent; multi-worker deployments still need a distributed/shared limiter across worker processes before enabling live enrichment at scale. See the [official API requirements](https://musicbrainz.org/doc/MusicBrainz_API).


## DNS rebinding protection

The media probe resolves and validates public IP addresses, then its custom HTTPS connection connects directly to the exact validated socket address while retaining the original hostname for TLS verification and SNI. It does not perform a second DNS lookup between validation and connection, and environment proxy settings are disabled so a proxy cannot bypass the pinned connection path. Redirect targets are independently validated and pinned when their connections are opened.


## Distributed MusicBrainz rate limiting

The metadata adapter supports an optional Redis-backed distributed gate. Configure `MUSICBRAINZ_REDIS_URL` with an authenticated `rediss://` endpoint on the service deployment. Every worker uses an atomic Lua reservation based on Redis server time, so simultaneous processes share the same one-request-per-second schedule. The reservation key is namespaced as `myaudiosources:musicbrainz:next-request`; use a dedicated Redis database or configure key namespacing if multiple independent applications share the same Redis instance. Redis errors fail closed before the MusicBrainz HTTP request is sent. If the variable is absent, the process-local event-loop gate remains active; that mode is suitable only while the deployment has one worker/process. Do not use Google Drive as a distributed lock: its file API does not provide the atomic compare-and-set semantics needed for a reliable rate limiter.


## Per-source discovery diagnostics

`find_best_audio()` now returns a sanitized `sourceDiagnostics` array alongside the selected candidate (or no-match result). Each attempted adapter reports its source ID/name and tier, search-result and candidate counts, resolved-stream count, probe attempts/failures, resolution failures, eligible/rejected counts, and categorized rejection reasons. Adapter-level search failures are represented by a status and exception type; raw exception messages, stream URLs, signed query parameters, credentials, and media bytes are never copied into the report.

The statuses distinguish `search_error`, `no_candidates`, `no_eligible_match`, and `matched`. Resolution and media-probe failures are counted separately so a provider API outage is not confused with a dead CDN URL or an unverified media payload. Diagnostics are observational only: they do not change source-tier order, eligibility thresholds, candidate ranking, provider cooldowns, or production gateway routing. They are intended for manual/controlled diagnostics and should be reviewed for privacy before any external report is shared.
