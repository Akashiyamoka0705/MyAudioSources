# Development-state ledger

Baseline reviewed: 2026-12-25, main da4225856f8fd9dddc16196d0e36122b39d82b24.
This is a reconciliation checkpoint, not a live status source or authorization to merge.
Refresh issue, PR, branch, CI and deployment evidence before each repair.

| Work | State | Evidence / next action |
| --- | --- | --- |
| PR #91 / issues #89 #90 | Superseded, closed; gateway recovery verified | PR #101 merged at 4990155bb0721aad74e07e798bd1dfa2b797f0c1. Exact deployment smoke 51864705189; live probe 51864704991 search/stream/segment success, health degraded to available; health rerun 51864705077 passed required manifests. Device playback unverified; issues #89 and #90 closed after original job diagnostics and scheduled recovery runs 52119594135 and 52109140762 verified. |
| PR #78 / #97 / issue #92 | Superseded PRs closed; direct validation recovered | PR #101 preserved diagnostics and tests; CI 51864564881 passed 496 tests, live validation 51864564973 all four Serein targets passed, post-merge validation 51864705005 passed. Issue #92 remains open: scheduled validation 52076259528 passed required targets but optional ReChord target 5 returned HTTP 503. Original exact cause still unverified. |
| PR #102 / issue #98 | Merged; incident closed | Squash 7339201a6d3b921a76b10cba6b430a29098ba316; CI 52071174213 passed 502 tests including real Git concurrent push and conflict. Post-merge discovery 52254582639 and catalog validation 52254582533 passed. | 
| PR #104 / issue #6 | Merged; post-merge workflows passed | Squash a426c7d973d49ca5fbd795c5bef316fd25248edb; exact head CI 52319092066 passed 530 tests; post-merge catalog validation 52322551631 and candidate discovery 52322551660 passed. No playback acceptance or automatic provider activation. Issue #6 remains open. |
| PR #103 / issue #92 | Open; live failure persists | Head 79dda6db02b7af45add007b8710bc533b5a285d5; run 52290160456 job 161712279983 passed 18 safety tests, both Muzo manifest/search passed but stream request returned HTTP 404 even with fresh IDs. All four Serein targets passed. Hold merge and avoid repeated live probes; root cause unknown. |
| PR #37 / issue #6 | Superseded, closed | Remaining regression coverage merged via PR #93 at 0647473f07b4b9b85365a2ac904cbe749fa99ec0; CI 51813956571 passed 484 tests; post-merge CI 51815027118 passed. Issue #6 remains unresolved. |
| PR #35 / issue #6 | Superseded, closed | Reconciled PR #94 merged at 70668a3d8656c255fded6343cdcb3550a4d753cc; CI 51821608093 passed 487 tests; live qualification 51849156556 passed; post-merge CI 51849263609 and private snapshot validation 51849263602 passed. Issue #6 remains unresolved; production deployment unverified. |
| PR #88 | Parked | Documentation-only local replica design; native acceptance prerequisite. No PR CI returned. |
| Issue #5 | Known monitoring incident | Evidence run 52308379265 / job 161772421203 (Dec 27–28 UTC window): expected 96, observed 29, provisional matured missed 65; re-read 300 Actions records, 29 scheduled runs all currently successful, 2 retried, 28 observed gaps over 30 min, longest 86 min 4 sec between 52236079213 and 52247964068. Root cause unverified. Read-only cadence diagnostics added for future audits; no schedule change or closure. |
| PR #110 / issue #6 | Merged; deployment metadata gate passed | Main 1b3ee5f57ba4fb63dc3077f41d99ea21a87a513a; main CI 52336638406 passed 584 tests, Instant 52336638580 passed 120, deployment 52336638509 verified exact revision and five metadata HTTP 200 contracts. iTunes available; MusicBrainz unavailable. Issue #6 reopened; playback not tested. |
| PR #111 / #112 | Merged; repair workflow linked | Main ec23947f8dcf77bcf82ee32a1f1465bb90c7fc86; exact-head and post-merge 52332315929 / 52332316088 passed. Scheduled prompt verified updated, model pin not verified. |
| Issue #6 | Active development plus real runtime incident | Discovery 503 remains unresolved; runs 52113633688 and 52074324722 show connection errors, and 51993758406 manifest unavailable; do not infer playback acceptance from CI. |
| Linux dev15 | Native offline and selected isolation accepted | P5-N1.1–.4: 285/285 privileged native tests and two successful one-shots; P5-N2.1 isolation accepted; P5-N2.2.1 contract audit and .2–.5 offline identity/relay/replica/recovery complete. Remaining integration, reboot and actual rollback pending; Windows baseline retained. |
| Watchdog report lifecycle | Partial acceptance | Scheduled evidence retrieval recovered in Dec 27 audit; complete real scheduled report persistence, archive retrieval and retirement still require evidence. |

