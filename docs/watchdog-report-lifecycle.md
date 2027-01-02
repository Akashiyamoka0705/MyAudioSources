# Watchdog report lifecycle

Status: PRs #79–#82 merged. Active report persistence, synthetic live Drive archive
and independent retrieval, and archive/retirement workflow execution verified.
A complete real audit's archive/retirement and Instant model pin remain unverified.

## Instant-only operation

The existing 22:00 Asia/Manila automation remains the single ChatGPT watchdog.
Its prompt requires Instant-only operation, bounded tasks, small PRs, no
automatic higher-model escalation, and durable handoff when blocked.
The scheduler API exposes no model-setting control, so model pinning is not
verified. A prompt instruction is not a model pin.

## Mandatory repair handoff

Use the [Instant-first repair runbook](INSTANT-REPAIR-RUNBOOK.md) from the
current main revision for every repair decision, including escalations
and non-escalated failures. Record the linked revision and selected domain
with the evidence and outcome. If the runbook is unavailable, continue
read-only audit and persistence; do not mutate repairs from an old copy.
GitHub Immediate Failure Recovery retains its one retry and links this guide
in persistent failure issues. The offline Instant repair checks workflow is
also included in its watched list; no additional schedule is created.

## Active reports

Use `watchdog/reports/active/<auditId>.json` (UTC timestamp plus 12 hex digits).
Validate and canonicalize with `scripts/watchdog_report.py:report_bytes`.
Schema v2 adds the workflow cadence checkpoint, discovery-stage counts, job IDs,
reason and action codes, and escalation inventory. It is structured evidence,
not verbatim human-readable audit prose. Legacy v1 remains supported for
existing minimal reports. Never label partial evidence complete. No credentials, private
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
credentials, private IDs or signed links. After the receipt has been committed to main, a separate retirement job checks
out main, retrieves the actual archive using a new credential session, verifies
the canonical content, digest, size, revision, issue references and exact active
bytes, then removes only the verified active copy. Failure or a partial audit
retains the active copy. Drive objects and Git history are not deleted.
The manual `Watchdog archived report retrieval` workflow accepts a validated
audit ID, verifies the archive against its receipt and publishes a short-lived
sanitized report artifact. Retention is owner-controlled.

## Model-free evidence collector

The read-only `Watchdog audit evidence` workflow is scheduled at 20:45 Manila
(12:45 UTC), 75 minutes before the nominal watchdog. It paginates GitHub Actions
and open issues, reads current workflow schedules and produces a bounded rolling
24-hour artifact and sanitized job log. It is preliminary evidence: the expected
cadence and missed-count lower bound are provisional, uncertain counts remain
null, and the Instant watchdog must inspect failing jobs/artifacts, compare with
the previous verified audit, and collect the delta since the snapshot. No provider
calls, no GitHub content writes, and no additional ChatGPT task slot.

### Provider health cadence diagnosis (issue #5)

The evidence collector adds an optional top-level `providerHealthCadence`
object to the existing schemaVersion 1 snapshot without changing ledger
counts. It is null when current provider workflow inventory or history is
incomplete, the workflow is inactive, or cron is unsupported.
It separates scheduled run records from other events, current status and
conclusion counts, retried and unknown-attempt counts, observed interarrival
gaps above the cron-derived grace, and the five longest qualifying gaps
with bounding run IDs and UTC timestamps. Start/end boundary intervals are
censored; an empty window has null intervals. The first-attempt completed
created-to-updated span is an API timestamp span, not job duration or a
measurement of queue delay; missing/invalid timestamps are excluded and
sample count accompanies the maximum.

Read actual run/job evidence before attributing gaps to the scheduler,
concurrency, runner pressure or job failure. No one-to-one cron-tick mapping
is asserted, no cron or concurrency change is made, and no provider probe
or retry is added. Historical or incomplete evidence does not close #5.
Use `python -m unittest discover -s tests -p test_watchdog_evidence.py -v`
or the Instant repair watchdog domain for offline regressions.

## Acceptance checklist

- [x] Strict bounded report validation and canonical SHA-256.
- [x] Local synthetic tests for immutable upload, readback, replay, issue handoff
  and active-file retention (17 watchdog tests).
