# Judge Q&A

### What makes TracePilot agentic?
TracePilot separates observation, investigation, hypothesis ranking and independent verification. The investigator prioritises evidence and records each read. An optional constrained LLM planner can prioritise the order of already-collected evidence, but it cannot call tools or set a diagnosis. The deterministic verifier remains authoritative. In offline mode, deterministic policy is used and the dashboard says so.

### Is the whole system powered by an LLM?
No. The core detection, evidence validation, hypothesis scoring and final verification are deterministic and auditable. LLM assistance is optional and limited to evidence prioritisation. We deliberately keep the final verdict outside the model to reduce unsupported blame.

### What happens if the cause is not in the known hypothesis set?
TracePilot can return UNKNOWN, INCONCLUSIVE or ABSTAIN when no candidate has sufficient mapped support, evidence is missing, or signals conflict. The unknown-cause benchmark checks this open-world abstention behaviour with out-of-vocabulary evidence.

### How do you know the diagnosis is correct?
The system checks cause-specific metric conditions and an independent confirming signal, preserves provenance and timestamps, rejects stale or malformed readings, and checks contradictions. The synthetic benchmark measures behaviour on generated cases only. We do not claim production accuracy from it.

### Is confidence a probability?
No. It is an evidence-weighted heuristic score. It is labelled as not statistically calibrated. A probability claim would require calibration on an independent, representative, labelled dataset.

### Is it really read-only?
The investigation adapters query or receive telemetry; they do not have restart, rollback, deploy, database-write or configuration-write tools. The optional LLM only receives a minimised evidence index and returns an ordering of existing IDs. The OTLP receiver writes to TracePilot's own bounded in-memory telemetry store, not back to the sender. The local evidence-withdrawal demo creates a new local snapshot and does not alter source data.

### Does it connect to real platforms?
There is an OTLP/HTTP metrics receiver and an optional allowlisted Prometheus query adapter. The supplied demo data and dependency maps are synthetic. A complete real deployment still needs environment-specific traces, logs, change history, dependency topology and validation against the target platform.

### What happens if the model provider fails?
The planner falls back to deterministic evidence prioritisation. The verifier is independent of the model and still controls the verdict. Offline mode is the default.

### What is the biggest current limitation?
The canonical scenario catalogue is narrow and the confidence score is not calibrated on independent production incidents. The current LLM planner prioritises evidence already collected; it does not autonomously discover or create new source connectors. We state these boundaries explicitly.
