# Development-state ledger

Baseline reviewed: 2026-12-25, main da4225856f8fd9dddc16196d0e36122b39d82b24.
This is a reconciliation checkpoint, not a live status source or authorization to merge.
Refresh issue, PR, branch, CI and deployment evidence before each repair.

| Work | State | Evidence / next action |
| --- | --- | --- |
| PR #91 / issues #89 #90 | Superseded, closed; gateway recovery verified | PR #101 merged at 4990155bb0721aad74e07e798bd1dfa2b797f0c1. Exact deployment smoke 51864705189; live probe 51864704991 search/stream/segment success, health degraded to available; health rerun 51864705077 passed required manifests. Device playback unverified; incident closure pending review. |
| PR #78 / #97 / issue #92 | Superseded PRs closed; direct validation recovered | PR #101 preserved diagnostics and tests; CI 51864564881 passed 496 tests, live validation 51864564973 all four Serein targets passed, post-merge validation 51864705005 passed. Issue closure pending review. |
| PR #37 / issue #6 | Superseded, closed | Remaining regression coverage merged via PR #93 at 0647473f07b4b9b85365a2ac904cbe749fa99ec0; CI 51813956571 passed 484 tests; post-merge CI 51815027118 passed. Issue #6 remains unresolved. |
| PR #35 / issue #6 | Superseded, closed | Reconciled PR #94 merged at 70668a3d8656c255fded6343cdcb3550a4d753cc; CI 51821608093 passed 487 tests; live qualification 51849156556 passed; post-merge CI 51849263609 and private snapshot validation 51849263602 passed. Issue #6 remains unresolved; production deployment unverified. |
| PR #88 | Parked | Documentation-only local replica design; native acceptance prerequisite. No PR CI returned. |
| Issue #5 | Known monitoring incident | Schedule delivery gaps; independent local monitoring planned, not implemented. |
| Issue #6 | Active development plus real runtime incident | Discovery 503 remains unresolved; do not infer playback acceptance from CI. |
| Linux dev15 | Parked, implementation/package unverified | Native dev14 publisher namespace mismatch diagnosed; verify source and build before transfer. Existing Windows agent unchanged. |
| Watchdog report lifecycle | Partial acceptance | Complete real scheduled report persistence, archive retrieval and retirement still require evidence. |

## Reconciliation gate (proposed policy, not yet enforced by automation)

1. Retrieve current open issues and PRs, exact failed run/job/step, tested SHA, deployed SHA where available.
2. Compare related branches and changed files against main; distinguish squash-merged/superseded changes from genuinely pending work. Branch ancestry alone is insufficient.
3. Classify production regression, known incident, unfinished feature, expected test, external failure or unknown. Keep real incidents visible even if a correction is pending.
4. Prefer existing correction over duplicate patch; reconcile overlapping changes and verify current CI before merge. Never weaken security, access, identity or media gates to pass a test.
5. Distinguish pending, merged, deployed, superseded, parked and independently resolved. CI alone is not live recovery.
6. Record evidence, blockers and next action. If evidence is unavailable, report unknown and avoid speculative mutation.

No PR closure, merge, production configuration or automation change is authorized by this ledger itself.
