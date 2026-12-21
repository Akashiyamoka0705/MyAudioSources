# Discovery recording qualification
Strict discovery searches require exact Unicode-normalized title and supplied
artist/release; explicitly requested ISRC must be valid and be confirmed by the
candidate. A requested duration must be present and within 3 seconds or 2%
(capped at 8 seconds). Unstructured browsing still uses exact title/artist
phrases. Explicit preview/snippet qualifiers and preview flags are rejected.
Non-strict matching retains existing behavior.

A discovery FLAC probe checks plausible STREAMINFO fields, derives duration from
sample count/sample rate, and rejects a measured duration inconsistent with
catalog duration. Search and playback re-resolution apply the same check before
seek probing. Missing catalog length, zero total samples, and formats without supported duration evidence
remain explicitly duration-unverified; this is not proof of a full recording.
Header inspection does not establish original encoding provenance, detect all
lossy-to-lossless transcodes, or verify the entire file. No source is promoted to
the permanent catalog by this change.

These conservative checks intentionally trade some recall for correctness when
structured release/ISRC fields are provided. Root production provider routes and
credentials are unchanged.
