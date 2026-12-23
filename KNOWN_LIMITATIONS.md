# Known limitations — current release

## Scope

- The canonical incident catalogue covers three illustrative scenarios: payment latency, inventory freshness and checkout dependency errors.
- Demo telemetry, dependency maps, change events and confirming signals are synthetic unless the operator configures a live adapter.
- OTLP and Prometheus adapters are available, but a complete target-environment deployment with traces, logs, change history and topology has not been independently demonstrated.
- The current optional LLM planner reorders already-collected evidence; it does not dynamically discover new source systems or invoke arbitrary investigation tools.
- LLM planning is disabled by default. Offline deterministic policy is the default, and the UI reports which mode was used.

## Diagnosis and evaluation

- The final verifier is deterministic and uses domain-specific evidence rules. New incident classes require explicit schema, mappings and tests.
- Confidence is an evidence-weighted heuristic, not a calibrated probability.
- The published benchmark is synthetic and shares the declared scenario mechanism. It is not an independent real-world or production accuracy estimate.
- Unknown-cause benchmark cases test abstention when evidence has no mapping to the candidate set; they do not prove detection of every novel causal mechanism.
- Severe noise reduces coverage by design. An inconclusive result is preferable to unsupported blame.

## Operational hardening still required before production

- TLS, identity integration, role-based access and secret management appropriate to the deployment.
- Deployment-specific authentication and authorisation review for all source adapters.
- Real trace/log/change/topology connectors and source health monitoring.
- Clock-skew handling, richer trend baselines and broader anomaly detection.
- Independent labelled incident corpus, adversarial evaluation and statistical confidence calibration.
- Load, concurrency, resilience, dependency outage and browser compatibility testing in the target environment.

## Read-only statement

The project contains no remediation tool path. The optional planner can only order existing evidence IDs; the deterministic verifier controls the verdict. The OTLP endpoint ingests telemetry into TracePilot's own bounded store and does not write back to the sending system.

## Generic log investigator
- The 18-case fresh-wording file was used during rule development; after context filtering it is regression data, not an independent holdout. See `FRESH_WORDING_RECHECK.md`.
- The generic path still uses deterministic language cues; unfamiliar phrasing can be missed or misread. Independent evaluation is required.
- One log line plus an abnormal metric on the same component can still produce a probable candidate; evidence diversity does not prove causal independence.
- Attribution has not been established across a broad multi-component, real-world corpus.