- [x] Existing automation prompt updated without changing schedule.
- [x] GitHub CI passed (51098040291 and 51098021171); PR #79 merged.
- [x] Detailed structured checkpoint (v2).
- [x] First partial report persisted on main and exact bytes read back.
- [x] Archive workflow ran successfully (51098251000); partial report correctly remains pending.
- [ ] Scheduled automatic report persistence and full sanitized narrative coverage.
- [ ] Confirm actual scheduled model pin or an equivalent verified Instant-only
  execution arrangement.
- [x] Live Drive synthetic immutable upload and independent readback verified (51099441221; 50 bytes).
- [ ] Complete real sanitized audit Drive archive, receipt, removal and retrieval.
- [x] Archive and retirement job execution verified (51100598444); partial report retained.
- [x] Independent retrieval/retirement tested locally; 30 targeted watchdog tests pass across reporting, storage and collection.
- [ ] Verify watchdog audit coverage and safe repair path on actual incidents.

No provider routing, production deployment settings or provider credentials are
changed. No extra ChatGPT automation slot or paid dependency is required.

## P3-N5.1–P3-N5.3 — offline incident advice

Run `python -m scripts.instant_repair_check watchdog` and full Catalog
validation. Focused repair: `python -m unittest discover -s tests -p
test_watchdog_provider_incidents.py -v`. Keep expected suspended external
failures visible; only authenticated current state plus fresh matching scoped
evidence can classify them as expected. Unknown or inconsistent evidence stays
in review. No retry or actual escalation suppression is implemented here.

Deduplication uses a canonical provider-incident-v1 key containing only
allowlisted provider instance, bounded nonnegative configuration generation,
durably allocated episode and known nonhealthy incident enum. Repeated
observations within an episode share one key; new generation, recovery episode,
provider or incident separates them. Malformed keys, unknown scope, unavailable
receipts or conflicts require evidence review. No credential, URL, recording
ID or raw upstream payload belongs in an incident key. A matching key is only
advisory until trusted durable receipt provenance, retention, episode allocation
and issue-open state are enforced. Never close or suppress unexpected internal
failures on the basis of a string match. Revert the isolated PR if regression
occurs; preserve reports and durable receipts. P3-N5.4/.5 remain offline work;
no new live checks or production integrations are authorized.

### P3-N5.4/.5 — sanitized advisory contract and acceptance

`incident_report` emits a fixed version-1 object: allowlisted provider, state
and incident, strict scope flag, canonical incident key or null, escalation
disposition, action, expected-suspended/internal-review flags, report visibility,
automatic-retry flag. No raw upstream strings, links, secrets or track data.
Unknown scope or missing generation/episode blocks external incident advice.
A verified internal fault never deduplicates. Unknown evidence remains review.
All reports remain visible and automatic retry is always false; a matching
receipt cannot authorize issue suppression. The helper is not a new report
archive schema or a live watchdog integration.

Acceptance: run the focused command above (14 tests, including all allowlisted
provider/state/incident combinations), then the watchdog Instant domain and
Catalog CI; verify the exact head and post-merge runs. On failure, revert the
isolated PR only; preserve evidence and receipt state. Before actual integration,
require authenticated current lifecycle and observation provenance, durable
episode allocation and confirmed open issue/receipt reconciliation, sanitized
audit schema review, verified archive/readback and production operator approval.
No integration into live escalation/retry workflows, routing, archive retirement
or credential renewal in this change.

### P3-N6 — credential expiry review

