# Discovery expansion (phase 3 / initial phase 4 read path)

The existing root gateway and provider fallback routes are unchanged.
Discovery free-text mode distinguishes exact normalized title, combined
title/artist (either order, including "by"), and artist-only browsing.
Structured requests keep strict title, artist, version, ISRC and duration
identity checks. Identity filtering precedes media resolution; mere HTTP
range support is no longer accepted as media integrity for Discovery.

The independent `/discovery/metadata/search?q=...` endpoint searches
MusicBrainz and the Philippines iTunes Store in parallel, with bounded
requests and per-process rate gates. It returns metadata-only results
without preview URLs, artwork, playback IDs or full media. These results
are never added to ReChord's playable search response. The iTunes Search
API is documented at https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/index.html .
Commercial metadata coverage is not licensed full-track availability.
The metadata endpoint is intentionally diagnostic; integrating its
results as search planning hints is a subsequent step.

For each Discovery request the existing local SQLite index is queried
concurrently with live adapter search. Previously verified Audius
references are deduplicated, re-fetched through the official public
track endpoint, and subjected to current identity and media tests.
Absence or failure of the local catalog does not block live discovery.
Archive item references are not stable file-level recording references,
so they are not replayed from the catalog yet; the live resolver rejects
ambiguous multi-track items instead of selecting an arbitrary file.

No media, user queries, or metadata-only results are persisted by this
update. Permanent ingestion remains disabled until actual playback
confirmation and a single authorized snapshot writer are designed.
The catalog is initially empty; mocked tests prove read-path behavior,
not live cache hits. Remaining work includes licensed full-track
sources, metadata-guided planning, persistent verified-source ingestion,
actual ReChord playback and seek testing, and deferred provider fallbacks.
