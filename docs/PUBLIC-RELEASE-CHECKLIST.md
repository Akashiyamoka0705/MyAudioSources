# Public release checklist

Updated: 2026-12-19

This checklist distinguishes repository work that can be completed and tested automatically from release gates that require an operator decision, legal review, or real-device testing. A successful CI run is not a public-release approval.

## Current assessment

**Not yet ready for public release.** The ReChord gateway is deployed and its basic health check passes. The current production route remains the existing Serein/Muzo proxy; the source-agnostic discovery engine is not yet the production playback route.

## Automated gates

- [x] Python modules and tests compile.
- [x] Unit/regression suite passes in GitHub Actions.
- [x] Catalog schema and allowlisted endpoint configuration validate.
- [x] Gateway host allowlist and provider/instance-scoped track IDs are covered by tests.
- [x] Gateway upstream HTTPS connects to the exact globally routable IP validated during connection setup, while preserving original-host TLS SNI/certificate verification.
- [x] Gateway refuses redirects, disables environment proxies, caps JSON bodies at 512 KiB, and uses bounded upstream timeouts.
- [x] Provider health metrics and cooldown behavior are implemented.
- [x] Gateway smoke check passed after the DNS-pinning change.
- [ ] Re-establish a stable live Serein search/stream-resolution baseline. The latest scheduled probe returned HTTP 503 during gateway search; this is an upstream/provider availability failure, not a passing qualification.
- [x] Add a second, explicitly host-pinned Serein instance slot with search failover and instance-scoped track IDs; mock tests cover primary timeout and primary success.
- [ ] Configure the second portal's private manifest URL in Render and GitHub Actions. The latest direct validation returned HTTP 401 for the existing Serein private URL; the alternate secret was not configured in that run, so dual-endpoint live failover is not yet verified.
- [ ] Add repeatable end-to-end tests for search, namespaced stream resolution, and fallback behavior against controlled mock upstreams.
- [ ] Confirm the deployed Render service is running the latest main-branch commit after each gateway code deployment.

## Engine and source gates

- [x] Metadata-enrichment protocol and MusicBrainz adapter implemented.
- [x] Candidate metadata corroboration, ambiguity/conflict rejection, explicit version checks, and release-aware tie-breaking implemented.
- [x] Registry exposes optional metadata enrichment to the discovery engine.
- [ ] Wire the discovery engine into a deliberate production-facing route only after its source adapters are registered, qualified, and covered by integration tests. Do not bypass the current Serein/Muzo production path while doing this.
- [ ] Decide whether Jamendo's current API terms and the intended application model permit integration; do not proceed without that determination.
- [ ] Keep Audius and Internet Archive experimental until identity, rights/use eligibility, and actual ReChord playback requirements are satisfied.
- [ ] Configure and test a shared authenticated Redis limiter before running MusicBrainz enrichment across multiple workers. The process-local limiter remains the single-worker fallback.

## Manual/operator gates

- [ ] Test a representative set of tracks in ReChord on more than one device or Android version, including normal playback, forward/back seek, next/previous, and provider failure fallback.
- [ ] Review the public app identity, ownership/contact details, and support route.
- [ ] Prepare and review a privacy policy and terms of service that accurately describe the deployed service, logs/metrics, optional Google Drive storage, third-party providers, retention, and user responsibilities.
- [ ] Confirm the intended public audience, permitted jurisdictions, and whether any provider terms impose additional restrictions.
- [ ] Review Render plan, expected usage, availability limits, and operating-cost exposure before inviting public users.
- [ ] Verify secret rotation/recovery procedures for provider manifest URLs and Google OAuth credentials without exposing secrets in repository files or logs.

## Release decision

A public beta can be considered only when the automated gates are green, the production provider path is stable, the manual/operator gates are complete, and the owner explicitly approves the public terms and operational exposure. Until then, keep access limited to testing and do not advertise the service as universally compatible or lossless-certified.
