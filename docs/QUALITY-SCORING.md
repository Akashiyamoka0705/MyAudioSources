# Candidate quality scoring

The offline scoring script creates catalog/quality_scores.json from candidate, static-inspection, and AI-triage ledgers. It makes no network requests.

## Evidence dimensions

| Dimension | Weight | Meaning |
|---|---:|---|
| License | 15 | License identifier/static license evidence exists |
| Tests | 10 | Test files detected; not a test-quality judgment |
| Manifest | 15 | Static manifest evidence exists; not endpoint availability |
| Inspection | 10 | Bounded static inspection completed |
| AI relevance | 10 | AI triage marked relevant; routing hint only |
| Provider-specific protocol | 15 | Client-specific evidence reference |
| Search and stream | 15 | Provider/client-specific validation evidence reference |
| Transport | 10 | Provider/client-specific transport evidence reference |

Unknown dimensions are excluded from the provisional evidence score and reduce coverage; they are never silently treated as passing. A final score is withheld until at least 60% evidence coverage and provider-specific protocol plus search/stream evidence exist. Every result remains ineligible for automatic ranking or publication.

## Hard gates

A missing license identifier, any critical/elevated static finding, or an AI irrelevant assessment blocks the candidate. ReChord and BitChord are assessed independently. Generic protocol fixtures, synthetic transport/reliability tests, GitHub stars, repository recency, AI summaries, and provider marketing claims do not count as provider-specific runtime evidence. No score establishes content rights, playback, lossless or Hi-Res quality. Manual review remains required.

Run: python scripts/score_candidates.py and python -m unittest discover -s tests -v
