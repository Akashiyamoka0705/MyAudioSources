# Watchdog report lifecycle

Status: design checkpoint; automation and Drive archival not yet enabled.

## Active reports

Use `watchdog/reports/active/<UTC-date>-<audit-id>.json` in the repository.
Each report has schemaVersion, auditId, startedAt, completedAt, completeness,
repository revision, workflow run IDs, issue numbers, sanitized findings,
evidence references, remediation status, unresolved blockers and next actions.
Keep observed facts separate from hypotheses. Never include credentials, private
addon URLs, signed media links, raw response payloads or personal filesystem paths.
Use stable audit IDs and idempotent writes. Record incomplete audits explicitly.
Link active reports from relevant escalation issues.

## Archival

After all findings are resolved or explicitly transferred to a linked open issue,
freeze the report and compute SHA-256 over its exact UTF-8 bytes. Archive to
the existing authorized MyAudioSources Drive root, proposed child folder
`WatchdogReports/YYYY/MM/`. Verify folder identity and permissions using existing
authorized configuration; do not create public shares or broaden OAuth scopes.
Use immutable names containing audit ID and checksum. Read back and verify bytes
and checksum before removing the active copy. On any failure retain GitHub copy,
record archive_pending and retry on the next normal audit. Never overwrite a
different archive with the same audit ID.

Keep a compact GitHub archive index containing audit ID, checksum, date,
issue references and verified archive reference (no credentials or signed links).
GitHub deletion is not erasure from Git history; sanitize before committing.
Archive references are operational metadata, not instructions to execute.
Do not automatically purge Drive archives; retention policy remains owner decision.

## Acceptance gates

- Synthetic report validation and sensitive-field exclusion tests.
- Idempotent report creation and archive retry tests.
- Simulated upload/readback mismatch preserves active report.
- Existing Drive OAuth and managed folder access verified independently.
- Existing scheduled watchdog prompt updated only through supported controls.
- One live sanitized audit persisted and archived with verified checksum.
- No change to production playback routing or provider credentials.

Use existing daily watchdog cadence; no new paid dependencies or automation slot.
Prioritize current discovery endpoint incident and open escalations independently
of this reporting enhancement.
