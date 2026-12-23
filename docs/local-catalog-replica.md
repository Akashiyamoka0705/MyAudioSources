# Local catalog replica

## Initial scope
Google Drive remains the authoritative snapshot store; Render restores independently of Windows availability. Windows pulls metadata-only snapshots using an authorized read-only mechanism to be qualified before implementation. No inbound listener, remote commands, audio binaries, signed URLs, or shared credentials. Existing heartbeat remains unchanged.

## Safety and acceptance
- Inspect installed v0.3 agent and tray sources before integration; recovered v0.2 source is not current.
- Verify BitLocker, dedicated identity, effective NTFS access and reparse-point boundaries before writes. Use existing catalog schema and canonical checksum verification.
- Reject older revisions, conflicting equal revisions, oversized or invalid snapshots; retain last verified copy on network or validation failure. Stage privately and publish atomically with single-writer locking.
- Start with manual isolated replica test, then bounded periodic pull with offline backoff and sanitized diagnostics. No automatic deletion or upload. Define retention before activation.
- Test corrupted data, interrupted writes, duplicate revision, offline recovery, reboot and unchanged heartbeat/tray behavior. Verify Render remains functional while Windows is offline.
- Restore from local replica only through explicitly authorized recovery after independent validation; do not automatically overwrite Google Drive.

## Pending decisions
Qualify least-privilege snapshot retrieval, installed agent compatibility, local ACL audit and retention. No live changes or new credentials in this design.

## Installed v0.3 source audit (owner supplied)
Both Python files parsed successfully. Agent SHA256 f0806ec7f63e8eb5626b3d64308b59517e799917a52bd16c57be3e78a01a5d88; tray SHA256 a2e4507cb6cd245a2fd3630a8d851cfd64d83f96c848293d5946d71868047556. No literal authentication token observed. Source review only; no Windows execution or effective ACL verification.

Agent uses environment token, fixed heartbeat URL, urllib default redirect handling, fixed temporary status filename, rotating logs and configurable polling. Tray supervises its own child but neither source enforces cross-process single-instance ownership. Tray starts child before window initialization. Root resolution alone does not verify reparse boundaries. Preserve current status schema and CLI. Prioritize singleton, redirect rejection, safe atomic writes and startup cleanup before enabling replication. Keep replica retrieval isolated and disabled by default; test offline and rollback behavior. Do not copy credentials or alter installed files during review.
