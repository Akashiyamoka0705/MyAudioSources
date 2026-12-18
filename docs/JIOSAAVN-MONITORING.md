# JioSaavn native source monitoring

BitChord includes JioSaavn as a native source rather than a custom add-on. This workflow checks the public JioSaavn API with a fixed exact-match query: Yellow by Coldplay.

The monitor:
- Calls search.getResults and selects an exact title/artist match.
- Calls song.getDetails for the selected song ID.
- Confirms the details response contains an encrypted media URL and records only whether the catalogue advertises a 320 kbps rendition.
- Never decrypts, logs, stores, downloads, or dereferences the media URL.
- Uses ordinary HTTPS GET requests with an exact host allowlist, public DNS checks, no redirects, an 8-second timeout, and a 512 KiB response limit.
- Does not send IP-forwarding or cookie headers.

Status:
- up: search and song-details metadata both respond as expected.
- degraded: endpoint responds but no exact track match or expected details are present.
- down: network/DNS failure or HTTP 5xx.

This is not an audio playback test. It does not prove decryption, CDN reachability, AAC bitrate, or audible quality. BitChord's native source code remains responsible for stream URL decryption and rendition selection.
