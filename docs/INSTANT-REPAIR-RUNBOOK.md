# Instant-first repair runbook

Start here for every MyAudioSources escalation, manual repair and maintenance handoff.
This is the operational index; linked specialist documents retain their technical
detail. It is not authority to enable providers, change account permissions,
or mark production recovered. No higher reasoning model is required for the
bounded workflow below; if unavailable evidence or complexity blocks a repair,
stop with a reproducible handoff rather than automatically escalating models.

## 0. Mandatory watchdog entry point and maintenance

This Markdown file on the default branch is the editable, version-controlled
source of repair procedures. [Edit this file](https://github.com/Akashiyamoka0705/MyAudioSources/edit/main/docs/INSTANT-REPAIR-RUNBOOK.md)
through a reviewable branch/PR (or edit it in your local checkout). Git history
is the revision history; no separate static copy is authoritative.

For each watchdog run, read current main's exact commit and this runbook
before repair decisions. Use the same process for GitHub retry escalations,
non-escalated failures, manual repairs, and future development regressions.
The [Immediate Failure Recovery workflow](../.github/workflows/immediate-failure-recovery.yml)
provides the link in escalation issues after its existing one-retry limit.
The [Instant repair checks workflow](../.github/workflows/instant-repair-check.yml)
is also monitored for persistent failure; it remains offline and unscheduled.
Do not retry a workflow just because a guide changed.

For every incident, record the runbook revision (main SHA), selected domain,
reproduction/test result, disposition and next action in the existing issue
or PR and watchdog audit narrative where supported. No schema change is required.
If the current runbook or reconciliation evidence cannot be read, keep the
incident visible, continue read-only audit/report persistence and defer repair
mutations. A stale copy, issue text or PR branch cannot replace trusted main.
The guide does not override authorization, access, privacy or safety boundaries.

### Add or revise a repair procedure

1. Find the existing domain and specialist guide. For a new failure class,
   add a symptom/reason, evidence collection, smallest safe action, retry/stop
   conditions, regression test, rollback and independent verification.
2. Put durable lessons in this runbook or a linked specialist document in
   the same PR as the repair; add the new reference here. Preserve existing
   safeguards. Record unverified hypotheses as such; do not promote them to
   automatic repair rules.
3. For a new offline regression suite, edit the allowlisted `DOMAINS` map in
   [scripts/instant_repair_check.py](../scripts/instant_repair_check.py). If adding
   a new domain, also update the workflow's manual choice list, the table below
   and its tests. Keep fixtures deterministic, credential-free and local.
4. Run the selected domain, the repair-runner tests and full Catalog validation
   CI on the exact PR head. Review the diff; verify post-merge and record
   the commit. Never automatically activate a source or close an incident
   merely because its procedure was added.
5. The next watchdog or manual repair reads the updated main version. No
   duplicated repair instructions in the scheduled prompt are needed for new
   cases; keep specialist detail and repair knowledge in GitHub.

## 1. Triage (read only)

1. Read current main SHA, open escalation issues and related PRs. Read the
   latest watchdog report and the original failing run, job, step, attempt,
   timestamps and tested SHA. Never rely on a summary alone. Record unknown
   when inaccessible. Compare related branches against main, including
   squash-merged or superseded work (see [ledger](development-state-ledger.md)).
2. Classify: code regression, config/credential, upstream outage or limit,
   monitoring gap, storage/agent fault, expected unfinished feature, or unknown.
   Separate manifest, search, identity, stream metadata, media evidence and
   device playback. A manifest or offline CI pass is not playback evidence.
3. Select one domain below and run its offline checks. Reproduce the symptom
   with a small fixture before patching. Use disposable stores and synthetic
   or explicitly authorized media only; no private URL or live playback is
   needed for these repair checks. Do not bypass access or qualification gates.
4. Reuse an existing patch when appropriate. One symptom, one small PR,
   one failing-before/passing-after test. Check all changed-file workflow
   triggers before pushing or merging. Never automatically dispatch a live
   media probe or assume media rights from a manifest.
5. Run the affected domain and full Catalog validation CI on the exact head.
   Check the diff, conflicts and checks, record the revert SHA and stop if
   any unexpected failure appears. A rollback is a reviewed revert PR, not
   force-push, credential rotation, deletion or restoring stale state.
6. Verify actual deployment and independent evidence where authorized. Keep
   incidents open if only the code/fixture gate passed; annotate the issue
   with evidence and its next action. Never manufacture success.

## 2. Offline repair checks

From the repository root with Python 3.12 and existing dependencies:

```sh
python -m pip install -r addon_server/requirements.txt
python -m scripts.instant_repair_check --list
python -m scripts.instant_repair_check discovery
python -m scripts.instant_repair_check all
```

Or open Actions → Instant repair checks → Run workflow and select the domain.
It requires no provider secrets, writes no production data, has no schedule
and does not repair automatically. The selected suites use existing local
fixtures/mocks, not live provider calls. The all choice runs the union of
these suites, not every repo test; run the full Catalog validation as well.
Missing/empty test modules and failures return a nonzero exit status.

P3-N3.2: the watchdog domain includes canonical report, immutable archive,
independent retrieval/retirement, synthetic Drive-probe and repair-runner
regressions, all using mocks or disposable fixtures. Both offline workflows
use matching positive PR/push directory filters for code, tests, configuration
and workflow changes; relevant runbook edits also trigger checks. The runner
self-tests guard domain coverage and filter parity. These are change-triggered
checks, not new schedules or proof of live archive or repair. See the
[watchdog lifecycle guide](watchdog-report-lifecycle.md#p3-n32--offline-repair-coverage).

| Symptom / domain | First evidence and action | Stop or handoff condition |
| --- | --- | --- |
| Discovery 503, empty search, incorrect identity, sparse browse — discovery | Check /discovery/catalog/status and /discovery/catalog/refresh-status, original run reason per source and stage. Use fixture regression, verify current native identity and authorization; differentiate no match from outage. | Do not increase retry/query bounds, bypass native evidence or fall back to unrelated recordings to pass. External outage remains open. |
| Serein/Muzo manifest 401/403, stale add-on link, search/stream error, cooldown — provider | Compare sanitized manifest state and stage; confirm configured host and main/alt order; same URL must deduplicate. Use mocked statuses, fresh synthetic IDs, explicit cooldown. | Authentication expiry is possible, not proven by a single response. User renews a confirmed expired URL via official account and updates secret references in GitHub/Render privately; no repeated live probes, auto-rotation or credential logging. 429/5xx/upstream errors: honor cooldown and wait. |
| Han quota/URL — quota | H4 is offline and disabled. Validate config, read ledger status using specialist guide; local cap 90 attempted reservations per rolling 24 h, reported provider limit 100/day. Preserve durable ledger. | No reset, refund, restore of stale ledger, auto-renewal or activation. Missing/corrupt ledger fails closed. H5 needs explicit activation and verified storage/rights/quota semantics. |
| Google Drive OAuth, snapshot checksum, stale revision, disk/agent heartbeat — storage | Inspect sanitized status, last known good revision/checksum, age, mount/service health and OAuth failure code. Preserve last verified state. For local agent use /agent/status; stale heartbeat is not proof of lost files. | User handles OAuth or mount permissions; no overwriting trusted revision, repartition, deletion, agent package install or touching encrypted storage remotely. |
| Missed schedule, repeated workflow failure, incomplete watchdog/archive — watchdog | Compare expected vs observed schedule ticks (scheduled runs only), exact attempts and open issues; differentiate late from absent runs. Read the evidence collector's providerHealthCadence (if non-null): actual interarrival gaps, status/conclusion, retries and boundary intervals. These are not exact missed cron slots or proof of scheduler cause. Existing recovery workflow retries a listed failure once then escalates. Archive only canonical complete report with verified issue handoff, receipt and independent readback. | No new retry loop or extra task slot; do not close unresolved issues or retire partial reports. Confirm actual archive/retrieval before claiming persistence. Scheduler model pin is unverified. |

For generic HTTP/transport failures, check access, identity, size, redirect,
timeout and Range evidence independently with local synthetic fixtures.
Use normal fallback ordering (discovery before curated, Serein primary/alternate
before Muzo; Han only a future fallback after Muzo, currently disabled).
Do not change routing as an incidental repair.

### P1-N2/P1-N3 search and catalog acceptance

- Run `python -m scripts.instant_repair_check discovery` for exact title/artist,
  artist/album browse, ambiguous metadata, transport, no-match versus outage,
  deduplication and native reference recovery; then run
  `python -m scripts.instant_repair_check storage` for snapshot restore,
  refresh health and periodic recovery. These are offline checks only.
- On a failed search, diagnose metadata intent, catalog readiness, native
  identity/rights and transport separately. Preserve the last verified snapshot;
  do not cache raw media URLs, increase request bounds, or convert an outage
  into a successful empty response. Run full Catalog validation as well.
- On 403 from the pinned CC0 diagnostic (P1-N1), stop media requests, retain
  issue #6, and record the upstream status; descriptive identifying User-Agent
  is already shared with the native adapter. Do not bypass a denial.
- Instant repair selection changes must pass the offline PR workflow on the
  exact reviewed head, with post-merge checks. Roll back the selection/workflow
  via reviewed revert if it regresses; no production route changes are needed.

### P1-N4/P1-N5 client delivery and ranking

- Read [client delivery and ranking decision](P1-SEARCH-DELIVERY-AND-RANKING.md).
  Current ReChord reads one tracks list; use the existing bounded response.
  A repeated query may be client-cached; do not add pagination or network
  requests to compensate for the absence of client support.
- Run `python -m scripts.instant_repair_check discovery` for the single-response
  browse cap and unverified popularity regression fixtures. Relevance, existing
  corroboration, identity and source policy remain authoritative. Unknown or
  unapproved popularity data must not change ordering. Preserve existing default
  and revert the isolated change if this fails. No API key or live media needed.

### P1-N1.1–P1-N1.6 controlled and external qualification

Read [controlled qualification recovery](P1-N1-QUALIFICATION-RECOVERY.md).
Run the Instant discovery domain for the fixed FLAC byte slices and safe
failure classes. The deployed scoped smoke now checks the controlled fixture
first; only a normal scheduled run or explicit external opt-in proceeds to
the pinned Commons fixture, and only after control success. A controlled
pass does not resolve issue #6. The existing watchdog no-retry handoff covers
both steps; classify the failed step from sanitized logs, stop on denial and
preserve the separate live/device gate. Roll back via the isolated PR.

### P1-N6 identity, quality, resolution and Range

Run the discovery domain for recording identity/deduplication, duration and
preview rejection, compressed-media evidence, bounded media probes, transport
and nonzero Range, plus the scoped router acceptance. These are offline checks.
A changed identity or duration must not be promoted; ignored Range is not seek
support. Diagnose each stage separately and preserve source eligibility and
request bounds. Revert the isolated change if regression checks fail. Live
controlled and IETF fixture transport passed previously; neither establishes
music discovery or device playback. Commons remains a separate open incident.

### P2-N1/P2-N2 unified routing and curated fallback

Run the offline provider domain for unified search/stream, ordered fallback
and cooldown. Discovery runs first within a bounded deadline reserving time for curated
fallback. Curated search starts only after discovery returns no eligible result,
fails, or reaches its deadline. Atmos and unsupported quality modes retain
the documented direct curated exception. Do not reintroduce concurrent probes. Preserve identity, requested quality and Range gates;
provider-reported quality is not measured quality. Keep Serein primary/alternate
before Muzo, deduplicate identical endpoints, and leave Han disabled. No live
probe is required for these tests. Revert isolated regressions via reviewed PR.

### P2-N4 stale reference recovery

Use the offline provider domain to distinguish an expired unified token (404,
new search required) from a still-valid token with failed stream resolution.
The latter may try remaining configured providers in order only with sufficient
recording identity and unchanged requested quality. Lost Range must not pass
as discovery success. A mismatched recording must never reach stream resolution.
Do not extend token TTL, reuse stale URLs, or bypass the Commons identity
exception. No live request is required; revert isolated regressions.

### Discovery deployment versus playback (issue #6)

- Run `python -m scripts.instant_repair_check discovery` for the catalog
  reference recovery and deployment contract fixtures. The reviewed Commons
  native metadata adapter is exercised with HTTP MockTransport; media evidence
  is synthetic. The test must reject a changed license or duration mismatch.
- The existing Discovery expansion live validation workflow is now a
  deployment/metadata-only check. It waits for the exact expected Git SHA
  in /healthz, checks the discovery manifest contract, and calls only
  /discovery/metadata/search. A wrong revision, HTTP error or invalid metadata
  contract fails; no results are absence of metadata, not playback failure.
  Its output expressly says playback not tested. A metadata source outage
  is separately reported; do not claim search/stream recovery.
- Do not run the legacy positive or general gateway smoke as a substitute:
  its expected source-page filter is applied after unrestricted server search.
  A future live acceptance must restrict the actual server-side candidate
  lookup and resolution to approved material before any media request. Reuse
  the existing exact native CC0 metadata validation and fixture regression;
  never substitute unrelated candidates or loosen qualification.
- R6 scoped offline route acceptance: `python -m unittest discover -s tests -p
  test_discovery_scoped_acceptance.py -v` (one command). Uses an isolated
  ASGI router, real registry and native adapter, mock metadata, synthetic FLAC
  STREAMINFO and validated nonzero Content-Range. License change blocks media;
  ignored Range is not seek success. The positive smoke workflow now runs this
  offline check instead of unrestricted gateway search. Live authorized media
  and real-device playback remain separate acceptance gates.
- Exact deployed CC0 gate: the existing **Discovery ReChord endpoint smoke test**
  now checks /healthz exact revision, manifest, and /discovery/qualification/cc0
  once. This diagnostic allows exactly one publicly dedicated recording, never
  a general search or stream URL. The title, file SHA-1 from Commons metadata,
  size, current CC0 evidence and native identity are rechecked before media.
  Only two bounded 206 responses are accepted; no redirects or full download.
  Rate-limit failures and upstream unavailability remain failed evidence; no
  retry of media. See `tests/test_discovery_fixture.py` in the discovery domain.
  Immediate Failure Recovery routes a failed trusted-main scoped smoke directly
  to existing issue #6 using a run/attempt marker, never the generic retry.
  A closed issue or unreadable comments requires manual reconciliation; no new
  issue, reopening, or media retry. Offline watchdog domain covers the handoff.
  Successful qualification is one scoped native lookup/resolution/media/Range
  proof, not general discovery, catalog recovery or actual Android playback.
  On HTTP 503, record the allowlisted fixtureFailureCode and the last verified
  stage; unknown reason remains unknown. Do not repeat media inspection solely
  to recover missed diagnostics. Latest real test 52339759341 verified native
  lookup and fresh resolution, failed media, and did not perform nonzero Range.
  Roll back the route in a reviewed revert and keep the scheduled smoke scoped
  (do not restore unrestricted searches).
- If the deployment gate fails, inspect its exact head and sanitized step
  outcome, rerun the offline discovery domain, and compare /healthz revision.
  Do not mask failed checks, retry unrestricted playback, or update routing.
  Roll back catalog behavior in a reviewed revert PR while retaining the
  metadata-only deployment boundary; keep issue #6 open until separately
  authorized end-to-end evidence exists.

### Schedule-delivery anomaly (issue #5)

- Read `providerHealthCadence.deliveryState` together with scheduled conclusions,
  `provisionalMaturedRunDeficit`, `lastToEndSeconds` and interarrival gaps. A
  successful most recent run is not a cadence pass. A no-gap label is only a
  statement about observed intervals; inspect the provisional deficit as well.
- If history or workflow inventory is incomplete, use unknown; do not infer
  missing events. Expected minus observed is provisional, not a cron-slot map.
  Compare complete 24-hour windows and inspect retry/cancellation evidence.
  Do not alter cron, concurrency or add catch-up probes without evidence that
  the proposed change addresses the delivery mechanism. Retain issue #5 until
  independently stable; the offline watchdog domain covers the classifier.
- Inspect run/job start and completion for the longest observed interval and
  compare the run creation/update spans for overlap. GitHub documents that
  cron delivery may be delayed or dropped during high load; this is a possible
  explanation, not proof for this repository. Its off-hour 7/22/37/52 cron
  already avoids the top of the hour. No observed cancellation or overlap
  justifies changing concurrency. Do not fabricate missing scheduler events.

## 3. Mandatory handoff (copy into an issue or PR)

```text
Issue / symptom:
Runbook main revision / selected domain:
Observed UTC time / original run / job / step / attempt:
Main SHA / failing SHA / deployed SHA (or unknown):
Classification / exact sanitized reason:
Existing PR / overlapping change:
Domain / failing fixture / command:
Minimal changed files / before-after test results:
Exact-head CI run IDs / status:
Rollback commit / protected state to preserve:
Production or device verification (verified / not tested / blocked):
Open blocker / next smallest action / owner:
```

Use allowlisted reason codes, public run IDs, and commit hashes only. No
private manifests, tokens, signed stream URLs, raw upstream payloads, user
queries or personal paths in GitHub, reports or logs.

## 4. Next steps and verification gates

- Issue #6: PR #110 contains deterministic catalog recovery and metadata-only
  deployment verification. Independently authorize and isolate any media gate
  before use; do not infer live playback from deployment or CI.
- Issue #92: reconcile draft PR #103, manifest/search versus failed stream
  stage; avoid repeated probes while upstream cause is unknown.
- Issue #5: audit cadence using evidence collector; implement gap analysis
  independently of live probing. Do not treat 96 expected ticks as 96 actual runs.
- Real watchdog archive/retirement: verify complete sanitized audit, exact
  issue handoff, independent Drive retrieval and receipt before retiring.
- H5 / local replica: parked until prerequisites in the ledger are verified.
  H4.5 passing tests do not activate Han or prove production playback.
These are Dec 28, 2026 checkpoint references, not a live incident inventory.

## 5. Existing guides (retained technical source of truth)

| Area | Guides |
| --- | --- |
| General operations / rollback / release | [Operations](OPERATIONS.md), [reliability](RELIABILITY-TESTING.md), [protocol](PROTOCOL-TESTING.md), [transport](MEDIA-TRANSPORT-TESTING.md), [release checklist](PUBLIC-RELEASE-CHECKLIST.md), [state ledger](development-state-ledger.md) |
| Gateway / providers | [ReChord gateway](RECHORD-GATEWAY.md), [unified gateway](unified-gateway.md), [provider validation](PROVIDER-VALIDATION.md), [known provider evidence](known-provider-media-evidence.md), [Han quota repair](HAN-QUOTA-REPAIR.md), [JioSaavn monitor](JIOSAAVN-MONITORING.md), [Lossless Bridge monitor](LOSSLESS-BRIDGE-MONITORING.md), [Monochrome research](MONOCHROME-COMPATIBILITY-RESEARCH.md) |
| Discovery / catalog / qualification | [Engine](AUDIO-SOURCE-ENGINE.md), [roadmap](DISCOVERY-ENGINE-ROADMAP.md), [expansion](DISCOVERY-EXPANSION.md), [independent discovery](INDEPENDENT-PROVIDER-DISCOVERY.md), [next candidates](PROVIDER-DISCOVERY-NEXT-CANDIDATES.md), [lossless source expansion](LOSSLESS-SOURCE-EXPANSION.md), [Audius catalog](AUDIUS-CATALOG.md), [catalog maintenance](catalog-maintenance.md), [Openverse](openverse-discovery.md), [scoring](QUALITY-SCORING.md), [source qualification](independent-source-qualification.md), [recording qualification](recording-qualification.md), [compressed media](compressed-media-qualification.md), [playback qualification](RECHORD-PLAYBACK-QUALIFICATION.md) |
| Storage / local agent | [Drive storage](DRIVE-STORAGE.md), [documentation storage](DOCUMENTATION-DRIVE.md), [storage foundation](STORAGE-FOUNDATION.md), gateway heartbeat section and parked replica PR #88. Agent package-specific install/rollback remains separate; verify package and native service before changes. |
| Watchdog / reports | [Watchdog lifecycle](watchdog-report-lifecycle.md), [pipeline report contract](DISCOVERY-PIPELINE-REPORT-CONTRACT.md), [runtime reports](RUNTIME-DISCOVERY-REPORTING.md) |


### Provider lifecycle recovery (P2-N6)

See [Provider lifecycle storage and recovery](PROVIDER-LIFECYCLE-RECOVERY.md). Offline guards are not production authority. Never reset missing state, replay old qualification, or bypass access denial. Run the provider Instant domain and full Catalog validation before merging changes.


### Native Linux dev15 isolation repair (P5-N2.1)

Keep both acceptance units inactive between checks; never run concurrently. Verify package manifest and installed module bytes, then inspect systemd effective settings, service identity, mount and sanitized status. Reuse verified root-controlled disposable source under /opt (PrivateTmp hides /var/tmp); run test_linux_dev4, dev5, dev6, dev9 through dev15 using their full test_linux_devN module names with unittest, PrivateNetwork=yes, ProtectSystem=strict, ProtectHome=yes, PrivateTmp=yes, InaccessiblePaths=/srv/myaudiosources and only disposable test directory writable. Expected 72 tests, no skips. Preserve failures; do not relax sandbox or change genuine evidence. Native account temporary writes and selected transient sandbox probes are separate from fixture coverage. Direct runtime_preflight as root must reject unexpected_service_identity; read_evidence must reject missing/malformed/stale invocation; nonroot publish_evidence must reject invalid_publisher_identity before touching any path. Matching evidence readability alone is not authorization. See roadmap and ledger for operator evidence. No production activation or credential transfer during isolation repair.

### P5-N2.2 integration boundary (planning checkpoint)

See [roadmap P5-N2.2.1](PROJECT-ROADMAP.md#p5-n221--offline-integration-contract-audit-2027-01-01-pht) and ledger for the contract audit and pending gates. Existing native isolation repair above remains authoritative. Linux reporting and replication are deliberately blocked; the current gateway has a single heartbeat slot. Do not reuse Windows credentials, weaken the offline unit, register a production route or initialize catalog state to force a pass. The next change is an isolated synthetic identity model with no route wiring; actual new repair procedures and corresponding offline regressions remain to be developed.

### Agent identity model (P5-N2.2.2, offline only)

Run `python -m scripts.instant_repair_check storage` and `python -m unittest discover -s tests -p test_instant_repair_check.py -v`. The storage domain includes `test_agent_identity.py` and the unchanged legacy heartbeat suite. Reproduce scope conflict, missing/invalid credential, unauthorized or malformed/oversized report, out-of-bounds source time, replay or stale status using the fixed-clock synthetic tests. The model is dormant; its errors are not live endpoint diagnoses. For an actual incident, first inspect coarse status and the exact deployed revision; do not infer lost data from a stale heartbeat. Preserve Windows status, use separate owner-provisioned credentials only after reviewed authorization, and inspect clock evidence without resetting timestamps or replay history to force a pass. No sharing tokens, logging raw bodies, exposing the internal status reader, enabling outbound IP in the acceptance unit, or dispatching provider probes. If the offline check regresses, revert only the identity model PR and its linked tests/selection; rerun storage and full Catalog CI. Native and HTTP integration remain gated.

### Restricted reporting relay (P5-N2.2.3, offline only)

Use storage Instant domain (includes `test_agent_relay.py`) and runner tests. Reproduce disabled/credential-unavailable, invalid or stale source report, unapproved version, 401/403, 404/5xx, 409, 429, 3xx, timeout and invalid receipt using mocks. One attempt, no retry, no raw exception or response logging. An actual stale heartbeat is not loss of local data. Check the trusted source timestamp, deployed version, authorization and last verified status separately; no timestamp rewriting, reuse of Windows credentials, redirect-following or alternate URL. A missing proposed endpoint is expected until reviewed registration; no probing it. Preserve the dev15 network-denied unit and authoritative state. See P5-N2.2.3 roadmap for distinct exporter/relay account, handoff, TLS/egress and adapter acceptance gates. No native service exists in this PR. Roll back using reviewed revert of the relay and shared validator extraction; rerun storage and full Catalog validation. Do not enable any native networking or change tokens to make a fixture pass.

### Read-only catalog replica contract (P5-N2.2.4, offline only)

Run `python -m scripts.instant_repair_check storage`, runner tests and full Catalog validation. For actual client compatibility, use `python -B -m scripts.catalog_replica_parity /path/to/agent-v04-linux-dev15.zip` on POSIX with the verified original archive; the script verifies its pinned SHA-256, uses a disposable private directory and mock opener, and fails closed on different bytes. No VM or Drive is needed. Reproduce absent/shared/incorrect credential, unavailable snapshot, known recovered-previous snapshot, invalid receipt, digest mismatch, oversized/noncanonical body, revision conflict/rollback and explicit initialization. A 503 from the dormant contract is not proof of a real Drive outage. Never probe the unregistered endpoint, pass Drive credentials to the replica, return an older snapshot as latest, overwrite Drive from local data, remove checkpoints/markers or initialize an existing root to force success. Preserve trusted state; review current credential scopes, verified revision and actual mount/ACL/egress separately before native acceptance. The real adapter must enforce a streaming byte cap and TLS. Revert the isolated contract and linked tests if offline regressions fail; no production state restoration is implied. P5-N2.2.5 continues fault/recovery coverage.

### Integrated offline fault/recovery acceptance (P5-N2.2.5)

Run storage Instant domain (includes `test_agent_integration_recovery.py`), runner tests and full Catalog validation. With a verified original dev15 ZIP on POSIX, run `python -B -m scripts.catalog_replica_parity /path/to/agent-v04-linux-dev15.zip --faults`. Private disposable fixtures only; never inject faults in installed state. Check fixed outcomes, call count, preserved snapshot/checkpoint, last successful timestamp and independent Windows status. Timeout/unavailable without Retry-After: bounded mock retries only. 401/403, 404, redirect, checksum rejection, rate-limit/valid Retry-After or local write failure: do not loop or bypass. Existing scheduler persists cooldown and refuses corrupt status. Interrupted checkpoint-first write may retain old bytes but make them unreadable: preserve the advanced trusted checkpoint and recover only from fresh authenticated matching/newer revision. Missing or corrupt checkpoint/marker: stop for reviewed recovery, never delete/reinitialize. Retain last verified success on outages; do not treat stale status as lost files. Revert isolated fixture/selection/docs changes if CI regresses; no production state change. Actual native/HTTP adapter implementation and authorization gates are P5-N2.2.6.1–.4 in the roadmap. No VM needed until .6.3; no real credential or endpoint probe without explicit authorization.

### Restricted offline health handoff (P5-N2.2.6.1)

Read [offline health handoff](P5-OFFLINE-HEALTH-HANDOFF.md) and run the storage Instant domain (includes test_agent_offline_handoff.py), repair-runner tests and both offline CI workflows. Reproduce missing/unsafe paths, symlink/hardlink/FIFO, wrong mode/identity, stale or invalid source, noncanonical projection and failed replace on disposable fixtures only. No credential or network I/O. Reject and preserve source/last projection; never loosen permissions, run as root, refresh timestamp or initiate relay on failed export. Directory fsync failure after rename means uncertain publication, not successful export. Native setgid/ACL/mount/identity and unit verification remain gated at .6.3; .6.2 adds bounded transport and durable replay policy. Revert isolated script, fixtures and guide if checks regress. Do not install or enable example units, transfer tokens or modify the VM without approved native acceptance.

### 2027-01-02 PHT incident reconciliation checkpoint

See the [current roadmap checkpoint](PROJECT-ROADMAP.md#2027-01-02-pht--watchdog-reconciliation-current-checkpoint) for exact evidence. #187 and #92 closed after verified correction/recovery; #188/#189 remain open following owner-reported renewal pending normal scheduled evidence, #5 cadence and #6 broader scope remain open. Before committing tests that read new fixtures or docs, include their dependencies first or commit atomically; historical intermediate-commit CI failure is not a new production fault. All existing repair and authorization gates apply. This is an evidence checkpoint, not a new automatic repair rule.
