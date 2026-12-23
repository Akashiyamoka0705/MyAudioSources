# Discovery Engine Roadmap

Updated: 2026-12-22

## Goal

Build a source-agnostic discovery and verification engine. Do not make a fixed provider list the discovery universe. Treat source integrations as replaceable adapters, and keep discovery, metadata enrichment, media delivery, and fallback policy separate.

## Source roles

### 1. Metadata enrichment

Metadata services identify recordings and improve matching. They do not count as playable audio sources.

Initial candidates (reviewed 2026-12-19):
- **MusicBrainz** — recording, artist, release, and ISRC lookup. Public API requires a meaningful User-Agent and no more than one request per second per application. Free service use is non-commercial; commercial use requires the applicable plan. Do not treat a MusicBrainz result as evidence that audio exists.
- **ListenBrainz** — useful for community listening statistics, recommendations, and metadata display, but its current artist/recording-to-MBID lookup endpoint now requires a user token. Since MusicBrainz already provides the public recording/ISRC lookup needed by this engine, defer ListenBrainz integration unless a specific public endpoint adds distinct value. Never collect or embed a user's ListenBrainz token just to duplicate MusicBrainz lookup.

Implemented foundation: `audio_engine/metadata.py` now defines a separate metadata-enrichment protocol and a MusicBrainz adapter for recording search and ISRC lookup. It returns metadata-only records, enforces a process-wide one-request-per-second schedule across adapter instances in a worker, and never returns playable URLs. Candidate corroboration is now wired into `find_best_audio` as an optional metadata-enrichment stage. It enriches up to five candidates per source, flags conflicting ISRC/title/artist/duration/version metadata, and keeps metadata failures non-fatal.

### 2. Direct playback/catalog sources

- **Audius** — public MP3 stream endpoint; smoke-tested but not yet production-qualified. Search rows are now locally reordered by title and optional artist similarity before limited resolution/probe work. This improves probe-budget relevance but does not establish recording identity. Keep isolated until identity and real ReChord playback tests pass.
- **Internet Archive** — retain as a low-priority, opportunistic backup candidate for older/public-domain album material. Keep its conservative license and original-file checks, but do not spend substantial engineering effort optimizing catalog coverage. It remains experimental and unregistered; it may only be considered when the normal providers have no usable result and a candidate independently passes recording-identity and bounded media checks. Uploader-supplied rights metadata is not a legal guarantee.
- **Jamendo** — future candidate for independent/Creative Commons catalog coverage. The official API requires a registered Client ID, and its published API terms restrict free use to non-commercial applications, require track-level license compliance, attribution, and a direct backlink to the work. Do not implement until the intended app/use is confirmed compatible with the current terms and the Client ID is configured securely.
- **User-owned libraries** — optional separate integration class (e.g. Navidrome/Subsonic/Jellyfin/Plex). These are not public-catalog fallbacks and should only be enabled when the user controls the server and authorizes access.

### 3. Research-only integrations

- **Meting** — useful research reference for a unified interface across NetEase, Tencent, KuGou, Baidu, and Kuwo. It includes platform-specific signing/encryption and relies on platform behavior that may change. Do not import it as a runtime dependency or assume its endpoint methods are authorized or stable. Review each upstream platform's official developer access and terms before any independent adapter is considered.
- **Unknown2077/bitchord-flac-addon** — valuable research reference for multi-catalog ranking, duration-safe fallback, and byte-level FLAC inspection. It is GPL-3.0-only and documents third-party resolver/mirror pools. Do not copy/adapt its code without a licensing decision; do not trust its advertised FLAC tier or execute its resolver code as part of discovery. A clean-room manual protocol probe is a separate future gate, not production approval.
- **Free Music Archive** — not a direct streaming candidate at present. Its official developer page says the API was shut down, direct hotlinking is not allowed, and automated search scraping is not approved. Revisit only if FMA grants explicit developer access or documents a supported integration path.

## Matching and ranking policy

1. Prefer exact ISRC when both sides supply a valid ISRC, but retain title/artist/duration as consistency checks and flag contradictory metadata.
2. Otherwise compare normalized title and artist; use duration to disambiguate versions, edits, live recordings, remasters, and covers.
3. Do not accept title-only similarity as proof of identity. Ambiguous candidates remain unresolved.
4. Identity confidence is a hard eligibility gate. Among candidates that pass identity, prefer measured media evidence, then transport reliability. A requested album is a release-level tie-breaker only after media quality, transport, and recording-match score; an album mismatch never rejects an otherwise valid recording, because the same recording may appear on a compilation or reissue.
5. Provider-declared codec, bit depth, sample rate, quality tier, and bitrate remain claims until independently observed from the media payload or a trusted documented playback contract.
6. Keep the source's original track identifier and source provenance attached to every candidate. Never silently combine metadata from one recording with audio from another.

## Important current implementation gap

The current `SourceAdapter` combines catalog search and stream resolution. The separate metadata-enrichment interface and optional candidate-enrichment stage now exist. Release-aware evidence now distinguishes an exact release-title match from a release not listed by MusicBrainz or unavailable release data; a release-title mismatch is informational and does not override a valid recording identity. The bounded process-local cache now coalesces concurrent identical lookups. A Redis-backed distributed MusicBrainz limiter is implemented as an optional gate. Set MUSICBRAINZ_REDIS_URL to an authenticated rediss:// endpoint to coordinate all workers with an atomic Redis-time reservation. When configured, Redis failures fail closed before sending a MusicBrainz request. Without the variable, the adapter retains its process-local gate; do not scale live enrichment across multiple workers until a shared Redis endpoint is configured and tested.

The engine enforces identity confidence as a hard eligibility gate (default match score 0.78, with contradictory valid ISRCs and metadata conflicts rejected). Among candidates that pass that gate, measured media evidence ranks first; HTTP Range support breaks ties; identity score follows. When recording scores tie, an exact requested-album match is a non-blocking release-level tie-breaker before duration availability and stable source identifiers. Album mismatch never reduces identity score or eligibility. A verified stream that ignores Range remains eligible, but is marked as lacking confirmed byte-range seeking. This prevents an unverified or weakly matched candidate from winning solely on a declared quality label while allowing a verified payload to win among identity-qualified candidates.

## Safety and operational requirements

- Do not bypass DRM, account authentication, app attestation, anti-bot challenges, borrow/checkout controls, geographic controls, or subscription restrictions.
- Do not dynamically import or execute third-party connector code from configuration, a repository URL, or a resolver response.
- Do not forward API credentials to media/CDN hosts.
- Enforce HTTPS, host allowlists, public-address checks, redirect validation, response-size caps, per-source timeouts, request budgets, and rate limits.
- Before arbitrary media hosts are used in production, address DNS rebinding by binding validation to the actual connection destination rather than resolving once and then allowing a separate client-side DNS lookup.
- Media probes remain bounded. No full-track downloads for discovery qualification.
- Smoke-test success means only that the tested API path worked at that time. It does not establish rights, full-file integrity, sustained playback, seeking, or ReChord compatibility.
- No experimental source is added to the production gateway until it passes automated tests, live diagnostics, identity checks, and a real ReChord playback/seek test.

