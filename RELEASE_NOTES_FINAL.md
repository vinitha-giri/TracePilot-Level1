> Historical note from an earlier stage. Current facts: README.md, KNOWN_LIMITATIONS.md, FINAL_TEST_REPORT.md.

# Final release

## Changes since Phase 4
- Removed the investigator's early stop.
- Verifier now requires two evidence types and blocks material contradiction; lists failed requirements.
- Evidence withdrawal, five structured stage outputs, next step.
- HTML and JSON report (`report.py`, `/api/report`) and a header link on the dashboard.
- Benchmark gains an unknown-cause condition and precision, recall, specificity, F1, FPR and FNR.

## Not done
Dashboard redesign and historical analytics; OTLP data in investigations; Prometheus adapter; stale-telemetry handling; authentication for the dashboard.

## Hackathon final
- Added `signature.py`, `/api/assess`, dashboard panel, `send_sample_otlp.py`, `test_signature.py`, `ASSESSMENT.md`, `COMPLETION_REPORT.md`.

## Hackathon release
- One authoritative investigation for agents, APIs, reports and dashboard diagnosis panels.
- New cases normal and conflict, `evaluate_cases.py`, `test_unified.py`.
- `/api/assess` and `/api/investigation` now return the unified outcome.

## Submission
- `/api/dashboard` snapshot per run; `/api/report?run=ID` returns that exact result.
- Dashboard renders only the snapshot; real agent timestamps and durations.
- `EVALUATION_SPEC.md`, per-kind results in `evaluate_cases.py`, `test_dashboard.py`.

## Final submission
- Fix: stale, invalid or wrong-unit readings no longer appear as supporting evidence.
- `prometheus.py`, multiple-reading evaluation format, confusion matrix, safe network binding, `test_evidence_sources.py`.


## Reviewed safety and judge-readiness upgrade
- Tightened the independent verifier to require 3 independent supporting signals, score ≥ 0.65, margin ≥ 0.15, 2 evidence types and no material contradiction.
- Re-ran the 600-case synthetic benchmark: incorrect verified cases fell to zero in this generator; coverage fell to 62% under moderate noise and 10% under severe noise. This is an explicit safety-first precision/coverage trade-off, not a production accuracy claim.
- Added `/api/preflight` and a dashboard readiness panel for planner/provider status, telemetry configuration, change-event source and lineage limitations. No credentials are returned and no test network requests are made.
- Fixed planner configuration diagnostics so invalid/incomplete provider setup is no longer silently erased from fallback metadata.
- Added regression tests for stricter verification, provider fallback diagnostics and preflight status.
