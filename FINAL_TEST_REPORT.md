# Test report — reviewed release

- 187 automated tests passed on the Linux validation environment using the available Python runtime.
- Complete suite command: `python -B -m unittest discover -v`.
- `holdout_benchmark.py` completed for seed 2026 / 50 cases per scenario-condition (600 synthetic cases).
- `/api/preflight` endpoint is covered by an HTTP regression test and confirms the default offline/read-only state without exposing credentials.
- The dashboard readiness panel displays planner configuration, telemetry adapter status, change-event source status and the limitation that the service topology is illustrative rather than measured lineage.
- Verifier thresholds are regression-tested; canonical known-fault scenarios remain VERIFIED, while weak or ambiguous evidence abstains.

Not tested: Windows execution, external Gemini/OpenAI-compatible connectivity, a real Prometheus/OTLP environment, production trace/log/change lineage, load, other browsers and screen-reader accessibility. The synthetic benchmark is not production accuracy evidence.

## v2
223 tests passed from a fresh extraction on Linux, Python 3.12.3 and 3.14.6 (baseline 218). Windows not tested.


## Updated Level 1 package (2026-12-23)

After conservative generic-language filtering and two additional regression tests, the full suite passed 225 tests. See `FRESH_WORDING_RECHECK.md` for the development-set recheck and its non-independent evaluation caveat.
