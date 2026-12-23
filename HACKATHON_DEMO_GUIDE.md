# TracePilot — 5-minute judge demonstration

## Before the demo

1. Start with `py ops_center.py` (Windows) or `python3 ops_center.py`.
2. Open `http://127.0.0.1:8787`.
3. Keep the **Known fault** and **Unknown cause** scenarios ready.
4. If demonstrating the optional LLM planner, configure its provider before starting the server. Otherwise explicitly show `Policy fallback`; do not imply a model was called.

## Run of show

### 0:00–0:40 — Problem and safety

"TracePilot is a read-only incident investigation agent. It does not restart services, roll back deployments or mutate production systems. It detects, investigates and explains."

Point to the read-only badge and agent pipeline.

### 0:40–1:20 — Detection

Choose **Live stream** and explain that the dashboard is receiving the local synthetic telemetry stream. Then choose **Known fault** to make the incident reproducible.

Show the symptom, affected service and observed metrics.

### 1:20–2:30 — Investigation

Show the Observer, Investigator, Analyst and Verifier stages. Open the evidence reading trace. Explain that evidence has provenance, timestamps, support and contradiction relationships.

If enabled, show whether the planner used `llm_assisted`; otherwise explain deterministic fallback honestly.

### 2:30–3:30 — Diagnosis

Show the verified candidate, competing causes, supporting evidence, confidence type and next step. Emphasise that the score is a heuristic, not a probability.

### 3:30–4:20 — Challenge the system

Choose **Unknown cause**, then **Lookalike**, **Contradictory** and **Missing data**. Demonstrate that a signal can be abnormal without a verified root cause. Explain why abstention is safer than false blame.

### 4:20–5:00 — Evaluation and architecture

Show the benchmark protocol and test command. Explain that the published numbers are synthetic engineering tests, not real-world accuracy claims. Close with the live OTLP and Prometheus integration points and the read-only boundary.

## Avoid these claims

- Do not say the model autonomously diagnoses all production failures.
- Do not call the heuristic score a probability.
- Do not call synthetic telemetry a live production integration.
- Do not claim zero false positives in real systems based on the synthetic benchmark.
- Do not claim that the optional LLM is active unless the dashboard shows `AI assisted` and the run metadata confirms it.
