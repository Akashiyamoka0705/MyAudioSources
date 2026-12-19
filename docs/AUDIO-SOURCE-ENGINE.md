# Audio source engine

## Product direction
MyAudioSources is a source-agnostic audio discovery and delivery engine, not a fixed list of provider integrations. The provider catalog is a curated fallback and compatibility registry, not the discovery universe.

## Search and selection order
1. Discovery adapters search independently reviewed, dynamic source connectors.
2. Candidate verification resolves each result and performs bounded media checks before selection.
3. Curated adapters (currently Serein and Muzo) are queried only when discovery has no suitable verified match.
4. Last-resort adapters may include YouTube Music and, only if a legitimate full-track playback route exists, Spotify.

A stage advances only when it has no candidate meeting both the identity threshold and minimum streaming-evidence threshold. Results are ranked by measured media evidence first, then identity match. Provider-declared codec, quality, sample rate, bit depth, file extension, and marketing labels are claims—not measurements.

## Candidate identity
Use ISRC equality when both sides provide it. Otherwise compare normalized title and artist, with duration as a disambiguation signal. Never select solely by similar title. Ambiguous matches should remain unresolved.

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
audio_engine/core.py provides provider-neutral request/candidate models, matching, evidence ranking, and staged fallback orchestration. audio_engine/media_probe.py adds a bounded HTTPS range probe that reads at most 64 KiB, rejects non-public hosts and unsafe redirects, and identifies media signatures/FLAC STREAMINFO from actual bytes. This is basic payload evidence, not a full-file checksum/decode or proof of source provenance. The system still needs reviewed live source adapters before it can perform broad live discovery. Integrate with the ReChord gateway only after those layers pass CI and controlled live tests.
