# Live provider validation

`scripts/provider_validator.py --live` checks only targets explicitly entered in `catalog/validation_targets.json`. The initial target list is intentionally empty: discovered repository metadata and README URLs are untrusted and are never converted automatically into network destinations.

## Adding a reviewed target

A target requires:
- candidate repository full name;
- client exactly `rechord` or `bitchord`;
- HTTPS `baseUrl` and exact `allowedHost` match;
- optional manifest/search paths (path-only, no query/fragment);
- optional bounded `searchQuery` for a provider-specific search probe (otherwise a generic probe is used);
- optional maintainer-reviewed `streamTrackId` to exercise stream resolution.

The runner refuses non-HTTPS origins, URL credentials, nonstandard ports, host/allowlist mismatches, redirects, non-global DNS addresses, non-JSON responses, oversized bodies, and slow requests. It uses GET only. It never sends authentication headers or tokens. It does not fetch a media URL returned by a provider. A stream-resolution probe runs only when a specific track ID is explicitly configured.

Manifest, search and stream JSON are checked against the existing client-specific contracts. A target without an explicit stream test is `partial`, not passed. Search probes can use known title/artist terms where a provider's upstream expects realistic queries; this is not proof of playback. A stream miss is a failure. The result ledger records evidence and sanitized errors, not response bodies. For a resolved stream, it may also record a small allowlist of provider-declared audio metadata (codec, container, format, sample rate, bit depth, bitrate, and quality labels); it never records the media URL. These fields are untrusted provider claims, not measurements of the audio payload.

## Important limits

This checks endpoint shape and reachability at one point in time. It does not execute provider code, verify client integration, play audio, test seek behavior, prove content rights, measure sustained reliability, or certify codec/bitrate/sample-rate claims. A successful HTTP/JSON response is not an approval. Results do not change `catalog/providers.json`.

Run offline tests with `python -m unittest tests.test_provider_validator -v`. Configuration-only validation is `python scripts/provider_validator.py`; live checks require `--live`.


## Private manifest URLs

For a personal add-on URL (for example a Serein Ephemera URL containing a private path token), store the complete URL as a GitHub Actions repository secret named `SEREIN_ADDON_URL`. For Muzo, store the generated key-bearing add-on URL as `MUZO_ADDON_URL` (the allowlisted host is `bitchord-addon.kouzu.in`). The target registry stores only the environment-variable name and the exact approved hostname. The validator checks that the secret resolves to an HTTPS `/manifest.json` URL on that exact host. It never writes the private path to the validation artifact; evidence records only the hostname. If the secret is absent, the target is reported as skipped. Never put personal manifest URLs or Muzo API keys in repository files, issues, logs, or chat.

The current Muzo site generates a key-bearing URL. Add it later as a separate secret only after its generated hostname and route are confirmed. JioSaavn is treated as a native client integration rather than a custom add-on endpoint. Lossless Bridge is monitored separately while its service is unavailable; it is not included in the validated provider target list.


Lossless Bridge is currently excluded from this validation target list while its service is unavailable. It is monitored separately by [the Lossless Bridge availability workflow](../.github/workflows/lossless-bridge-monitor.yml), using the same `LOSSLESS_BRIDGE_ADDON_URL` secret. See [availability monitoring](LOSSLESS-BRIDGE-MONITORING.md).
