# Lossless Bridge availability monitoring

Lossless Bridge is temporarily excluded from provider endpoint validation and from provider scoring/publication. Its private URL remains stored only as the GitHub Actions secret `LOSSLESS_BRIDGE_ADDON_URL`.

The separate `Lossless Bridge availability monitor` workflow runs every six hours (and can be run manually). It probes only the explicitly allowlisted Lossless Bridge host:
- Fetches the private manifest URL from the secret and validates the BitChord manifest contract.
- Probes the search endpoint with a harmless fixed query.
- Does not send authentication headers, follow redirects, execute add-on code, fetch returned media URLs, or record the private URL path or response bodies.
- Uploads a sanitized JSON report and adds a short status summary to the Actions run.

Status meanings:
- `up`: manifest and search both respond with valid BitChord JSON.
- `degraded`: the manifest is reachable but search is blocked, requires authentication, or returns an invalid response; it is not considered ready.
- `down`: DNS/network/timeout or HTTP 5xx indicates an outage at the checked endpoint.
- `not_configured`: the GitHub Actions secret is absent.

A 401/403 means the endpoint answered but access was refused; it is therefore reported as `degraded`, not proof that the whole service is offline. A successful probe is only a point-in-time reachability check, not proof of playback, audio quality, or rights. This monitor does not automatically re-add Lossless Bridge to the validated provider catalog.
