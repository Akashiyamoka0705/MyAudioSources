# Persistent internal source catalog (Phase 2)

This is the MyAudioSources internal index, not the external Audius service.
The dedicated Drive root's marked `AudiusCatalog` child holds immutable,
checksum-addressed JSON revisions. Normal Drive cleanup sees only direct
root-level managed cache files and cannot select this child or its snapshots.
No audio bytes, signed playback URLs, provider credentials, or user playlist
data are stored. Only approved provider-native references and bounded track
metadata/evidence belong here. The current schema accepts external Audius
and Internet Archive references; any additional resolver requires explicit
schema support and authorization review.

The private SQLite index is recreated on each hosting process start. Startup
restore is read-only and runs outside the gateway startup path; the optional
status endpoint provides only state, revision and record count. Existing
streaming and search routing does not use this index yet. Set
`MYAUDIOSOURCES_CATALOG_ENABLED=false` to disable startup restoration.
No new paid disk is required. No local Windows replica or remote access is
enabled.

A main-only Actions workflow creates an **empty** revision 1 if none exists,
downloads and verifies the latest snapshot, and reconstructs/reopens a fresh
SQLite database. It uses existing project OAuth secrets and prints only a
sanitized receipt. Never place actual catalog records in the public repository.
No scheduled or public writer is enabled; future ingestion must qualify rights,
identity, media integrity, and distinguish actual playback from probing.

Snapshots are canonical UTF-8 JSON (8 MiB/10,000-record limit), sorted by stable
reference, with SHA-256 and size verification. Revisions are immutable and
published strictly in sequence, by a single authorized writer. Concurrent
writers are unsupported; duplicate versions fail closed. A corrupted latest
snapshot can be read from one of the four preceding listed revisions, exposed as degraded
recovery; it is never silently overwritten or advanced. No cleanup/retention
of permanent snapshots is automatic. SHA-256 detects corruption, not tampering
by an actor able to rewrite both the content and its metadata; OAuth and Drive
access restrictions remain critical. This is not a signed backup or an
independently encrypted snapshot. Windows replica isolation and recovery
drills with real data remain future work.
