# Five-minute judge demo

**Start:** `py ops_center.py` (Windows) or `python3 ops_center.py` (macOS/Linux). Open `http://127.0.0.1:8787`.

| Time | Action | Expected result | What to explain |
|---|---|---|---|
| 0:00 | Show the command center and readiness panel | Read-only badge, four-stage flow, planner/source readiness | TracePilot detects and investigates; it cannot remediate. Be transparent about offline planner and synthetic source status. |
| 0:30 | Select Payments → Normal | NO ANOMALY | No unnecessary root-cause claim when the symptom is healthy. |
| 1:00 | Select Known fault | VERIFIED pool exhaustion | Show the symptom, affected service, competing causes and evidence. |
| 1:50 | Open evidence trace | Ordered reads and provenance | Each evidence item has a source, time, signal and support/contradiction mapping. |
| 2:20 | Withdraw E-105, then restore it | Verdict downgrades and returns | Evidence removal changes only the local demo snapshot; no source system is changed. |
| 3:00 | Select Lookalike / Unknown cause | UNKNOWN or INCONCLUSIVE | Similar symptoms are not enough; unsupported hypotheses are not forced. |
| 3:40 | Select Contradictory / Missing data | PROBABLE or INCONCLUSIVE | Conflicts and evidence gaps are visible. |
| 4:20 | Select Data platform and Checkout known faults | Their scenario diagnoses | Same pipeline handles three illustrative domains. |
| 4:45 | Show benchmark, preflight and tests | Safety-first synthetic benchmark + passing test suite + `/api/preflight` | Explain the precision/coverage trade-off and that these are not production accuracy claims. |

If an LLM provider is configured, the planner label should say **AI assisted**. Otherwise it should say **Policy fallback**. Do not claim an LLM was used unless the current run metadata confirms it.

Close by stating the boundaries: synthetic demo telemetry, optional OTLP/Prometheus adapters, a narrow scenario catalogue, heuristic confidence and no independent production validation.
