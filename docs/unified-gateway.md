# Unified Discovery-first preview add-on

Install the opt-in manifest at /unified/manifest.json. Existing root and
/discovery routes remain unchanged. The new route invokes existing Discovery
(including concurrent permanent catalog reference search) first. It requires
independently probed codec evidence and nonzero range support. Explicit
lossless and high-resolution requests never accept lossy Discovery results;
Atmos and unrecognized quality modes defer to existing configured providers.

Only if Discovery has no qualifying results, times out or fails, search
configured Serein primary, alternate, Muzo primary in order, skipping results
that fail strict recording identity. Stop after the first eligible provider.
Provider results are not independently quality-qualified; the response labels
their evidence as provider-reported. Forward existing quality parameters and
verify provider declarations for explicit lossless/high-resolution/Atmos at
resolution. This is not independent codec validation of a known provider.

All Unified results use short-lived opaque IDs (30 minutes, 500 entries);
no stream URLs are retained. Revalidate a Discovery stream at resolution.
On failure, attempt at most one exact-recording resolution per remaining provider with title/artist and
release, duration or ISRC evidence, from later known providers only when a
known provider was selected. No automatic substitution of Wikimedia
recordings (creator credit need not identify a commercial performer).
If a qualified provider fails resolution, continue in the existing provider order. No fallback on a guessed or expired Unified ID, and no broad title-only
replacement on stream failure. The same explicit quality request is retained.
Discovery budgets and known-provider requests are bounded.

This is a preview, not a replacement for the existing production addon.
Device playback, seeking, extensive commercial catalog coverage and
independent known-provider media qualification remain pending.


Version 0.2.0 shares one bounded metadata-intent preflight with Discovery,
so artist/album filters and exact title/artist refinement apply consistently
to both tiers. Catalog metadata never becomes a playable row. Explicit
identity parameters take precedence; ambiguous catalog results remain browse
queries. The root production add-on remains unchanged. A known provider's
header evidence is independently inspected where supported; unverified
provider-reported media stays explicitly labelled and is not proof of
lossless, Atmos, or real-device compatibility.

Version 0.2.1 also restricts ambiguous metadata-backed browsing to known
title/artist catalog pairs and original-query matches. Repeated exact
artist credits take priority over a same-name album/title; users can still
request a specific recording with explicit title and artist. The live
smoke now attempts one known-provider stream resolution when an exact
commercial search result is returned.

## Production readiness and release gate

The live smoke now records a separate server readiness verdict in its Actions
job summary. A missing, unavailable, or provider-reported-only fallback is
**not qualified**, even when diagnostic monitoring exits successfully. Wrong
identity, wrong tier, lossy substitution, invalid opaque ID, or unsafe URL
fails the smoke. Run `python -m scripts.unified_gateway_smoke --strict` for
an explicit server-only release gate. This does not activate any route.

Before root production activation:

1. Require green catalog CI and a current `server_qualified` smoke verdict.
2. Test the opt-in Unified addon in real ReChord with the authorized Goldberg
   Variations BWV 988 Aria discovery fixture and Yellow by Coldplay fallback:
   confirm track identity, requested quality, sustained playback, forward and
   backward seek, next and previous transitions. Check Paramore artist browse
   and Like Jennie (not a remix); report absent results honestly.
3. Record the tested app version, release SHA and device results. Do not treat
   a server/header probe as device qualification.
4. Only after these gates, prepare and verify a separate root-routing change
   with backward-compatible IDs and a rollback to the current Serein-first root.
   Re-run live smoke after activation; roll back if regression is observed.
