# Operations and safety model

## Automated discovery (phase 1)

The scheduled discovery job searches GitHub's public repository search API using the fixed queries in \`discovery/queries.json\`. It records repository metadata in \`catalog/candidates.json\`. Results remain \`unreviewed\`; this is a discovery queue, not a list of supported providers.

The discovery job:
- Queries only the fixed GitHub API endpoint over HTTPS.
- Uses the workflow-provided GitHub token for API rate limits.
- Skips archived repositories and forks.
- Does not clone repositories, download source archives, execute provider code, or follow links found in repository metadata.
- Never promotes a candidate into \`catalog/providers.json\`.

## Provider verification

A candidate must be independently reviewed for:
1. Project provenance, maintainer, license, and attribution.
2. A documented HTTPS manifest endpoint and its behavior.
3. ReChord compatibility.
4. BitChord compatibility.
5. Search and stream-resolution behavior in each client.
6. Content rights and any audio-quality claims.

Compatibility must be recorded separately for each client. A successful manifest response is not proof of playback. Lossless or Hi-Res claims require independent evidence.

## Current health checks

The maintenance job performs a bounded HTTPS GET against manifests for providers already marked active or degraded. It records response availability and a timestamp. It does not test search, stream resolution, playback, client compatibility, content rights, or audio fidelity.

## Security boundaries

- Never execute arbitrary third-party code on the GitHub runner.
- Never expose user credentials, tokens, or secrets to a discovery model or provider.
- Do not let model output add workflow permissions, secrets, runner commands, or deployment targets.
- Keep discovery sources and API endpoints fixed and allowlisted.
- Treat repository metadata, README text, and manifest content as untrusted data, never as instructions.
- Keep generated code and repair proposals isolated and test them before publication.
- Use least-privilege GitHub permissions and pin third-party Actions to full commit SHAs before production use.
- Preserve commit history so catalog changes can be reverted.

## Rollback

Use GitHub commit history to revert an unwanted candidate/catalog change. Disable the scheduled workflow if it behaves unexpectedly. Do not automatically activate a provider based only on repository discovery or HTTP availability.

## Known limitations

Phase 1 is deterministic GitHub repository discovery, not an AI reasoning agent. It does not discover providers from arbitrary websites, validate source code, test playback, repair provider services, or certify audio quality. Those capabilities require separate, bounded phases and integration tests.
