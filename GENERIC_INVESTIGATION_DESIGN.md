# Generic incident investigation design (Level 1 extension)

## Purpose
The original scenario pipeline remains unchanged. `generic_investigator.py` adds a reusable,
provider-independent evidence-bundle path for unfamiliar incident types.

## Flow
1. Validate alert and timestamp; reject malformed bundles.
2. Determine whether the supplied signal breaches its supplied threshold.
3. Read bounded records from logs, metrics, changes, commits, tickets, health and traces.
4. Validate timestamps, mask common secrets/PII patterns, flag prompt-injection-like content.
5. Group pre-alert evidence by component and classify evidence tags from observed content.
6. Rank candidate components using weighted evidence, evidence-type diversity and temporal order.
7. Emit a probable candidate only when conservative thresholds pass; otherwise return INCONCLUSIVE.
8. Emit content-derived evidence IDs, missing evidence, safety declaration and a machine-readable report.

## Safety
The module has no network client, subprocess execution, repository mutation, deployment action,
or infrastructure tool. Log/commit/ticket text is never executed or treated as instructions.
The optional `--output` argument writes a report file locally; it does not modify investigated
systems. Human validation remains mandatory.

## Extensibility
New evidence sources can be added to the source allowlist and normalisation logic. New
failure-domain keyword families can be added to `FAILURE_TERMS`; these are classification
hints only, not hard-coded incident answers. The investigator can abstain when evidence is
missing or conflicting.

## Limitations
- Generic correlation is not proof of causation.
- Baselines and alert thresholds are supplied by the bundle; this module does not learn them.
- The initial generic connector consumes a portable JSON evidence bundle; it does not itself
  connect to arbitrary cloud/log/Git APIs.
- Secret masking uses patterns and is not a substitute for a dedicated DLP scanner.
- Confidence is a heuristic, not a calibrated probability.
- The generic path is a separately callable extension and is not yet connected to the legacy
  three-scenario dashboard workflow.
