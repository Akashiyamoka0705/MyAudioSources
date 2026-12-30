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


## P2-N6.7 production-readiness sequence (2026-12-30 PHT)

| Code | Scope | Gate |
| --- | --- | --- |
| P2-N6.7.1 | Candidate storage/identity preflight | Offline check implemented; actual hosts unverified |
| P2-N6.7.2 | Trusted clock and private key custody | Establish host time source/boot anchor and restricted key access |
| P2-N6.7.3 | Single writer and independent receipt authority | Verify separate failure/rollback domain, publication/reconciliation and private authenticated channel |
| P2-N6.7.4 | Restart, outage and rollback acceptance | Disposable non-production databases; verify failure never authorizes routing |
| P2-N6.7.5 | Operator acceptance and production integration decision | No activation until all prerequisites and P2-N7/N8 eligibility gates pass |

Candidate design (not approved deployment): existing Linux VM for lifecycle state,
another independently administered durable host for receipts. The Hyper-V guest
and its Windows host share a physical failure domain; separate partitions or
virtual disks are insufficient to establish physical independence. Drive is
archive-only. Render free ephemeral storage remains unsuitable as authority.
No paid service, new public listener, port forwarding or transfer channel is
provisioned. If no independent host is available, keep production blocked and
continue only offline development. The native VM and host are inaccessible to
the current repository session.

### Read-only host preflight (P2-N6.7.1)

On each actual Linux host, from a verified checkout, run as the intended
non-root service account, not sudo/root. Replace the example paths with
existing private owner-only dedicated directories chosen by the operator:

```sh
python -m addon_server.provider_lifecycle_store --role state --root /srv/myaudiosources/lifecycle
python -m addon_server.provider_lifecycle_store --role receipt --root /srv/myaudiosources/receipts
```

Run the second command on the independently selected receipt host, not
automatically in the same VM. Do not create or change directories solely to get
a pass; review mount, owner, permissions and service identity first. The
preflight checks existing absolute roots without symlinks/reparse points,
directory owner-only permissions, Linux non-root identity, access flags, mount
read-only flag, and allowlisted regular owner-only files with one link. The
state role allows state.sqlite and its SQLite sidecars; the receipt role allows
authority.sqlite and its sidecars. Mixed roles, unexpected entries and orphan
sidecars block. No database is opened, initialized, changed or read for content,
and no key, path, device identifier, or user identity appears in the JSON.
An existing database is not thereby valid; disk persistence, writable capacity,
symlink races, ancestor ownership, actual service sandbox and physical isolation
are not established by this check. Trusted admins/service must control paths
and ancestors; no untrusted request paths.

Exit 0 means candidate_path_passed only; production_ready always false.
Exit 2 means blocked. For authority_path_invalid, verify the configured root
and actual account locally; never blindly chmod/chown or redirect to ephemeral
storage. For authority_identity_invalid, confirm the dedicated non-root Linux
identity. For authority_storage_readonly, check the mount; do not remount or
change global permissions automatically. For authority_file_unsafe,
authority_directory_not_dedicated or authority_orphan_sidecar, preserve all
files; do not remove or repair SQLite sidecars, symlinks or hardlinks in place.
Use the existing Instant provider domain and focused store tests. No new
scheduled task or network call. Return only sanitized JSON and whether the
host's actual independent mount and reboot persistence were verified separately.

Next: obtain operator confirmation of an independent receipt host and verify
trusted time/key custody without sharing secrets; no real initialization or
live routing is authorized by this preflight.


### P2-N6.7.2 — local clock and key custody primitives

The offline key loader accepts an existing checkpoint.key containing exactly
32 raw bytes, in a separate private directory, owned by the non-root service
account, mode 0400 or 0600, regular file, single link, no final symlink.
It never generates or prints keys. Trusted administrators must control
ancestors and prevent concurrent replacement. Do not put keys in Git,
Drive archives, command arguments or logs. Actual generation, distribution,
rotation and service isolation remain operator-controlled deployment gates.

sample_local_clock observes Linux boot UUID, UTC and monotonic time with
a bounded sampling interval. It does not establish trusted UTC or persist
an anchor. Use independently verified time and the existing checked-time
guard; after reboot or discontinuity block until requalified. No automatic
clock adjustment, key creation, network request or production activation.
Repair: run the provider Instant domain; preserve files and investigate
authority_key_invalid or clock_untrusted locally, without exposing secrets.


