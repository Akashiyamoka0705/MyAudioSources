# MyAudioSources project roadmap v2.0

Approved planning baseline: 2026-12-29 PHT; reviewed main c4b0d7b0b366ddec5db86f1530cac3905eb094c2.
This is the project planning index, not live status or authority to activate sources. Read the [ledger](development-state-ledger.md) and [repair runbook](INSTANT-REPAIR-RUNBOOK.md) before changes. Specialist guides remain authoritative for technical detail.

## Objectives and constraints

Discovery-first eligible audio search, recording identity, measured quality, stream resolution and seeking, with curated fallback when discovery cannot satisfy the request. Prefer free infrastructure and Instant-first maintenance: small reversible changes, deterministic offline tests, exact-head CI, post-merge and independent runtime acceptance. No automatic model escalation, new paid dependency, access-control bypass, or source activation without eligibility and evidence.

## Phases

| Phase | Scope | State / exit gate |
| --- | --- | --- |
| P0 | Consolidate roadmap and ledger | This documentation PR; verify merge |
| P1 | Core independent discovery | Engine, catalog and metadata route implemented; issue #6 open; authorized live media and actual search acceptance pending |
| P2 | Unified fallback | Existing implementation; verify tier order, quality, stale reference recovery and failure handling; historical Muzo issue #92 closed; Serein #188/#189 open |
| P3 | Autonomous maintenance (parallel) | Watchdog and repair suites implemented; issue #5 cadence, complete real archive lifecycle and repair coverage pending; model pin unverified |
| P4 | Personal production acceptance | Real-device independent playback, seek, transitions, quality upgrade and fallback; explicit operator acceptance |
| P5 | Linux agent migration | VM foundation, dev15 native offline one-shot and selected isolation accepted; integration contract audit and dormant identity, relay, replica and offline recovery complete; native integration, reboot and rollback pending; preserve Windows baseline |
| P6 | Post-release expansion | Full audio caching, alternative storage, additional eligible providers, optional public release parked |

Allocate approximately 80% of development effort to core discovery and 20% to maintenance, not a completion percentage. Do not expand infrastructure merely because live qualification is blocked.

## P0-N1–P0-N4 search audit (read-only code review)

- P0-N1 / P0-N2: consolidate this index and ledger. R1–R4 completed; R5 metadata deployment gate passed; R6 offline acceptance passed, live blocked; R7 runbook implemented; R8 cadence diagnostics implemented, recovery pending.
- P0-N3: `addon_server/discovery.py` search resolves intent, starts bounded catalog lookup, runs registry identity/media qualification, and returns at most five tokenized candidates. `discovery_catalog.py` reads ready/restored snapshots with a two-second bound, revalidates up to three native references per adapter, and does not reuse cached media URLs. Runtime acceptance remains separate.
- P0-N3: `addon_server/unified.py` coalesces in-flight searches, enforces deadlines, selects qualified discovery results, and has known-provider fallback. Discovery results require confirmed Range and requested quality; known browse result caps are 30 for artist/album, 20 for ambiguous metadata, 10 otherwise. Atmos/other mode takes known route directly. Audit these exceptions against the agreed policy before changing behavior.
- P0-N4: prior chat goal was initial 5–10 results followed by expansion. Current endpoints return a single JSON response, not a demonstrated progressive delivery protocol. Existing bounded browse lead expansion and deduplication are not client-visible pagination. First verify client protocol support; prefer deterministic bounded offline tests and no extra upstream calls until justified.
- P0-N4: current known browse ordering uses match score and catalog corroboration, explicitly not popularity. Prior Apple Music, Last.fm and YouTube Music popularity research is a proposal, not implemented acceptance. Review official permitted metadata access and client needs; never let popularity override identity, rights or quality gates.
- Recovered historical regression queries include artist, exact track, broad theme and ambiguous titles; use synthetic or authorized fixtures for media qualification, metadata-only for other queries. Verify initial/repeated search behavior, deduplication, empty vs unavailable and stable ordering.

## Evidence and retained work

- Core identity, metadata corroboration, version rejection, bounded transport and ranking: [engine roadmap](DISCOVERY-ENGINE-ROADMAP.md).
- Serein alternate real-device test Dec 19: specific FLAC 16-bit/44.1 kHz stream, forward/back seek and track transitions passed; not independent discovery or universal compatibility.
- PR #117 merged c4b0d7b0b366ddec5db86f1530cac3905eb094c2; 596 full / 132 Instant checks on PR; post-merge runs 52343673393 and 52343673280 passed. Scoped failure handoff is no-retry, issue #6 only.
- Independent scoped run 52339759341: native lookup/resolution verified, media HTTP 503, Range and device not tested. Await specific safe diagnostic; no repeated media probes solely to recover missing evidence.
- Issue #5: 27 of 96 expected scheduled health runs in latest complete audit, 94 matured, provisional deficit 67; all observed successful. Cause unknown; no schedule change without justified evidence.
- Drive catalog snapshot and synthetic archive readback verified; complete real audit archive/receipt/retirement still pending. Windows v0.3 heartbeat previously verified; later checkpoint validation developed, deployment unverified.
- Prior chat proposals: two-day discovery cache expiry and 80% recycle threshold require policy reconciliation; separate disposable discovery cache from durable catalog and full audio cache. Full audio cache remains parked. MEGA backup and other storage alternatives not required now.
- Provider URL expiry is a diagnostic hypothesis, not proof; user renews confirmed expired credentials privately. Han quota protection remains disabled pending activation gates.
- Historical chat-derived items are planning notes, not independent implementation proof; verify against source and tests before marking complete.

## Permanent task register

Use P{phase}-N{task} in every development checkpoint, PR title/body, ledger entry and watchdog repair handoff where applicable. Number tasks independently within each phase; never renumber or reuse an assigned code. Append new numbers for new scope. Historical R1–R8 labels remain evidence references, not current task identifiers. When resuming in a new chat, read this register, current ledger and repair runbook; verify current revision and task evidence before acting.

