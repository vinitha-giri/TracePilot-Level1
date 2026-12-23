# Level 1 Phase 4

## Setup
Python 3.10+, no packages to install. `python ops_center.py` (add `--otlp-port 4318` for OTLP), then open http://127.0.0.1:8787. Tests: `python -B -m unittest -v`.

## Changes
- New: `otel_adapter.py`, `calibration.py`, `holdout_benchmark.py`, `test_phase4.py`, `HOLDOUT_RESULTS.json`, this file.
- `ops_center.py`: `--otlp-port` and `--otlp-host` options; `GET /api/otlp/metrics` and `GET /api/calibration`.
- `README.md`, `START_HERE.md`, `JUDGE_DEMO.md`: Phase 4 sections appended.
- Unchanged: dashboard HTML, agents, scenarios, telemetry stream, investigation and reports.

See README.md for OTLP and benchmark limitations.
