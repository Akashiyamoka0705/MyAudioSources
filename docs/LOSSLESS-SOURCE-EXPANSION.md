# Authorized lossless discovery expansion

## Wikimedia Commons

An isolated Discovery-only adapter queries the official Wikimedia Commons
Action API with a small bounded result count. The initial version accepts
only original native FLAC files carrying explicit CC0 dedication metadata,
no listed restrictions, a creator credit and matching recording title.
It excludes Public Domain Mark-only files (jurisdictional recording rights
may differ), attribution-dependent licenses pending client attribution UI,
media wrappers and alternate/transcoded assets. Search returns no raw media
URL; resolution re-fetches the primary file metadata by numeric page ID
and rechecks identity, license and original HTTPS host. The independent
media and range probes still determine actual integrity and seek support.
A declared FLAC format without a verified FLAC header is rejected.
No new local/Drive records are written. No change to the root gateway.

Wikimedia is a general file repository, not an official mainstream
commercial recording catalog. Creator credit is not proof of label/artist
endorsement, and a CC0 declaration cannot independently guarantee rights
ownership. Album/ISRC-specific requests are excluded and duration must
match when supplied. This is intentionally a narrow source adapter.

The live workflow tests two published CC0 examples, including the
Goldberg Variations recording on Commons. It reports only integrity,
sample rate, bit depth, range evidence and whether search recovered the
same page ID; it never logs media URLs. A server range test is not actual
ReChord playback or seeking.

API documentation:
- https://www.mediawiki.org/wiki/API:Imageinfo
- https://www.mediawiki.org/wiki/API:Search
- https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines

## Openverse (future lead aggregation)

Openverse indexes open-licensed and public-domain audio across several
repositories. Its own documentation warns that individual licensing and
attribution must be independently verified. Treat results as discovery
leads, not playable URLs; independently validate the originating catalog,
recording identity, original file rights and media bytes. Anonymous quotas
and pagination restrictions must be respected. No scraping or arbitrary
host probing. No direct Openverse stream adapter is enabled here.

https://openverse.org/about
https://api.openverse.org/v1/

## Jamendo (staging adapter; pending prerequisites)

The official tracks API supports FLAC streaming as a requested format.
Production activation requires an application-specific client ID, agreement
to the API terms and a client attribution/backlink path per recording.
Free API use is limited to non-commercial purposes; commercial use requires
appropriate permission. No test credential is used in production, no
download endpoint is used to evade streaming permissions, and no permanent
Jamendo media/cache ingestion is authorized. Integration should be
activated only after the user confirms these prerequisites.

`audio_engine/jamendo.py` now contains an isolated, disabled-by-default
staging adapter. Even explicit authorized-test configuration does not enable
it in the source registry. All current tests use synthetic fixtures and
make no live Jamendo requests. It requests only the documented `audio`
stream in FLAC format (not the download field), uses a small result limit,
rejects unreviewed URL shapes, revalidates native track ID, recording
identity, duration, license metadata and canonical creator backlink on
resolution, and marks format as unverified. It rejects ISRC-specific
requests because the track endpoint does not establish ISRC identity.
It cannot write into the permanent Audius catalog.

Activation checklist:
- Confirm application-specific credential, permitted use and API terms.
- Verify ReChord actually displays creator, provider, license and backlink.
- Review real streaming host/redirect behavior, media integrity and seeking.
- Implement a provider-specific no-persistence policy before registration;
  do not create permanent Jamendo references or offline audio.
- Keep this independent catalog separate from mainstream commercial
  coverage claims; no licensed commercial catalog is established by this work.

The staging code is not a production source. A subsequent reviewed change
must explicitly enable registration only after these checkpoints pass.

https://developer.jamendo.com/v3.0/tracks
https://developer.jamendo.com/v3.0/authentication
https://devportal.jamendo.com/api_terms_of_use

Commercial metadata from iTunes/MusicBrainz remains metadata-only.
Full mainstream commercial playback still requires an authorized catalog
or playback integration.


### Search-backend overload handling

A bounded diagnostic on 2026-12-21 UTC returned HTTP 200 with
`cirrussearch-too-busy-error` from the documented simple Commons search API.
The adapter now treats this as upstream unavailability and suspends text
search locally for at least five minutes (or longer Retry-After). Native
file-ID metadata lookups remain subject to the normal shared request budget;
they are not disabled by a text-search-only overload. HTTP 429/503 and
maxlag/ratelimited retain whole-API cooldown, honoring Retry-After. There are
no retries, alternative hosts, or relaxed recording/license gates.
The process-local cooldown is not a distributed limiter. Live FLAC smoke is
manual dispatch after recovery rather than on each commit; the existing
automatic repository tests and private catalog maintenance remain active.


### Internet Archive transport diagnostics

The fixed public metadata diagnostic returned HTTP 200 and 20 rows in CI,
while the deployed Discovery search returned a request failure. This is not
proof of a DNS, TLS, remote-server, or hosting-platform fault. The engine
classifies typed transport exceptions with bounded categories (DNS, TLS,
connect, read, write, protocol, proxy, decoding or timeout); it never exposes
exception text, request URLs or private data. Malformed Audius and Archive
response envelopes are errors rather than legitimate empty catalogs.
No retry, alternate host, certificate bypass or routing change is introduced.
Production gateway smoke runs automatically on main pushes only, and the
downstream ReChord smoke follows main gateway runs or its existing schedule.
Branch CI still runs unit tests without spending production source requests.
