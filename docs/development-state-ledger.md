# Development-state ledger

Baseline reviewed: 2026-12-25, main da4225856f8fd9dddc16196d0e36122b39d82b24.
This is a reconciliation checkpoint, not a live status source or authorization to merge.
Refresh issue, PR, branch, CI and deployment evidence before each repair.

| Work | State | Evidence / next action |
| --- | --- | --- |
| PR #91 / issues #89 #90 | Superseded, closed; incidents open | PR #95 merged at 913b50e910448cad3b0480a0ab1b041a7c90a5dd; PR #96 merged at 8d29a8dd5f4eeff07da25262c179857b2f4355dd. Post-merge CI 51859516718 passed 491 tests. Live smoke 51859516682 verified exact deployed revision and both Serein manifests HTTP 308 to unapproved HTTPS hosts. Redirect refusal preserved; destination identity and recovery unverified. |
| PR #78 / issue #92 | Active diagnostic correction | Head ff907f74a583b3013c345d349c497d82076f2d92; CI 51087528706 passed; 2 ahead/29 behind. Reconcile before merge; underlying endpoint failure unresolved. |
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
