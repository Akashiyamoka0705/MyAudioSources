# ReChord real-device playback qualification

## Purpose

This is the manual integration gate between a provider's successful manifest/search/stream-resolution checks and actual playback in ReChord. It records behavior observed on a real Android device. It does not automate the Android app, fetch full media, or infer audio fidelity from provider metadata.

The first successful Serein alternate test is retained as a **single-track baseline**: Daft Punk — "Get Lucky" (feat. Pharrell Williams and Nile Rodgers) played for more than one minute; forward/backward seeking and next/previous track transitions worked after a retry. ReChord 1.30.0 on a realme RMX3851 / Android 16 reported FLAC, 44.1 kHz, 16-bit, stereo. This historical observation is not a multi-track qualification and does not establish lossless provenance.

## Test discipline

- Use only streams you are authorized to access through your own configured add-on.
- Do not share private manifest URLs, tokens, signed media URLs, account details, or unredacted credentials.
- Keep the provider and client separate in every result. ReChord success is not BitChord certification.
- Record the exact app version, Android version, device model, test date, and provider instance label (for example, `serein-alternate`, never its private URL).
- Use at least five distinct tracks from at least three albums when available. Include the known baseline track, one short track, one longer track, and tracks with different declared formats/containers where available.
- Do not force a specific codec. Record what ReChord actually reports and distinguish it from the provider's declared metadata.
- Do not use network capture or log sharing that exposes signed media URLs or private tokens. Redact those values before sharing logs.

## Test matrix

For each track, perform:

1. Search and select the intended recording. Confirm title, artist, and album/version are correct.
2. Start playback from the beginning. Confirm audible output and note time-to-first-audio approximately.
3. Let it play for at least 60 seconds (longer for the long-track case). Note stalls, skips, or decoder errors.
4. Seek forward, then backward. Confirm playback resumes at the expected position; distinguish timeline seeking from merely changing the UI position.
5. Use Next, then Previous. Confirm the expected tracks load without a stuck player or stale stream.
6. If practical, repeat once after leaving the app and returning. Do not treat this as a required background-play test unless that is in scope.

A track passes only if the correct recording plays, remains stable, both seek directions resume correctly, and next/previous transitions work. A failed step is recorded as failed; do not average it away across tracks.

## Overall qualification gates

- **Single-track verified:** one track completes the full test matrix.
- **Multi-track verified:** at least five distinct tracks across at least three albums pass, including short and long cases.
- **Provider/client qualified:** multi-track verification is repeated on a second test session or day, with no unresolved critical playback failures.
- **Not qualified:** any unresolved wrong-recording match, persistent decoder/container error, unusable stream, or seek/transition failure.

These are project evidence labels, not guarantees of future uptime. Keep provider/client status provisional if sample coverage is incomplete.

## Failure capture

For each failure, record:
- Track identity (title, artist, album, and version; omit personal library identifiers).
- Step that failed and approximate elapsed time.
- Exact ReChord error text/code, if shown.
- Whether retrying the same track worked.
- Whether switching to another track/provider recovered playback.
- Relevant redacted ReChord logs.

Never include the full stream URL, private add-on URL, authorization headers, tokens, or account identifiers. If a log contains them, redact before uploading.

## Audio-quality evidence boundary

Record the app's reported codec, sample rate, bit depth, channel count, and bitrate as **playback-reported values**. Keep provider-declared values in a separate field. Neither alone proves the original source is lossless or Hi-Res. Establishing lossless provenance requires an independently trustworthy source and media-integrity evidence; this playback test does not perform that verification.

## Submit results

Copy `reports/manual-rechord-playback-template.json`, fill in the observed values, and retain the original template unchanged. Attach the completed report to the project discussion or provide the redacted results in the development chat. Do not commit private URLs or raw unredacted logs.

## Current next action

The existing evidence covers one successful Serein alternate track only. Complete the five-track matrix on the same ReChord device before changing production provider order or marking Serein broadly qualified.
