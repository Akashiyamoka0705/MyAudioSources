# Runtime discovery reporting

The discovery report contract is now populated by `audio_engine.reporting.build_discovery_run_report` using the sanitized `sourceDiagnostics` returned by `find_best_audio`.

This is an additive reporting layer: it does not alter source ordering, candidate ranking, URL resolution, media probing, metadata enrichment, or the existing production gateway.

## Runtime mapping

- Catalog search, recording identity, stream resolution, media inspection, quality evidence, and bounded transport evidence are derived from actual engine diagnostics and the selected/alternative candidate evidence.
- Candidate-repository discovery, policy screening, static adapter review, connector qualification, and real ReChord compatibility remain explicitly `not_tested` by this runtime function. Those gates belong to the separate integration-qualification workflow and are never inferred from a successful track search.
- Provider health is `not_checked` here; provider-instance health reports remain separate.
- Reports omit query text, track metadata, track IDs, stream URLs, resolver payloads, credentials, and raw exception text.

## Usage

```python
from audio_engine.reporting import build_discovery_run_report

result = await registry.find_best_audio(request, probe_candidate=probe)
report = build_discovery_run_report(result, run_id="unique-run-id", trigger="manual")
```

The returned dictionary conforms to the version-1 discovery report shape and can be persisted by a caller or uploaded as a CI artifact. Persistence and gateway integration are intentionally separate follow-up work.

## Executable discovery-first pipeline

`scripts/run_discovery_search.py` now runs a bounded end-to-end search using the reviewed Audius public-catalog adapter as the discovery tier and Internet Archive as the last-resort tier. It limits each source to at most five candidates, resolves only public streams, performs bounded media-prefix and non-zero Range probes, and returns the sanitized `discoveryReport` from the registry.

Example:

```bash
python scripts/run_discovery_search.py --query "Yellow Coldplay" --title "Yellow" --artist "Coldplay" --album "Parachutes" --max-candidates 5
```

MusicBrainz enrichment is opt-in with `--metadata-enrichment` because it is a separate metadata service with its own usage policy and rate limit.

The scheduled/manual workflow `.github/workflows/discovery-first-track-search.yml` runs a canary search and uploads the report artifact. A completed search with no qualified result is still a completed run; consumers must inspect `pipelineStatus` rather than interpreting a green workflow as proof of catalog coverage.

This runner deliberately does not register Serein or Muzo. The known-provider fallback system remains a separate second-stage integration.
