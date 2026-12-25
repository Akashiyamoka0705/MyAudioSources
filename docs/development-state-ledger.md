# Development-state ledger

Baseline reviewed: 2026-12-25, main da4225856f8fd9dddc16196d0e36122b39d82b24.
This is a reconciliation checkpoint, not a live status source or authorization to merge.
Refresh issue, PR, branch, CI and deployment evidence before each repair.

| Work | State | Evidence / next action |
| --- | --- | --- |
| PR #91 / issues #89 #90 | Active diagnostic correction | Head 26bc55ce083255b68c49c889b73cec405476754a; CI 51699905333 passed; 2 ahead/1 behind at baseline. Verify current compatibility and live evidence. Preserve redirect refusal. |
| PR #78 / issue #92 | Active diagnostic correction | Head ff907f74a583b3013c345d349c497d82076f2d92; CI 51087528706 passed; 2 ahead/29 behind. Reconcile before merge; underlying endpoint failure unresolved. |
| PR #37 / issue #6 | Substantially superseded, open | CI 50836035194 passed; 1 ahead/82 behind. Main incorporates most added lines and newer classifications. Replacement public-source tests and Commons overload tests verified; confirm malformed Audius/Archive and unknown API error coverage before retirement. |
| PR #35 / issue #6 | Partially superseded, open | CI 50827856914 passed; 3 ahead/83 behind. Preserve newer adapter and private index budget; reconcile maintenance stop conditions, bounded diagnostic counters and tests. |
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
