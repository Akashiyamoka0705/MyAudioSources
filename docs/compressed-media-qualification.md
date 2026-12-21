# Compressed-media evidence
Discovery now reads Xing/Info and VBRI tags on the first validated Layer III
frame to derive an encoded duration using frame count, sample rate and MPEG
version. It rejects a mismatch against known catalog duration and a tag byte
count larger than the bounded HTTP object's advertised length. Missing tags
remain duration-unverified. This is header evidence, not verification of
every frame, playback of the full recording, or source provenance. No CBR
estimate is presented as an exact length.

Two complete, consistent AAC ADTS frame headers establish lossy codec evidence
only in the isolated Discovery route. Shared provider media-probe quality labels
remain unchanged. ADTS duration, MP4/AAC duration, HE-AAC output sample rate and
full decoding are not yet verified. Inspection stays within the existing 64 KiB
prefix; no new network destinations, downloads, or credentials.

Jamendo's official API offers music streaming and FLAC format selection but
requires an application client ID. It is a candidate, not an enabled adapter.
Production use must comply with API and recording permissions; no shared test
credential, preview URL or access-control workaround is used.
References:
- https://ffmpeg.org/doxygen/trunk/mp3dec_8c_source.html
- https://wiki.multimedia.cx/index.php?title=ADTS
- https://developer.jamendo.com/v3.0/authentication
- https://developer.jamendo.com/v3.0/tracks/file
