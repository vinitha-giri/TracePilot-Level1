# TracePilot Level 1 upgrade summary

## What changed
This release preserves the original TracePilot implementation and adds a separate generic,
evidence-first investigation path for unfamiliar incident bundles.

- `generic_investigator.py`: bounded read-only JSON bundle investigator.
- `examples/generic_sql_incident.json`: runnable SQL/schema incident example.
- `examples/generic_sql_incident_output.json`: captured example output.
- `test_generic_investigator.py`: tests for generic diagnosis, false alarms, abstention,
  prompt-injection-like content, secret masking, input validation and nine failure-domain labels.
- `GENERIC_INVESTIGATION_DESIGN.md`: architecture and limitations.
- `README.md` and `CHANGELOG.md`: updated instructions.

## Verification performed
- Full unittest suite: 195 tests passed.
- Generic investigator test subset: 8 tests passed.
- Example CLI: exits successfully and returns `PROBABLE_RCA` for `orders-loader`.
- No third-party dependencies were added for the generic investigator.

## Quick test
```bash
python -B -m unittest discover -v
python -B generic_investigator.py examples/generic_sql_incident.json
```

## Important limitations — read before submission
- The new generic bundle investigator is a separately callable extension. It is not wired into
  the existing legacy dashboard workflow, which still uses its three canonical scenario rules.
- The generic extension consumes a supplied JSON evidence bundle. It does not automatically
  connect to arbitrary live log, cloud, Git, ticket or configuration systems.
- A `PROBABLE_RCA` is a leading evidence-correlated component, not proof of causation.
- Confidence is a heuristic score, not a calibrated probability.
- Secret masking is pattern-based and cannot guarantee detection of every secret or personal datum.
- This upgrade does not establish hackathon compliance or guarantee qualification. Run it in
  your target environment, inspect its output, and disclose these limitations to judges.
