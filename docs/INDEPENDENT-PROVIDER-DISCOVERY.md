# Independent Provider Discovery — 2026-12-19

## Executive result

No newly reviewed third-party repository is approved for direct production integration yet.

The most relevant candidate found is `divyanshxyz/bitchord-addon` (MIT), a BitChord-compatible server that combines a local FLAC directory, an optional Navidrome/Subsonic library, JioSaavn search/stream fallback, and Tidal metadata lookup. Its architecture contains reusable ideas, but its current implementation has material audio-metadata correctness problems. Do not fork or deploy it as-is.

Repository: https://github.com/divyanshxyz/bitchord-addon

## Compatibility

- BitChord's addon protocol uses `GET /manifest.json`, `GET /search?q=...`, and `GET /stream/{id}`.
- ReChord's current `AddonClient` uses the same manifest/search/stream model and explicitly documents that custom addons do not need BitChord device attestation. Its client can still receive normal HTTP 401/403 from a service that requires separate authorization.
- The candidate declares `search` and `stream`, and uses the expected track fields and stream response shape. It is therefore structurally compatible with the shared addon protocol, subject to an actual app-level test.
- BitChord 1.9.1 offers optional addon attestation. The candidate does not implement it. That does not inherently prevent use, but BitChord may label the addon outdated; ReChord intentionally retains its attestation-free custom-addon path.

References:
- BitChord addon protocol: https://bitchord.kushagrasingh.in/docs
- ReChord addon implementation: https://github.com/dabestakoh/ReChord/blob/main/app/src/main/java/com/music/bitchord/data/sources/AddonSource.kt
- ReChord addon client: https://github.com/dabestakoh/ReChord/blob/main/app/src/main/java/com/music/bitchord/data/sources/addon/AddonClient.kt
- ReChord sync policy: https://github.com/dabestakoh/ReChord/blob/main/docs/UPSTREAM-SYNC-POLICY.md

## Source-level audit

### Useful architecture

- Local FLAC library scanning and embedded metadata/artwork extraction.
- Direct FLAC file serving with HTTP Range support.
- Optional Navidrome/Subsonic search and stream bridge.
- JioSaavn search and stream resolution as a broad-catalog fallback.
- Manifest quality settings and lossless-output gate.

These are architectural patterns worth considering for a separate, clean implementation. The local FLAC and Subsonic portions are user-library infrastructure, not a new public music catalogue.

### Blocking correctness issues

1. **JioSaavn is falsely advertised as lossless.** In `src/saavn.ts`, a `quality=lossless` search result is labelled `format: flac` and `audioQuality: LOSSLESS`. The resolver later returns `format: mp4`, `codec: aac`, `container: mp4`, while its lossless branch still labels the stream 16-bit/44.1 kHz and sets a lossless-sized bitrate. This is lossy AAC, not FLAC.
2. **Tidal search rows are not backed by Tidal playback.** `src/tidal.ts` marks Tidal search results as FLAC/LOSSLESS, but `src/index.ts` resolves a Tidal track by searching JioSaavn and streaming the first Saavn match. The metadata source and audio source differ, and the returned audio can be lossy.
3. **Atmos metadata can be fabricated.** The Tidal metadata's Atmos flag is copied onto the JioSaavn stream response even though the resolved Saavn media is not thereby proven to be Dolby Atmos.
4. **Subsonic stream metadata is hard-coded.** `src/subsonic.ts` always reports FLAC, 16-bit/44.1 kHz and a fixed bitrate, although the search path accepts non-FLAC suffixes and the actual server stream format may vary.
5. **Tests do not validate real playback or metadata truth.** `src/test.ts` checks the bundled sample file's metadata and only checks that Saavn search returns results. It does not verify that a Saavn stream is actually FLAC, nor does it validate stream bytes, content type, or codec.
6. **Operational hardening is incomplete.** The visible server code enables permissive CORS, exposes a POST rescan route without authentication, and does not implement the current optional BitChord addon-auth verifier. The Range parser also needs stricter validation before public deployment.

These findings are based on static source inspection only; the third-party project was not executed.

## JioSaavn candidate

The underlying `sumitkolhe/jiosaavn-api` project is MIT-licensed and documents a self-hostable unofficial API with Cloudflare Workers and Vercel deployment options:
https://github.com/sumitkolhe/jiosaavn-api

It is a plausible **lossy catalogue expansion** candidate, not a lossless provider. Before adding it, MyAudioSources must independently test search, stream resolution, final media URL, actual response content type/codec, byte delivery, range support, and sustained playback. Never label a Saavn AAC/MP4 stream as FLAC or LOSSLESS.

The MIT license covers the API code; it does not grant rights to JioSaavn's catalogue or media. Check the service's terms and applicable rights before public redistribution or deployment.

## Decision

- Do not fork or deploy `divyanshxyz/bitchord-addon` as-is.
- Do not integrate its Tidal-to-Saavn path or its lossless claims.
- Consider a clean, narrowly scoped JioSaavn provider adapter only after independent live stream verification. It must advertise the actual codec/container/quality returned by the media endpoint.
- Consider a separate optional Navidrome/Subsonic connector only if the user chooses to connect a personally controlled server/library. Keep it isolated from public-provider fallback and never log credentials or tokenized stream URLs.
- Keep current provider order unchanged: Serein first, Muzo last. No new provider enters production until it passes provider-level checks and a real ReChord playback test.

## Next validation gates

1. Probe the official/unofficial JioSaavn API without downloading or storing media; record sanitized search and stream-resolution results.
2. If a stream URL is returned, validate only permitted public response metadata and a small bounded byte-range sample; verify actual codec/container rather than trusting API labels.
3. Add a manual ReChord-compatible contract test for manifest, search, stream JSON, HTTPS media URL, codec/container consistency, and range support.
4. Require a real ReChord playback test before production ordering changes.
