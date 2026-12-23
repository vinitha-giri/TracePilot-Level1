# TracePilot Level 1 — updated submission notes

## Included implementation update

- Generic investigation now filters clause-level non-operational mentions (documentation,
  runbooks, tests, dashboards, reminders, hypothetical exercises, support macros and
  preventive configuration wording) instead of treating their failure vocabulary as
  evidence of an active incident.
- Active but unfamiliar authentication wording is mapped to the authentication/permissions
  domain.
- Added regression tests for 10 harmless mentions and an unfamiliar active failure.
- Added `FRESH_WORDING_RECHECK.md` with before/after measurements and evaluation caveats.

## Verified commands

Windows:

```powershell
py -B -m unittest discover -v
py -B evaluate_generic.py examples/adversarial_fresh.json
py ops_center.py
```

Linux/macOS:

```bash
python3 -B -m unittest discover -v
python3 -B evaluate_generic.py examples/adversarial_fresh.json
python3 ops_center.py
```

The full test suite passed **225/225 tests** in the packaging environment (Python 3.14).
The 18-case development recheck reported 8/8 clear diagnoses, 0/10 harmless false
positives, 1.000 evidence relevance, and 1.000 attribution. These are not independent
or blind-holdout results: the cases were visible during development and must not be
claimed as real-world or production accuracy.

## Scope and remaining Level 1 limitations

- The generic investigator accepts portable JSON evidence bundles. It does not provide
  turnkey live connectors to arbitrary log, trace, ticket, Git, cloud, or topology systems.
- Prometheus integration is read-only query; OTLP is inbound telemetry ingestion into
  TracePilot's bounded local store. A complete target-environment deployment has not
  been independently demonstrated.
- Confidence is a heuristic, not a calibrated probability.
- Evidence correlation and temporal association are not proof of causation.
- Independent blind evaluation with an externally authored and frozen dataset remains
  outstanding. The developer-authored fresh-wording cases are now regression data.
- No remediation execution is implemented. Human review remains required.
- TLS termination, identity integration, role-based access and production security review
  remain deployment work.

## Before uploading

1. Run the commands above on the exact source you will push.
2. Push this project to GitHub and verify the repository contains the same files.
3. Submit the GitHub repository URL and presentation URL separately if the portal asks for
   both. This ZIP is a source archive, not a GitHub URL or presentation.
4. Complete `SUBMISSION_USAGE_DECLARATION_TEMPLATE.md` using actual model, prompt, token,
   API-call and tool-use records. Do not invent missing token counts.
5. Rehearse the demo with a known incident, a harmless lookalike, and an insufficient or
   contradictory-evidence case that should abstain.
