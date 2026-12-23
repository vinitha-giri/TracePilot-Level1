# Release notes

## Level 1 investigator upgrade
- Evidence-based primary and secondary domains, new database connectivity domain.
- Explanation block, causal chain with evidence IDs, factorised confidence, contradiction and abstention handling.
- Masking of component, signal and dependency names and more secret formats; injection and SQL comment handling; deep-nesting returns 400.
- Dashboard summary above the raw JSON. New `test_generic_regressions.py`.

## Final candidate
- Time windows and event/observation time in the generic investigator; earlier changes no longer add weight.
- 120 s alignment and unassessed-cause disclosure in the Operations Center; unusable readings marked on the dashboard.
- Wider masking with false-positive tests; `test_generalisation.py`, `GENERALISATION_RESULTS.md`.

## Competition candidate
- `concepts.py`, `approval_package.py`, `evaluate_generic.py`, rejected evidence, timeline, change annotations, GSTIN/UPI masking, fuller dashboard summary.
