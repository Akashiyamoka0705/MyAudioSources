# Provider Discovery — Next Candidates (2026-12-19)

## Decision

JioSaavn is excluded from the candidate list because ReChord warns about mismatched recordings. No provider order or production gateway configuration was changed.

## Candidate review

### 1. Confih Hi-Res (Qobuz + Tidal) — not compatible with our ReChord target

Repository: https://github.com/confnameless/confih-addon
Live service: https://bitchord.confih.tech
License: GPL-3.0 (repository metadata); README says no license file is included yet, so reuse rights are unclear and must be resolved with the author.

Documented requirements:
- Own Qobuz or Tidal subscription.
- BitChord 1.9.1+ official Android app.
- Manifest declares `bitchordAuth: true` and server requires official BitChord signed hardware-backed proof. Forks, scripts, and other apps are intentionally rejected with HTTP 401.

This makes the live service unsuitable for ReChord, which is a BitChord fork and does not implement the official BitChord attestation identity. Do not attempt to spoof or bypass that authentication. Self-hosting might avoid the public server's gate only if the upstream software explicitly supports a legitimate user-owned mode, but license/reuse ambiguity and account/provider API requirements remain.

Source: https://github.com/confnameless/confih-addon

### 2. Unknown2077 BitChord FLAC Addon — candidate for isolated research only

Repository: https://github.com/Unknown2077/bitchord-flac-addon
License: GPL-3.0-only
Last pushed: 2026-12-13 (observed during this review).

Documented architecture:
- NetEase, Kuwo, Kugou, and Internet Archive search/resolution.
- Optional Monochrome and PencariMusic sources.
- Binary FLAC STREAMINFO probing, duration-aware matching, fallback chains, and HTTP Range recovery.
- Optional route secret; Cloudflare Worker deployment.

Potential value:
- It has independent catalog paths beyond Muzo/Serein.
- It claims to verify FLAC headers rather than trusting catalogue labels.
- Its strict mode is designed to return only verified native FLAC.

Reasons not to integrate yet:
- GPL-3.0-only would require a deliberate licensing decision before copying or adapting code into MyAudioSources.
- It relies on multiple third-party resolver/mirror endpoints whose authorization, terms, reliability, and long-term availability have not been independently established.
- README claims and unit tests are not evidence that each upstream stream is currently reachable or that a ReChord session can play it.
- Optional Monochrome/Pencari paths are not evidence of a new independent provider.
- No third-party code was executed as part of this review.

Next safe gate: build a clean-room, manual-only probe against the public addon protocol or a separately isolated self-hosted test instance, without deploying it into the production fallback chain. Record per-source search, resolved media host, content type, Range response, and codec verification. Do not download/store full tracks.

### 3. Confih-style user-subscription providers — architecture only

The Qobuz/Tidal pattern returns a short-lived signed CDN URL so audio goes directly from the user's subscribed provider to the player. That architecture is useful, but any implementation must use a supported user-authorized access flow and must not defeat app attestation, subscription controls, DRM, or provider access restrictions.

### 4. User-owned media library — viable but conditional

Repository: https://github.com/rairulyle/bitchord-selfhosted-addon
License: MIT
Supports Plex, Jellyfin, and Subsonic-compatible servers (including Navidrome). It streams original user-owned files and preserves seeking/range support.

This is not a public catalogue and adds no music. It is only useful if the user already runs one of those servers and has a library to connect. Its optional BitChord app-auth issuer is described by the project as unverified; do not enable that feature without independently verifying the issuer. Keep the setup URL and credentials private.

## Current production posture

- Keep Serein as primary and Muzo as last fallback.
- Keep Monochrome excluded from playback.
- Keep JioSaavn excluded.
- Do not add Qobuz/Tidal, Unknown2077, or a self-hosted library adapter to production yet.
- Next implementation task: a manual-only candidate diagnostic for the Unknown2077 multi-source addon, after a focused source and upstream-host review. If it cannot be validated safely without executing untrusted code or violating upstream access rules, stop and document the limitation rather than integrating it.
