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
On failure, attempt one exact-recording fallback with title/artist and
release, duration or ISRC evidence, from later known providers only when a
known provider was selected. No automatic substitution of Wikimedia
recordings (creator credit need not identify a commercial performer).
No fallback on a guessed or expired Unified ID, and no broad title-only
replacement on stream failure. The same explicit quality request is retained.
Discovery budgets and known-provider requests are bounded.

This is a preview, not a replacement for the existing production addon.
Device playback, seeking, extensive commercial catalog coverage and
independent known-provider media qualification remain pending.
