# MyAudioSources repository guidance

## Repairs and maintenance

For every repair, incident, and development regression, begin with
[docs/INSTANT-REPAIR-RUNBOOK.md](docs/INSTANT-REPAIR-RUNBOOK.md), read at the
current trusted main revision. Read the relevant specialist guide and state
ledger before mutating code. Select the repair domain, use deterministic
offline regression tests, make small reversible PRs, and document verification
and rollback. Keep unresolved incidents open and distinguish test success
from actual deployment recovery. If current evidence or the runbook is
unavailable, defer repair mutations and preserve a read-only handoff.

When adding a new repair procedure, update the runbook or its linked specialist
guide and the relevant offline regression coverage in the same reviewed PR.
Do not automatically escalate models, change provider routing, rotate secrets,
or trigger live media checks without authorization and verified scope.
The maintained runbook is the single repair entry point; follow all
higher-level user and safety requirements.
