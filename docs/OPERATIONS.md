# Operations and safety model

## Automated discovery (phase 1)

The scheduled discovery job searches GitHub's public repository search API using the fixed queries in `discovery/queries.json`. It records repository metadata in `catalog/candidates.json`. Results remain `unreviewed`; this is a discovery queue, not a list of supported providers.

The discovery job:
- Queries only the fixed GitHub API endpoint over HTTPS.
- Uses the workflow-provided GitHub token for API rate limits.
- Skips archived repositories and forks.
- Does not clone repositories, download source archives, execute provider code, or follow links found in repository metadata.
- Never promotes a candidate into `catalog/providers.json`.

## Deterministic candidate quality gate (phase 3)

After discovery, `scripts/filter_candidates.py` evaluates repository name and description only:
- A candidate must explicitly mention ReChord or BitChord.
- It must also contain an add-on/provider signal such as add-on, plugin, extension, music source, resolver, or manifest.
- Obvious standalone players, clients, and firmware projects are held as `low_signal` unless they also have an explicit add-on/provider signal.
- Low-signal candidates are retained in the discovery archive and are not sent to Gemini.
- Eligible candidates are tagged with target client(s), a deterministic score, and a reason. These fields are routing hints, not proof of compatibility.

The gate deliberately favors precision over recall. A legitimate add-on whose repository name and description omit the target client may be held back; it can still be reviewed manually and discovery queries can be refined.

## AI-assisted triage (phase 2)

The discovery workflow sends only candidates that pass deterministic filtering and static inspection (up to 20) to Gemini. The request contains public repository metadata plus bounded inspection summaries (file/test/manifest signals and finding codes/severities). It does not send API keys, GitHub tokens, private repository content, user data, or source code.

- Configure the repository Actions secret `GEMINI_API_KEY`; never store the key in a tracked file.
- The default model is `gemini-3.5-flash-lite`; the workflow sets it explicitly and can be changed in the workflow file.
- AI output is stored separately in `catalog/ai_assessments.json`. It cannot edit the candidate catalog or published provider catalog.
- Every recommendation is fixed to `manual_review`; AI cannot approve, activate, publish, deploy, change permissions, or execute commands.
- Output is allowlisted against candidate names and fixed enums, and summaries are length-limited.
- Quota, authentication, model, network, and service errors are recorded as a sanitized status. Discovery and deterministic validation continue without AI.
- The workflow makes one generation request per run and does not retry quota failures. No automatic paid fallback is configured.

Gemini free-tier prompts and responses may be used by Google to improve its products. Only public, non-sensitive metadata is sent. Review Google's current AI Studio terms and rate limits before enabling the workflow.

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

This phase still discovers from GitHub repository metadata only. It does not inspect source code, validate source code, test playback, repair provider services, or certify audio quality. Those capabilities require separate, bounded phases and integration tests.

## Bounded static repository inspection (phase 4)

The discovery workflow statically inspects up to 20 candidates that pass the deterministic metadata gate. It reads the GitHub repository tree and a small allowlist of text files (README, license, manifest, package/dependency metadata, selected entry points, and tests). It records findings in `catalog/source_inspections.json`.

- The inspector never clones, installs, executes, or imports third-party code.
- It does not send source code to Gemini.
- File and response sizes, request timeouts, number of repositories, and number of files per repository are bounded.
- Static indicators can identify missing licenses, missing tests/manifest evidence, preview-only audio claims, dynamic execution primitives, possible credential forwarding to API-supplied URLs, and fragile access-restriction checks.
- Findings are heuristics for prioritizing review, not a complete security audit. False positives and missed issues are possible.
- Every inspection remains `not_approved`; no finding can activate or publish a provider.

## Offline protocol fixture gate

`scripts/protocol_harness.py` validates local manifest, search, and stream JSON fixtures for ReChord and BitChord separately. It is included in the normal unit-test suite. It performs no network requests and never executes third-party code. The ReChord profile remains attestation-free; its exact structured-metadata parser contract is still marked for source-level confirmation. A passing fixture suite does not approve providers or establish playback, rights, or lossless quality. See [PROTOCOL-TESTING.md](PROTOCOL-TESTING.md).


## Controlled media transport tests

The media transport stage uses synthetic bytes and a server bound only to `127.0.0.1`. It tests valid `206` responses and their `Content-Range`/length consistency, ignored Range requests (`200`), same-loopback redirects, `401/403`, `404/410`, and `416`. The probe rejects non-loopback URLs and external redirects. Run `python scripts/media_transport.py --loopback-smoke`; these tests are part of the normal unit-test suite.

These are generic transport tests, not ReChord- or BitChord-specific playback certification. HTTP range support does not establish seek behavior, codec truth, lossless/Hi-Res fidelity, content rights, or provider reliability. No real media is fetched and no provider is promoted by passing.


## Provider reliability and fallback simulation

`scripts/reliability_harness.py` models ordered primary/backup selection, bounded retries for transient failures, immediate fallback for permanent failures, in-memory cooldowns, recovery after cooldown expiry, and separate state for ReChord and BitChord. It accepts injected callables and contains no HTTP client. Synthetic unit tests are run by the standard CI suite. This is not production routing code or a live reliability measurement; it does not change provider status or publish providers. See [RELIABILITY-TESTING.md](RELIABILITY-TESTING.md).


## Evidence-led candidate quality scoring

The quality report is generated offline by `scripts/score_candidates.py`. It uses explicit weights for license evidence, tests, manifest evidence, completed static inspection, AI relevance, provider-specific protocol validation, provider-specific search/stream validation, and provider-specific transport evidence. Unknown dimensions reduce evidence coverage and are not treated as passing. A final score is withheld until the minimum evidence threshold and provider-specific protocol plus search/stream evidence are present. Missing license identifiers and critical/elevated static findings block candidates; AI-irrelevant candidates are also blocked. ReChord and BitChord are assessed independently. Generic fixture results, synthetic transport/reliability tests, repository stars, and marketing claims cannot substitute for provider-specific evidence. Even evidence-ready results remain manual-review only and never enter the published catalog automatically. See [QUALITY-SCORING.md](QUALITY-SCORING.md).


## Allowlisted live endpoint validation

`scripts/provider_validator.py --live` checks only manually curated targets in `catalog/validation_targets.json`. The list starts empty; discovery and README content never populate network targets. It performs GET-only manifest/search checks and an optional stream-resolution check only for an explicitly configured track ID. Exact HTTPS hostname allowlisting, public DNS checks, redirect refusal, timeout/body limits, JSON content-type validation, and no credential headers are enforced. Returned media URLs are never fetched. The scheduled/manual workflow uploads a report artifact and has read-only repository permissions. Results do not publish or approve providers. See [PROVIDER-VALIDATION.md](PROVIDER-VALIDATION.md).
