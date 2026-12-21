# Openverse search leads
Openverse indexes open media. It does not verify individual recording licenses;
its metadata is never sufficient to authorize playback.

- GET /discovery/leads/search?q=... returns music metadata only, at most ten
  results, with reported licenses and explicit nonplayable flags.
- No raw media or landing URLs, credentials, preview playback, downloads,
  persistent caching or pagination.
- Anonymous process-wide budget: one request per 15 seconds, 80 per rolling
  day, one-hour cooldown on HTTP 429. Not a distributed limiter; revisit before
  multiworker/public scaling. At most 1 MB and 3.5 seconds per index query.
- Optional Commons lead forwarding is OFF by default. To enable after live
  qualification, set DISCOVERY_OPENVERSE_COMMONS_LEADS=true. Only native Commons
  CC0 FLAC file titles can reach the existing primary Commons API and identical
  identity, license, media integrity and seek checks. Openverse media URLs are
  never fetched. Direct Commons hits take precedence.
- No production fallback or root streaming routes changed. No source discovered
  by this mechanism is eligible for permanent catalog ingestion merely because
  it appeared in search.
- References: https://api.openverse.org/v1/ and https://openverse.org/about

The private catalog maintenance job uses a separate, targeted CC0/FLAC
index request with fixed search topics. Only matching native Commons pages
are hydrated; no indexed media URL is fetched. Full primary source and
media qualification is still required before publishing a reference. An
index outage, quota failure, or empty search is not evidence of playback.
This path does not enable Openverse forwarding in the production registry.


Live anonymous index qualification now runs only on manual dispatch after
any upstream cooldown. It is not repeated automatically on branch and main
pushes (which previously hit HTTP 429 after successful branch qualification). Main
repository unit tests and private snapshot verification are unchanged. This
reduces duplicate requests, not a distributed upstream rate-limit guarantee.
