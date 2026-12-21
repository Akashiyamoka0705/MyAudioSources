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
playback history. The reviewed seed remains pinned. A bounded scheduler may also look for
new CC0 original FLAC records using two fixed public search topics (Goldberg
Variations and Scott Joplin), never live user searches. It admits at most
two new qualifications per run, at most five total qualification attempts,
and at most twelve catalog records from this expansion. The native page,
title/creator, any supplied duration, CC0 status, measured FLAC and seek
evidence must agree before publication. Newly admitted records enter the
oldest-first recheck rotation; already quarantined records stay excluded.
Optional discovery failures are counted separately and do not invalidate a
healthy existing snapshot. No personal account sources are accepted,
including Han HiRes, which is restricted to personal add-on use under its
published terms (https://hanhires.my.id/terms). No private URL is stored.
Other catalogs require explicit qualification and permission before adoption.

Catalog search separates the documented list=search query from native image
metadata hydration, uses Wikimedia's FLAC MIME search filter and retains all
native-file and CC0 verification. The private maintenance report distinguishes
empty successful searches, timeouts, transport failures, upstream errors,
local cooldowns and qualification rejection. HTTP 429/503, API maxlag,
access denial or rate limiting end the run's optional upstream search; the
adapter respects Retry-After (with a conservative 60-second minimum).
Existing snapshots stay intact. No raw provider errors, query histories,
private identifiers or credentials appear in diagnostics.
