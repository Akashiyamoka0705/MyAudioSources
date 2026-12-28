# P1-N4 / P1-N5 — client delivery and popularity review

Reviewed 2026-12-29 PHT. Read with the [Instant repair runbook](INSTANT-REPAIR-RUNBOOK.md),
[protocol fixtures](PROTOCOL-TESTING.md), [project roadmap](PROJECT-ROADMAP.md)
and [state ledger](development-state-ledger.md). This is a design/acceptance decision,
not a runtime feature or authorization to fetch audio.

## P1-N4 — progressive search delivery

Directly inspected the current public ReChord source:
- [AddonClient.kt](https://github.com/dabestakoh/ReChord/blob/main/app/src/main/java/com/music/bitchord/data/sources/addon/AddonClient.kt), blob 0d45ba9dc180e52f097314c474f7edfc465fafb2, lines 138–172: one GET search, one parsed response, no protocol limit parameter. Settings, quality and structured title/artist hints remain supported. Searches are shared/cached (SEARCH_TTL_MS = 10 minutes in this inspected source).
- [AddonModels.kt](https://github.com/dabestakoh/ReChord/blob/main/app/src/main/java/com/music/bitchord/data/sources/addon/AddonModels.kt), blob 4b5d0d2f975f63556f037b82ac5040f95dfd845f, lines 160–170: only the tracks list is read.
- [AddonSource.kt](https://github.com/dabestakoh/ReChord/blob/main/app/src/main/java/com/music/bitchord/data/sources/AddonSource.kt), blob 09d5200fc87209c4a234942e90d52640973f1f7c, lines 167–198: caller trims the single list using its own limit.

**Decision:** no cursor, server-sent events, background replacement list, or
second automatic request. Current Android version on the user's device is
unverified, but this inspected implementation does not consume incremental
updates. Repeating a query may be served from the client cache; it is not a
reliable expansion mechanism. Retain the current bounded single JSON
response. Discovery returns at most five qualified rows; Unified's existing
artist/album browse expansion is bounded and within one response. Do not
increase budgets, relax eligibility, or change provider order to simulate
progressive results. Revisit true progressive delivery only with a supported
client contract and separate tested implementation.

Offline repair: `python -m scripts.instant_repair_check discovery` covers
intent, sparse browse, deduplication, search transport and catalog recovery.
Use synthetic rows; distinguish empty eligible results from source failure.
For device acceptance separately record app version, exact deployment SHA,
one query's visible result count and a repeated query outcome; no media is
needed for this UI/protocol check. A one-response list is expected, not a
failure of progressive delivery. Do not automatically retry on an empty list.
Rollback any future delivery change by reverting its own PR.

## P1-N5 — permitted popularity metadata

Existing Unified browse order is match score then catalog corroboration, with
recording deduplication; corroboration is not popularity. Keep that behavior
as default. Reviewed candidate metadata access (no API calls or keys):

| Source | Official evidence | Decision |
| --- | --- | --- |
| Last.fm | [track.getInfo](https://www.last.fm/api/show/track.getInfo), [API](https://www.last.fm/api), [usage introduction](https://www.last.fm/api/intro) | Listener/play counts and a track or MusicBrainz ID lookup exist, key required. Candidate for personal metadata-only use after API terms and specific intended use are verified; commercial/research use requires prior contact. Full terms could not be retrieved during this review; no integration or key request. |
| Apple Music | [catalog charts](https://developer.apple.com/documentation/applemusicapi/charts), [developer tokens](https://developer.apple.com/documentation/applemusicapi/generating-developer-tokens) | Most-played storefront chart exists, requires developer-program token; park rather than add a paid dependency. Existing iTunes metadata corroboration is not a chart position. |
| YouTube | [video statistics](https://developers.google.com/youtube/data/reference/rest/v3/videos), [developer policy guidance](https://developers.google.com/youtube/terms/developer-policies-guide) | Views/likes are video-specific, not verified recording popularity. Policy limits combining API data with other sources. Do not scrape YouTube Music, infer official MV existence as popularity, combine YouTube stats into cross-source rank, or retrieve audio. Park until a permitted use is verified. |

### Proposed bounded ranking gate (not implemented)

Only for classified artist/album browse, after existing identity and rights
checks and within the existing provider tier and quality policy. Start with
one approved, attributable metadata source, never a combined score. Only
verified same recording identifiers (not title-only, not remix/live aliases).
Keep relevance primary and only use comparable fresh popularity evidence
as a tiebreaker within an equal-relevance group, never to promote an
unqualified row. If the whole tied group lacks comparable evidence, preserve
existing order; unknown/stale/conflicting evidence stays unknown, not zero.
Exact-track and structured identity, source priority and quality policy are
unchanged.

Before implementation, verify API terms including storage/attribution and
request cap; obtain authorized credentials if necessary. Use pre-fetched
authorized metadata or leave the feature disabled, no synchronous new
network calls in the search path. Define an explicit finite TTL and cap on
entries and refresh requests in a separate reviewed PR. No user query,
private listening data, stream URL or credentials in stored metadata/logs.
Reuse the existing Instant discovery domain. Add offline regression tests:
equal-relevance eligible rows, higher popularity cannot override relevance,
no effect on exact matches, no effect on source/quality gates, ambiguous
or missing identity, stale/partial group preserves default, stable order,
duplicate recordings, simulated rate-limit/outage, disabled feature
preserves byte-for-byte contract. Any new storage must have separate
retention and rollback policy. One reviewed revert or disabled flag restores
the current default; never close issue #6 based on ranking or metadata.

P1-N4 source review is complete; no compatible progressive client protocol
was found. P1-N5 source and policy review is complete; provider selection
and live ranking are not approved or implemented. Device acceptance and
P1-N1 media qualification remain independent.