## Reconciliation gate (proposed policy, not yet enforced by automation)

1. Retrieve current open issues and PRs, exact failed run/job/step, tested SHA, deployed SHA where available.
2. Compare related branches and changed files against main; distinguish squash-merged/superseded changes from genuinely pending work. Branch ancestry alone is insufficient.
3. Classify production regression, known incident, unfinished feature, expected test, external failure or unknown. Keep real incidents visible even if a correction is pending.
4. Prefer existing correction over duplicate patch; reconcile overlapping changes and verify current CI before merge. Never weaken security, access, identity or media gates to pass a test.
5. Distinguish pending, merged, deployed, superseded, parked and independently resolved. CI alone is not live recovery.
6. Record evidence, blockers and next action. If evidence is unavailable, report unknown and avoid speculative mutation.

No PR closure, merge, production configuration or automation change is authorized by this ledger itself.

## Discovery reconciliation checkpoint (2026-12-29)

Reviewed scope: existing discovery validation and catalog recovery branches. Older
branches may be ahead because of squash merges. Test names from strict-positive
smoke, bounded-query retry, Wikimedia native FLAC, qualified-reference maintenance,
strict-recording qualification and compressed-media qualification all remain in
main; do not merge stale copies solely on ancestry. Prior positive/query-only and
periodic/populated recovery checks remain represented. PR #110 is the discrete
remaining catalog reference correction; the old live smoke is not an authorized
end-to-end gate because its candidate filtering occurs client-side. No provider
activation, route order changes, increased search bounds or production recovery claim.

## R6–R8 checkpoint (2026-12-29 PHT)

- R6: isolated synthetic route acceptance added to the discovery repair domain.
  Do not interpret mocked metadata, header inspection or Range as live playback.
  Production media acceptance requires server-side scope established before any
  media request and rights verified for the exact recording; real-device seeking
  is separate. Legacy positive workflow now exercises offline route acceptance.
- R7: runbook and ledger align with merged PR #110 and open issue #6.
- R8: complete history read of 300 unique Actions records covering
  2026-12-27 16:28:09Z to 2026-12-28 16:28:09Z: 96 expected, 94 matured,
  28 scheduled successes, provisional deficit 66, 1 retry, 27 gaps over 30 min;
  longest 5164 s (52236079213 to 52247964068), max non-retried created-to-updated
  span 49 s. No observed cancellation; scheduler root cause unknown. Evidence
  collector now distinguishes observed gap, stale latest and no scheduled runs.
  No cron/concurrency change, additional probe or issue closure. Exact CI and
  post-merge evidence must be recorded separately.

## Deployed scope and cadence follow-up (2026-12-29 PHT)

- PR #114 merged at 5d0c22d5ff0bdeeb5d94bb0d0a1f98cad198eed9;
  post-merge 52338127754 passed 586 tests, 52338127748 passed 122 Instant
  checks, 52338127825 isolated acceptance passed. 52338128006 produced complete
  cadence evidence (28 successes, 66 provisional deficit, 27 gaps).
- Exact fixture provenance: https://commons.wikimedia.org/wiki/File:Goldberg_Variations_BWV_988_01_Aria.flac
  (CC0 recording, Open Goldberg Variations/Kimiko Ishizaka; SHA-1
  d7714c9de3ac6f091741fb097a7981aeec63ec49, size 81737255 bytes, 299.52 s).
  New fixed diagnostic pins this metadata before two strictly bounded 206
  checks; legacy endpoint smoke replaced with exact deployed revision and
  scoped fixture check. No general search, redirects, fallback or device
  playback. Exact-head and live evidence must be recorded independently.
- Issue #5 follow-up: longest gap 52236079213 to 52247964068, jobs
  161534551442 and 161572336495 start 8 and 11 seconds after run creation,
  complete in 27 and 34 seconds, respectively. No overlapping observed
  provider-health runs in the full 24 h window, including push and retry.
  GitHub documentation recognizes delayed/dropped scheduled events during
  high load; root cause remains unverified. Existing cron already avoids
  top of hour; no new schedule, catch-up, runner change or issue closure.

