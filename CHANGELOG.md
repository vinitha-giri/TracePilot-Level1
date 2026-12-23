# Changelog

- Verdict reliability (PHASE1_NOTES.md)
- Token, Host check, history files, evaluator fix
- Seven agent reports and change timing
- Rate limit, audit log, history API and retention, /api/ready, Prometheus host list, SIGTERM, dashboard panels, benchmark

## Evaluator fix
- `expected_verdict` and `category` are now required and checked; older case files must be updated.
- Verdict and cause scored separately; full 5x5 matrix; specificity and false-positive rate are now counted per (case, cause) pair, so they differ from earlier versions.
- Exit code 2 for invalid cases.

## Release
- Fixed: the same measurement counted twice toward the score (scores are lower now).
- Fixed: withdrawing a scripted record left the same reading in place.
- Fixed: trace and database readings were labelled as metrics; evidence now has source and time.
- Fixed: demo change events did not match the scripted evidence; agents now ignore a withdrawn symptom.
- New console with case buttons, withdrawal, operator next step and declared severity. Metric baselines, history and timeline kept.

## Consistency corrections
- Trace wording no longer counts hypotheses as eliminated after their first record.
- Investigation confidence and leading hypothesis score shown separately.
- Snapshot, clock and causality notes on screen and in the report.
- Restored the investigation timeline and observation times, which the previous console had dropped; evidence reading trace now visible.


## Verification report consistency fix

- Separate genuinely missing readings from conflicting readings in the Root Cause Verification agent report.
- Preserve conflicting conditions under `contradictions` and missing conditions under `missing`.
- Added regression coverage for mixed missing/conflicting evidence.


## Generic incident investigation extension

- Added `generic_investigator.py` for provider-independent investigation of portable incident bundles outside the original canonical demo scenarios.
- Added bounded multi-source evidence normalisation, content-derived evidence IDs, pre-alert correlation, nine failure-domain classification hints, dependency blast-radius candidates, and honest inconclusive outcomes.
- Added prompt-injection-like text detection, common secret/email masking, input size limits and explicit read-only/human-approval metadata.
- Added a generic SQL/schema incident example, design note and eight focused tests (including coverage of all nine failure-domain labels).
- The generic path is intentionally separate from the legacy scenario dashboard. It is not a claim of arbitrary live connector support or proof of causality.

## v2: log interpretation
- interpret.py labels records (hypothetical, historical, prevented, mention, warning, quoted, informational, other component) and explains exclusions.
- Failure records followed by normal failure metrics are excluded.
- Separate recall, precision, false-positive, abstention, relevance and attribution measures.
