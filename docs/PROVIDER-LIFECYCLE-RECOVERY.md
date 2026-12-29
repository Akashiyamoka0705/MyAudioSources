# P2-N6 — Provider lifecycle storage and recovery

Status: offline implementation only. No production activation.

## Authority and storage

Use one authoritative durable SQLite writer on a trusted host. Render free
ephemeral storage is not authoritative. The existing Linux VM is a candidate,
not an approved deployment. Google Drive may archive authenticated checkpoints
but is not a transactional database or a freshness oracle. Do not expose the
VM or database publicly. If authority is unavailable, future lifecycle-aware
routing must exclude affected curated providers rather than assume availability.

## Recovery contract

- Only an authorized collector supplies deduplicated fresh validation cycles,
  scoped to provider instance and configuration generation.
- A single stream 404 is not a provider outage. Three consecutive eligible
  cycles are the initial offline threshold. Access denial stops normal access;
  do not infer credential expiry. Rate limits require separate backoff.
- A configuration change clears operational evidence and eligibility, preserves
  operator disable, and requires fresh qualification before availability.
- Schedule and reserve recovery atomically. Never shorten an existing delay.
  A reservation is not proof of qualification. No generic retry of denied access.
- After interruption, confirm the previous worker has stopped before returning
  to suspension. Require a new authorized schedule. Never replay an old success.
- Only full authorized qualification may emit qualified_success. A 2xx response
  alone is insufficient. Han remains disabled pending permission and quota gates.

## Clock and checkpoint gates

The offline validate_clock helper compares trusted UTC and monotonic seconds
on the same boot, with a five-second tolerance. It is not a time authority.
After reboot or discontinuity, stop dispatch until independently trusted time
is established. Persist boot identity and clock anchors in the future supervisor;
never accept caller-controlled time from public requests.

The offline verify_checkpoint helper rejects older revisions/generations and
same-revision conflicts against a trusted record set. It does not authenticate
checkpoints or detect rollback of both database and checkpoint. Before routing,
implement independent authenticated checkpoint retention, freshness and atomic
publication rules. Do not accept an arbitrary higher revision as proof of trust.
An unavailable or stale checkpoint must not silently authorize routing.

## Repair and rollback

Run python -m scripts.instant_repair_check provider and full Catalog validation.
Preserve corrupt or missing database evidence; never auto-initialize, reset,
or restore an older backup into service. Explicit offline provisioning starts
all providers suspended except Han disabled. Schema v4 is preproduction only;
no migration of deployed databases is claimed. Roll back code without rolling
back authoritative state; incompatible schema must fail closed.

## Remaining gates

P2-N6.6: verify store and supervisor contracts, trusted clock/checkpoint
integration, authenticated transport, single-writer authority, outage behavior,
and production storage selection. P2-N7: full recovery qualification.
P2-N8: availability-aware routing. P3-N5/N6: watchdog classification and
credential renewal. No production provider activation until applicable gates
pass. Do not log URLs, credentials, or private recording identifiers.


## P2-N6.6.1–P2-N6.6.5 offline acceptance and repair

| Code | Implemented offline | Production prerequisite |
| --- | --- | --- |
| P2-N6.6.1 | Exact record agreement, fail-closed routing | Authoritative independent latest state |
| P2-N6.6.2 | Canonical HMAC-SHA256, 60-second freshness | Private key custody, independent freshness |
| P2-N6.6.3 | Clock/boot guard; full records, evidence and recovery schedule digest; atomic guarded reservation; one concurrent winner | Trusted time acquisition and persisted/requalified boot anchor; single authorized supervisor |
| P2-N6.6.4 | Separate SQLite latest-receipt primitive with explicit initialization, compare-and-set sequence, bounded authenticated packet codec | Physically independent durable authority, authenticated private transport, key provisioning, source rollback prevention, outage and restart verification |
| P2-N6.6.5 | Deterministic offline acceptance, existing Instant provider domain and repair instructions | Native deployment and independent acceptance, no production enablement |

The v2 checkpoint binds the validated lifecycle, evidence and recovery rows in a
single read transaction. The guarded consumer requires an exact latest receipt,
a fresh signed packet and a consistent clock sample. The write guard verifies
the digest under the same SQLite write lock that consumes a reservation. A
changed schedule invalidates the previous packet even without a record revision
change. The older record-only helpers and low-level write primitives remain
offline test/building blocks; do not expose them as production APIs.

The separate receipt store must be explicitly provisioned with a signed sequence
1; later publication requires the current receipt and exactly the next sequence.
Missing, empty or invalid stores fail closed, not reinitialize. The packet codec
accepts a bounded JSON array and verifies HMAC; it is not TLS, an endpoint, an
authenticated network channel or key management. Test keys are synthetic only.
Store and receipt in the same temporary directory during tests demonstrate
transactional mechanics, not independent storage or rollback resistance. If
both stores are rolled back or an authorized signer signs stale state at a new
sequence, the primitive cannot independently detect that; the production
authority must disallow this. Do not use caller-supplied time or latest receipts
from a public request. Do not dispatch a recovery worker until authoritative
receipt freshness and single-supervisor ownership are enforced; a new mutation
invalidates the prior snapshot and must be independently published before use.

### Instant repair decision table

| Sanitized symptom | Offline action | Stop condition |
| --- | --- | --- |
| clock_untrusted | Run clock/boot fixture, compare trusted monotonic and UTC anchor | No recovery after reboot until time is requalified |
| checkpoint_invalid / checkpoint_stale | Run wire, signature and latest receipt replay fixtures; check authorized key source and age | No accepting stale packets or changing freshness to hide failure |
| checkpoint_conflict | Run schedule/evidence digest and competing-reservation fixtures; compare independently retained latest receipt | Preserve both stores; never sign arbitrary restored state |
| authority_invalid / authority_unavailable / authority_conflict | Run receipt CAS, missing/empty authority and sequence tests | No automatic reset, rewrite or fallback to same-disk stale backup |
| recovery_not_eligible | Run deadline, disabled-provider and single-use tests | No shortened delay, denied-access retry or qualification bypass |

One-command focused regression:
`python -m unittest discover -s tests -p test_provider_lifecycle_store.py -v`.
Full repair domain: `python -m scripts.instant_repair_check provider`.
Also run the full Catalog validation and Instant repair checks on the exact
reviewed PR head; check post-merge status. For regressions revert only the
affected reviewed commit, preserving all durable state and incident evidence.
Production topology, trusted clock/key/transport and watchdog integration remain
blocked on independent verification. No changes to routing or provider secrets.
