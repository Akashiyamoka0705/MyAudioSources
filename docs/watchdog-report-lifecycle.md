# Watchdog report lifecycle

Status: implementation under review in PR #79. Production activation and live
Drive verification remain pending.

## Instant-only operation

The existing 22:00 Asia/Manila automation remains the single ChatGPT watchdog.
Its prompt requires Instant-only operation, bounded tasks, small PRs, no
automatic higher-model escalation, and durable handoff when blocked.
The scheduler API exposes no model-setting control, so model pinning is not
verified. A prompt instruction is not a model pin.

## Active reports

Use `watchdog/reports/active/<auditId>.json` (UTC timestamp plus 12 hex digits).
Validate and canonicalize with `scripts/watchdog_report.py:report_bytes`.
The v1 schema holds bounded component states, run IDs, issue numbers, revision
and completeness; it does not yet carry the full audit narrative or cadence
checkpoint. Never label partial evidence complete. No credentials, private
addon URLs, signed links, raw payloads or personal paths may be published.
Git history is public and deleting a file does not erase its history.

## Archive

The proposed Watchdog report archive workflow runs when an active report is
committed to main, or by manual dispatch. It uses existing Drive OAuth
configuration, verifies the MyAudioSources root and a dedicated marked
WatchdogReports child folder, and writes an immutable audit-ID/checksum filename.
No new account permission, scope or public sharing. The folder is intentionally
flat and isolated from existing expiry cleanup.

Only complete reports are eligible. Every non-passed/non-recovered finding
must be explicitly transferred to a verified open issue: put the exact line
`Watchdog audit: <auditId>` in the linked issue body and verify the underlying
handoff first. Partial reports remain active. Identical retries verify existing
bytes; duplicates, mismatches, malformed data and Drive errors fail closed.
Receipts in `watchdog/reports/archive-index/<auditId>.json` contain audit ID,
digest, byte count, verified state, revision and issue numbers; never Drive
credentials, private IDs or signed links. No active file is automatically
deleted in this phase, even after receipt creation. Removal and retrieval
verification are separate acceptance gates. Retention is owner-controlled.

## Acceptance checklist

- [x] Strict bounded report validation and canonical SHA-256.
- [x] Local synthetic tests for immutable upload, readback, replay, issue handoff
  and active-file retention (11 watchdog tests).
- [x] Existing automation prompt updated without changing schedule.
- [ ] GitHub CI for latest PR head and merge.
- [ ] Full audit/checkpoint schema and routine report persistence.
- [ ] Confirm actual scheduled model pin or an equivalent verified Instant-only
  execution arrangement.
- [ ] Live Drive OAuth, folder and checksum round trip with a real sanitized audit.
- [ ] Live archive receipt persistence, retrieval and safe active-file removal.
- [ ] Verify watchdog audit coverage and safe repair path on actual incidents.

No provider routing, production deployment settings or provider credentials are
changed. No extra ChatGPT automation slot or paid dependency is required.
