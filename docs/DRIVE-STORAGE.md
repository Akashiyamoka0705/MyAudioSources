# Google Drive temporary storage

Google Drive is an optional persistence adapter for discovery records, provider metrics, and validation reports. Live ReChord search and playback must continue from the last loaded in-memory catalog if Drive is unavailable.

## Folder and records

Create a dedicated MyAudioSources folder through the adapter or use its returned folder ID. Managed records are tagged with Drive appProperties identifying this application and a storage category. The adapter only enumerates tagged files inside the configured folder.

Recommended records: providers.json (database, protected), provider_metrics.json (metrics), last_known_good.json (backup, protected), candidate snapshots, and dated discovery/failure reports.

Never store audio, signed media URLs, OAuth tokens, private manifest URL values, or provider credentials. Store secret references such as MUZO_ADDON_URL rather than their values.

## OAuth

Use an authorized Google user OAuth client and a refresh token. Create a Desktop app OAuth client in Google Cloud, download its JSON, and run the one-time helper at `scripts/google_drive_oauth.py` on your own computer. It uses PKCE and a local loopback callback, creates the dedicated MyAudioSources folder, and prints the values to configure privately in Render. Do not paste the output into chat or commit it. Publish an External consent-screen app to Production before relying on its refresh token; External apps left in Testing have refresh tokens that expire after seven days. For a single-account personal project, Google may also offer Personal mode during project setup. The intended scopes are:

- https://www.googleapis.com/auth/drive.file — the only scope requested. It allows this app to create and manage its own files and is sufficient for the Drive API operations used here, including the quota metadata request. The app does not request broad Drive read access.

Google documents these scopes and recommends requesting the narrowest scope required. See [Google Drive scope guidance](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) and [about.get](https://developers.google.com/workspace/drive/api/reference/rest/v3/about/get).

Runtime environment variables: GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET, GOOGLE_DRIVE_REFRESH_TOKEN, GOOGLE_DRIVE_FOLDER_ID. Desktop client secrets are not confidential in native apps; keep the downloaded credential JSON private nonetheless. Never commit or paste their values into chat. The adapter creates a dedicated folder if needed; use the returned folder ID as GOOGLE_DRIVE_FOLDER_ID. A service account is not assumed to have access to a personal My Drive.

## Quota and cleanup

Cleanup triggers only when account storage usage exceeds 80%, and targets 70%. It is dry-run by default. It permanently deletes only expired, app-tagged files inside the configured folder and only categories with an explicit retention policy. Current provider database and last-known-good backup are protected. If quota is unknown or unlimited, cleanup does nothing.

Initial retention: candidates 7 days, discovery reports 14 days, failure reports 14 days, aggregate metrics 60 days. Cleanup is not enabled in production until OAuth and folder isolation have been verified.

## Failure behavior and current boundary

Drive errors must not clear the in-memory catalog or block gateway search/stream routes. This commit adds the schema, seed database, and storage adapter primitives. It does not yet connect Drive to Render or the daily discovery workflow. OAuth credentials are not configured yet, and no Drive files have been created.