## Work sequence

1. [x] Add the metadata-enrichment protocol and a MusicBrainz adapter with strict one-request-per-second scheduling and a descriptive User-Agent.
2. [x] Add an optional Redis-backed distributed limiter with fail-closed behavior when configured.
3. [x] Add optional candidate enrichment and contradiction detection (ISRC, title, artist, duration, and common version markers).
4. [x] Harden the media transport probe against DNS rebinding and verify redirects against the actual connection target.
5. [x] Add release-aware metadata evidence and single-flight metadata caching.
6. [x] Enforce identity as the eligibility gate, then rank identity-qualified candidates by measured media evidence.
7. [x] Add sanitized per-source diagnostics for search, resolution, media probing, and candidate rejection; keep Audius and Internet Archive outside the production registry until qualified.
8. Reassess Jamendo eligibility and API terms before creating an adapter.
9. [x] Qualify Internet Archive's bounded public-item transport and non-zero Range behavior; keep it last-resort and unregistered.
10. [x] Improve provider search relevance and enforce title, artist, duration, ISRC, and explicit recording-version identity checks.
11. [x] Complete real ReChord playback and seeking qualification for the tested Serein alternate stream before considering any production fallback-order change.

### Diagnostics milestone

The engine now emits per-adapter diagnostics for each attempted discovery tier. Search errors, empty searches, stream-resolution failures, media-probe failures, ineligible candidates, and successful matches are separately observable. The diagnostic payload is sanitized and does not include raw exception messages or stream URLs. This is a debugging/qualification aid only; it does not alter fallback policy or production routing.

### Experimental provider smoke-report parity

Audius and Internet Archive manual smoke tests now share `scripts/smoke_report.py` and emit the same versioned JSON structure: search/candidate/resolution/probe counts, stage-specific failure types, bounded media evidence, and a clear qualification scope. Reports omit raw exception messages and resolved stream URLs. These workflows remain manual and experimental; a reachable bounded probe is not proof of identity, full-file integrity, rights clearance, sustained playback, or seek compatibility.

### Internet Archive bounded smoke qualification

The earlier broad query run #50457938736 demonstrated that some public items can resolve and pass bounded prefix and non-zero Range probes. Follow-up identity-aware manual qualification on 2026-12-20 was much less conclusive: run #50585000677 found three candidates, but all three were rejected as recordings that did not match the requested track; no streams were resolved or probed. This is consistent with uneven archive coverage and broad catalog metadata. Treat Internet Archive as an opportunistic older-album backup, not a provider whose recall or qualification rate is a current optimization target. Preserve its conservative license/original-file safeguards and only consider an item after independent identity and media checks.

### Live Serein bounded media probe

The scheduled Serein-only live probe now exercises gateway search, namespaced stream resolution, a bounded media-prefix inspection (up to 64 KiB), and a non-zero Range request (up to 16 KiB at a 1 MiB offset). Run #50458935878 passed on 2026-12-19. The report does not expose the resolved media URL and explicitly excludes Muzo. This qualifies the tested Serein endpoint and bounded transport path only; it does not prove sustained playback, ReChord decoding, audible correctness, or timeline seeking in the actual app.

The adapter now orders returned search rows by title and artist similarity before spending the limited resolution/probe budget. This is a recall-preserving ordering aid, not an identity decision; the engine's existing identity threshold and metadata contradiction checks remain mandatory.

### Internet Archive rights-metadata gate hardening

The Internet Archive adapter now accepts only exact canonical HTTPS Creative Commons license URLs on `creativecommons.org`: CC0 1.0, Public Domain Mark 1.0, and CC BY 3.0/4.0. It no longer treats free-form text such as “public domain” as sufficient evidence, and rejects lookalike hosts, HTTP URLs, query/fragment variants, and non-allowlisted licenses such as BY-NC and BY-SA. Only original audio files remain eligible; this is a conservative metadata filter, not a legal determination or guarantee that an uploader's rights assertion is accurate. Regression tests cover misleading free-form rights text, noncommercial/share-alike licenses, and hostile/lookalike URLs. Catalog validation run #50460049733 passed on 2026-12-19.

### Explicit recording-version identity gate

The core matcher now extracts conservative, explicit version markers (including live, remix, remaster, acoustic, instrumental, demo, radio edit, extended, sped-up/slowed, mono/stereo, and clean/explicit variants) from both the requested title and candidate title. If the marker sets differ, the candidate is rejected with the sanitized `version_mismatch` identity reason before fuzzy scoring or exact-ISRC acceptance. This prevents a close-title live/remix/remaster candidate from winning solely because its artist/title similarity or media quality is high. Matching version markers continue through the existing title/artist/duration checks. Regression coverage includes studio-versus-live rejection, matching live-version acceptance, and a version mismatch not being overridden by an exact ISRC. Catalog validation run #50459672350 passed on 2026-12-19.

### Real ReChord playback and seeking qualification

On 2026-12-19, the user confirmed a real-device ReChord test of Daft Punk — "Get Lucky" using the Serein alternate route on ReChord 1.30.0 / Android 16. Playback continued for more than one minute, and forward seek, backward seek, and subsequent/previous-track transitions responded successfully. The supplied log confirms that the first progressive-source attempt failed container sniffing, after which ReChord reopened the same source as DASH (application/dash+xml); Android's FLAC decoder then initialized successfully and first audio arrived 375 ms after track selection. ReChord reported FLAC, 44.1 kHz, 16-bit, stereo, approximately 944 kbps.

This is a successful real-app compatibility test for this specific Serein alternate stream and device/app combination. The initial container-detection warning is recoverable in this test, but should remain visible in diagnostics; do not suppress it or assume every Serein item follows the same path. This single-track test does not establish every catalog item's identity, complete-file integrity, universal device compatibility, or blanket lossless provenance. Keep the existing production provider order unchanged pending broader identity and source qualification.

### Non-zero byte-range qualification

The shared manual reports now make a second bounded request at a non-zero offset (1 MiB, at most 16 KiB). A valid 206 response must begin at the requested offset and its Content-Range must agree with the received body. A server returning 200 is marked as ignoring Range; 416 is recorded as unsatisfiable (which can simply mean the resource is shorter than the chosen offset). This is transport-level seek evidence only and does not prove ReChord player compatibility or accurate timeline seeking.

### Recording identity diagnostics for covers and alternate takes

