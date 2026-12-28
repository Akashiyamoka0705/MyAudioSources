# Independent source qualification

Independent repository leads are untrusted metadata, not playback providers.
The independentReview and independentEvidence fields are discovery hints only.
No keyword, software license, AI assessment, or successful HTTP response
establishes authorization to stream recordings.

## Review gates

1. Identify the official service and documented API, including search and
   recording lookup. Verify official documentation independently of repository claims.
2. Review service terms, authentication, quotas and permitted client usage.
   Do not bypass restrictions or use undocumented private endpoints.
3. Verify recording-level rights and permitted streaming, caching and redistribution
   separately. Unknown or conflicting rights block promotion.
4. Review adapter design: explicit HTTPS hosts, public DNS, bounded requests,
   redirect restrictions, sanitized diagnostics, no credential forwarding to
   untrusted destinations, and source isolation.
5. Qualify a permitted recording: identity/version, full-track duration,
   actual media format, bounded range or segment transport, and preview rejection.
6. Verify real client playback and seeking before production promotion.

A documentation mention is not proof of any gate. A repository software license
is not a recording license. A missing preview mention is not full-track evidence.
No discovered repository code may be executed automatically.

## Evidence and activation

Record official documentation references, review date, exact adapter revision,
recording rights evidence and sanitized test outcomes. Never persist private
manifest URLs, tokens or raw credential-bearing responses.

Unknown, failed or stale evidence remains unqualified. Existing runtime provider
allowlists and catalog activation rules remain unchanged. Independent metadata
leads are excluded from the existing add-on AI triage. A separate reviewed
adapter change and acceptance tests are required for activation.