Post-merge PR #115 2be6bec4b8312dea0784949cd5e4cadb3c6a7a81: gateway 52339581915 verified exact
revision and Drive connected, expansion 52339581924 passed metadata only;
CI 52339581995 and Instant 52339581893 passed. Scoped run 52339759341
(job 161879782175) returned 503 with native lookup and resolution verified,
media failed, nonzero Range and device playback not tested. Specific server
reason was not included in the original sanitized client report; do not guess.
Allowlist the safe reason for future scheduled checks; no immediate media retry.

PR #116 merged at 856ec7f065d422860df1fd6992e58df585f491a6; post-merge
CI 52340363575 and Instant 52340363697 passed. Safe fixture failure codes now
survive the client boundary for the next normal scoped smoke. The recovery
workflow is being extended with a separate no-retry, issue #6-only failure
handoff; offline tests and independent live evidence remain distinct.

## Roadmap v2 reconciliation (2026-12-29 PHT)

See [project roadmap](PROJECT-ROADMAP.md) for approved phases and permanent phase-qualified task register. PR #117 merged at c4b0d7b0b366ddec5db86f1530cac3905eb094c2; exact-head 52343464823 passed 596 full tests and 52343464760 passed 132 Instant checks; post-merge 52343673393 and 52343673280 passed. Scoped failure handoff to existing issue #6 is deduplicated and does not retry media. Latest complete issue #5 audit: 27 scheduled successes, 94 matured of 96 expected, provisional deficit 67; no confirmed scheduler cause. Both issues remain open. Search audit finds single-response discovery cap five, bounded catalog reference revalidation, known browse expansion but no verified progressive client delivery or popularity ranking. No runtime change or new probe in this documentation batch.

Task tracking convention: P{phase}-N{task}. Current checkpoint P0-N1–P0-N4 in PR #118; P0-N5 pending. Historical N5/N6/N7/N8 map to P1-N1/P2-N1/P3-N2/P4-N1 respectively. Use full codes in future handoffs; preserve historical evidence labels.

P1-N1: scheduled run 52366027941 verified deployed c4b0d7b0b366ddec5db86f1530cac3905eb094c2, native lookup and resolution; fixtureFailureCode range_http_403, media failed, Range/device not tested. Upstream denial cause unknown. No retry or access-control bypass; inspect permitted access requirements or select another authorized fixture through reviewed qualification policy. P0-N5 release checklist refreshed in PR #118; merge pending.

P0-N5: PR #118 merged at 223bc890d1bf7be40645eba292b3c812348c9ed7; 33 unique task codes verified, docs-only review (no completed CI on final docs head). P1-N1: PR #119 merged at 2e7c46b27bafad9d628d5bfebddb78128b3f1193; exact-head catalog runs 52366818196/52366807568 and Instant 52366807647 passed. Consistent Wikimedia identification and no-retry 403 fixture assertion; production acceptance pending. P1-N2/P1-N3: extend explicit Instant discovery selection with existing intent integration, expansion, query intent and search transport tests. Catalog recovery suite already selected. This is offline acceptance coverage, not new runtime behavior or production proof.


## P1-N1–P1-N5 checkpoint (2026-12-29 PHT)

- P1-N1: PR #119 post-merge full 52367069633 (596) and Instant 52367069238
  (132) passed. No newer scheduled scoped fixture result for the PR #119
  revision was returned; last observed real fixture result remains 403
  (52366027941), with no automatic media retry. Keep issue #6 open.
- P1-N2/P1-N3: PR #120 merged b551d21e6b159d1d69cd870e3df4287608c6fb0f.
  Exact head 97fc3780f30bb0f62ba5be04e821627de4b8d662 full CI 52367965428
  (598 pass), Instant 52367965539 (177 pass); post-merge 52368274857 and
  52368275086 passed. Search/intent and catalog restore/refresh fixtures
  have reproducible Instant discovery/storage commands, automatic offline
  PR verification and runbook guidance. Actual live recovery not proven.
