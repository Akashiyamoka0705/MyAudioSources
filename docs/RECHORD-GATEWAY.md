# ReChord gateway

MyAudioSources exposes a small HTTP add-on gateway implementing the ReChord add-on
contract: \`/manifest.json\`, \`/search?q=...\`, and \`/stream/{id}\`. It proxies
only configured upstream add-ons; it does not execute provider code or download
audio.

## Deployment

The repository includes a Render Blueprint in \`render.yaml\`. Deploy the
repository as a new Render service, then set these environment variables in the
service dashboard using the private manifest URLs already held in GitHub Actions
secrets:

- \`MUZO_ADDON_URL\`
- \`SEREIN_ADDON_URL\`
- optional \`SEREIN_ALT_ADDON_URL\`

Each value must be the full HTTPS \`.../manifest.json\` URL. Values are runtime
secrets and must never be committed to the repository, copied into issue reports,
or pasted into chat. The gateway accepts only the exact configured provider
hosts in \`addon_server/app.py\`, refuses redirects, checks public DNS, and
bounds JSON response size and request time.

After deployment, verify:

- \`/healthz\` returns service health.
- \`/manifest.json\` declares \`search\` and \`stream\`.
- \`/status\` shows provider host and manifest reachability without revealing
  private URL paths.
- Add the service base URL (not the manifest path) to ReChord's add-on screen.

## Playback behavior

Search queries each configured provider independently. A timeout or failure at
one provider does not prevent results from another. Track IDs encode provider
and instance identity, so a stream request returns to the exact upstream that
produced the row. The gateway strips upstream \`streamURL\` fields so playback
uses its own namespaced stream route.

The gateway forwards provider-declared stream metadata but does not measure the
audio bytes. FLAC, sample rate, bit depth, and bitrate claims remain unverified
until payload inspection is added. It never fetches a media URL itself.

## Serein alternative instances

The public Serein website (`https://serein.gaury.dev/`) is its service directory and
account portal, not itself an add-on manifest endpoint. It says users sign in with
Discord and generate a private URL for a selected add-on; the public status panel
currently reports backend uptime as unknown. The gateway must not treat the website
root as a playable upstream or attempt to extract a user-specific URL from a browser
session. A user-generated private URL remains a runtime secret.

An alternate Serein instance can be configured as \`SEREIN_ALT_ADDON_URL\`.
It is queried independently and can continue supplying results when the primary
Serein instance times out. The current service does not discover arbitrary
websites at request time. Candidate discovery must first identify an attributable
public instance, then the validator must verify the exact HTTPS host, manifest,
search, and stream-resolution behavior before that instance is promoted into
runtime configuration. This prevents an untrusted URL or redirect from becoming
a playback proxy target.


## Scheduled provider health monitoring

The `.github/workflows/provider-health-check.yml` workflow runs every 15 minutes
and can also be started manually from GitHub Actions. It calls only the gateway's
`/status` endpoint. That endpoint checks the configured providers' public
`/manifest.json` responses and reports the gateway's Drive-backed catalog and
the current metrics/cooldown summary.

This is a manifest-reachability check, not a search or playback test. It does
not call provider `/search` or `/stream` routes and therefore does not spend
Muzo search credits. A reachable manifest does not prove that search or stream
resolution is working; only real search/stream outcomes update the provider
performance metrics and clear a cooldown. Any configured provider whose
manifest is unavailable causes the scheduled workflow to fail visibly in
GitHub Actions. The workflow prints provider names and status only, never
private manifest paths, tokens, or credentials.


## Outage notifications and daily reports

GitHub Actions marks the 15-minute provider monitor as failed when the gateway
or a configured provider manifest is unavailable. GitHub can notify the repository
owner about failed workflow runs according to the account's notification settings;
enable Actions failure notifications in GitHub notification preferences to receive
those alerts. No third-party webhook or additional secret is required.

The `.github/workflows/daily-provider-health-report.yml` workflow runs daily at
00:00 UTC (08:00 Philippines time) and can be started manually. It publishes a
Markdown summary in the Actions run and uploads JSON/Markdown report artifacts
with 30-day retention. The report includes the previous 24 hours of completed
manifest-monitor and Serein-only live-probe outcomes plus a current
provider/cooldown/catalog snapshot and the gateway's available cumulative
search/stream counters.

The manifest success rate measures manifest-monitor runs only. The separate
live Serein success rate measures the fixed-query search and stream-resolution
probe; it excludes Muzo and does not prove downloaded audio integrity or
uninterrupted playback. Search/stream counters are the gateway's cumulative
metrics, not a 24-hour event history. The daily report itself does not issue
provider searches and does not consume Muzo search credits. Reports do not
include queries, track metadata, signed URLs, private endpoint paths, or credentials.


## Live Serein probe

The `.github/workflows/live-serein-provider-probe.yml` workflow runs every six hours
and can also be started manually. It performs one fixed search and one stream-resolution
request through the gateway, explicitly using `provider=serein`. This provider filter
prevents fallback to Muzo, so the scheduled probe does not consume Muzo search credits.
The probe checks that Serein returns at least one namespaced result and that its stream
resolver returns an HTTPS media URL. It never logs that URL, downloads audio bytes, or
claims to verify playback/audio integrity. Search results and stream metadata are summarized
without track titles or identifiers. The ordinary ReChord search behavior remains unchanged
when the optional provider filter is omitted.


## Manual Muzo diagnostic

The `.github/workflows/manual-muzo-provider-diagnostic.yml` workflow is
manual-only: it has no schedule and no push trigger. Starting it from the
GitHub Actions tab performs one fixed Muzo-only search and one stream-resolution
request through the gateway. The explicit `provider=muzo` filter prevents
Serein fallback. This intentionally uses Muzo search credits, so run it only
when a diagnostic is needed. The workflow records result count and basic stream
metadata, but never logs signed media URLs, track titles, identifiers, or
credentials. It does not download audio bytes and therefore does not prove
uninterrupted playback or audio-file integrity.