MusicBrainz enrichment preserves ordered artist-credit join phrases (for example, featured-artist and collaboration credits) rather than flattening contributors with generic separators. This avoids needlessly degrading artist matching for credited collaborations. It also records the strongest title/artist evidence when no recording can be corroborated and classifies common rejection causes separately: artist-credit mismatch (which can indicate a cover/remake), explicit version mismatch, duration mismatch, or title mismatch. The label is intentionally diagnostic rather than a definitive cover detector; title and artist metadata alone cannot prove that two performances are the same recording. Corroborated records also retain MusicBrainz recording disambiguation text for review. Regression tests ensure a same-title recording by a different artist and a materially different-duration alternate take are not merged. Album/release mismatch remains informational so a correct recording on a compilation or reissue is not rejected solely because its album differs.

### Ambiguous metadata identity gate

MusicBrainz enrichment can return multiple equally strong recording IDs when provider metadata omits edition/version distinctions. Such a result is now explicitly ineligible for selection, even when its media probe and fuzzy title/artist score otherwise pass. Per-source diagnostics record `metadata_ambiguous` separately from a metadata contradiction. A unique corroborated recording remains eligible; metadata lookup failures remain non-fatal. This closes the gap between the roadmap rule that ambiguous candidates remain unresolved and the ranking implementation.

### Gateway DNS-rebinding protection

The public gateway's upstream JSON client now resolves DNS inside the HTTPS connection path, validates every returned address as globally routable, and connects directly to the exact validated socket address. TLS certificate verification and SNI continue to use the original hostname. The gateway disables environment proxies and refuses redirects, so a second client-side DNS lookup or redirect cannot silently change the destination. Response bodies remain capped at 512 KiB and requests retain an eight-second socket timeout. Regression tests cover private-address rejection and prove that the checked IP is the address passed to connect while the original hostname is retained for TLS. This is a code-level security improvement; deployment and live endpoint verification are still required.

## Current production boundary

Serein remains primary. Muzo remains the existing last curated fallback. No change to production provider order, gateway routing, or secrets is authorized by this roadmap.


### Release-aware candidate tie-breaking

The core matcher now records an album similarity score when both the request and provider candidate supply an album. This value is not added to the recording identity score and is never an eligibility condition. Ranking consults it only after measured media quality, transport evidence, and recording-match score are tied, allowing the requested album edition to win without excluding the same recording from a compilation or reissue. Regression tests cover both exact-album preference and continued compilation eligibility.


### Identity-aware experimental source qualification

The shared Audius and Internet Archive smoke-report runner now separates recording identity from transport reachability. A manual run can supply an expected title and artist (plus optional duration and ISRC); only then does the report apply the core identity matcher and explicit version/ISRC contradiction gates. Reports distinguish `identity_and_transport_qualified` from `transport_only_identity_unverified`. Omitting expected title/artist never upgrades a reachable stream into a recording match. Both states remain bounded diagnostics only: neither proves full-file integrity, rights, sustained playback, or ReChord playback/seeking. Manual workflow inputs expose these expected metadata fields, and regression tests cover unverified identity, a qualified match, and a live/studio version mismatch. Audius and Internet Archive remain experimental and unregistered.


### Experimental-provider priority reset (2026-12-20)

The latest manual qualification runs were:

- Audius run #50584951776: five candidates resolved and passed bounded transport probes, but all five failed the expected recording-identity check. This is transport-only evidence, not an exact-recording match.
- Internet Archive run #50585000677: three candidates were returned and all three failed the expected recording-identity check. No media streams were resolved or probed.

Operational decision: do not optimize Internet Archive catalog recall or expand its smoke-test matrix at this stage. Keep it as a low-priority optional backup for older album material, behind the existing provider path, and never let it bypass identity, rights-metadata, or media-probe gates. Audius also remains isolated until exact-recording matches are demonstrated. Engineering priority stays on the Serein-first production path, Muzo fallback reliability, provider health reporting, and automated failure recovery. The production gateway order remains unchanged: Serein primary, Muzo fallback.


### Discovery-first runtime milestone (2026-12-20)

The project priority has now been explicitly reset to finish the independent search/discovery/stream engine before integrating the known-provider fallback system.

Implemented in PR #9 (merged as `4d5ff5738b3740e220bb76fcafd653ba319cc53b`):

- `SourceRegistry.find_best_audio()` now attaches a privacy-safe, versioned discovery-run report to every result.
- Per-source diagnostics distinguish search, identity, stream resolution, media evidence, and byte-range outcomes.
- `scripts/run_discovery_search.py` runs Audius as the experimental discovery tier and Internet Archive only as last resort, with at most five candidates per source and bounded prefix/non-zero Range probes.
- A scheduled/manual canary workflow records stage-level results as an artifact.
- Reports deliberately mark source-repository discovery, policy review, static adapter review, connector qualification, and real ReChord compatibility as `not_tested` until those separate gates actually run.