### P2-N6.7.3 — challenge-bound receipt response

Offline receipt_response reads the current independent receipt and authenticates
the bounded encoded packet with a domain-separated HMAC over a 32-byte challenge.
verify_receipt_response checks the response MAC, packet signature and existing
60-second freshness limit. The future private transport consumer must generate
a cryptographically random challenge for every request, consume it once, impose
a deadline and reject unavailable authority. No listener or transport is added.
Shared HMAC keys permit forgery by any key holder; restrict custody to trusted
participants. This does not prove physical independence, prevent authority
rollback, or guarantee state remains unchanged after response generation.
Single-writer publication and reconciliation remain mandatory. Run the provider
Instant domain for replay, tampering, stale response and missing-store failures.
Never reset the receipt database to resolve a failure.


ReceiptChallenge adds a process-local cryptographically random challenge and
a locked single-use consumer, including on failed verification. The initial
five-second monotonic deadline is conservative and provisional. It does not
perform network I/O, establish trusted time, or authorize a recovery worker.
Supply a current trusted clock sample at acceptance. Never reuse a challenge,
extend its deadline to hide outages, or retry denied provider access.
Run the provider Instant domain for consumed/expired challenge failures.


### P2-N6.7.5 — production acceptance register

Decision: BLOCKED for production. Offline development may continue under P2-N7
and P2-N8, with no activation or live dispatch. This register is documentation,
not a runtime authorization gate. No checklist flag may override missing evidence.

| Gate | Required evidence | Current status |
| --- | --- | --- |
| Storage | Actual non-root preflight on both hosts, persistent mount and restart verification | Unverified |
| Independence | Separate administrative and physical rollback/failure domains | Unverified |
| Clock | Trusted UTC source, persistent boot anchor and reboot requalification | Unverified |
| Key custody | Restricted provisioning, distribution, rotation and service isolation | Unverified |
| Transport | Private authenticated channel, bounded requests and single-use challenge | Offline primitives only |
| Publication | Single writer, source rollback prevention, latest receipt reconciliation | Offline primitives only |
| Outage | Native restart, interrupted publication and independent outage acceptance | Disposable fixtures only |
| Qualification | P2-N7 authorized provider-specific qualification | Pending |
| Routing | P2-N8 fail-closed integration and deployment acceptance | Pending |
| Operator | Explicit approval of verified topology and activation | Pending |

For each gate record exact revision, date, sanitized evidence and reviewer.
Never include secrets, private paths or provider URLs. Missing evidence means
blocked, not passed. Do not reset databases or weaken authentication to clear
a blocker. The existing provider Instant command remains the repair entry point.

PR143 exact-head Catalog 52566031298 and Instant 52566031363, post-merge
52566724794 and 52566724814 passed. PR144 exact-head 52566841595 and
52566841544, post-merge 52567079575 and 52567079513 passed. PR145 exact-head
52567186535 and 52567186602, post-merge 52567387696 and 52567387639 passed.
PR146 exact-head 52567444999 and 52567445105 passed; merged
5039d08bbf297112fea5d1ea2dcbb1a656fe1f1d. Post-merge evidence tracked separately.


### P2-N7.1 — offline recovery scheduling policy

Only suspended, explicitly authorized providers may receive a scheduling
recommendation. Upstream and qualified repeated-track incidents use provisional
one-hour exponential backoff capped at 24 hours. A validated Retry-After can
extend beyond that cap; never shorten it. Rate limits without a validated delay,
access denial, endpoint 404/410, and unknown evidence require review, not
automatic requests. Endpoint review must establish current configuration and
permission without inferring expiry. Disabled Han remains disabled.
The pure plan_recovery helper does not persist counts, schedule, reserve,
dispatch, renew credentials or grant access. Future supervisor must supply
trusted time, durable failure counts, verified incident scope and permission,
and enforce the existing atomic schedule/reservation and acceptance gates.
Run the provider Instant repair domain. No new live probes or schedules.


### P2-N7.2 — provider-specific qualification evidence contract

