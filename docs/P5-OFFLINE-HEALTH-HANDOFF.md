# P5-N2.2.6.1 — manual offline health handoff

Development contract only. No native installation, networking, credentials, route
registration, timer or production change. Native acceptance requires owner approval
at P5-N2.2.6.3. Do not execute these templates on the VM yet.

## Separation and paths

- Source: existing dev15 `/srv/myaudiosources/state/agent_status.json`
  (agent owner/group, 0600; state directory 0750). Validate the exact supported
  dev15 version and source timestamp (900 s age, 300 s future tolerance).
- Exporter runs as existing myaudiosources account, no extra groups. It reads only
  the fixed source and writes a canonical health-only JSON projection; private
  paths, warnings, directories, extra fields and credentials are not copied.
- Proposed separately provisioned non-login account/group myaudiosources-relay
  must have distinct nonzero UID/GID and no supplementary groups. Never add it
  to the agent group or the agent to the relay group. No credentials yet.
- Root-owned /run/myaudiosources-handoff (0755), with spool child owned
  myaudiosources:myaudiosources-relay, mode 2750 (setgid). Agent owner publishes
  via atomic replacement; relay group reads health.json (0640) but cannot write
  or replace files. Root/admin provision explicitly each boot; no auto-create,
  recursive chown, permission adjustment or deletion in the application.
- Fixed-directory traversal rejects symlinks and writable/untrusted ancestors;
  fixed file opens reject symlinks, hardlinks, nonregular files, wrong modes
  and owners; bounded read and canonical revalidation at both boundaries.
  No arbitrary path argument. Native mount UUID, ownership, ACL, setgid
  inheritance, and effective cross-account access must still be tested.
- Root-controlled /opt/myaudiosources-handoff code (scripts and addon_server
  modules, no writable ancestors); review exact SHA and imports before copying.
  No service executes from the data disk. Use only the minimal reviewed module
  closure (handoff, agent_identity, agent_relay, package initializers if present);
  no gateway process.

## Unit contracts (not installed)

Exporter, manual oneshot, no privilege bypass. Native acceptance must verify
existing mount UUID and dev15 gate before starting; no concurrent agent instance.
The exporter does not itself attest mount identity. Only after successful export
may the owner manually invoke the checker.

```ini
[Unit]
Description=MyAudioSources offline health exporter (manual only)
RequiresMountsFor=/srv/myaudiosources
[Service]
Type=oneshot
User=myaudiosources
Group=myaudiosources
WorkingDirectory=/opt/myaudiosources-handoff
ExecStart=/usr/bin/python3 -B -E -s -m scripts.agent_offline_handoff export
ProtectSystem=strict
ProtectHome=yes
PrivateDevices=yes
PrivateTmp=yes
PrivateNetwork=yes
RestrictAddressFamilies=AF_UNIX
NoNewPrivileges=yes
CapabilityBoundingSet=
AmbientCapabilities=
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
ProtectProc=invisible
RestrictSUIDSGID=yes
RestrictRealtime=yes
RestrictNamespaces=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
SystemCallArchitectures=native
UMask=0077
ReadWritePaths=/run/myaudiosources-handoff/spool
TimeoutStartSec=15
Restart=no
```

Relay-side **checker only**, no network, no token read, no catalog access and no
permission to consume/delete or acknowledge handoff. Read-only filesystem.

```ini
[Unit]
Description=MyAudioSources offline health handoff checker (manual only)
[Service]
Type=oneshot
User=myaudiosources-relay
Group=myaudiosources-relay
WorkingDirectory=/opt/myaudiosources-handoff
ExecStart=/usr/bin/python3 -B -E -s -m scripts.agent_offline_handoff check
ProtectSystem=strict
ProtectHome=yes
PrivateDevices=yes
PrivateTmp=yes
PrivateNetwork=yes
RestrictAddressFamilies=AF_UNIX
NoNewPrivileges=yes
CapabilityBoundingSet=
AmbientCapabilities=
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
ProtectProc=invisible
RestrictSUIDSGID=yes
RestrictRealtime=yes
RestrictNamespaces=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
SystemCallArchitectures=native
UMask=0077
InaccessiblePaths=/srv/myaudiosources
TimeoutStartSec=15
Restart=no
```

## Instant verification and recovery

Run `python -B -m scripts.instant_repair_check storage` and the runner tests,
then both offline CI workflows. Local tests use disposable same-account POSIX
fixtures and mocked role identity checks, not actual cross-account DAC or
systemd. Native .6.3 must include synthetic input, effective ACL/group checks,
separate unit mount/network denial and rollback, not genuine state corruption.

The CLI returns 0 only for a completed export or successful validation, 3
for fixed rejection/unavailable reasons. Never log untrusted paths or raw JSON.
On invalid/stale source, preserve the previous projection and inspect original
agent status independently; do not update timestamps to force a pass. On
unsafe file/directory/identity or missing spool, stop and review provisioning;
do not loosen permissions or run as root. On write failure before replace the
old complete report remains, and temporary file is removed. If fsync after
replace fails, publication durability is uncertain: stop, do not run checker
as proof of that export. The /run handoff is intentionally volatile, not a
durable queue. No automatic relay attempts, replay ledger, or cryptographic
attestation in this step: a compromised exporter can forge allowed fields.
A stale prior report may still be readable until its age limit; never launch
checker/relay on failed export. Durable replay and transport gated at .6.2.
No root-race or compromised-agent containment guarantee beyond the proposed
separate account and narrow projection.

Rollback via reviewed revert of code/tests/guide and roadmap. VM remains
unchanged. Future native teardown: stop the two dedicated units, remove only
reviewed dedicated code/unit/spool/account after confirming no dependents;
preserve dev15, source data, checkpoint and Windows/Drive state. Never enable
the templates or transfer credentials as part of this task.