First live canary: Actions run [#50627808450](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50627808450). Both catalog searches completed, four candidates were evaluated, three streams resolved, three bounded media probes completed, and all three non-zero Range probes succeeded. None passed the requested Yellow/Coldplay recording-identity gate. This is a successful technical pipeline run with no qualified recording match; it is not a production source qualification.

Next gates:
1. Improve catalog search recall while retaining the strict identity gate.
2. Demonstrate at least one exact recording match from the discovery tier.
3. Repeat bounded media and Range verification on that exact match.
4. Complete real ReChord playback and seeking qualification before production promotion.
5. Only after the discovery-first path is reliable, integrate Serein/Muzo as the separate known-provider fallback layer. Do not change their existing production order during this milestone.

PR #10 adds more accurate empty/outage/partial status semantics, separates unresolved streams from failed media probes, and adds a bounded second Audius query variant.

 
### Discovery search and playback gates (2026-12-22)

- [x] Isolated discovery routes installed separately from the existing production fallback gateway.
- [x] Metadata-rich authorized Commons fixture produced a server-qualified stream; live header evidence showed stereo 24-bit/96 kHz FLAC and non-zero byte-range support.
- [x] Query-only failure localized by sanitized smoke diagnostics: Commons no candidates, Audius no eligible match, Archive timeout (HTTP 503 / partial pipeline).
- [x] Add native Commons file-title browse aliases, including narrowly bounded classical catalog/movement-number formatting; structured identity, native ID revalidation, license and media gates stay unchanged. Prefer exact artist matches over unrelated title collisions in query-only ranking.
- [x] Require the positive smoke to find the exact native fixture page in both search and stream resolution, not merely any playable result.
- [x] Confirm the changed query-only route in the deployed service via the exact-fixture positive smoke. [Run #50876215204, attempt 2](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50876215204/attempts/2) passed both structured and query-only searches of the exact fixture (one result each, verified stereo 24-bit/96 kHz FLAC headers and non-zero byte-range support). The initial attempt returned no query-only match; the follow-up passed. CI run #50876105606 passed all 378 tests.
- [ ] Validate artist intent and canonical recording lookup for broader catalog browsing; an artist match cannot be returned if no authorized source supplies it. Do not treat metadata-only leads or remixes as the original recording.
- [ ] Complete real ReChord discovery playback, seek and track-transition tests.
- [x] Implement the existing known-provider tier in an opt-in Unified preview; server-side fallback search and bounded stream resolution now qualified in run #50906460831. Root production promotion still requires real-device qualification.

The browse alias is a search label rather than proof of recording identity, and
quality-first ordering still applies to structured recording requests. A live
server smoke does not prove device playback or the availability of mainstream
recordings from authorized sources.


### Metadata intent and opt-in fallback integration (2026-12-22)

- [x] Exact-title refinement landed in PR #54; post-merge catalog validation #50903224173 and gateway smoke #50903224124 succeeded. These checks do not prove mainstream recording availability.
- [x] Implement bounded, cached iTunes and MusicBrainz preflight with safe field queries and a conservative cross-catalog agreement check; keep metadata separate from audio.
- [x] Implement exact artist and album browse identity filters, bounded Audius metadata leads, and preserve ambiguous queries without guessing a recording.
- [x] Share the resolved query between isolated discovery and the opt-in unified known-provider fallback. Preserve configured Serein primary → alternate → Muzo ordering; continue to later providers on exact-identity stream-resolution failure. Do not change the existing root gateway.
- [x] Local regression suite: 398 tests passed (local FastAPI version differs from production pin; CI verification required).
- [x] PR CI and deployed version 0.4.0 discovery / 0.2.0 unified smoke verification (PR #55).
- [ ] Validate actual artist, album and original recording availability; a metadata hit is not a playable result.
- [ ] Complete real ReChord discovery and unified playback, timeline seek, and next/previous qualification.
- [ ] Production promotion only after device qualification and explicit release decision.

The fallback implementation remains opt-in through `/unified/manifest.json`.
An unknown or ambiguous metadata result leaves browse matching unchanged.
Explicit recording fields remain authoritative; catalog lead queries cannot
bypass identity, access, media or transport gates.


### PR #55 live results and follow-up (2026-12-22)

PR #55 merged as `938cd39fa6eb480dcf8741555aa696585a1a8ded`.
- [x] Post-merge catalog validation [#50905451390](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50905451390): 398 tests passed.
- [x] Deployed gateway smoke [#50905451341](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50905451341): passed.
- [x] Unified live smoke [#50905451302](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50905451302): verified preview manifest, catalog revision 2, discovery FLAC at 24-bit/96 kHz with Range support, and ten exact Yellow/Coldplay title/artist results from known-provider fallback. This proves search fallback, not resolution or ReChord playback of those ten rows.
- [ ] Discovery relevance [#50905451200](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50905451200): iTunes available, MusicBrainz throttled/cooldown; 20 metadata results for Paramore all matched expected artist, but one playable lossy result did not. Like Jennie had one expected metadata identity and no expected playable result. Still Into You, Yellow and Brand New Eyes returned partial pipeline 503. The workflow succeeded as a diagnostic, not a relevance pass.
- [x] Follow-up implementation: disambiguate repeated exact artist matches from self-titled album/name collisions, prioritize a single exact title against a same-name album, restrict ambiguous browse candidates to exact catalog title/artist pairs, and allow the bounded metadata request enough time for the existing upstream rate gate. Ambiguous catalog rows remain choices, not proof of original recording identity.
- [x] Verify the 0.4.1 Discovery / 0.2.1 Unified deployments and live known-provider stream resolution (PR #56, runs below).
- [ ] Real ReChord playback/seek and device transitions remain mandatory before replacing root routing.

No new provider credentials, provider order changes, or production route
replacement. Lack of qualifying results must not trigger relaxed audio
identity or access restrictions.


### Server-side fallback integration milestone — PR #56 (2026-12-22)

Merged as `841f79b189fe5af987b20885eab3fe40a8830815`. All five post-merge workflows succeeded:
- [Catalog validation #50906460714](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50906460714): 401 tests passed.
- [Gateway smoke #50906460720](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50906460720): passed.
- [Discovery-first qualification #50906460708](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50906460708): workflow passed.
- [Unified smoke #50906460831](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50906460831): deployed preview 0.2.1, catalog revision 2, authorized discovery FLAC 24-bit/96 kHz with non-zero Range support. Yellow Coldplay returned 10 title/artist-matched known-provider rows; one selected known-provider stream resolved HTTP 200, with independently verified media header and LOSSLESS reported. This is bounded evidence, not a guarantee of exact mastering, complete-file integrity, seek, or ReChord playback.
- [Discovery expansion #50906460924](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50906460924): verified deployed discovery 0.4.1 and metadata availability. iTunes available, MusicBrainz throttled then cooldown. All five isolated discovery queries returned 503 partial pipeline with two source search failures and no qualified candidates. Incorrect lossy playable rows did not recur for Paramore and Like Jennie in this run, but correct audio recall is not demonstrated. Diagnostic success is not a catalog relevance pass.

**Status:** server-side discovery-first known-provider integration is implemented and live-qualified for the tested fallback selection and bounded header. The existing root remains untouched. The next required gate is actual ReChord device use with the opt-in manifest at https://myaudiosources-rechord.onrender.com/unified/manifest.json, including playback, forward/back timeline seek, next/previous transitions, and correctness of artist/title/version. Broad independent discovery availability and metadata ambiguity remain open; do not mark public release complete.


### Production readiness gate (2026-12-22)

- [x] Separate live Unified server qualification from diagnostic success. Strict mode rejects empty/unavailable fallback, unresolved media, and provider-reported-only evidence; wrong identity/contract is a failure in normal monitoring too.
- [x] Add regression tests for qualification, no fallback, upstream failure, wrong identity, invalid IDs, wrong tier, unsafe URL, and unverified/lossy media.
- [x] PR #57 merged as `c5a75b9fb24c9a0f48572f821b8a49c90a6233f1`. Post-merge [catalog validation #50910785239](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50910785239): 408 tests passed. [Unified live smoke #50910785114](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50910785114): `server_qualified`, catalog revision 2, discovery 24-bit/96 kHz FLAC with Range support, 10/10 exact Yellow/Coldplay search results and HTTP 200 known fallback with verified lossless header. Device qualification remains `not_tested`.
- [ ] Real ReChord tests on Unified 0.2.1 (discovery and known fallback); verify original-version search, sustained playback, forward/back seek, next/previous.
- [ ] Separate root production change and rollback test after qualification. No production route or provider order changed in this readiness-gate patch.


### Unified interactive search latency (2026-12-22)

The user confirmed actual ReChord playback, forward/backward seeking, next/previous track transitions, artist browse and original-version matching on the Unified preview. Search remains unreliable on the first attempt: a repeated query returns results. This is consistent with timeout or cache warming, not proof of either cause. Production activation remains blocked by first-attempt search reliability.

- [x] Bound interactive search including admission wait, run independent discovery and the ordered known-provider chain concurrently after a short discovery head start, preserve discovery priority within a bounded grace window, and keep the Serein instances sequential. Coalesce identical in-flight requests for the same client and quality, with no completed result/failure cache. Metadata retains its existing TTL cache and a shorter interactive preflight budget.
- [x] Preserve completed adapter results at a discovery deadline instead of discarding them with a slow source. Standalone discovery has unchanged budgets.
- [x] PR #58 merged as `8ccabb0bd92ccdaf26489e07bb63bb0d96064dea`; [catalog CI #50915655736](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50915655736), gateway smoke, discovery qualification and expansion workflows succeeded. [Unified live smoke #50915655929](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50915655929) confirmed server qualification: discovery 8.139 s, first Yellow/Coldplay fallback 4.991 s, repeat 2.666 s (10 exact rows both attempts). Shared deployment cache state unknown; first request not guaranteed cold.
- [x] Add interactive early completion after a fully qualified discovery adapter finishes, with a short competing-source window; requested quality and Range must pass before shortening the wait. Standalone discovery remains unchanged.
- [x] PR #59 merged as `850ac093a7195f575dd8a93f423c253252242410`; post-merge [catalog validation #50916346432](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50916346432) passed 415 tests; gateway, discovery expansion and independent qualification succeeded. [Unified live smoke #50916346353](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50916346353) returned `server_qualified`: discovery 7.295 s with 24-bit/96 kHz FLAC and Range support, first Yellow/Coldplay 3.165 s, repeat 1.834 s; both searches 10/10 exact title/artist, known stream HTTP 200 independently header-verified LOSSLESS. Single-run timings, shared server cache state unknown; independent discovery is still slower than target.
- [ ] Real ReChord first-attempt search retest; production routing and rollback qualification after successful device tests.

The nine-second server ceiling is not a guarantee that ReChord will wait that long; responsive searches should finish earlier. No root route, provider credentials, access limits, or stream validation changed.


### Current master checkpoint — 2026-12-22 (supersedes older pending status)

Use this checkpoint together with the historical evidence above. Completed code, server checks, user-reported device results, and outstanding release gates are distinct.

**Device and design decisions**
- [x] User reports Unified preview first-attempt search now works after PR #59; previously reported sustained playback, forward/back seek, next/previous, artist browse and original-version matching. These are user reports, not a fresh instrumented test of every provider or later commit.
- [x] User tested direct ReChord add-on search and observed a single bulk response, unlike native YouTube Music progressive search. Defer progressive delivery; optimize one bounded response.
- [ ] Retest latest build with Disney (franchise vs same-name song), Speechless (including Naomi Scott), Taylor Swift (including You Belong With Me), You Belong With Me individually, TWICE, My Chemical Romance; record source, result counts, relevance, versions, first-attempt latency and playback.
- [ ] Target 30–50 unique relevant broad-browse results when available, 10–20 ambiguous-title choices, concise exact-recording results without breaking existing fallback contract. No unrelated padding or promise of unavailable recordings.

**Merged search improvements**
- [x] PR #60 adaptive output caps: artist/album 30, ambiguous 20, other 10.
- [x] PR #61 provider ID deduplication; #62 stable browse relevance ordering.
- [x] PR #63 metadata classifier evidence up to 40 and conflict records up to 20 per source; #64 regression coverage for late artist evidence and ambiguous Speechless.
- [x] PR #65 explicit featured-artist credit matching; comma/ampersand collaboration coverage remains incomplete.
- [x] PR #66 one optional metadata-led provider lookup for sparse classified artist/album results, 750 ms timeout, existing identity checks; #68 skips optional lookup near deadline. PR #66 live smoke initially failed, retry passed; cause unproven.
- [x] PR #69 stable cross-ID deduplication on matching reported ISRC, title, artist, album, duration and quality attributes within selected provider; missing quality evidence is not proof of identical mastering.
- [x] PR #70 bounded upstream candidate inspection up to 60 for classified artist/album browse; default root and exact fallback cap 30; optional root candidate_limit parameter clamped 1–60. No additional upstream request for depth alone. Merged f8df4023783c0f57aa31ee7563689e95d07a343c; CI #50950685589; post-merge gateway #50950866404, Unified #50950866454, Serein #50950866405 and catalog #50950866504 all succeeded. Detailed readiness logs not yet inspected; broad catalog recall not proven.

**Active branch and next engineering steps**
- [ ] Branch feat/missing-browse-lead-selection, commit 43def4bba90ef843c0b5554c3677d0eed035345d: retain up to 20 metadata leads instead of two. Committed only, not merged or validated.
- [ ] Select a normalized missing recording lead rather than the first already-returned lead; skip duplicate queries; test existing leads, no missing lead, timeout, exact fallback unchanged.
- [ ] Revisit sparse expansion threshold (currently fewer than 10 eligible rows; exactly ten does not expand). Keep one optional lookup, 750 ms timeout, nine-second overall deadline and verified provider limits. Validate actual coverage before increasing request budget.
- [ ] Qualify free, permitted metadata/popularity sources: Last.fm free top-track/listener/scrobble access if allowed, Apple Music charts/top songs if accessible, official YouTube video/search metadata, views and likes only where terms permit intended use. No mandatory paid subscriptions, scraping prohibited endpoints, undocumented API bypass, or invented search/listen counts. YouTube Music internal listening data and Apple Music likes/search counts are not assumed accessible.
- [ ] Use practical relevance and catalog coverage rather than precise popularity measurement. Official music video presence is optional evidence, never a requirement; include album tracks, singles, collaborations. Do not label catalog ordering as popularity. Qualify terms, quota, attribution, retention and cross-source combination before integrating each signal; skip disallowed or paid-only sources.
- [ ] Build optional source-attributed popularity adapters, preferably off critical search path; missing data must not block or penalize results. Test ranking, missing-track retrieval, franchise/category intent and collaboration matching. Flexible artist/category browse, strict selected recording identity, playback substitution and audio quality verification.
- [ ] Expand authorized independent discovery catalog and persistence; metadata-only leads never count as playable. Preserve discovery-first selection, sequential configured fallback order, bounded media and Range verification. Han Hi-Res remains unqualified; no personalized URLs in logs/docs.

**Cross-project outstanding work**
- [ ] Storage: 150 GiB local partition and v0.3 agent heartbeat/startup/tray implemented; verify reboot recovery, manual recovery executable, long-term reliability and backup/restore. Drive OAuth testing-mode renewal remains recurring; do not expose credentials.
- [ ] Catalog: revision 2 verified fixture foundation; expand authorized recordings, persistent deploy-safe storage, stale refresh, backups and recovery.
- [ ] Automation: GitHub checks and daily watchdog/failure escalation implemented; audit open issues #5 (schedule gaps), #18 (endpoint validation), #6 (end-to-end acceptance), latest escalations, recovery/rollback and diagnostic retention. Current issue status requires fresh verification.
- [ ] Release: inspect latest detailed server qualification, run strict live gate and device regression, record tested app version/commit/results, obtain explicit production routing decision, preserve legacy IDs and rollback path, postactivation verification. Root production remains unchanged.
- [ ] Parked until initial release: full audio cache, local audio cache server, Drive audio cache fallback, advanced sync and additional streaming apps.

Maintenance rule: update this roadmap after each meaningful merged implementation, validation, device report, blocker or approved design change; include evidence links/commit IDs and distinguish pending work from completed work. Review outstanding gates before advancing; never infer release readiness from workflow success alone.

### PR #71 checkpoint (2026-12-22)
- [x] Merged missing-lead selection as `249885b67348e9ee052f507911e37e5c4629e503`: retain up to 20 metadata leads, skip normalized title/artist already present and original query, expand classified sparse browse below 20 eligible rows rather than 10. One optional lookup, 750 ms timeout, deadline gate and exact fallback unchanged.
- [x] Initial CI #50954870376 ran 432 tests with one failure: old integration expected a redundant third request. Corrected expectation and preserved provider ordering and identity assertions; CI [#50955475085](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50955475085) succeeded before merge.
- [ ] Post-merge live checks and real catalog coverage validation pending. Matching normalized title/artist leads does not establish release identity or popularity. External free popularity source qualification remains next; no external integration or production routing change.

### PR #72 checkpoint (2026-12-22)
- [x] PR #71 post-merge workflow statuses succeeded: catalog #50956721343, expansion #50956721464, gateway #50956721615, Unified #50956721392. Detailed readiness verdict and device catalog coverage not yet verified.
- [x] PR #72 merged as `03586098b3623a9b88092d2e5fa45012bb0304ed`: classified artist/album browse uses normalized existing catalog leads as a secondary relevance tie-break. Provider order within ties and strict recording behavior preserved; no new API requests or telemetry. Not a popularity metric.
- [x] Initial CI #50957258733 ran 434 tests with one failure due to old sparse expansion order expectation; corrected test retains filtering and dedup assertions. Revalidation [#50958407995](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50958407995) succeeded before merge.
- [ ] PR #72 post-merge validation, broader metadata coverage, franchise/category recognition, permitted external popularity signals and device acceptance remain pending. Production routing unchanged.

### PR #73 checkpoint (2026-12-22)
- [x] PR #72 post-merge catalog #50958647132 and Unified #50958647060 workflow statuses succeeded; detailed readiness verdict not inspected.
- [x] PR #73 merged as `d1aed917158d7ce7e3138a55daa57f45e6998d0c`: interleave matching records from agreeing artist/album catalog intents, up to 20 per catalog and 20 retained search leads. Preserve source IDs, exact recording and conflict handling, existing request budget. Tests cover combined artist/album and exact recording. CI [#50959095681](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50959095681) succeeded.
- [ ] Post-merge validation and real catalog coverage remain pending. Franchise/category recognition next; avoid treating brand or franchise association as recording identity. External popularity integration and production activation remain pending.

### PR #74 checkpoint and maintenance handoff (2026-12-22)
- [x] PR #73 post-merge catalog #50959897197, discovery expansion #50959897259 and gateway #50959897190 succeeded; no Unified live smoke recorded for that change.
- [x] Repository connection checked: GitHub reports read, push and administrative permissions enabled. No permission change is needed.
- [x] PR [#74](https://github.com/Akashiyamoka0705/MyAudioSources/pull/74) is draft, not merged. Head `ec8d7a872f1938d9edfd260b114150bf833e9a6d`. [Catalog validation #50962555845](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50962555845) ran 439 tests, with one failure: soundtrack browse accepts a catalog pair with a different release, while the existing integration test requires both pair and release. Exact-title collision regression passed. This is an unresolved behavioral contract, not a GitHub authentication failure.
- [ ] A proposed edit to the shared gateway module was rejected by the editing tool's safety check. Do not retry through another interface, weaken safeguards, or merge this incomplete PR. Resolve future soundtrack/franchise work as a separate metadata-only browse design: broad catalog association, distinct track/release identifiers and source evidence; no new playback routing, provider access or stream qualification changes. Keep selected-recording identity strict and require independently authorized playback. Use permitted metadata interfaces and synthetic fixtures; no personal tokens or URLs in source, tests or logs.
- [ ] Reconcile the soundtrack metadata contract and document the expected behavior before implementation. Keep the existing failing regression visible until the behavior is genuinely corrected; do not merely remove or weaken it. Real-device regression and production activation remain pending.

**Routine maintenance workflow (Instant-friendly, all models)**
1. Read this latest checkpoint and inspect the current PR/head and CI state first. Distinguish a repository authorization error, a test failure, an editing-tool refusal and a provider failure; each has a different remedy.
2. Scope routine changes to a single feature or module with independent tests. Prefer isolated metadata-only functionality, configuration documentation, test fixtures and operational diagnostics over coupling unrelated behavior into the main gateway.
3. Get the latest file revision before an edit, work on a feature branch, run relevant and full regression checks, and review the diff. No secrets or permission broadening; stop on a rejected operation rather than routing around it.
4. Keep failing or incomplete changes in draft. Record commit IDs, actual CI results, blockers and the next concrete task here; do not mark a task complete solely because a file was committed.
5. Escalate genuinely complex reasoning or multi-module regressions to a higher model when available; routine maintenance can continue on Instant when its available tools permit the action. Model choice does not change GitHub permissions or override safety restrictions.
6. Leave production routing and existing working playback unchanged until the documented device, server and rollback gates are satisfied.

### PR #74 conservative correction (2026-12-22)
- [x] Draft branch commit `1f50d96b079540de24d4208c44e0bcbcd030061e`: require both explicit soundtrack release evidence and the catalog-supported normalized title/artist pair for candidate acceptance. Preserve the existing regression tests, exact-title collision handling, provider configuration and gateway routing.
- [x] [Catalog validation #50967919718](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50967919718) succeeded; logs confirm all 439 tests passed, including both soundtrack regressions.
- [ ] Keep PR #74 in draft pending review of integration boundaries; broader metadata-only browse and device acceptance are not implemented or validated.
- [x] Ordinary repository code edits remain possible. The prior rejected gateway edit was not retried. The exact reason for that restriction remains unknown; model choice or encrypted/obfuscated source is not a remedy. Keep the repository readable and credentials protected.

### PR #74 metadata naming checkpoint (2026-12-22)
- [x] Instant read/write verified on the draft branch: `da11f3b806827ef14e3dda0c8861d327702e8595` recognizes subject-prefix releases with an explicit soundtrack token, including standard motion-picture qualifiers; `5ae7e2ea1636138cd32a043929239193040cb0a7` adds a metadata-only regression excluding unrelated releases.
- [x] Catalog validation [#50968776996](https://github.com/Akashiyamoka0705/MyAudioSources/actions/runs/50968776996) completed successfully (test count not independently inspected).
- [ ] The downstream candidate matcher still requires the contiguous release phrase and catalog pair. The metadata improvement alone does not establish end-to-end recall. Keep draft; bare franchise queries and broader catalog coverage remain unresolved. Do not retry the previously rejected gateway edit or change playback safeguards. No production routing or permission changes.

### Superseding maintenance decision (2026-12-22)
- [x] PR #74 closed without merge; retain its historical branch. The independent category metadata design branch `feat/catalog-category-metadata` is parked, not deployed.
- [x] Owner approved Instant-first maintenance: small readable modules, focused commits, independent tests, clear diagnostics, documented rollback, no unnecessary paid dependencies. Ask before changing reasoning effort. Preserve security and authorization; do not circumvent tool restrictions. Free-plan connector and automation availability is not guaranteed.
- [ ] Next: inspect catalog persistence and document current restart/deployment behavior; test recovery using synthetic metadata and temporary storage before changing production storage.
- [ ] Audit local agent startup and storage availability, then watchdog diagnostics and recovery. Full audio caching and category expansion remain deferred. Keep production routing unchanged.


### Catalog recovery checkpoint — 2026-12-22

- PR #75 merged at `4b6acbde566c7c2b2d0be9b8645d5af552ba3713`; catalog CI 51068811678 passed. Synthetic populated snapshot restored into independent temporary SQLite indexes.
- PR #76 merged at `03e9cc9934636e27e7c07766e218eea863727830`; catalog CI 51069218120 passed. Empty-snapshot tests cover rollback rejection and active index retention after simulated remote read failure.
- Remaining: populated outage recovery, periodic refresh loop, live restart durability, local replica and watchdog integration. No production routing changes or live recovery claims.

- PR #77 merged at `3f88e505309099e1019de0dd6bc58d12c82b661c`; catalog CI 51072409336 passed. Populated catalog remains searchable through simulated periodic refresh outage and advances to revision two after recovery. Mocked delays and remote reads; live restart durability, local replica and watchdog integration remain open.


### Watchdog Instant-only development checkpoint — 2026-12-22

- [x] Existing daily 22:00 Manila automation updated with Instant-only/no automatic higher-model escalation policy. Scheduler model pin itself remains unverified; no model-setting control was exposed.
- [x] PR #79: strict bounded report schema, immutable Drive archive/readback, explicit open-issue handoff validation, GitHub receipt workflow, and local synthetic regression tests. No active report deletion or provider routing change.
- [ ] Validate final PR head in CI, merge the reviewed implementation, verify live Drive authorization and publish a complete sanitized audit/receipt.
- [x] Schema v2 adds workflow cadence ledger, discovery stage telemetry, escalation inventory and reason/action codes; 16 targeted local watchdog tests pass.\n- [ ] Integrate routine report persistence and previous-checkpoint retrieval, and cover remaining sanitized audit narrative details.
- [ ] Verify Instant-only scheduled execution and safe autonomous repair coverage; no higher model without owner approval. Production readiness remains unverified.
- [ ] Review unresolved priority escalations and scheduled discovery endpoint failure independently; diagnostic-only PR #78 CI passed but root cause is not established.

- [x] PR #79 merged at `c2a4ea0d24a5ccf26ae7b9796b34527beeeb10d7` after both CI runs 51098040291 and 51098021171 passed; 17 targeted synthetic tests passed locally.
- [x] First verified partial incident checkpoint persisted at `watchdog/reports/active/20261222T153807Z-c2a4ea0d24a5.json` and exact bytes read back. Archive workflow 51098251000 completed successfully; partial report deliberately remains active. No live Drive upload was attempted.
- [x] Existing watchdog prompt now includes v2 persistence/readback instructions; schedule remains 22:00 Manila. Actual model pin and scheduled execution still require verification.
- [ ] Next: controlled live Drive archive/readback, complete audit baseline and Instant-only execution verification, then escalation remediation and production readiness. Do not claim fully operational until these gates pass.


### Watchdog operational verification — 2026-12-22 UTC

- [x] PR #80 merged at `442d228cb3ed5abee267822f922525e0f62bb8ba`; CI 51099171699 / 51099206544 passed. Live Drive probe 51099441221 verified 50-byte synthetic upload and independent readback with SHA-256 `b8120947c99ee7ce72a1b60bd92617932f99bf40b6256046d0ada26de8ab2995`. Existing OAuth and managed folder verified; no credential changes.
- [x] PR #81 merged at `dd33c049177c809e006414c1e91c57800af737f3`; CI 51100033282 / 51100070280 passed. Archive and separate retirement jobs 51100598444 both passed; original partial report remained active. Independent receipt-based retrieval/retirement implemented and simulated; real complete-audit removal not yet exercised.
- [x] PR #82 merged at `bff1aba234d70361b990daed0427749b7625b528`; CI 51101117442 / 51101156231 passed. Read-only model-free evidence collector 51101320267 ran successfully: complete paginated rolling-window history, workflow and issue inventories; 578 runs, 32 workflows, 35 failures, two open escalation issues. Provisional provider cadence 96 expected / 27 observed / 67 matured-gap lower bound.
- [x] Existing watchdog automation updated to consume the collector's evidence while retaining the 22:00 Manila schedule and Instant-only/no automatic escalation requirement. Collector scheduled at 20:45 Manila; actual recurring run still to be observed. No additional ChatGPT task slot.
- [x] Closed #67 after exact failed tests were verified passing on corrected merged branches and PR #74 final branch (closed unmerged, feature parked); closed #18 after equivalent validator configuration recovered (7 targets, 6 fully passed, zero skipped). Neither closure certifies playback readiness.
- [x] #6 latest discovery endpoint failure 51068303150 verified: manifest OK, search 503, Audius no eligible match, Internet Archive timeout, Wikimedia upstream unavailable, no candidates for downstream probes. #5 and #6 remain open; no speculative routing/cron changes.
- [x] Saved new partial audit checkpoint `watchdog/reports/active/20261222T155148Z-bff1aba234d7.json` based on verified collector evidence and incident dispositions. 30 targeted local watchdog tests passed.
- [ ] Next scheduled end-to-end Instant audit, strict scheduler model pin verification (API does not expose a setter), complete sanitized audit with actual Drive receipt and removal/retrieval, remaining #5/#6 root cause and repair. Physical device playback remains owner-verified only.


### Current development handoff — 2026-12-23 Manila

- [x] Owner returned to Instant and approved resuming main development with watchdog operational for routine use, not fully autonomous certification.
- [x] Manual evidence run 51102684800 passed: 581 rolling-window runs, 32 workflows, 35 historical failure records, two open escalations (#5/#6). Cadence 96 expected / 27 observed / 67 provisional matured gaps. Collector activation-date false positive possible; do not treat current cron as historical schedule.
- [x] Manual Instant audit inspected discovery failed job 157682034108, confirmed #5/#6 open and #18/#67 closed, persisted schema-v2 partial report at watchdog/reports/active/20261222T160248Z-01d2038b7c64.json (commit fc78ec7d04a009f7f769e3b2a19c9ed78edcdc49), exact readback verified. No code repair or complete audit claimed; rolling-window counts are not prior-checkpoint deltas.
- [ ] Observe scheduled 20:45 evidence and 22:00 watchdog, actual model pin (unverified), report archive workflow for manual report, complete real audit archive/retirement/retrieval, safe Instant repair and CI. Continue #5/#6 investigation in parallel; no speculative cron/routing changes.
- [x] Catalog persistence foundation and synthetic cold restore, rollback rejection and periodic outage recovery (PRs #75–77) complete; live durability not proven.
- [ ] Next engineering priority: inspect catalog refresh freshness telemetry and add isolated regression-tested diagnostics if missing; verify live restart/deploy recovery without disrupting production, then local agent startup/reboot and replica reliability. Local source files and physical tests may require owner input.
- [ ] Expand authorized independent discovery coverage and address #6; retain strict identity/media gates, bounded search and sequential known-provider fallback. Latest Unified preview device regression remains outstanding; prior user-reported first-attempt search/playback/seek passed.
- [ ] Release: strict live qualification, device regression, explicit owner approval for root routing, legacy ID compatibility and rollback. Root remains unchanged. Category/franchise work, full audio cache and advanced sync remain parked.

Use Instant for routine work; ask owner before any higher reasoning effort. This handoff supersedes earlier pending watchdog infrastructure and search-branch checkpoints, not their historical evidence.


### Deferred multi-cloud storage expansion — owner decision

- Complete and verify existing Google Drive integration and local SSD storage/replica, including restart recovery, integrity checks and watchdog diagnostics, before adding another cloud provider.
- Park MEGA (candidate archival backup), Cloudflare R2 (candidate server-accessible failover) and optional Backblaze B2 (disaster recovery) under the Drive/storage integration phase. No accounts, credentials, dependencies or live integrations added now.
- After existing storage acceptance, design a modular provider-independent interface; qualify current free quotas, transfer and inactivity limits, official API/SDK support, credential handling and billing safeguards before enabling writes. Prioritize MEGA for archival evaluation; no paid dependency or assumption of guaranteed free capacity.
- Replicate critical catalog snapshots and operational reports with revision/checksum verification, bounded usage, safe retention and tested failover; do not treat aggregate capacity as unique redundant storage. Full audio caching remains separately deferred until after initial release.
- Continue current catalog refresh diagnostics PR #83 and existing storage roadmap first; Instant-first maintenance remains unchanged.


### PR #83 catalog refresh diagnostics

- [x] Merged `5a92227dfafd9bbef5c553421e70cbfbf354c7dd` after CI 51107439839 passed. Initial CI 51105347044 failed one of 473 tests because the recovery attempt transitions to checking; corrected regression verifies failed between attempts and checking during recovery.
- [x] Separate `/discovery/catalog/refresh-status` endpoint reports attempt/success UTC timestamps, consecutive failures and outcome without raw errors. Existing readiness response and last verified index retention preserved.
- [ ] Verify deployment and endpoint response, distinguish last verified read from latest remote revision or record age, integrate watchdog freshness checks and live restart recovery. No production routing changes.


### Live catalog diagnostic acceptance — 2026-12-23 Manila

- Post-merge catalog validation 51107851671 and private snapshot validation 51107851601 succeeded.
- Owner supplied live PowerShell endpoint responses: readiness `ready`, revision 2, record_count 1; refresh outcome `verified`, consecutive_failures 0, attempt 2026-12-22T21:21:39.560098+00:00, success 2026-12-22T21:21:40.771367+00:00 (1.211269 seconds).
- Live endpoint acceptance passed; this is a point-in-time verified read, not proof of newest remote revision, record freshness, restart recovery or sustained reliability.
- Next: watchdog freshness monitoring with bounded grace, then live restart acceptance and local replica. Additional clouds remain parked.


### Catalog watchdog monitoring — implementation

- PR #85 merged dd8b7ffb2c6796712a2dcffff3db91a3431f569b; CI 51178127584 passed. Pure read-only freshness classifier, 45/75 minute thresholds, three failures and two-minute checking warning.
- PR #86 merged 551b12be41f646d90384e7dee1840f7d4ea2990f; CI 51179708076 passed. Fixed endpoint probe adds sanitized catalogHealth state, observation time and transport to watchdog evidence; no credential transmission or recovery mutations. Existing schedule and permissions retained.
- Pending first live collector evidence, post-merge CI, detailed refresh metrics and watchdog consumption/recovery acceptance. No scheduler changes. Then live restart and local SSD replica.


### Live watchdog catalog evidence acceptance

- Run 51179922107, job 158071445649 completed successfully. Actual job log catalogHealth: state healthy, transport received, observedAt 2026-12-22T21:55:44.655343+00:00; historyComplete true for rolling run inventory.
- Live read-only monitoring accepted for this observation. Full scheduled ChatGPT audit consumption, detailed metrics and autonomous repair remain unverified. Post-merge catalog validation 51179922182 was still running at inspection.
- Next: bounded detailed metrics, watchdog consumption and restart recovery, then local replica.


### Enhanced watchdog catalog metrics

- PR #86 post-merge catalog CI 51179922182 passed.
- PR #87 merged c02d5c37fb8ae54738e49d9df4dfd3587421ccca after CI 51181356396 passed. Sanitized revision, record count, readiness, outcome, UTC attempt/success, verified-read age, successful refresh duration and failure count now included in evidence. No raw response or recovery mutations.
- Pending live enhanced evidence and post-merge CI, scheduled watchdog consumption, live restart recovery and local replica. Verified-read age is not record age or proof of newest remote revision.


### Enhanced live evidence accepted

- PR #87 post-merge runs 51181627539 and 51181627620 passed. Job 158077365308 emitted healthy/received at 2026-12-22T22:04:16.712947+00:00, ready revision 2, one record, verified, zero failures, refresh 1.036 seconds, verified-read age 418.134 seconds.
- Watchdog interpretation contract: re-probe before action if evidence is older than 45 minutes; transport failure or unverified is not evidence of corruption; restored_previous requires investigation, not deletion; repeated failures or stale read require incident investigation; healthy does not prove newest remote revision. Never mutate snapshots based on telemetry alone. Scheduled ChatGPT prompt consumption remains unverified.
- Next acceptance: controlled live restart, compare revision and record count before/after, confirm verified refresh and search. Local replica follows. No restart initiated by this documentation update.


### Owner-confirmed live restart restoration

- Owner confirmed clicking Render restart. Earlier PowerShell baseline ready revision 2, record_count 1, verified, zero failures, success 2026-12-23T01:01:42.709801+00:00. Post-restart owner output ready revision 2, record_count 1, verified, zero failures, attempt 2026-12-23T01:03:57.237525+00:00, success 2026-12-23T01:03:58.495772+00:00 (1.258247 seconds).
- Owner-confirmed restart and endpoint restoration accepted; independent Render event logs, post-restart catalog search and watchdog observation remain pending. No claim of complete storage acceptance or local replication.
