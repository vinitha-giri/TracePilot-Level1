# TracePilot competition-readiness upgrade

## Implemented in this release

- Reworked the operations dashboard into a dark observability command center with responsive layout, animated agent stages, animated dependency edges, service status nodes, confidence indicator and reduced-motion support.
- Added a constrained optional LLM evidence-prioritisation planner to the main investigation path. It is offline by default, receives only an allowlisted evidence index, can only order existing evidence IDs, and is cached for five minutes to avoid repeated model calls on dashboard refreshes.
- Kept the deterministic verifier authoritative. LLM output cannot set the root cause, alter observations, call tools or access target systems.
- Added structured diagnosis fields: `cause`, `where`, `why`, `supporting_evidence`, `confidence` and `confidence_type`.
- Extended HTML reports with structured diagnosis and planner transparency.
- Corrected the synthetic unknown-cause benchmark: unknown cases now contain unmapped observations rather than fabricated random support for known hypotheses.
- Updated README, architecture, security, configuration, judge demo, judge Q&A, benchmark protocol and limitations.
- Added tests for offline fallback, provider misconfiguration, schema-constrained model planning, planner caching and open-world abstention.

## Verification

- `python -B -m py_compile *.py` — passed.
- `python -B -m unittest discover -v` — 187 tests passed.
- `python -B holdout_benchmark.py` — reproduced 600 synthetic cases; see `HOLDOUT_RESULTS.json`.
- Local HTTP smoke test — health, dashboard and HTML endpoints returned successfully.
- Scenario matrix — normal, known fault, unknown, lookalike, contradictory and missing-data cases exercised across all three scenarios.

## Important boundaries

This is a hackathon prototype, not a production-ready incident-management system. The LLM planner prioritises already-collected evidence; it does not autonomously discover sources or invoke arbitrary tools. Synthetic benchmark metrics are not real-world accuracy estimates. Confidence is heuristic and not calibrated. Target-environment live source integration and independent evaluation remain required.


## Reviewed safety/readiness follow-up
- The independent verifier now requires 3 independent supporting signals, score ≥ 0.65, margin ≥ 0.15, at least 2 evidence types and no material contradiction.
- The refreshed synthetic benchmark reports 100% precision / 57.33% recall / 72.88% F1; moderate-noise verification coverage is 62%, severe-noise coverage 10%, with zero incorrect verified cases in this generator. This is a safety-first coverage trade-off, not production validation.
- Added a read-only `/api/preflight` endpoint and dashboard readiness panel, plus tests.
- Fixed the planner's provider-configuration error metadata so fallback reasons are retained.
