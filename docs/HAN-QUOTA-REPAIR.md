# Han Hi-Res quota ledger: offline maintenance

This module is not connected to the gateway, a provider, or a scheduled probe.
The user reported a 100-use daily allowance; the local budget is 90 attempted
reservations in a rolling 24-hour window. It cannot measure use outside the
gateway or promise the provider's own reset/counting semantics.

## H4.2b — clock and ledger protection

The ledger uses elapsed monotonic nanoseconds, not dates or wall time.
Every committed reservation updates its clock and integrity digest in one
SQLite write transaction. On a changed Linux boot ID, elapsed time between
boots is not credited; the next reservation attempt anchors the new boot.
A full ledger may therefore remain full for up to another 24 hours.
On the same boot, a clock regression fails closed.

Prerequisites: one durable local SQLite database, shared by all writers on
one Linux host and monotonic clock namespace. Do not use network filesystems,
independent copies, ephemeral deploy volumes, or multiple hosts. The database
digest detects accidental row and clock changes; it is not authentication
and cannot detect replacement with an older internally consistent backup.
Legacy schema files are deliberately rejected without migration or reset.

## H4.3 — read-only diagnosis

Run from the repository root, with an existing operator-approved ledger path:
```bash
python -c 'from pathlib import Path; from addon_server.han_quota import status; import sys; print(status(Path(sys.argv[1])))' /path/to/quota.sqlite
```

Only the reason and remaining local budget are returned. It does not parse
provider URLs, consume a reservation, log secrets or invoke network calls.

## H4.4 — bounded recovery

| Reason | Action |
| --- | --- |
| ready | No repair needed. |
| exhausted | Do not retry in a loop. Wait for capacity; do not clear the file. |
| missing | Keep disabled. Check configured path and durable mount. Never provision automatically. |
| storage_unavailable | Check file access, lock contention and durable mount. Recheck once after the fault is corrected. |
| clock_unavailable | Check Linux boot identity / monotonic clock namespace. Do not change the wall clock to release quota. |
| ledger_invalid | Preserve the file and escalate; do not delete, recreate, automatically restore or change its contents. |

A changed boot ID is handled automatically on the next reservation attempt.
No request is authorized by a status result; only a committed reservation
can authorize one future unit of work. Never refund or repeat an ambiguous
attempt automatically. No quota-counter reset on URL renewal.

There is no production provisioning step in H4. A first-use empty ledger
would need operator verification of durable storage and a known safe
starting allowance. A lost ledger is not equivalent to a new account;
restore or reprovision only with independent evidence of usage or after
an independently verified full quiet window, including external usage.
Never restore a potentially stale snapshot as an active ledger.

## H4.5 — Instant-first regression checklist

```bash
python -m unittest discover -s tests -p test_han_quota.py -v
```

Standard-library-only unit tests use disposable files and simulated clocks.
No API keys, provider calls or paid services are required. Check missing and
corrupt files, exhausted capacity, exact expiry, wall-clock jumps, reboot,
monotonic rollback, concurrent writers, deleted/changed rows, read-only
status and incompatible schema. Make small commits and re-run the tests.
Rollback the code on regressions while leaving the ledger and Han disabled.
Do not downgrade an active ledger to an older schema.

Still blocked for production: confirm storage durability/clock topology,
independently verify the provider's quota semantics and authorized material,
and require an explicit activation decision. No runtime registry, renewal
or live playback changes are included in H4.

## P2-N5.1 — official terms review (2026-12-29 PHT)

Official terms https://hanhires.my.id/terms and privacy https://hanhires.my.id/privacy updated 2026-12-23: free personal playback 100 songs/day and 300/72h; default free link currently three days, renewal via permitted app controls, not automatic. Free offline downloads unavailable. Private link must not be shared; scraping, quota evasion and burdensome automation prohibited. Exact counting/reset semantics and permission for intermediary gateway and scheduled validation remain unconfirmed. Rights eligibility also remains unverified. Keep Han disabled, no automated provider probes, no credential renewal automation, no caching audio. Obtain provider clarification before activation. Local 90-attempt rolling budget is a conservative offline control, not proof of compliance with provider counting or external device usage.

P2-N5.2: existing quota ledger requires durable single-host Linux storage; do not use ephemeral deployment files or restore stale snapshots. Evaluate existing local agent topology without exposing a private host or adding paid infrastructure. Continue generic offline provider lifecycle development independently of Han eligibility.
