# Discovery pipeline report contract

Status: initial contract for the discovery-first pipeline. This document defines the report shape before wiring every stage into runtime orchestration and the watchdog.

## Why this exists

A successful GitHub Actions job, a reachable provider manifest, or a working fallback provider is not proof that source discovery is producing qualified catalog coverage. The report keeps discovery outcomes separate from provider availability and makes every qualification gate observable.

The machine-readable contract is `schemas/discovery-run-report.schema.json` (JSON Schema 2020-12, version 1).

## Required pipeline stages

The report requires one result for every stage below. A stage that did not run must be marked `skipped` or `not_tested`; it must never be silently omitted or counted as a pass.

| Stage key | Meaning | Examples of a pass |
|---|---|---|
| `candidate_discovery` | Find candidate catalog/source integrations | Candidate records discovered |
| `policy_screening` | Screen documented access, licensing, terms, and restrictions | Candidate is eligible for technical review |
| `static_adapter_review` | Inspect adapter design and code without executing candidate code | Contract, host, data-flow and safety review passed |
| `connector_qualification` | Verify the reviewed connector's documented API contract and bounded access | Manifest/API contract and safe connectivity checks passed |
| `catalog_search` | Search a real catalog for a test recording | Search returned bounded, parseable results |
| `recording_identity` | Verify that a candidate is the requested recording/version | ISRC or sufficiently strong title/artist/duration/version evidence |
| `stream_resolution` | Resolve the selected catalog item to a playable stream contract | Stream/manifest resolves without exposing its URL in reports |
| `media_inspection` | Inspect bounded media bytes or manifest segments | Container/initialization structure is independently recognized |
| `quality_evidence` | Record measured codec/container/quality evidence separately from provider claims | Evidence supports a conservative quality tier |
| `transport_verification` | Verify bounded response and byte-range behavior | Expected bounded range request succeeds or is explicitly reported as ignored |
| `rechord_compatibility` | Verify app compatibility | Automated protocol checks and, where required, recorded real-device playback/seek evidence |

## Outcome semantics

- `passed`: the stage's own acceptance checks passed.
- `no_candidates`: a valid search completed but produced no candidates. This is not an outage.
- `rejected`: candidates were evaluated and rejected by a qualification gate.
- `skipped`: intentionally not run due to tier policy or a documented prerequisite.
- `failed`: an attempted stage failed due to a technical error.
- `blocked`: a required user/legal/credential decision or external prerequisite prevents execution.
- `not_tested`: evidence is not available; this must not be treated as success.

Counts are stage-local. `reasonCounts` and `failureCode` use bounded machine codes, never raw exception text. `evidenceRefs` may contain repository paths, workflow run IDs, or artifact names, but must not contain signed URLs, private manifest paths, credentials, personal listening queries, or full media URLs.

## Provider health is separate

`providerHealth` describes configured runtime provider instances only. It must not determine whether discovery is healthy. A healthy Serein/Muzo fallback cannot turn an empty or broken discovery pipeline green; conversely, a healthy discovery scan must not conceal a broken production provider.

## Source tiers and promotion

- `discovery` sources are evaluated first.
- `curated` sources are fallback candidates only when no discovery-tier candidate passes identity and minimum media-evidence gates.
- `last_resort` sources remain last.
- Promotion is an explicit decision, never implied by discovery, declared codec metadata, a successful manifest request, or a green workflow.
- Production promotion requires policy eligibility, identity confidence, measured media evidence, bounded transport evidence, and the required ReChord compatibility evidence. Production fallback order remains unchanged until separately reviewed and authorized.

## Version 1 privacy and safety rules

The report deliberately excludes raw search queries, track titles, artist names, media URLs, private manifest URLs, credentials, response bodies, and raw exception messages. Use stable source IDs and bounded reason codes. Do not download full tracks for qualification, execute dynamically discovered adapter code, or bypass DRM/authentication/anti-bot/geo/subscription restrictions.

## Implementation sequence

1. Add this contract and validate example reports in CI.
2. Adapt `audio_engine.find_best_audio` source diagnostics into stage-level outcomes without changing ranking or fallback behavior.
3. Add discovery-specific scheduled/live reports and durable artifacts.
4. Extend the watchdog to evaluate missing/stale reports and stage-level coverage/quality regressions independently of provider health.
5. Add source qualification evidence and promotion review gates; keep experimental sources out of production until every gate passes.
