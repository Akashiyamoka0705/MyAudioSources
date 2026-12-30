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


## P4-N1–P4-N4 personal acceptance checklist

Use the existing v1 report template unchanged for each provider/client session.
Record the following additional session observations in a separate redacted
companion note, linked by test date and nonsecret session label. All begin
not_run. Do not treat a missing observation as a pass.

| Code | Check | Acceptance evidence |
| --- | --- | --- |
| P4-N1 | Preflight | Actual client/device versions, network type, deployed revision if verified, selected route, authorized source scope; otherwise explicitly unknown |
| P4-N2 | Independent discovery | Correct recording and version, independently corroborated route provenance, audible playback, at least 60 seconds where duration permits, forward/back seek resumes audio |
| P4-N2 | Quality upgrade | Same recording, baseline and requested quality, actual playback-reported codec/rate/depth before and after; no upgrade claim from metadata alone |
| P4-N3 | Transitions | Expected next/previous recording, no stale stream or stuck player |
| P4-N3 | Fallback | Naturally occurring eligible fallback, observed source and correct recording; if no event occurs mark not_run, do not induce production outages |
| P4-N3 | Recovery | Authorized recovery already qualified by lifecycle gates, observed playback and correct priority; otherwise blocked |
| P4-N4 | Personal release | Operator explicitly accepts tested scope, limitations and outstanding issues; no implied public release |

For independent discovery use an eligible recording with verified access rights
and route evidence; controlled silence and scoped external transport fixtures
do not alone qualify general discovery. For curated sessions use the existing
five-track/three-album matrix and repeat-session gate. Keep each route and
provider separate. Unknown provenance means independent acceptance is unverified
even when audio plays. If a short recording is under 60 seconds, record actual
duration and full playback separately; do not count it as a 60-second sample.

Record each step as pass, fail, not_run or blocked, with reason and sanitized
evidence. Stop on access denial, wrong recording, unexpected charge/quota,
or exposed credentials; do not retry to bypass restrictions. Do not enable
Han, change provider order, disable a healthy provider, or rotate credentials
for this checklist. Report a failure through the current Instant repair
runbook and existing issue, with exact revision where known. No device test
is automated by this document. P4-N2–P4-N4 require operator participation.