| Code | Task | Baseline status |
| --- | --- | --- |
| P0-N1 | Consolidate project roadmap | PR #118 |
| P0-N2 | Reconcile ledger and historical accomplishments | PR #118 |
| P0-N3 | Audit search, discovery and catalog integration | Initial review complete |
| P0-N4 | Reconcile progressive search and popularity requirements | Requirements reviewed |
| P0-N5 | Verify documentation PR and refresh release checklist | Pending |
| P1-N1 | Authorized scoped live media qualification and targeted repair | Pinned CC0 fixture passed; broader acceptance pending |
| P1-N2 | Verify independent search and query intent regression cases | Pending acceptance |
| P1-N3 | Verify persistent catalog retrieval, refresh and recovery | Partial |
| P1-N4 | Verify client support for progressive results; implement if supported | Pending |
| P1-N5 | Review permitted popularity metadata and bounded ranking | Pending |
| P1-N6 | Verify identity, measured quality, stream resolution and Range end-to-end | Partial |
| P2-N1 | Verify discovery-first fallback and quality policy, including exceptions | Pending acceptance |
| P2-N2 | Verify curated provider ordering and failure handling | Partial |
| P2-N3 | Diagnose Muzo and confirmed add-on URL expiry; verify recovery | Historical #92 closed; device acceptance separate |
| P2-N4 | Verify stale reference recovery and unified route integration | Pending acceptance |
| P2-N5 | Qualify Han Hi-Res and activate only after all gates | Approved priority; blocked on eligibility and durable quota |
| P2-N6 | Persistent provider suspension management | Offline foundation merged PR137–147; production gates blocked |
| P2-N7 | Automatic provider recovery qualification | Offline acceptance merged PR148–156; production blocked |
| P2-N8 | Provider availability-aware fallback routing | Offline .1–.5 merged PR157–158; production blocked |
| P3-N1 | Diagnose and recover provider monitoring cadence (issue #5) | .1 evidence; .2–.4 verified PR171; .5 recurring gaps verified; correction pending |
| P3-N2 | Complete real watchdog archive, receipt, retirement and retrieval | .1 partial; .2 offline merged PR165; .3/.4 blocked |
| P3-N3 | Verify autonomous repair coverage, deduplication and safe escalation | .1–.2 offline verified PR167/169; .3 manual reconciliation evidence; autonomous acceptance pending |
| P3-N4 | Verify scheduled Instant execution arrangement and report persistence | Partial: offline converter merged; scheduler gate configured; historical replay verified; normal scheduled acceptance pending |
| P3-N5 | Watchdog external incident classification | Offline .1–.5 merged; live integration gated |
| P3-N6 | Credential expiry detection and authorized renewal handling | Offline .1–.2 merged PR163; .3 collection/renewal gated |
| P4-N1 | Prepare real-device acceptance checklist | Prepared; see playback qualification guide |
| P4-N2 | Test independent playback, quality upgrade and seeking | Pending |
| P4-N3 | Test transitions, fallback and recovery | Pending |
| P4-N4 | Obtain operator personal-release acceptance | Pending |
| P5-N1 | Verify dev15 package and native systemd service | .1–.4 native offline acceptance complete; production gated |
| P5-N2 | Verify restricted identity, storage and catalog replication | .1 accepted; .2.1 audit and .2.2–.2.5 offline models/recovery complete; .2.6.1 offline handoff complete; native gated |
| P5-N3 | Verify reboot recovery and Windows rollback | Pending |
| P5-N4 | Migrate production agent after acceptance | Parked |
| P6-N1 | Design disposable discovery cache expiry and recycling policy | Parked |
| P6-N2 | Implement authorized full audio caching and local fallback | Parked |
| P6-N3 | Evaluate alternative storage backends | Parked |
| P6-N4 | Evaluate Han activation and additional eligible sources | Han scope advanced to P2-N5; additional sources parked |
| P6-N5 | Evaluate optional user-owned libraries | Parked |
| P6-N6 | Complete public-release gates and obtain explicit approval | Parked |

## Next batch and historical alias mapping

Prior N1–N4 map to P0-N1–P0-N4. Prior N5 maps to P1-N1; N6 to P2-N1; N7 to P3-N2; N8 to P4-N1. These are aliases only; use full codes going forward. Finish P0-N5 before advancing core work. P3 can run in parallel without displacing core discovery. See [release checklist](PUBLIC-RELEASE-CHECKLIST.md) for separate public-release requirements.

## Approved provider lifecycle amendment (2026-12-29 PHT)

Execute P2-N5 through P2-N8, then P3-N5/P3-N6 before resuming remaining P3 tasks. Han qualification precedes activation; activation also requires lifecycle and routing gates. Keep existing priority Serein primary, Serein alternate, Muzo, then eligible Han. Suspended providers are skipped, not deleted. Restore original priority only after qualified recovery. Independent discovery remains first for supported modes.

P2-N5: existing han_config and han_quota are offline only. Confirm authorized access/material, provider counting/reset semantics and allowance, durable single-host SQLite topology, charge every applicable attempt including probes, and fail closed on missing/invalid/exhausted ledger. Reported 100/day and local 90/rolling 24h are not verified provider terms. No live probe or production activation until gates pass. See HAN-QUOTA-REPAIR.md.

P2-N6/P2-N7: deterministic persistent state, separate operator disable from outage suspension, distinguish isolated track 404 from repeated fresh-reference failure, manifest 404/410, access denial, rate limit and transport/5xx. Empty valid search is not failure. Respect Retry-After; no bypass or credential guessing. Bounded scheduled recovery only, require fresh identity/quality/stream/Range evidence appropriate to provider before restoration. Missing or corrupt state must not silently clear suspension. Define durable storage and concurrency before integration.

P2-N8/P3-N5/P3-N6: exclude suspended providers from normal routing; preserve identity and quality gates. Report external incidents separately from internal defects, deduplicate escalations, retain evidence and do not suppress unexpected internal failures. Confirm expiry before authorized renewal; otherwise request operator action privately. No new paid service or model upgrade. Use offline tests, exact-head CI and post-merge verification.

P2-N6.7.1–P2-N6.7.5 production-readiness subtask register: see [provider lifecycle recovery](PROVIDER-LIFECYCLE-RECOVERY.md). The read-only Linux host preflight is not deployment approval; independent receipt host, trusted clock/key custody, private transport, and restart/outage acceptance remain necessary.


## 2026-12-30 PHT — verified P2-N6/P2-N7 checkpoint

Permanent codes unchanged. P2-N6 offline foundation PR137–147 merged;
production acceptance remains blocked by independent durable hosts, trusted
time, key custody, private transport, publication reconciliation and native
restart tests. P2-N7 status:

| Code | Status / evidence |
| --- | --- |
| P2-N7.1 | Scheduling policy merged PR148; post-merge checks passed |
| P2-N7.2 | Scoped qualification contract merged PR149; post-merge checks passed |
| P2-N7.3 | Recovery classification merged PR150; post-merge checks passed |
| P2-N7.4 | Guarded completion merged PR151; post-merge checks 52571750920 / 52571750936 passed |
| P2-N7.5 | Persistent backoff first increment PR152 merged 889d6c62e07e139db6c0929c6f28bae7c60c2d47; exact-head 52571879766 / 52571879773 passed; post-merge pending |
| P2-N7.5.1 | Next: prevent legacy scheduling bypass; interrupted reservation handling |
| P2-N7.6 | Pending offline integration acceptance and Instant repair review |
| P2-N8 | Offline implementation and regression acceptance; no production activation |
| P3-N5 / P3-N6 | Pending watchdog incident and credential integration |

Schema v5 is preproduction only; v4 fails closed, no automatic reset/migration.
Han remains disabled, Muzo live recovery unverified. P2-N5 activation remains
blocked; no new live probes. Keep this roadmap and ledger synchronized at
each merged milestone, retaining exact CI evidence and explicit runtime gaps.


### P2-N7.5 continuation

PR152 post-merge Catalog 52572238650 and Instant 52572238331 passed.
P2-N7.5.1 PR154 merged 3b92f32ce0192d3f72e4d7cc5d8740a2e943e403;
exact-head Catalog 52572438341 and Instant 52572438415 passed.
P2-N7.5.2 guarded reviewed hold release is the next offline increment;
acceptance pending. P2-N7.6 follows. Production remains blocked.


P2-N7.5.2 PR155 merged 0b3b741760bd5434d9ea3ba79b4368650218d357;
exact-head Catalog 52572819630 and Instant 52572819465 passed.
PR154 post-merge Catalog 52572685747 and Instant 52572685707 passed.
P2-N7.6 integrated offline acceptance next; P2-N8 remains pending.


P2-N7.6 PR156 merged 2f2414bdbe0cada7e3d09d64417839431e74b04b;
exact-head Catalog 52573225433 and Instant 52573224536 passed.
PR155 post-merge 52573114300 / 52573114259 passed.
P2-N7 offline acceptance complete; production gates remain blocked.
P2-N8 subtasks: .1 pure ordered availability policy; .2 search dispatch
integration; .3 stream/token and fallback dispatch integration; .4
fresh authority failure and concurrency acceptance; .5 Instant repair
acceptance. No production switch until P2-N6.7 and Han-specific gates.


P2-N8.1 PR157 merged af739012a5cb8cfd17bcc6cb68639a7e4d066a11;
exact-head Catalog 52574551785 and Instant 52574552250 passed.
PR156 post-merge 52574402046 / 52574402245 passed.
P2-N8.2–P2-N8.5 — opt-in Unified acceptance (PR #158):
| Code | Offline result | Production |
| --- | --- | --- |
| P2-N8.2 | Fresh configured/accepted search and browse dispatch | Not wired |
| P2-N8.3 | Old token, scoped resolver, fallback and verifier gating | Not wired |
| P2-N8.4 | In-flight result rejection, shared waiter recheck, authority and configuration failures | Not wired |
| P2-N8.5 | Provider Instant regression domain (116 local tests); offline gateway smoke | Offline CI passed; production unverified |

P2-N8.2 original head Catalog 52575137857 and Instant 52575137830 passed;
PR157 post-merge Catalog 52574985823 and Instant 52574985926 passed.
PR158 merged ca4873d00db813cf927b0be5d116a9ce8f2a6879; exact-head Catalog 52648712356 and Instant 52648712437 passed; post-merge Catalog 52648868349, Instant 52648868335 and Unified offline smoke 52648868399 passed.
No production provider activation. Remaining P2-N6.7 topology/authentication,
P2-N5 Han eligibility/quota, root route scope and real-device gates remain open.
Next offline priority after exact-head acceptance: P3-N5, then P3-N6.


### 2026-12-30 — P3-N5 checkpoint

- P3-N5.1 merged in PR #159 (`1eea22fd4b127cfaa42a3ddc7acc302cf7fc2f14`); exact-head Catalog 52650817204 and Instant 52650817205; post-merge 52652093317/52652093222 passed.
- P3-N5.2 merged in PR #160 (`e510333c82b44e3aadf9c9499693df006f3bc322`); exact-head Catalog 52652507490 and Instant 52652507463; post-merge 52786679459/52786679652 passed. Advisory decisions only.
- P3-N5.3 merged in PR #161 (`ae19082578aa807ec1d2a83a20bec4a2d4f71c8c`): canonical generation/episode/provider/incident identity, verified-scope deduplication recommendations, no receipt creation or suppression. Eight malformed-key cases reproduced before correction; all nine focused tests pass after correction. Exact-head Catalog 52787110789 and Instant 52787110673; post-merge 52787319103/52787319246 passed.
- P3-N5.4/.5 merged in PR #162 (`0f20c07ae88c3fb6c2253ad21542a1ca6abf0a9e`): fixed sanitized advisory JSON contract, all provider/state/incident combinations, conservative scope and receipt checks. 14 focused tests passed; exact-head Catalog 52787652303 and Instant 52787652424, post-merge 52787952362/52787952316 passed. Live integration remains gated. No production authority or activation.
- Watchdog #132 and #133 closed as completed after all six original run attempts and corrected fixture diffs verified (#131 and #139). Exact and post-merge CI evidence in issue comments. #5 cadence, #6 independent discovery and #92 Muzo remain open. No deployment or device test.

### P3-N6 and watchdog follow-up (2026-12-30 PHT)

- P3-N6.1–.2 merged PR #163 (`9b5cfbe6aecb8f6892f764f34bae66e132455389`): distinguish HTTP access/endpoint failures from explicit official expiry evidence, require generation match, verified scope and trusted time, and separate authorization/method review from actual renewal. Six focused tests passed; exact-head Catalog 52788257659 and Instant 52788257718; post-merge 52788465822/52788465825 passed. P3-N6.3: authorized evidence collection, operator-managed private renewal, new-generation qualification and deployment acceptance remain gated; never rotate or activate automatically.
- #5: run 52762300624, complete 24h window, 26/96 observed scheduled successes, matured deficit 68, 25 gaps >30m. No cause established; no schedule change.
- #92: scheduled 52706744347 passed manifest/search/stream for both Muzo targets, after 52477242098 attempt 2 stream HTTP 404. Keep open pending reliable qualification; #103 parked.
- #6: historical scoped CC0 run 52758154275 verified native lookup, resolution, FLAC and nonzero Range at deployed revision c25a02f43522660c0bcdd90488a509050b798e86. Not general discovery or device playback; keep open.
- P3-N2: archive 52772756505 completed but latest partial report 20261230T144313Z-c25a02f43522 remains active; actual log says incomplete/untracked audit pending. No verified report-specific receipt/readback; no retirement or alteration. Next complete audit must incorporate fixed CI escalations and missing telemetry without inventing evidence.

### Next focus after P3-N5/N6 offline acceptance

1. P3-N2: reconcile a complete watchdog audit from actual connector evidence,
   verify exact issue handoff and report-specific archive receipt/readback
   before retirement. Retain partial reports; don't overwrite historical evidence.
2. P3-N3/P3-N4: verify real repair handoff and model/schedule evidence, with
   existing offline Instant repair commands; no extra schedule or model upgrade.
3. P3-N1: continue existing cadence window analysis; resolve proven delivery
   mechanism before any scheduling change. P3-N6.3/P2-N6.7: authorized
   official credential evidence and independent durable authority remain gated.
4. P1-N1/#6 and P2-N5/Han: broader scoped authorized discovery and native
   device acceptance/eligibility remain separate production gates.

### P3-N2 checkpoint — 2026-12-31 PHT

- P3-N2.1: seven active audit files observed; latest partial report remains
  unchanged, no archive-index found. Historical audit evidence incomplete.
- P3-N2.2: offline archive-readiness hints merged in PR #165 at
  `0477c33766309c31ebb599a9c605d757950cd5d4`. Seven focused tests passed
  locally (three new). Exact-head Catalog 52790748000 and Instant 52790747991
  passed; post-merge Catalog 52790870052 and Instant 52790870063 passed.
  The historical partial report returned five review flags: finding evidence,
  issue handoff, partial audit, stage evidence, and unknown workflow history.
  Hints are advisory only; retain existing archive eligibility and all pending
  real-evidence gates. See watchdog lifecycle specialist guide.
- P3-N2.3/.4: real complete audit, issue handoff, verified report-specific
  archive receipt/readback and retirement remain blocked. Do not promote
  partial evidence or delete reports. P3-N3/P3-N4 remain separate.

### P3-N3.1 — generic escalation replay safety (2026-12-31 PHT)

- Review: issues #5, #6 and #92 remain open. Generic recovery lacked a
  run/attempt replay guard; scoped fixture handoff already had one. No evidence
  of a duplicate historical attempt is asserted.
- Offline patch: exact paginated open-issue title matching, bot-authored
  run/attempt markers in body/comments, ambiguous/read-error stop. Failing
  before and 11/11 focused tests passing after (six new). PR #167 merged at
  `84eb20e4048f013833c47ece0d06452d6e52693e`. Exact-head Catalog 52792124960
  and Instant 52792124851 passed; post-merge Catalog 52792300177 and Instant
  52792300127 passed. Independent real-event acceptance pending. Existing retry
  policy and scoped fixture
  handoff unchanged. See watchdog lifecycle guide. No live probe or issue closure.

### P3-N3.2 — offline repair coverage (2026-12-31 PHT)

- Identified 19 of 38 selected modules absent from Instant path filters;
  four existing mocked report/archive/retrieval/probe test modules and the
  repair-runner self-tests were absent from the selected watchdog domain.
- Added five modules to the selection (43 unique overall); synchronized
  positive PR/push path filters for both offline workflows. The new coverage
  regressions fail before the patch and pass after. Local watchdog 82/82
  passed, including a rerun with Python network connections blocked; local
  YAML parse passed. PR #169 merged at
  `658b58bd31a909f91bb78656b7d8f99444c69e6e`. Exact-head Catalog 52793556971
  and Instant 52793557132 passed; post-merge Catalog 52793723134 and Instant
  52793723043 passed. P3-N3.3 real-event acceptance pending.
- Broader change-triggered offline CI only; no new schedule or live probes,
  no production/routing/credential change, no issue closure. See runbook and
  watchdog lifecycle guide; rollback via isolated reviewed revert.

### P3-N1 monitoring cadence checkpoints

| Code | Scope | Status |
|---|---|---|
| P3-N1.1 | Collect schedule delivery evidence (#5) | Historical evidence collected |
| P3-N1.2 | Observed run-start delay evidence | Offline verified (PR #171) |
| P3-N1.3 | Successful scheduled check freshness | Offline verified (PR #171) |
| P3-N1.4 | Advisory monitoring actions | Offline verified (PR #171) |
| P3-N1.5 | Consecutive real audits and corrective acceptance | Pending |

No cron change or provider state mutation; root cause unconfirmed.

- PR #171 merged at `fe94aa3db3282ea39a7f9c42b5e42631d63340c0`. Exact-head Instant 52797000876 and Catalog 52797000912 passed; post-merge Instant 52813160743, Catalog 52813160802 and evidence collector 52813160871 passed. The push-triggered collector (not a scheduled audit) observed 27 successful scheduled runs, 94 matured ticks, provisional deficit 67, 26 gaps above 30 minutes, freshness 780 seconds (completion proxy), and 26 first-attempt start-delay samples (maximum 0 seconds). It advised schedule delivery and deficit review. Issue #5 remains open; no proven scheduler cause or consecutive scheduled acceptance. No new provider probe, retry, schedule or routing change.

- P3-N1.2/.3 follow-up: strict first-attempt and completion-window validation; two new regressions fail before and all 15 focused tests pass after. PR #173 merged at `e12a5ef78a91fbdfa5e543ceb30373519e84c2f8`; post-merge Catalog 52814519624, Instant 52814519635 and evidence collector 52814519666 passed. Independent scheduled acceptance remains pending. No change to issue #5 disposition.

- P3-N1.5: push-triggered collector 52814519666 / job 163484409716, window 2026-12-29 18:36:07Z to 2026-12-30 18:36:07Z: complete history and workflow inventory, zero failed runs, 27 scheduled successes of 96 expected (94 matured), provisional deficit 67, 26 gaps above 30 minutes, longest 4859 seconds. Freshness proxy 1236 seconds, 26 first-attempt samples, zero unknown attempts. No new scheduled watchdog report observed; root cause and consecutive scheduled recovery remain unverified. Retain issue #5 and existing schedule. P3-N2.3/.4 and P3-N3.3 remain gated on real evidence.

- P4-N1: personal device acceptance checklist prepared in [ReChord playback qualification](RECHORD-PLAYBACK-QUALIFICATION.md); existing v1 template retained. Independent discovery, quality upgrade, fallback/recovery and operator acceptance separated. P4-N2–P4-N4 not run; require actual device evidence and authorized route scope. No production change.


### P5-N1.1 — local agent source recovery (2026-12-31 PHT)

Recovered existing saved archives, without editing or installing them:

| Archive | SHA-256 |
| --- | --- |
| agent-v04-linux-dev15.zip | `f9460ab147559c3dc6dc7cba26e3fe28bcc6f845760637d4445fc667f1c1d9b6` |
| agent-v04-linux-dev14.zip | `507170f86d9afe2803831578121f7334973e250a5b344258219f3acc6d8a3c6d` |
| agent-v04-dev42.zip | `80f2603372c97e502ef40ea2fe8e8489fe5e2c5e49920d37e67d30fe787fe8c7` |

Also recovered earlier dev14/dev15 archives. All five passed ZIP CRC and safe
path checks; these locally computed hashes identify the recovered bytes, not
an independent release signature. Linux dev15 contains all 63 dev42 Python
files (six differ) and 20 additional Python files. All 83 parse successfully.
Its version is 0.4.0-linux-dev15. Offline command in a disposable extraction:
`umask 077; PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -v`.
285 discovered, 271 passed, 14 root-owned fixture skips, zero failures
(4.451 s, Python 3.12). Publisher namespace correction exists in dev15,
including 12 focused tests which passed; actual native service remains
unverified. The manual acceptance unit exists, but its README still refers
to dev14 and its disk UUID is installation-specific. Review the unit,
publisher namespace and native identity before any transfer or installation.
Do not treat this as a production package or overwrite existing state.
Retain unchanged original archives and Windows agent; no credentials,
production routes, mounts, services, schedules or provider access changed.

| Code | Scope | Status |
| --- | --- | --- |
| P5-N1.1 | Recover dev14/dev15 and verify archive/source baseline | Complete (recovery and unprivileged offline checks only) |
| P5-N1.2 | Reconcile Linux package and documentation; retain immutable originals | Offline package prepared |
| P5-N1.3 | Review manual systemd acceptance contract and publisher namespace | Static and offline review complete |
| P5-N1.4 | Full offline/privileged fixture and native one-shot acceptance | Native offline acceptance passed (operator evidence) |
| P5-N2.1 | Restricted identity, mount and storage isolation acceptance | Native isolation acceptance passed (operator evidence) |
| P5-N2.2 | Catalog replication and authenticated outbound reporting acceptance | .1 audit and .2–.5 offline models/recovery complete; .6.1 offline handoff complete; native acceptance gated |
| P5-N3.1 | Reboot and restart recovery | Pending |
| P5-N3.2 | Windows baseline and reviewed rollback | Pending |
| P5-N4 | Production migration with owner acceptance | Parked |

Keep Windows baseline and existing repair gates. Follow the storage-domain
Instant runbook; preserve failed evidence and stop rather than relax checks.

- P5-N1.2: uploaded original Linux dev15 SHA-256 matched recovered baseline. Consolidated documentation-only ZIP `agent-v04-linux-dev15-consolidated.zip`, SHA-256 `10c1c84b8216cf99817b1f65978dce1d1876de3af5c087abf2ce76f0156fc4dc`, 140 files; corrected acceptance README, added checksum manifest and packaging note, two byte-identical builds. Original Python, unit and example config unchanged. Disposable development container: 285 tests passed, zero skipped/failures, 10.544 seconds, including privileged fixtures. Artifact delivered in chat, not committed to repository. Native VM and fixed UUID match unverified; no installation or activation. Next P5-N1.3. Preserve original archives and Windows agent.

- P5-N1.3: consolidated ZIP digest reverified; systemd 257 static `systemd-analyze verify acceptance/myaudiosources-offline-acceptance.service` exit 0; publisher namespace 12/12 focused tests and full 285/285 offline tests (11.281 s, root disposable container). Publisher requires trusted PID 1 mount view, exact eight writable binds and writable publisher root; agent requires read-only root. Privileged `+` prestart native namespace behavior is not established by static verification or mocked tests. Before native start verify actual ext4 UUID matches both unit and publisher, service identity, trusted root-owned code, directory ownership and mount topology; no changes to existing state or security controls to force success. Follow package acceptance README and storage Instant runbook. P5-N1.4 native one-shot pending operator access; no installation or production activation.

### P5-N1.4 — native offline acceptance (2027-01-01, operator evidence)

- Ubuntu ISO checksum confirmed by operator. Consolidated archive SHA-256 and
  internal manifest matched the P5-N1.2 baseline. Native Ubuntu systemd 259.9,
  Python 3.14.4; provisioned ext4 mount identity matched the package, service
  account and directory ownership verified. Existing offline config matched
  the example without overwriting it.
- Unprivileged native suite: 271 passed, 14 skipped. Root-controlled disposable
  native regression: **285/285 passed**, zero skips, 3.095 s, exit 0, with
  private networking and temporary directories, protected home/system and
  inaccessible data root. Initial staging under /var/tmp failed with
  226/NAMESPACE before tests ran: PrivateTmp hid the source. Moving verified
  staging to /opt resolved it without weakening isolation. Preserve this
  failure evidence; Python 3.14 HTTPError cleanup ResourceWarnings remain a
  nonfatal maintenance item. Existing data-root files were unchanged by tests.
- Separate root-owned dev15 acceptance directory and static unit installed;
  deployed modules byte-matched verified source. Only the three code-path
  references changed in the unit, not its security settings. Both old and new
  units passed systemd verification. Original acceptance directory and unit
  retained, not overwritten.
- Two manually started native one-shots (VM journal 2027-01-01) returned
  Result=success, ExecMainStatus=0; clean shutdown, version 0.4.0-linux-dev15,
  92.84 GiB free of 97.87 GiB, outbound heartbeat disabled. Fresh invocation
  evidence verified on the second run. First-run status, lock, diagnostics
  and log files were service-owned 0600; evidence directory root-owned 0750
  and evidence file root-owned 0640, service group. Earlier lifecycle probe
  remained present. Status JSON contents not independently inspected in
  the supplied evidence. Both acceptance units ended inactive/static.
- Native positive-path acceptance is complete, not production readiness.
  Do not run old and new units simultaneously (shared state and evidence).
  The earlier dev14 code is retained as historical baseline, not a proven
  working rollback. No production installation, network activation, heartbeat,
  catalog sync, credential transfer or provider change. Actual negative
  identity/mount/storage isolation, replication, reboot and rollback
  remain pending. Next: P5-N2.1, restricted native isolation checks.


### P5-N2.1 — native isolation acceptance (2027-01-01, operator evidence)

Static systemd exposure 0.8; saved dev15 status healthy, mode 0600. Native account checks 15/15 (eight temporary writes, seven non-writable paths), UID/GID 986, no extra groups. Transient sandbox run-p3412-i1688: 20/20, exit 0, 108 ms; selected controls enforced including IPv4/IPv6 socket denial, AF_UNIX allowed, read-only root, hidden raw disk and protected home. Verified-source focused regression run-p3448-i5836: 72/72, zero skips, 0.055 s, exit 0. Direct installed-function checks 6/6: root runtime and nonroot publisher rejected, missing/malformed/stale invocation rejected, matching evidence readable. Mount substitution remains fixture-based; no destructive live mount test or full production security claim. No runtime changes. Next P5-N2.2: offline catalog/reporting contract review before any authorized outbound acceptance. P5-N3.1/.2 and P5-N4 remain gated.

### P5-N2.2.1 — offline integration contract audit (2027-01-01 PHT)

Reviewed main `c2b05e7e4a36015bdfbe9511f7951c1933fd642f`, PR #88's exact documentation patch and recovered original Linux dev15 archive (SHA-256 per P5-N1.1, ZIP CRC valid, all 83 extracted Python files byte-identical to archive). P5-N1.2 consolidated package was a documentation-only repack; this audit used the original runtime, not an independently re-downloaded consolidated ZIP. Focused local regressions with umask 077: `python -B -m unittest test_linux_dev2 test_linux_dev3 test_catalog_transport test_catalog_sync test_catalog_durable -q` — 24/24 passed, no skips, 0.606 s, offline. Prior PR #180 exact-head Catalog validation 53137923733 and Instant repair checks 53137923787 passed; post-merge Catalog 53138024957 and Instant 53138024967 passed.

- Gateway `addon_server/app.py`: one `AGENT_REPORT_TOKEN`, one process-memory heartbeat slot, coarse status readback. A second agent using the shared token would replace Windows status; restart loses that slot. Existing six heartbeat tests cover the legacy contract only. Linux payload uses the existing schema, but identity is not bound to a separate credential.
- Linux dev15: `run_agent` rejects enabled reporting or catalog sync before logging/worker startup; installed offline unit is IP-network-denied. Fixed heartbeat URL, existing no-redirect transport, explicit catalog opt-in. Keep these gates intact. No credentials copied, no VM or gateway changes.
- Replica: fixed proposed GET `/agent/catalog/snapshot` is not registered by the reviewed gateway app/catalog-runtime modules; production deployment not probed. Existing Drive snapshot store validates canonical schema/revision/checksum; runtime exposes status only. Client bounds bytes (8 MiB), rejects redirects and requires a unique SHA-256 header for durable retrieval. Local and server schema 1 share source allowlist, 10,000-record and 8 MiB limits; exact compatibility still needs cross-version fixtures.
- Existing scheduler is disabled in Linux; it does not initialize a replica. Durable publication uses a private catalog root, marker, checkpoint and lock; checkpoint-first interruption can leave the old snapshot unreadable until matching/newer authenticated recovery, so do not claim uninterrupted last-known-good availability or reset the checkpoint. No code activation or live retrieval.
- PR #88 remains parked (Windows-focused design); retain read-only metadata-only pulls, no inbound listener/remote command, separate credentials and Drive authority. Do not merge its historical branch blindly.

Proposed implementation order (all offline first; native/production acceptance separate):

| Task | Work and acceptance gate | State |
| --- | --- | --- |
| P5-N2.2.1 | Review exact contracts, existing tests and PR #88; reconcile prior CI | Audit complete |
| P5-N2.2.2 | Isolated authenticated agent identity/status model, distinct Linux and legacy Windows scopes; synthetic tests for cross-token rejection, separation, missing config, malformed and stale reports, unchanged legacy response | Implemented offline; no route wiring |
| P5-N2.2.3 | Design separate least-privileged outbound relay: fixed destination, no inbound listener or arbitrary URL, bounded sanitized read-only health projection, separate credential/storage and network controls; demonstrate failure containment with mocks | Offline model complete; native adapter pending |
| P5-N2.2.4 | Read-only replica contract with distinct catalog credential, verified canonical snapshot, digest and revision, schema parity fixtures, protected staging/lock and explicit initialization; independent Drive authority retained | Offline contract and pinned dev15 parity passed |
| P5-N2.2.5 | Offline regression for outage, corruption/rollback, interrupted publish, rate limit, stale status, unavailable credentials and Windows independence; document rollback and Instant repair entry | Offline fault acceptance passed |
| P5-N2.2.6 | Owner-approved native relay/replica acceptance with synthetic data first, verify security boundaries, no production credentials until reviewed authorization | Gated |

Do not enable dev15 networking or share the existing Windows bearer token. New functionality must remain dormant until independently reviewed. Reboot/restart and practical rollback still require P5-N3; migration remains P5-N4 gated.

### P5-N2.2.2 — dormant agent identity model (2027-01-01 PHT)

Implemented `addon_server/agent_identity.py` and synthetic tests. Fixed windows/linux scopes have distinct configured credential digests, reject cross-token and shared-credential configurations, and store only separate coarse health projections in process memory. Authorization precedes body parse; 16 KiB cap, strict JSON duplicate/nonfinite rejection, schema/measurement checks, UTC source age and future-skew bounds, per-scope ordered timestamp/replay check. Missing credential disables that scope. Legacy response shape is retained in the model; stricter timing/schema rules are not imposed on the live Windows endpoint. No gateway import, routes, environment changes, real secrets, VM changes, I/O or network activation. Scope comes from a future trusted route adapter, never the report body. Internal status reader is not a public route. Replay/order memory resets on process restart; durable replay/provisioning/rotation and HTTP adapter/body streaming remain separate review gates. Do not wire the model into the existing legacy route or weaken dev15's sandbox as part of this change.

Offline local validation: 13 new tests, all 6 existing legacy ASGI heartbeat tests, storage repair domain 39/39 (including those 19), runner self-tests 14/14. Initial runner failure was a missing local scratch test module; initial storage errors were missing scratch script and inherited SOCKS proxy dependency. Recovered exact-main fixtures and ran only the mocked suite with inherited proxies unset; all passed. Exact `addon_server/app.py` blob unchanged (`a19ebe4e2108dc7c421b5e1216f323964e6a521f`). PR #181 exact-head Catalog 53138494751 and Instant 53138494763 passed; merge `d00098d5915ffa193daeddba40b7f968e4b4fa84` post-merge Catalog 53138581781 and Instant 53138581746 passed.

Next P5-N2.2.3: design/test a separate restricted reporting relay with synthetic inputs; no native networking until explicit authorization. Rollback: reviewed revert of this isolated code/tests/repair-selection/docs change; no runtime state, VM configuration or credentials to revert.

### P5-N2.2.3 — dormant restricted reporting relay (2027-01-01 PHT)

Implemented `addon_server/agent_relay.py` using a shared pure health validator extracted from the dormant identity model; existing identity and legacy endpoint tests preserved. Explicit opt-in, one injected POST attempt only, to proposed fixed HTTPS `/agent/linux/heartbeat` (not registered; no live route or request). Strict bounded source bytes, approved dev15 version only, original UTC timestamp retained, health-only allowlist excludes paths, raw warning content, catalog state, credentials, requested identity and arbitrary destinations. Independent Linux credential format; cross-token rejection is demonstrated at the mock identity receiver (the relay alone cannot know the Windows credential). Bounded receipt contract, precise fixed outcomes for authentication, unavailable endpoint, conflict, rate limit, redirect, transport error or invalid receipt; no retries or exception text. No service, timer, disk access, environment lookup, network client or production activation. Transport is injected and trusted; timeout, response limit and no-redirect parameters are requirements, not proof that a native adapter enforces them.

Native design gate: separate offline exporter under the existing agent identity reads only the verified fixed status file and atomically publishes the minimal projection to a dedicated handoff directory. Before native use review fixed mount/device identity, no symlink/hardlink traversal, bounded regular file access, atomic export, ownership/modes and freshness. A distinct non-root relay account gets read-only access only to the handoff, never the data tree or Windows credential. Root-controlled code and dedicated credential injection; no credential in spool, CLI, logs or repo. Keep the dev15 acceptance unit IP-network-denied. Separate relay unit must prove no inbound listener, no filesystem writes except explicitly scoped transient needs, no private network targets, verified TLS, no inherited proxies/redirects, total deadline and bounded response read. Dynamic DNS/egress enforcement, source file permission/reader implementation, real HTTP adapter, route registration and scheduling remain gated; document and test before authorizing native integration. Never insert real secrets or enable networking to pass offline tests. Do not treat mock delivery as actual deployment health.

Offline results: 10 new relay tests and 13 existing identity tests passed (23/23); storage domain 49/49, including unchanged 6 legacy endpoint tests; repair-runner 14/14; no skip or failure. Mock adapter verifies credential separation, Windows independence and duplicate-report conflict. Gateway app blob unchanged `a19ebe4e2108dc7c421b5e1216f323964e6a521f`. PR #182 exact-head Catalog 53147510974 and Instant 53147511030 passed; merge `214e0d8b8b032f4aabc7af2b06ec02f066338789` post-merge Catalog 53147634415 and Instant 53147634429 passed.

Next P5-N2.2.4: isolated authenticated read-only catalog replica contract and schema parity. Rollback: reviewed revert of this module, shared validation extraction, tests, selection and documentation; no native state or credential changes.

### P5-N2.2.4 — dormant read-only replica contract (2027-01-01 PHT)

Implemented `addon_server/catalog_replica_read.py`: separate catalog bearer credential (distinct from explicitly supplied configured heartbeat scopes), authorization before any trusted latest-read callback, disabled without catalog credential, one read, canonical schema/digest/revision/record-count revalidation, strict receipt shape and 8 MiB body limit. No request-controlled revision, path, URL or write/bootstrap method. Success returns canonical bytes with single `X-Catalog-SHA256`, identity encoding, JSON content type, size and no-store; errors disclose no raw data or upstream detail. Refuses `recovered_previous` even though the server may use older verified state for cold start; never silently seed a new replica with known older data. Actual newest-store binding and streaming limits remain gated; injected callback is trusted, not proof of Drive permissions. No gateway registration or live retrieval; separate catalog credential must be compared against actual configured Windows/Linux credentials before activation.

Cross-version check `python -B -m scripts.catalog_replica_parity /path/to/agent-v04-linux-dev15.zip` verifies the recovered original ZIP SHA-256 `f9460ab147559c3dc6dc7cba26e3fe28bcc6f845760637d4445fc667f1c1d9b6` before importing client code from a private copy. POSIX disposable root only; mock HTTP opener and synthetic three-source metadata; no live Drive, VM, credential or network use. Server and actual dev15 canonical serialization and parsed values matched; pinned revision-2 fixture SHA-256 `a806c1601675c8071ddafe24de3137855badb872b3114a31185bb2d79027b88e`. Both parsers rejected selected malformed/noncanonical/credential-shaped fixtures. Existing GET URL and digest header validated; real dev15 durable pipeline rejected implicit initialization, accepted explicit initialization, verified readback, returned unchanged for matching revision, rejected older and conflicting equal revisions, then accepted newer revision. This is selected schema parity, not exhaustive compatibility, race-proof ACL or actual TLS/Drive acceptance. The archive is not part of GitHub CI; the pinned golden fixture and refusal of wrong archive are CI regressions.

Offline storage repair domain 58/58 (9 new replica contract tests), runner 14/14; separate pinned archive parity passed. Prior PR #183 exact-head Catalog 53148293052 and Instant 53148293056 passed; merge `04d1495870bd77dfd2323efb4cd5e59e2c1f0051` post-merge Catalog 53148388920 and Instant 53148388846 passed. Existing gateway app blob unchanged `a19ebe4e2108dc7c421b5e1216f323964e6a521f`.

Next P5-N2.2.5: offline fault/recovery regressions including interrupted publication, corrupted/missing checkpoint, bounded retry and rate limit. Native staging permissions, actual storage/egress, authenticated HTTP route, credential provisioning, durable replay and production authorization still gated. Drive remains authoritative; never upload local replica, initialize existing state, reset checkpoint or change VM. Rollback: reviewed revert of this isolated contract/tests/parity script/runbook/selection; preserve all local and Drive data.

### P5-N2.2.5 — offline failure and recovery acceptance (2027-01-01 PHT)

Added `test_agent_integration_recovery.py` (5 cases): all three scopes isolated, catalog outage leaves both health slots unchanged, reporting auth/rate-limit/redirect/outage failures leave catalog and both slots unchanged, fresh Linux recovery does not refresh Windows or permit duplicate report, known recovered-previous replica candidate denied. Storage domain 63/63, runner 14/14; selected legacy heartbeat tests still included. No production code or gateway app behavior changed.

Extended existing pinned original dev15 ZIP parity runner with `--faults`: `python -B -m scripts.catalog_replica_parity /path/to/agent-v04-linux-dev15.zip --faults`. Verified archive SHA from P5-N2.2.4, private POSIX disposable roots and mock openers only. Actual packaged client code passed: three transient attempts (backoff 1, 2 seconds mocked), pre-cancellation without request, one attempt for 401/403/404/redirect and valid Retry-After 429/503, no retry or state change on digest rejection, interrupted checkpoint-first write classified write_failed with no retry. Old snapshot bytes retained but read blocked after checkpoint advance; lower revision rejected and matching freshly authenticated revision finished publication. Corrupted snapshot recovered only against matching/newer trusted checkpoint; missing/corrupt checkpoint refused even explicit initialization with existing state. Actual scheduler persisted cooldown across reconstructed instance, preserved previous success on failure, resumed only at cooldown expiry, reset failures on success, refused corrupt status without fetch. No real reboot, TCP/TLS, Drive, VM mount/ACL or crash-power-loss test; faults are injected in fixture roots. Never reproduce corruption against installed state; preserve evidence. Archive optional acceptance is separate from archive-free CI. Real dev15 HTTP mock resource warnings from earlier regression remain a known cleanup item; no code change in original archive.

PR #184 exact-head Catalog 53149524106 and Instant 53149524157 passed; merge `96f0da77dc8e4d9b9ee0cf16e34bbc41b0a4002a` post-merge Catalog 53149634557 and Instant 53149634532 passed. Current gateway app unchanged `a19ebe4e2108dc7c421b5e1216f323964e6a521f`. Rollback: revert added recovery fixtures, runner selection and documentation via review; no data/state to restore.

P5-N2.2.6 remains gated, not native acceptance yet. Break into small reversible steps so the owner is not asked to boot the VM before needed:

| Task | Acceptance gate | State |
| --- | --- | --- |
| P5-N2.2.6.1 | Build locally testable fixed-path offline exporter and protected handoff, separate relay account/unit contract; no credential or IP networking | Offline implementation and fixtures complete; native gated |
| P5-N2.2.6.2 | Implement isolated HTTP adapters and synthetic local endpoint contract, bounded no-redirect TLS/egress strategy, independent credentials, durable replay policy; workflows must not trigger live media | In progress: synthetic inbound boundary; durable replay and client transport pending |
| P5-N2.2.6.3 | Owner-approved native VM synthetic handoff, mount/identity/ACL/network-negative tests and teardown/rollback (no production credentials) | Gated |
| P5-N2.2.6.4 | Explicitly authorized scoped gateway and read-only Drive integration, separate credential provisioning, Windows independence and native test evidence before any production migration | Gated |

No gateway route registration, network activation, service enablement, credentials or authoritative-state changes until appropriate review. P5-N3 reboot/rollback remains separate.

### P5-N2.2.6.1 — restricted offline health handoff (2027-01-01 PHT)

Implemented fixed-path exporter and read-only canonical handoff checker: source dev15 state, descriptor-relative non-symlink opens, exact ownership/modes, single-link regular file, bounded reads, approved version/time, allowlisted health projection, atomic publication to setgid handoff spool. No network, credentials, route or schedule. Separate manual exporter/checker unit contracts and native provisioning/rollback gates in [offline health handoff](P5-OFFLINE-HEALTH-HANDOFF.md). Local storage domain 84/84 (21 new handoff tests), repair runner 14/14. POSIX fixtures use same-account filesystem tests and mocked distinct identities; not native cross-account DAC/ACL, mount UUID, systemd or actual durability evidence. Volatile /run spool is not a replay ledger; failed export must block next attempt. Native acceptance remains gated. Next P5-N2.2.6.2: isolated adapters with synthetic endpoint, durable replay strategy and independent credentials; no activation.

### 2027-01-02 PHT — watchdog reconciliation (current checkpoint)

Reviewed trusted main `473069eec928fbf5583847a800593b3fc7fa75bf` and December 31/January 1 rolling evidence plus newer incidents. User reports replacing Serein links in GitHub and Render; no credentials were retrieved or changed by this review. Existing task codes retained; no new phase required.

| Task | Incident | Verified disposition / next gate |
| --- | --- | --- |
| P3-N3.3 | #187 | Closed completed after intermediate commit missing handoff documentation (53151334088 attempt 2/job 164591199454); PR #186 fixed dependency, exact head 53151355322/53151355284 and main 53151446158/53151446077 passed. Future commits should include required docs/fixtures before dependent tests; no automatic claim of broader autonomous repair acceptance. |
| P2-N3 | #92 | Closed historical endpoint validation: Muzo targets 4/7 passed manifest/search/stream in 52706744347, 52927119447/job 163860786899 and 53109886352/job 164461240287. #103 stays parked; original root cause and device playback unverified. |
| P3-N6.3 / P2-N7 | #188/#189 | Open. 53217349743 and 53222138603 required manifest failed; 53223839163 cooldown/prior HTTP 401 and shared alternate. Owner reports new links; await normal scheduled post-change manifest and scoped qualification. No extra probes, routing, auto-renewal or production lifecycle activation. |
| P3-N1.5 | #5 | Open. Complete rolling evidence 52975350474 then 53146658983: 27/96 then 26/96 scheduled successes; provisional matured deficits 67/68; 26/25 gaps >30 min; longest 4778/5104s. No scheduled cancellation/failure in those windows; newer manifest failures separate. No cause established; preserve schedule and concurrency. |
| P1-N1 / P1-N6 / P4-N2 | #6 | Open. Scoped 53185499487/job 164698683184 at exact reviewed main verified native lookup, resolution, 24-bit/96 kHz stereo FLAC and nonzero Range; device not tested. Broader authorized discovery and real-device acceptance remain gated. |
| P3-N2.3/.4 / P3-N4 | reporting | Jan 1 scheduled watchdog output partial; evidence recovered manually but real report persistence and archive/receipt/retrieval not verified. Keep partial evidence visible and report/archive gates intact. |

Next: normal Serein recovery evidence and continued #5 cadence review; P3-N4 bounded persistence work remains open. Resume P5-N2.2.6.2 independently when ready; no VM boot or production migration needed for this reconciliation. No changes to runtime, provider routing, credentials, schedules or repository workflow triggers. Rollback via reviewed documentation revert; issue closures based on separately verified recovery remain historical evidence.

### 2027-01-02 — P3-N4.1 preliminary checkpoint and Serein recovery

- #188 and #189 closed after normal scheduled runs 53259847304 (job
  164936126662) and 53260926654 (job 164939534628): required manifests OK,
  primary search/stream and bounded transport successful; alternate shared
  endpoint, not independently tested. Owner-reported URL update; expiry
  remains plausible, not proven. No additional live calls.
- P3-N4.1: offline rolling-evidence to canonical partial-report converter,
  with strict issue-inventory requirement, unknown audit-delta counts,
  allowlisted fields and no success claims. Focused tests pass; workflow
  checks and actual scheduled persistence remain acceptance gates.
- P3-N4 overall remains open; no scheduler/model pin, archive or production
  activation. #5 cadence and #6 device playback remain open.
  See watchdog-report-lifecycle.md for the checkpoint procedure and rollback.

### 2027-01-02 PHT — P3-N4.2 scheduled integration (acceptance pending)

- PR #191 merged at `0bae3567ff71c1ac0389e3182927c0110252dbcc`.
  Exact PR-head Catalog validation 53266750233 and Instant repair checks
  53266750162 succeeded; corresponding merge-head runs 53266824276 and
  53266824394 succeeded. This establishes offline acceptance only.
- The existing 22:00 Asia/Manila watchdog automation was updated on January 2
  at 08:16 UTC with mandatory early checkpoint conversion, immutable write,
  exact-byte readback, and separate subsequent audit report. Schedule unchanged;
  strict model pin is not exposed in task metadata and remains unverified.
- Historical scheduled evidence run 53146658983, successful job 164576310814,
  collector revision `d00098d5915ffa193daeddba40b7f968e4b4fa84`,
  window end 2027-01-01T13:42:34Z. The report was committed manually on January 2
  at `77dca2bd8fd16123c5ff842ac968d05ac04ddecd` and remains active:
  [20270101T134234Z-00265183361e.json](../watchdog/reports/active/20270101T134234Z-00265183361e.json).
  Independent local converter replay from the original job log matched the
  fetched committed bytes exactly (SHA-256
  `c9fc15a810996b02049db703ed95ecadc39f9894aed78d4c9e8d1b7e5fe59a97`).
  This is historical partial evidence, not a completed January 1 audit or a
  successful new scheduled execution. No archive receipt or retirement claimed.
- Next acceptance: inspect the next normal scheduled watchdog result, verify
  current collector provenance, new canonical partial report, exact-byte
  readback, active retention and explicit limitations; record evidence before
  marking P3-N4.2 complete. If missing or partial persistence fails, retain
  evidence and diagnose the failed gate; do not force another scheduled run.
  No new schedule, credential, provider probe, routing, VM or production change.

### 2027-01-02 PHT — P5-N2.2.6.2 synthetic inbound HTTP boundary

First isolated slice: current dormant Linux health identity and read-only
replica contract can be exercised with a disabled-by-default synthetic ASGI
adapter. Exact paths/methods, independent credential scopes, approved version,
streaming body cap/event count/read deadline and sanitized failure responses.
No production route registration, network, native service, real credentials
or Drive access. Local focused tests: 10 new boundary, 13 identity and 10
relay, 21 offline handoff and 14 repair-runner tests passed.
The storage repair selection includes the boundary tests; exact
PR-head Catalog and Instant repair CI remain gates. Real client TLS/no-proxy/
no-redirect/egress and durable restart-safe replay are still pending, as are
all .6.3/.6.4 native and production acceptance. P3-N4.2 remains independent.
See [offline health handoff](P5-OFFLINE-HEALTH-HANDOFF.md) for repair and rollback.