Each Serein instance and Muzo must independently demonstrate authorized fresh
manifest, search, recording identity, resolution, requested media quality and
bounded nonzero Range evidence in one scoped cycle. A manifest or HTTP 200 alone
never qualifies. Han additionally requires verified permission and an already
reserved durable quota allowance. Han remains disabled; this contract does not
authorize its use. Use only permitted fixtures and bounded media checks, never
bypass access denial or download complete recordings for qualification.
qualification_complete validates exact provider, configuration generation,
cycle and strict boolean stage flags. It is a pure offline contract, not
authenticated evidence, a dispatcher or a state transition. A trusted
supervisor must establish actual evidence provenance, freshness, identity,
quality, rights and reservation; arbitrary caller flags cannot enable routing.
Run the provider Instant repair domain for missing-stage, cross-instance,
stale-generation and Han quota/permission regressions.


### P2-N7.3 — recovery outcome classification

The pure recovery_outcome helper distinguishes qualified evidence, external
wait, configuration review, rate-limit wait, independently verified internal
fault and evidence review. Only complete scoped evidence with healthy incident
and no contradictory fault can qualify. Incomplete or conflicting evidence
cannot reactivate. A track failure is not proof of provider-wide outage;
existing suspension thresholds and scheduling permission remain mandatory.
Access denial and endpoint absence require configuration review, not inferred
expiry or credential renewal. Internal repair requires independently verified
local fault evidence; an upstream error alone cannot authorize repair.
This contract has no dispatcher, persistence, authentication or watchdog
integration. P2-N7.4 must enforce the transition atomically; P3-N5 consumes
trusted outcomes later. Run the provider Instant repair domain.


### P2-N7.4 — guarded completion primitive

guarded_complete_recovery checks trusted clock, exact latest snapshot, current
recovering state, revision, generation, reserved row and full scoped
qualification within one write transaction. Reservation revision is the
qualification cycle identifier for this primitive. Successful completion
consumes reservation and clears the failure streak while retaining the last
probe cycle high-water mark. Routing remains blocked until the new snapshot
is independently published. Failed validation does not mutate state.
This is offline trusted-supervisor code; actual evidence authentication and
publication remain required. Legacy apply_event remains an offline low-level
helper and must not be exposed to production callers for qualified_success.
No live dispatch or activation. Run the provider Instant repair domain.


### P2-N7.5 — persistent backoff, first increment

Preproduction schema v5 adds generation-scoped recovery failure counts to the
authenticated snapshot. Existing v4 databases fail closed; no automatic
migration, reset or restoration is authorized. Disposable fixtures provision
v5 explicitly. guarded_fail_recovery consumes the current reservation and
persists failure count, suspended state and next eligible time in one write
transaction. Configuration/access holds have no scheduled attempt. A successful
guarded completion clears the count. First failed attempt waits two hours,
second four, capped at 24 hours except longer validated Retry-After.
Trusted supervisor must authenticate incident and permission. Legacy scheduling
and interrupted-worker handling still require integration to prevent bypass.
No live scheduling or activation. Run provider Instant checks.


P2-N7.5.1–P2-N7.5.2: interrupted reservations retain failure count and
legacy schedule_recovery rejects current-generation failure holds.
guarded_release_hold requires current authenticated snapshot, trusted time,
verified review and authorization, current suspended revision and failure
generation. It creates a new backoff schedule only if none exists. It cannot
reactivate or shorten a schedule. Access denial and unknown evidence remain
held. Review flags require authenticated supervisor provenance; no public
endpoint or production use. Existing interrupted-worker helper requires
confirmed stopped worker. Run provider Instant checks.


### P2-N7.6 — integrated offline acceptance

IntegratedRecoveryAcceptanceTests exercises a disposable state and receipt
database through reservation, access-denied hold, simulated independently
reviewed new incident, persistent waiting period, fresh qualification and
publication before routing. The review and qualification inputs are synthetic,
not permission to relabel a real access denial. Both databases are local test
fixtures, not evidence of independent production hosting.
Run python -m scripts.instant_repair_check provider; inspect the first failing
assertion, repair the smallest component, rerun provider and full CI.
Do not reset real state or retry external access to make a test pass.


### P2-N8.1 — ordered availability policy

