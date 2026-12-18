# Live provider validation

`scripts/provider_validator.py --live` checks only targets explicitly entered in `catalog/validation_targets.json`. The initial target list is intentionally empty: discovered repository metadata and README URLs are untrusted and are never converted automatically into network destinations.

## Adding a reviewed target

A target requires:
- candidate repository full name;
- client exactly `rechord` or `bitchord`;
- HTTPS `baseUrl` and exact `allowedHost` match;
- optional manifest/search paths (path-only, no query/fragment);
- optional maintainer-reviewed `streamTrackId` to exercise stream resolution.

The runner refuses non-HTTPS origins, URL credentials, nonstandard ports, host/allowlist mismatches, redirects, non-global DNS addresses, non-JSON responses, oversized bodies, and slow requests. It uses GET only. It never sends authentication headers or tokens. It does not fetch a media URL returned by a provider. A stream-resolution probe runs only when a specific track ID is explicitly configured.

Manifest, search and stream JSON are checked against the existing client-specific contracts. A target without an explicit stream test is `partial`, not passed. A stream miss is a failure. The result ledger records evidence and sanitized errors, not response bodies.

## Important limits

This checks endpoint shape and reachability at one point in time. It does not execute provider code, verify client integration, play audio, test seek behavior, prove content rights, measure sustained reliability, or certify codec/bitrate/sample-rate claims. A successful HTTP/JSON response is not an approval. Results do not change `catalog/providers.json`.

Run offline tests with `python -m unittest tests.test_provider_validator -v`. Configuration-only validation is `python scripts/provider_validator.py`; live checks require `--live`.
