> Historical note from an earlier stage. Current facts: README.md, KNOWN_LIMITATIONS.md, FINAL_TEST_REPORT.md.

# The investigation (one authoritative result)

`investigate()` in `agentic.py` serves the dashboard, `/api/live-investigation`, `/api/investigation`, `/api/assess` and `/api/report`.

1. Metric conditions (`signature.py`) decide VERIFIED, PROBABLE, INCONCLUSIVE, UNKNOWN or NO_ANOMALY.
2. For the canonical synthetic fault, the scenario evidence ledger can only downgrade VERIFIED. Other cases and OTLP data use observations only.

Parameters: `scenario`, `case=fault|normal|unknown|conflict|missing|multiple` (multiple: deploy only), `source=otlp`, `withdraw=ID,ID`, `format=json|html`.

`/api/report?scenario=...` re-runs a case; `/api/report?run=ID` returns a stored run.

OTLP: `py ops_center.py --otlp-port 4318`, then `py send_sample_otlp.py` (synthetic sample).

## Limits
- An unlisted cause that matches both the metrics and the confirming signal is still verified.
- From metrics alone, VERIFIED means the signature matched, not that causation is proven.
- `BENCHMARK.md` measures the earlier ledger agents in isolation, not this end-to-end verdict.
- No independent evaluation has been done. `py evaluate_cases.py your_cases.json` scores cases written by someone who has not read the rules. Do not tune rules on them.

## Reports
The dashboard report link opens `/api/report?run=ID`, the exact stored run on screen, including live and OTLP runs.
