# Permanent source-reference maintenance
The private catalog snapshot workflow runs at 12:25 UTC (20:25 Philippine
time), also on relevant changes to main and authenticated manual dispatch.
It is serialized using the existing private catalog snapshot concurrency group.

The first reviewed reference is Wikimedia Commons CC0 original FLAC file
page 28518178 (Goldberg Variations BWV 988 01 Aria). Before publication,
the native page ID, exact file title, current CC0 recording dedication,
title/creator, bounded FLAC header/sample count and non-zero range response
must pass. At most five approved references per run; refresh due after three
days. Upstream failures do not overwrite old verified evidence. Records age
out of active search after seven days. Each cache lookup independently
rechecks current native metadata/access, and the normal Discovery pipeline
re-resolves and probes bytes again. No public endpoint can submit records.
No audio, raw media URLs, credentials, queries, IP addresses, or user
identifiers are stored or logged by the writer.

Immutable revisions are published only if records change, through the existing
isolated checksum-verified Drive folder. The latest snapshot is read back
and cold-restored. The hosted server checks for a new revision every 30
minutes while running, with synchronized local readers, refusing rollback;
a temporary Drive outage leaves the active index intact. Deployment restart
also restores the latest valid revision. The prior schema remains compatible.

Server-qualified reference is NOT playback-confirmed: actual ReChord device
playback/seek telemetry is not available. We do not fabricate or increment
playback history. Only the reviewed seed is newly ingested automatically;
other catalogs need explicit qualification and permission before adoption.
