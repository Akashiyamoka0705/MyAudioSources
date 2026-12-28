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
