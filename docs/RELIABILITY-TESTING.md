# Provider reliability and fallback simulation

## Safety boundary

`scripts/reliability_harness.py` is a deterministic policy simulator. It has no network client and accepts only injected callables, so the test suite uses synthetic outcomes and never contacts provider URLs or executes add-on code. Results do not change `catalog/providers.json`.

## Behavior

- Provider order is explicit: primary first, then backups in the supplied order.
- Transient failures (`timeout`, `network_error`, HTTP 429, and HTTP 5xx) receive a bounded retry count.
- Permanent failures (HTTP 401/403/404, invalid response, policy denial) skip further retries and move to the next source.
- A consecutive-failure threshold opens an in-memory cooldown. Cooling providers are skipped until the injected clock passes the cooldown deadline.
- A successful response clears that provider's failure count and cooldown.
- State is isolated by client and provider ID; ReChord state does not affect BitChord state.
- If every source fails or is cooling down, the result is explicitly `all_sources_failed`.

## Run

```bash
python -m unittest tests.test_reliability_harness -v
python -m unittest discover -s tests -v
```

## Limits

This models orchestration policy only. It does not implement the actual ReChord or BitChord source-selection logic, HTTP retries, playback recovery, user-facing error handling, provider scoring, or persistent circuit-breaker state. It cannot establish that a provider is reliable. Retry/cooldown settings are conservative test defaults, not production tuning recommendations. Provider health must remain separate for each client, and no provider is approved by passing these tests.