eligible_fallbacks intersects configured instances with a fresh authenticated
routing decision, preserving Serein primary, alternate, Muzo, then Han.
Han defaults excluded and additionally requires activation and per-attempt
quota. Invalid inputs fail closed. after excludes earlier positions.
This pure helper is not wired to existing Unified or root routes. P2-N8.2
and .3 must check fresh authority before each search/stream dispatch,
including browse expansion and existing tokens; discovery remains independent.
Run provider Instant checks. No production switch.


P2-N8.2: Unified accepts an optional availability callback. None retains
legacy production behavior; injected callback must be bounded, local and
return fresh authenticated tuple on every dispatch. Exceptions and malformed
decisions deny requests. Primary search and optional browse expansion check
the gate; skipped configured providers count unavailable. No Han dispatch
or production wiring. Stream/token checks and in-flight response races are covered below.

### P2-N8.3–P2-N8.5 — opt-in dispatch and acceptance

- The same bounded local authority decision is checked before calling search,
  sparse browse, stream resolution and media verification, and again after
  each await. The current configured instances are checked as well; an input
  with an unknown provider, mismatched ID scope, malformed decision or missing
  authority denies dispatch. A cached token does not grant permission.
- A denied selected provider can only use the remaining configured and accepted
  positions with the existing exact recording and requested quality gates.
  In-flight suspended results are discarded before further work; shared search
  waiters recheck the returned provider. Discovery remains independent.
- This is a sampled decision, not an atomic lease or a revocation mechanism
  for bytes already sent. A suspend/recover cycle entirely between samples
  cannot be detected by a tuple; production needs authenticated bounded
  authority and revision/lease semantics, native host and publication
  acceptance, and separate root-route review. No runtime wiring; Han remains
  excluded. Do not authorize real requests using test acceptance.
- Instant repair: run `python -m scripts.instant_repair_check provider` (116
  local tests, including 30 Unified tests). For a routing regression isolate
  `python -m unittest discover -s tests -p test_unified_gateway.py -v`.
  Check configured scope, authority decision, dispatch/return stage and the
  synthetic failure assertion; no upstream URLs or credentials needed.
  If authority is unavailable, preserve the fail-closed result and inspect
  the trusted receipt; do not remove the guard, reset state, or retry media.
- The legacy automatic Unified smoke now runs only these offline gateway
  tests. Exact-head Catalog and Instant checks plus post-merge checks are
  required. Revert guard changes independently if necessary; retain the
  offline smoke boundary, never restore unrestricted live smoke.
  The Instant repair workflow already covers these tests and remains the
  watchdog-linked repair entry point.

## P3-N6.1–P3-N6.2 — credential expiry evidence and renewal advice

An HTTP 401/403, endpoint 404/410, rate limit, upstream failure, or URL shape
does not establish expiry. The offline `credential_expiry_advice` helper
requires authorized official expiry metadata (or operator-verified official
evidence), verified matching provider/configuration generation, trusted clock
and a bounded fresh observation. The proposed freshness budget is 300 seconds
inclusive; validate it against the eventual official evidence source before
production. An elapsed expiry timestamp establishes only expiry of that
credential under verified evidence, not the cause of a specific HTTP failure.
A future expiry does not establish validity or permission.

Even with confirmed expiry, advise private operator review unless both explicit
renewal authorization and the official renewal method have been verified.
Authorized renewal review is not a renewal operation. No secrets, URLs,
timestamps, user input strings or raw payloads are returned. No network request,
rotation, retry, activation or route change occurs. Actual P3-N6.3 integration
requires approved source, current access permission, trusted time, provenance
and private secret handling; when operator renewal is required, use official
account flow and update authorized GitHub/Render references privately. Do not
ask for the secret in chat. A new configuration generation must be qualified
through the existing recovery gates before any production eligibility; do not
treat renewed credentials or HTTP 200 as recovery by themselves.

Focused repair: `python -m unittest discover -s tests -p
test_watchdog_credential_expiry.py -v`; watchdog Instant domain:
`python -m scripts.instant_repair_check watchdog`. Verify exact-head and
post-merge Catalog/Instant CI. Revert isolated advisory PR if necessary; preserve
state, secrets, evidence, and the existing safety boundaries.
