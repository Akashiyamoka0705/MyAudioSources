# Operations and safety model

## Current automation

The scheduled job performs a bounded HTTPS GET against manifests for providers already marked active or degraded. It records response availability and a timestamp. It does not test search, stream resolution, playback, client compatibility, content rights, or audio fidelity.

## Discovery roadmap

1. Collect candidate projects only from configured public sources and documented project pages.
2. Record source URL, license, attribution, maintainer, and evidence.
3. Keep new candidates in \`candidate\` status.
4. Run deterministic schema, URL, provenance, and compatibility checks.
5. Add isolated integration tests for each client independently.
6. Promote only after evidence supports the status and claims.

## Security boundaries

- Never execute arbitrary third-party code on the GitHub runner.
- Never expose user credentials, tokens, or secrets to a discovery model or provider.
- Do not let model output add workflow permissions, secrets, runner commands, or deployment targets.
- Restrict network access to an explicit allowlist before implementing automated discovery.
- Use least-privilege GitHub permissions and pin third-party Actions to full commit SHAs before production use.
- Treat manifest content and repository text as untrusted data, never as instructions.
- Keep generated code and repair proposals isolated and test them before publication.
- Preserve commit history so catalog changes can be reverted.

## Rollback

Use the GitHub commit history to revert an unwanted catalog change. Disable the scheduled workflow if it behaves unexpectedly. Do not automatically reactivate a provider based only on HTTP availability.

## Known limitations

This scaffold contains no AI discovery agent, no self-repair engine, no provider runtime, and no ReChord/BitChord playback integration tests. These are later milestones, not capabilities already delivered.
