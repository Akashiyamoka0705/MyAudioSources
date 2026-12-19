# Monochrome connector compatibility research

**Reviewed:** 2026-12-19  
**Project:** MyAudioSources (ReChord / BitChord)

## Executive result

Do not add Monochrome to the production provider chain yet. Multiple community connectors reuse the same public Monochrome endpoints, but current upstream source documents a Cloudflare Turnstile playback-session gate. Community research also records successful catalog search followed by HTTP 401 on stream resolution without an interactive session. A working search response is therefore not sufficient evidence of playable audio.

## Official Monochrome API behavior

The official frontend currently defines:

- Catalog base: `https://apiv2.monochrome.st/catalog`
- Playback base: `https://apiv2.monochrome.st/default`
- Catalog search: `GET /search/tracks?q=...&limit=...`
- Track metadata: `GET /tracks/{id}`
- Audio range/stream: `GET /track/{id}`

The official playback-session code states that one Cloudflare Turnstile check creates a session used for protected API and audio hosts. It appends the session as `?s=` and protects `apiv2.monochrome.st`, `apiv2n2.monochrome.st`, `search-api.monochrome.st`, `tracks.monochrome.st`, and `senl.monochrome.st`.

The official README warns that self-hosted Monochrome instances cannot stream through the normal hosted API configuration; a separately working HiFi API endpoint is needed for Dev Mode.

## Community implementations reviewed

| Project | What it offers | License / caveat | Decision |
| --- | --- | --- | --- |
| [acedreamer/bitchord-monochrome-addon](https://github.com/acedreamer/bitchord-monochrome-addon) | Dedicated BitChord add-on; uses `tracks.monochrome.st/search` and `/track/{id}`; includes HiFi fallback logic. | MIT is declared in its README. Its public Render instance failed our prior diagnostic at search (no usable tracks). | Keep as a protocol/reference implementation; do not depend on its public host. |
| [shivamsingh-07/lossless-addon](https://github.com/shivamsingh-07/lossless-addon) | Dedicated `/c` Monochrome route alongside Instable; searches `/search/tracks`, resolves `/track/{id}`. | GPL-3.0. Its configured default host is the older `tracks.monochrome.st` API. | Useful for comparison; do not copy code into this project without adopting GPL-3.0 obligations and verifying current upstream behavior. |
| [Unknown2077/bitchord-flac-addon](https://github.com/Unknown2077/bitchord-flac-addon) | Optional `MONO_BASE` provider source. | GPL-3.0; documentation explicitly expects an unauthenticated self-hosted HiFi API mirror, not the official public service. | Not a direct solution to the official endpoint gate. |
| [Lakshya-Jatava/bitchord-monochrome-cloudflare](https://github.com/Lakshya-Jatava/bitchord-monochrome-cloudflare) | Cloudflare Workers port of the original BitChord Monochrome add-on. | Derivative port; README does not establish independent upstream access or successful current playback. | Reference only; no reason to fork separately. |
| [Wiojelt/WioLand](https://github.com/Wiojelt/WioLand) | BitChord/Dial modules and a detailed source audit. | Its 2026-12-13 research records catalog HTTP 200 but stream HTTP 401 for Monochrome without a Turnstile session, and says it removed Monochrome from its primary source chain. | Strong independent corroboration of the playback-session limitation. |

Several other GitHub repositories named `bitchord-monochrome-addon` appear to be copies of the same add-on rather than independent implementations with a different authentication solution.

## Diagnostic added to MyAudioSources

Workflow: `.github/workflows/manual-monochrome-official-api-diagnostic.yml`

It is manual-only and probes the official catalog endpoints, then checks a track stream endpoint with a small HTTP Range request if catalog results are available. It does **not** solve Turnstile, request or reuse a playback session, spoof a browser challenge, or download audio bytes. It reports only HTTP status, content type, and result counts; track IDs and media URLs are not logged.

### Measured official API result (2026-12-19)

Run: [Manual Monochrome official API diagnostic #1](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50435656753)

- Workflow/job conclusion: success.
- `/catalog/search/tracks`: HTTP 200, JSON, 5 usable track IDs returned.
- `/default/search/tracks` fallback: HTTP 200, JSON, 5 usable track IDs returned.
- `/default/track/{id}`: HTTP 401 on a Range request without a session.
- No Turnstile challenge or session token was used; zero audio bytes were downloaded.
- Diagnostic classification: `catalog_public_stream_requires_authorized_session_or_access`.

**Interpretation:** MyAudioSources can search the official public catalog without a session, but cannot stream the returned tracks through the tested server-side unauthenticated route. This is a confirmed catalog-only capability, not a working music provider. A catalog-index/search feature could be explored separately, but it must not be advertised or integrated as playable audio until Monochrome provides a supported server-side playback method or a user-authorized flow that complies with its access controls.

The existing public add-on diagnostic remains separate. Neither workflow changes the production provider order or enables Monochrome in the gateway.

## Integration gate

Only consider a provider adapter after all of the following are true:

1. The official or explicitly supported endpoint permits the intended server-side access method.
2. Catalog search returns usable track metadata.
3. Stream resolution succeeds under that permitted access method.
4. A short range probe confirms the expected media type without downloading a full track.
5. ReChord plays a real result successfully and its reported codec/quality is consistent with the actual stream.

Until then, keep Serein primary and Muzo as the tested fallback. Do not represent catalog search success as playback compatibility.
