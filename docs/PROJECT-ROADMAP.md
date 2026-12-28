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
| P2 | Unified fallback | Existing implementation; verify tier order, quality, stale reference recovery and failure handling; Muzo issue #92 unresolved |
| P3 | Autonomous maintenance (parallel) | Watchdog and repair suites implemented; issue #5 cadence, complete real archive lifecycle and repair coverage pending; model pin unverified |
| P4 | Personal production acceptance | Real-device independent playback, seek, transitions, quality upgrade and fallback; explicit operator acceptance |
| P5 | Linux agent migration | VM foundation and dev14 work reported; dev15 native package/service, replication, reboot and rollback unverified; preserve working Windows baseline |
| P6 | Post-release expansion | Full audio caching, alternative storage, Han activation, additional eligible providers, optional public release parked |

Allocate approximately 80% of development effort to core discovery and 20% to maintenance, not a completion percentage. Do not expand infrastructure merely because live qualification is blocked.

## N1–N4 search audit (read-only code review)

- N1/N2: consolidate this index and ledger. R1–R4 completed; R5 metadata deployment gate passed; R6 offline acceptance passed, live blocked; R7 runbook implemented; R8 cadence diagnostics implemented, recovery pending.
- N3: `addon_server/discovery.py` search resolves intent, starts bounded catalog lookup, runs registry identity/media qualification, and returns at most five tokenized candidates. `discovery_catalog.py` reads ready/restored snapshots with a two-second bound, revalidates up to three native references per adapter, and does not reuse cached media URLs. Runtime acceptance remains separate.
- N3: `addon_server/unified.py` coalesces in-flight searches, enforces deadlines, selects qualified discovery results, and has known-provider fallback. Discovery results require confirmed Range and requested quality; known browse result caps are 30 for artist/album, 20 for ambiguous metadata, 10 otherwise. Atmos/other mode takes known route directly. Audit these exceptions against the agreed policy before changing behavior.
- N4: prior chat goal was initial 5–10 results followed by expansion. Current endpoints return a single JSON response, not a demonstrated progressive delivery protocol. Existing bounded browse lead expansion and deduplication are not client-visible pagination. First verify client protocol support; prefer deterministic bounded offline tests and no extra upstream calls until justified.
- N4: current known browse ordering uses match score and catalog corroboration, explicitly not popularity. Prior Apple Music, Last.fm and YouTube Music popularity research is a proposal, not implemented acceptance. Review official permitted metadata access and client needs; never let popularity override identity, rights or quality gates.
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

## Next batch

N5: authorized scoped live qualification, exact failure reason, targeted fixture-backed repair if justified.
N6: verify discovery-first fallback and quality behavior with offline integration tests, then authorized runtime acceptance.
N7: complete real watchdog report archive and independent retrieval; keep cadence incident visible.
N8: prepare device acceptance checklist and obtain operator test evidence.
See [release checklist](PUBLIC-RELEASE-CHECKLIST.md) for separate public-release requirements; no public launch implied.
