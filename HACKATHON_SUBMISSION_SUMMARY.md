# TracePilot — Level 1 submission summary

**One-line pitch:** TracePilot is a read-only agentic incident investigation workflow that detects abnormal telemetry, compares competing root-cause hypotheses, and produces a verifiable evidence trail with an explicit abstention path.

## Problem addressed

Traditional alerting identifies that a metric crossed a threshold. It often leaves responders to manually determine which service failed, what mechanism caused the failure, and which evidence supports the conclusion.

## What TracePilot demonstrates

- Abnormal-signal detection over a streaming synthetic telemetry environment.
- Optional OTLP/HTTP and Prometheus read-only data paths.
- Evidence validation for freshness, units, ranges, source and conflicting readings.
- A multi-stage Observer → Investigator → Hypothesis Analyst → Verifier workflow.
- Optional constrained LLM evidence prioritisation, offline by default; the deterministic verifier remains authoritative.
- Competing hypotheses, supporting and contradicting evidence, confidence type, and an explicit unknown/inconclusive result.
- Evidence withdrawal, repeatable scenario cases, immutable run snapshots, and a polished animated operations dashboard.

## Evaluation

The full automated test suite is run with `python -B -m unittest discover -v`. The synthetic benchmark is run with `python -B holdout_benchmark.py` and saved in `HOLDOUT_RESULTS.json`.

The benchmark uses 600 generated cases. With the conservative verifier gate (score ≥ 0.65, 3 independent supporting signals, margin ≥ 0.15, 2 evidence types and no material contradiction), the fixed-seed run reports 100% precision, 57.33% recall, 100% specificity and 72.88% F1 on this synthetic generator. Verification coverage is 62% under moderate noise and 10% under severe noise: the deliberate trade-off is to abstain rather than issue weakly supported blame. These are not production metrics or independent real-world accuracy estimates. See `BENCHMARK.md` and `HOLDOUT_RESULTS.json`.

## Read-only guarantee

TracePilot has no target-system remediation, restart, rollback, deploy, configuration-write or database-write capability. Source integrations are read-only queries or inbound telemetry ingestion. The optional LLM planner can only order existing evidence IDs and cannot determine the final verdict.

## Limitations stated honestly

- The main scenarios and telemetry stream are synthetic and domain-specific.
- Real trace, log, deployment and dependency data must be connected and tested in the target environment.
- LLM-assisted planning is optional and requires explicit provider configuration; offline policy is the default.
- Confidence is heuristic and not calibrated on an independent labelled dataset.
- Live lineage is not connected; the displayed dependency topology is illustrative, not measured.
- `/api/preflight` and the dashboard readiness panel report configured versus unavailable integrations without exposing secrets.
- The application is a hackathon prototype, not a production incident-management platform.
