# Media transport validation

## Scope and safety

This stage tests HTTP media-transport behavior using tiny, synthetic byte payloads served only by a local server bound to 127.0.0.1. The probe refuses non-loopback URLs and its redirect handler permits only loopback HTTP redirects. It does not contact providers, download actual music, execute add-on code, or validate rights.

Run:

```bash
python scripts/media_transport.py --loopback-smoke
python -m unittest discover -s tests -v
```

## Scenarios

- Valid `206 Partial Content`: checks `Content-Range`, requested interval, received body length, and optional `Content-Length`.
- Range ignored: detects a `200 OK` response to a byte-range request. This is not automatically a broken stream, but range-based seeking cannot be assumed.
- Redirect: follows a same-loopback redirect and validates the final response. External or HTTPS redirects are deliberately refused by this fixture probe.
- Expired or denied: classifies `401` and `403` without assuming which authentication/expiry condition caused them.
- Unavailable: classifies `404` and `410`.
- Invalid range: classifies `416` as an unsatisfiable byte interval.

The harness is deliberately conservative: a malformed `206` response fails validation rather than being counted as range support.

## Interpretation limits

- HTTP byte-range support is a transport capability, not proof that ReChord or BitChord can seek correctly in actual playback.
- A `200` response to a Range request may still be playable; it only means the server did not honor that range request.
- A `401` or `403` may indicate expiry, access policy, or authentication; this harness cannot distinguish them.
- HTTP status and headers do not prove the media's codec, sample rate, bit depth, losslessness, or Hi-Res quality.
- No provider is approved or published by passing these tests. Keep ReChord and BitChord protocol assessments separate; these generic transport fixtures are not client-specific playback certification.

## Next validation boundary

Any future live-provider probe must be separately designed with explicit authorization, strict host allowlists, request/time/byte limits, and no playback or unrestricted URL following. The current automated suite remains local-only.
