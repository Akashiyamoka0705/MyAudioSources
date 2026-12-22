# Catalog category metadata

This independent feature describes catalog associations only. It does not replace the gateway, alter provider access, or resolve audio. PR #74 is closed unmerged and retained for history.

## Contract

Inputs: query text and authorized catalog records with source, recording ID, release ID, title, artist, release title and explicit category associations where available. Outputs: metadata choices with provenance, association reason and distinct recording/release identifiers. Unknown associations remain unknown. A title collision alone is not a franchise association. A soundtrack release may include conventional motion-picture qualifiers. Franchise membership requires explicit catalog evidence rather than a guessed brand association.

## Acceptance

Use synthetic fixtures to test qualified soundtrack titles, unrelated releases, title collisions, explicit franchise associations, missing evidence, duplicate records and distinct editions. Preserve exact recording search behavior. No stream URLs, credentials, provider calls, playback routing or media qualification changes in this feature. Metadata results are not playable results. Any future integration requires separate review and independently authorized playback.

Keep source readable, tests independent and changes small. Do not retry the previously rejected gateway operation or use this component to circumvent tool restrictions. Validate CI before merging. Production remains unchanged.