- P1-N4/P1-N5: PR #121 merged 5a4efb48806bf96d9963bf5f2cb28c434202b43e
  (reviewed docs-only diff, no exact-head CI returned). See
  [client delivery and ranking decision](P1-SEARCH-DELIVERY-AND-RANKING.md).
  ReChord's inspected source consumes one tracks list; no progressive
  delivery protocol found. Popularity review retains relevance/corroboration,
  with Last.fm full terms unresolved, Apple developer token required and
  YouTube cross-source ranking deferred. No new provider or runtime feature.
- PR #122 merged 83b25232ae4a599d231d6153f8ee3c6dbe971c32. Exact head
  dbe8f7bf8ca633c6849886f7cfd96d49143bc95e full 52368603584 (600 pass),
  Instant 52368603594 (179 pass); post-merge full 52368771599 and Instant
  52368771664 passed. Two mocked browse regressions passed, with direct
  runbook linkage and PR/push trigger coverage. Review and rollback via PR.
- Exit status: P1-N1 live media blocked (issue #6); P1-N2 search/intent
  and P1-N3 catalog recovery offline acceptance passed, production unverified;
  P1-N4 source review complete, true progressive delivery unsupported by
  inspected client; P1-N5 source/policy review complete, no approved live
  popularity integration. Next P1-N6 offline identity/quality/Range;
  live qualification and P4 device acceptance remain separate gates.


## P1-N1.1–P1-N1.6 recovery checkpoint (2026-12-29 PHT)

Current main/live /healthz revision 887e695845d0b497f86da056ef887d2a5237500b verified healthy before changes. Latest scoped run 52366027941 predates PR #119; media denial remains unverified after correction. Freesound CC0 non-musical FLAC candidate 320807 reviewed metadata only; authorized original access needs OAuth2 and exact pin/Range review. No activation. See [controlled qualification recovery](P1-N1-QUALIFICATION-RECOVERY.md). New fixed original silence FLAC path, exact deployed revision/strict ranges, distinct control/external failure classification and existing watchdog no-retry handoff; offline and deployment verification pending separately. Keep #6 open.

P1-N1.4–P1-N1.6: PR #124 merged aa553f6c1181366cce1df97819595b78946a2ce7; exact head fccd5b45aa235bf64981137898315b8702ce5394 full 52371032036 (604) / Instant 52371031998 (183) passed; post-merge 52371177856 / 52371177795 passed. Deployed control 52371319218 job 161987992937 verified exact revision, FLAC 44100/16/stereo and Range; native lookup/device not tested by design; external stage skipped. First PR head CI failed existing no-direct-push rule, removed trigger (issues #125/#126), not a production regression. Alternate IETF CC0 spoken test fixture reviewed and scoped for manual-only qualification; separate CI/live evidence pending. Wikimedia remains independent.

P1-N1.3: PR #127 merged 79b807869bd52523e2371e1c3e1a0a84d6fafc88. Exact head 8207a49f99e9946614b152b55b54709f250146b6 full 52371649819 (606) and Instant 52371649689 (185) passed; post-merge full 52371829861 and Instant 52371830030 passed. Gateway 52371829878 job 161989735378 exact SHA verified; metadata 52371829891 passed; controlled scoped workflow 52372009385 job 161990361301 qualified control at exact SHA, Commons explicitly skipped. One manual scoped IETF CC0 spoken fixture at deployed route returned qualified_external_testbench with nativeLookup verified, resolution verified, media verified_flac, range range_supported, 44100 Hz/16-bit/3 channels, durationVerification not_independently_verified, devicePlayback not_tested. Result recorded in issue #6 comment 8162292719; no retry. This is independent external scoped media transport proof, not catalog discovery or device acceptance. P1-N1.1 next normal scheduled Commons qualification still pending; latest prior 403 predates UA correction. P1-N1.2 deployment and policy review complete, root cause unverified. P1-N1.3 alternate transport passed; P1-N1.4 controlled transport passed; P1-N1.5 diagnostics implemented; P1-N1.6 Instant/watchdog linked. CI-only issues #125/#126 closed with corrected head and post-merge evidence. Keep issue #6 open until authorized source and end-to-end evidence; no new schedule or provider activation.


## P2-N6 lifecycle acceptance checkpoint (2026-12-30 PHT)

P2-N6.1–P2-N6.5: conservative classification and offline persistent state
in PRs #137–#140. PR #140 merged at 6cd2502c6676bf663224ed9bd7c6a62424a5d757;
exact-head Instant 52378614241 and Catalog 52378614268 passed. PR #141
head 1438372b8d38d2ceb6e26eba534977c929e036e7: Catalog 52563001490 and
Instant 52563001515 passed before the full-snapshot guard extension.
P2-N6.6.1–P2-N6.6.5 offline acceptance, clock/boot and atomic guard,
full-state digest, independent receipt primitive and packet authentication
are implemented in PR #141; focused lifecycle store suite 28 tests passed
locally. Final exact-head and post-merge CI must be verified separately.
See [specialist guide](PROVIDER-LIFECYCLE-RECOVERY.md) and Instant provider
repair domain. No production authority/transport, keys, worker ownership,
trusted clock source, or independent rollback prevention established.
No routing activation, new probes or incident closure. P2-N7/P2-N8 and
P3-N5/N6 integration remain separate. Muzo issue #92 remains open; Han disabled.


## P2-N6.7.1 host readiness (2026-12-30 PHT)

PR #141 merged 4840859048d4302ae576e556fe1d747b22fd69c1. Exact head
577a5c8c0111245a1b2d9b0425857356984565f5 Catalog 52564258206 and Instant
52564260207 passed; post-merge Catalog 52564426851 and Instant 52564426883
passed. PR comment 8192351189 records evidence.
P2-N6.7.1: read-only Linux storage role preflight and nine additional offline
regressions (37 focused tests passed locally); existing provider Instant repair
selection and safe handoff. Candidate roots only, no database initialization,
no permission modification or routes. Existing VM is not available to this
session; no independent receipt host confirmed. P2-N6.7.2–P2-N6.7.5 defined
in specialist guide. Exact-head/post-merge checks for this change remain separate.


### P2-N6.7 checkpoint

PR142–146 implemented offline host preflight, key/clock primitives,
challenge-bound and single-use receipt verification, and disposable outage
and rollback tests. PR146 merged 5039d08bbf297112fea5d1ea2dcbb1a656fe1f1d
after exact-head Catalog 52567444999 and Instant 52567445105 passed.
Production remains blocked: see P2-N6.7.5 acceptance register in
PROVIDER-LIFECYCLE-RECOVERY.md. Continue P2-N7 offline without activation.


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


P2-N7.5.1 PR154 merged 3b92f32ce0192d3f72e4d7cc5d8740a2e943e403;
exact-head Catalog 52572438341 and Instant 52572438415 passed.
PR152 post-merge 52572238650 / 52572238331 passed.
P2-N7.5.2 guarded hold release acceptance pending; no production activation.


P2-N7.5.2 PR155 merged 0b3b741760bd5434d9ea3ba79b4368650218d357;
exact-head 52572819630 / 52572819465 passed; PR154 post-merge
52572685747 / 52572685707 passed. P2-N7.6 integrated acceptance pending.


P2-N7.6 PR156 merged 2f2414bdbe0cada7e3d09d64417839431e74b04b;
exact-head 52573225433 / 52573224536 passed; PR155 post-merge
52573114300 / 52573114259 passed. P2-N8.1 offline routing policy next.


P2-N8.1 PR157 merged af739012a5cb8cfd17bcc6cb68639a7e4d066a11;
exact-head 52574551785 / 52574552250 passed; PR156 post-merge
52574402046 / 52574402245 passed. P2-N8.2 original head Catalog 52575137857 / Instant 52575137830 passed.
PR157 post-merge Catalog 52574985823 / Instant 52574985926 passed.

P2-N8.2–.5 PR #158: implemented opt-in dispatch and response rechecks for
search, sparse browse, existing tokens, remaining fallback/provider resolver,
media verification and shared search waiters. Local provider domain: 116/116;
30 unified gateway tests. Changed legacy automatic Unified live smoke to
offline gateway regression, with no production provider or media requests.
PR #158 merged ca4873d00db813cf927b0be5d116a9ce8f2a6879; exact-head Catalog 52648712356 and Instant 52648712437 passed. Post-merge Catalog 52648868349, Instant 52648868335 and Unified offline smoke 52648868399 passed. No production
authority, provider activation, network qualification, or incident closure.
Revert gateway/test changes independently of the offline smoke safety boundary;
never restore the unrestricted live trigger as a rollback. Next P3-N5/N6.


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

- P3-N1.2–P3-N1.4: merged and verified additive collector telemetry and regression tests. P3-N1.1 historical evidence in #5; P3-N1.5 remains pending.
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
