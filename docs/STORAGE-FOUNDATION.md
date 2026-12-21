# Storage infrastructure and isolation — roadmap phase 1

## Audit findings and design decision (pending owner approval)

The checked-in Render blueprint declares a Free web service, with no disk mount.
Render documents that Free web services cannot attach persistent disks:
https://render.com/docs/free and https://render.com/docs/disks. A SQLite file
on that service is not a durable database. Dashboard settings and any external
data store have not been independently inspected. Do not upgrade plans automatically.

Proposed no-new-cost option: store a versioned, application-owned catalog snapshot
in the dedicated Google Drive account, separate from expiring discovery cache and
documentation. Rebuild an ephemeral, private SQLite search index on Render after
restart from the last verified snapshot. Use one authorized publisher and
immutable version identifiers; never edit a shared SQLite file over Drive,
synchronize live WAL/SHM files, or overwrite the last verified snapshot.
A protected Windows replica on M: is optional and not a runtime availability
dependency. If Drive is down during a cold start, report catalog unavailable
and continue eligible live discovery and existing fallbacks. This does not promise
zero data loss: staged changes not yet published can disappear on restart.
Decide snapshot cadence, integrity/authentication, encryption and restore policy
in Phase 2 before enabling writes. A paid durable volume or managed database
is an alternative only after the owner approves pricing.

## Preflight shipped in this phase

`addon_server/catalog_storage.py` defines a read-only path preflight.
Use a dedicated absolute directory, not a drive root or directory reached through
a symlink or Windows reparse point. It checks only allowlisted catalog and
SQLite sidecar names; rejects hardlinks and non-regular files; on POSIX requires
owner-only directory/file permissions. A successful preflight is **not** proof
of persistence, an OS sandbox, or an effective Windows ACL check. Provision the
root securely outside the code and run the app as a least-privileged identity.
Only trusted administrators and the service identity may modify the storage
directory or its ancestors. Do not call these checks on arbitrary request paths.

Example read-only check for a pre-existing securely provisioned directory:

~~~sh
MYAUDIOSOURCES_CATALOG_ROOT=/path/to/private/catalog \
MYAUDIOSOURCES_CATALOG_STORAGE_MODE=ephemeral-cache \
python scripts/catalog_storage_preflight.py
~~~

Valid modes are ephemeral-cache, persistent-volume, local-replica. A mode label
is a declaration, never evidence that a persistent disk exists. This module is
not wired into the production gateway and creates no database or files.

## Windows audit

Run `scripts/audit_local_storage.ps1` in an elevated Windows PowerShell after
reviewing the script. It reads only project directory properties, BitLocker
status, volume capacity, task principal type, firewall defaults, share counts,
and matching agent process listener counts. It outputs sanitized JSON without
usernames, command lines, secrets, recovery keys, or unrelated directory names.
It does not change system settings. Unavailable results are unknown, not passes.
The audit is not a recursive file scan or an effective access test.

Review these gates before provisioning the replica:

- BitLocker protection must be on as well as the volume encrypted. Confirm the
  owner holds a recovery key privately. Preserve boot and tray behavior.
- NTFS ACLs must allow only the dedicated agent identity and required
  administrative identities. Never remove access blindly or change C: or other
  disks. A normal desktop user's permissions are not a separate sandbox.
  Test under the actual restricted identity against the catalog and a harmless
  sentinel outside the permitted root; verify permitted read/write and denied
  access. The audit's broad ACE count is only an indicator.
- The project must not have ordinary SMB shares, public listeners or port
  forwarding. Windows Firewall inbound default block is helpful but not a
  filesystem permission boundary. Do not change global outbound rules for the
  Python executable used by other applications; design scoped controls only.
- The existing authenticated outbound heartbeat is health-only, not a file
  transfer or remote execution channel. Do not extend it to accept commands or
  arbitrary paths. Do not open a public upload/download endpoint.
- Protect the future snapshot's integrity and access, establish encryption and
  tested restoration before calling it durable. Keep credentials outside
  catalog records, reports, repository, and plaintext log output.

Windows ACL/BitLocker/firewall changes, restricted-account tests, backup/restore
and real restart tests remain pending actual owner/device validation. No
production route, provider selection or storage configuration is modified here.
