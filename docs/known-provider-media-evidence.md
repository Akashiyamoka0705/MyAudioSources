# Unified independent known-provider media evidence

The opt-in Unified stream resolver now probes the HTTPS media returned by the
existing authorized provider resolver. It performs bounded header/range
inspection only, never downloads a full track, accesses keys, decrypts DRM,
logs media URLs, or changes the existing production root gateway.

Direct FLAC, MP3 and consecutive AAC ADTS frames can establish header-level
codec evidence. Known catalog duration is compared when available, and
nonzero range support is recorded. For a supported static DASH manifest,
the existing initialization/media/nonzero-range probes additionally inspect
the bounded ISO BMFF initialization for a clear single audio sample entry.
A valid fLaC/dfLa STREAMINFO or ec-3/dec3 entry plus a structural media
fragment prefix and segment range support can establish codec-header
evidence. This is not decoded audio, full-file integrity or whole-track seek
verification, and E-AC-3 alone does not establish Dolby Atmos JOC.

Verified media contradicting a provider lossless declaration or a specific
requested quality is rejected, with the existing narrowly identity-checked
fallback available. Unsupported or inaccessible probes retain the explicit
provider-reported quality classification for compatibility. Protected
streams are not independently qualified or decrypted. Atmos remains
provider-reported unless a future dedicated JOC verifier is implemented.
The root gateway, permanent catalog writer and credentials are unchanged.

Evidence: bounded header fixtures and local generated sine-wave fragmented
FLAC/E-AC-3 files; live Serein transport diagnostics expose only sanitized
header evidence. Actual ReChord playback still needs device confirmation.