See [provider lifecycle recovery](PROVIDER-LIFECYCLE-RECOVERY.md#p3-n61p3-n62--credential-expiry-evidence-and-renewal-advice).
The watchdog Instant domain includes credential expiry advice tests. Only fresh
official evidence with matching generation and trusted time can confirm expiry.
Access errors alone remain configuration/evidence review. Always keep findings
visible; no credentials are read, rotated or logged and no retry or activation
is performed. Authorized collection, renewal and qualification remain gated.

## P3-N2.2 — offline archive readiness review

`archive_readiness_reasons(report)` lists bounded review hints for partial
audits, legacy schema, unknown workflow history, missing stage/finding
telemetry, unsupported success claims and missing issue references. A valid
schema-v2 document can still have inadequate evidence. An empty hint list
does not authenticate the evidence, verify issue handoff, or authorize upload
or retirement. A documented failure may be fully investigated; do not turn
unknown telemetry into success. Event-only workflows may have null schedule
counts. Preserve historical reports unchanged.

Focused check: `python -m unittest discover -s tests -p test_watchdog_report_v2.py -v`.
Run `python -m scripts.instant_repair_check watchdog` and Catalog CI on the
exact reviewed head, then verify post-merge checks. Both push and PR paths
include the report validator and its v2 tests. Rollback via isolated revert;
preserve active reports and any verified receipts. No archive eligibility,
Drive operation, automated retirement or runtime/provider change is made here.
P3-N2.3/.4 require actual complete evidence and independent archive/readback.

## P3-N3.1 — generic persistent failure replay safety

For generic failures after the existing retry limit, match the exact open issue
title via paginated issue inventory (exclude pull requests). Validate run ID,
attempt and SHA. A bot-authored exact `Persistent failure: <run> / attempt
<attempt>` line in the existing issue body or comments identifies replay of
the same handoff. Different attempts remain visible; non-bot or substring
markers do not suppress them. Multiple matching issues, changed/closed issue,
or unreadable evidence fail the recovery job for manual reconciliation.
This does not deduplicate historical unmarked entries, guarantee cross-run
atomicity, or alter the one-retry policy or scoped fixture handoff.

Focused test: `python -m unittest discover -s tests -p test_scoped_fixture_escalation.py -v`.
Run the Instant watchdog domain and full Catalog CI on reviewed head and
verify post-merge. Roll back via reviewed revert; retain existing issues and
reports. Real-event evidence is separate: verify the recovery job, exact
run/attempt marker and open issue without deliberately triggering a failure.

## P3-N3.2 — offline repair coverage

Run `python -m scripts.instant_repair_check watchdog` for the full selected
watchdog domain, including base report validation, immutable archive upload
and verification, fresh retrieval/retirement, independent mocked Drive-probe
clients and the repair runner self-tests. The archive/restore tests use
synthetic reports, mocked clients and disposable directories; a successful
local test log does not establish a real archive or retire a real report.

The Instant and Catalog workflows use the same positive path lists for both
PR and push events. Broad core directory and workflow filters cover new
modules without manually duplicating individual paths. This can run more
existing offline checks on code/configuration changes, but adds no schedule,
paid model, provider probe or credential use. The repair-runner tests catch
path coverage drift and missing watchdog module selection. Focused check:
`python -m unittest discover -s tests -p test_instant_repair_check.py -v`.
Verify both exact-head and post-merge CI; revert the isolated change if checks
regress. No changes to actual repair authority, retry limits, archive rules,
provider routing or issue state. Real-event acceptance remains separate.

### Monitoring freshness advisory

Use `providerHealthCadence.successfulCheckFreshness` separately from deliveryState. Only first-attempt successful scheduled records with bounded updated_at establish freshness (completion proxy, not a probe timestamp). Start-delay samples measure created_at to run_started_at, not cron delivery or actual runner allocation. Missing samples are unknown. `monitoringActions` recommends reviewing freshness, delivery, deficit or actual failed runs; incomplete inventory suppresses cadence evidence. Update issue #5 for delivery gaps, inspect actual failed jobs separately. Never suspend providers, retry probes, renew credentials or change cron from these advisory fields alone. Re-run `python -m scripts.instant_repair_check watchdog` after edits.

### P3-N1.2/.3 — evidence input hardening

Only a strict integer `run_attempt` of 1 qualifies for first-attempt samples; boolean, floating-point, missing and invalid values remain unknown. Completed-span samples require a timestamp between run creation and the collector window end, matching freshness bounds. Future or malformed evidence cannot establish monitoring freshness. Two deterministic regression tests reproduce the previous defects; 15 focused tests pass locally after the fix. Run `python -m unittest discover -s tests -p test_watchdog_evidence.py -v`, then the Instant watchdog domain and Catalog CI. Roll back via isolated reviewed revert. No change to monitoring schedule, retry, provider routing or live acceptance.

## P3-N4.1 — preliminary partial checkpoint conversion

When a scheduled audit cannot finish, preserve the verified rolling evidence
before attempting additional investigation. The offline converter does not
collect evidence, contact services, write GitHub files or archive anything.
Verify the collector run/job, exact commit, timestamp, and complete issue
inventory first. Use the snapshot's UTC end time for the audit-ID prefix
and choose a unique 12-hex suffix (not an existing active or archived ID).

```sh
python -m scripts.watchdog_report watchdog-evidence.json AUDIT_ID COLLECTOR_SHA > partial.json
python -m unittest discover -s tests -p test_watchdog_report_v2.py -v
```

Replace the two uppercase arguments with verified values. Check exit status,
review the canonical output, and only then persist it at
`watchdog/reports/active/<auditId>.json` with exact-byte readback. Do not
overwrite an existing checkpoint: keep the original and use a separate
audit ID for further evidence. A failed write or conversion is a visible
handoff, not proof of persistence. Preserve the source snapshot separately.
The snapshot's end is the checkpoint time, not the completed audit time;
open escalation IDs and latest scheduled run references are historical
snapshot observations, not current state. Rolling counts are deliberately
null in this audit-delta schema, all findings unverified, and previous
completion unknown. Incomplete issue inventory fails closed because the
schema cannot distinguish unknown issue counts from empty. The converter
does not establish provenance or full coverage, and partial reports are
never eligible for retirement. No live audit scheduling or model pin is
changed; scheduled persistence remains unverified. Revert the isolated
change if regression occurs; retain all historical reports.


## P3-N4.2 — early scheduled checkpoint and replay safety

The existing ChatGPT watchdog prompt now gives report persistence a bounded
first execution batch, immediately after the direct issue inventory and
trusted-main runbook/validator checks, before exhaustive analysis. Do not
add a second task, change its timing or trigger a provider probe. Read the
unfiltered repository Actions run pages (100 per page) until the newest
successful scheduled `Watchdog audit evidence` run is found. The
workflow-specific runs endpoint was rejected by the connector; use the
existing repository-wide pagination rather than silently stopping at page 1.
Verify the successful evidence job, unique sanitized JSON record, collector
head SHA, snapshot bounds and complete issue inventory. Compare snapshot
end against the prior completed watchdog execution; older evidence may be
saved as historical but cannot establish current coverage.

For repeatable checkpoint IDs, use the snapshot end in UTC (compact
`YYYYMMDDTHHMMSSZ`) plus a hyphen and the positive evidence job ID encoded
as 12 lowercase zero-padded hex digits (reject overflow above 48 bits).
Use the P3-N4.1 offline converter with the verified collector head SHA,
not the current audit main SHA. If Python is unavailable, strictly validate
the equivalent fixed allowlisted schema and canonical UTF-8 bytes; otherwise
defer the write. Check active and archive-index paths first: create only
when absent; exact active byte match is a reuse, a conflict or uncertain
read is a visible blocker, not license to overwrite. Immediately fetch the
new active file and verify exact bytes before claiming persistence. Keep
all findings unverified, rolling counts null, and snapshot issues historical.
Continue the current direct escalation inventory, full ledger and triage
after the initial checkpoint; any later report gets a separate ID. Never
archive or retire a partial report or mark an issue transferred based on it.

Manual acceptance (2027-01-02): recovered the Jan 1 snapshot from scheduled
run 53146658983 / job 164576310814, collector revision
`d00098d5915ffa193daeddba40b7f968e4b4fa84`. The 7,491-byte canonical
partial checkpoint `20270101T134234Z-00265183361e` was committed on main
(`77dca2bd8fd16123c5ff842ac968d05ac04ddecd`) and exact readback verified.
Archive and retirement run 53270850843 both passed; active bytes remained
identical, no archive receipt exists. This is historical manual acceptance,
not automatic scheduled acceptance or a Drive archive. Focused report tests
13/13 passed. The existing automation prompt was updated and reread exactly;
daily 22:00 Asia/Manila schedule, flexible timing and enabled state retained.
Model pin remains unverified. On the next normal scheduled execution, require
actual successful report create/reuse, exact readback and a user-facing link;
record run/job and report ID; separately verify active retention and any
complete report's independent archive/receipt/retirement. Keep P3-N4 open
until this evidence is obtained. If the prompt regresses, remove the early
checkpoint instruction and restore end-of-audit persistence while retaining
the original audit/safety requirements and schedule; revert documentation
separately via reviewed PR. Preserve the active and historical reports.
