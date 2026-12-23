> Historical note from an earlier stage. Current facts: README.md, KNOWN_LIMITATIONS.md, FINAL_TEST_REPORT.md.

# Scope, limitations and next steps

This document is intentionally candid. It separates implemented behavior from capabilities that still require engineering or external authorization.

## Implemented in this submission

- A normalized freshness alert contract.
- A synthetic telemetry lab with repeatable scenarios.
- Bounded reads across metrics, lineage, runs, contracts and changes.
- A fixed allowlisted GET-only loopback probe.
- Temporal and graph checks, malformed-evidence quarantine and duplicate-ID rejection.
- Hypothesis planning interface with strict response validation and independent verification.
- Evidence-linked incident, false-alarm, multiple-cause and insufficient-evidence outcomes.
- Conditional two-factor replay attribution, evidence-withdrawal checks and a local HTML report.
- Automated regression tests.

## Not yet implemented or not established

1. **Live platform integration:** no FedEx platform, Unstop service or organizer telemetry endpoint is connected. The lab is synthetic.
2. **Broad anomaly coverage:** the primary alert contract is freshness lag. Generic metrics, resource saturation, error-rate spikes and partial data loss need additional detectors and evidence policies.
3. **Production security:** the loopback demo probe is intentionally narrow. A real adapter needs approved identity, TLS, secret management, network policy, audit logging, tenant isolation and authorization tests.
4. **Confidence calibration:** confidence is a heuristic category. It is not a probability and has not been calibrated against an independent labeled dataset.
5. **Independent benchmark:** the documented nine-case results are development-fixture results. They do not establish generalization or superiority over an LLM baseline.
6. **Live model evidence:** optional provider code is present, but the supplied verification record reports zero live provider attempts. No claim of measured live-LLM performance is made.
7. **Operational scale:** concurrency, sustained throughput, queueing, distributed deployment, availability and production latency have not been load-tested.
8. **Causal limits:** graph reachability and replay calculations support bounded explanations under stated assumptions; they do not prove ownership, intent or that a proposed intervention would restore service.

## Highest-value next engineering steps

### P0 — before claiming a live integration

- Obtain explicit written authorization and a documented telemetry contract.
- Implement one read-only adapter with strict endpoint allowlists, TLS verification, authentication, response-size/time limits and schema validation.
- Add automated tests proving the adapter has no write verbs or write-capable client methods.
- Keep secrets out of source, prompts, logs and reports; use the approved secret manager.
- Demonstrate the same investigation against a controlled staging source before any production source.

### P1 — improve diagnosis coverage

- Add detectors for partial row loss, latency, error-rate and resource anomalies.
- Add trace/request IDs and explicit producer-consumer delivery evidence.
- Handle multiple concurrent alerts and time-windowed baselines.
- Preserve the current abstention behavior when evidence is contradictory or incomplete.

### P2 — prove performance

- Create independently authored and sanitized incidents, held outside the prediction environment.
- Pre-register metrics: incident precision/recall/F1, exact root-cause accuracy, false-blame rate, abstention quality, citation validity, read count, latency and cost.
- Compare deterministic, one-shot model and adaptive-agent approaches under equal budgets.
- Calibrate confidence and publish reliability plots / Brier score only after enough independent labels exist.

## Claims safe to make in a presentation

- “The local synthetic demonstration runs end-to-end.”
- “The investigator uses a bounded, allowlisted read-only probe.”
- “The planner's proposals are independently verified against evidence.”
- “The current regression suite passed 103 tests in the reviewed environment.”
- “The current development benchmark reports its results on nine known fixtures.”

Avoid saying “FedEx-integrated”, “production-ready”, “100% accurate”, “95% confidence” or “proven on real incidents” unless those statements become independently true and documented.

## Phase 2B update — adaptive agent pipeline now implemented

The following items from the earlier roadmap are now implemented in the local synthetic operations-center demonstration: separate Observer / Investigator / Hypothesis / Verifier components; adaptive evidence selection; evidence-linked competing-hypothesis scores; a verifier that can abstain; a live synthetic event feed; and GET-only investigation/event APIs. See `agentic.py`, `ops_center.py`, `test_agentic.py`, and `RELEASE_NOTES_LEVEL1_PHASE2B.md`.

The earlier limitations still apply where relevant: the three operations-center scenarios are synthetic and rule-mapped; there is no real external telemetry integration; the new agent roles are deterministic Python components rather than separately hosted LLMs; confidence remains an uncalibrated evidence-weighted heuristic; and the new scenario suite is not an independent holdout. The broader original Level 1 engine continues to include its separate nine-fixture exercises. Total current automated tests: **103 passed** in the reviewed environment.
