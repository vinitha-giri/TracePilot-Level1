# TracePilot architecture

## Authoritative diagnosis path

1. **Source adapters** provide synthetic stream observations, validated OTLP/HTTP metrics, or allowlisted Prometheus query results.
2. **Observer** validates the incident signal and determines whether the symptom is abnormal.
3. **Evidence normalisation** maps observations to typed evidence with source, timestamp, signal identity, support and contradiction references. Stale, future, wrong-unit, non-finite and out-of-range readings are excluded.
4. **Investigator** reads the available evidence and records a step-by-step trace. It keeps all candidate hypotheses in consideration until the verifier has enough information.
5. **Optional reasoning planner** can prioritise the order of already-collected evidence. It is offline by default. When enabled, it receives only an allowlisted minimised evidence index and can return only an ordering of existing evidence IDs. It cannot query sources, invoke tools, modify evidence or set a diagnosis. Invalid/unavailable output falls back to deterministic policy.
6. **Hypothesis analyst** ranks candidate explanations from evidence support and contradiction. A ranking is not a verdict.
7. **Independent deterministic verifier** applies evidence sufficiency and source-diversity rules. It can abstain; the model planner cannot override it.
8. **Supporting investigation checks** add change timing and other diagnostic context. They do not write to target systems.
9. **Run store and report** persist one immutable investigation snapshot for the dashboard and exported report.

## Read-only boundary

- The investigated-system adapters are query/ingest-only; no remediation API is defined.
- The OTLP receiver accepts telemetry into TracePilot's local bounded store; it does not write back to the collector.
- Dashboard methods other than the OTLP telemetry-ingest endpoint reject mutation requests.
- Evidence withdrawal is a local demonstration control that creates a new investigation snapshot; it does not withdraw evidence from the source system.

## Evidence and confidence

A VERIFIED result requires the symptom and cause-specific conditions to be observed, plus independent confirming evidence. Missing, conflicting, stale or unsupported signals lead to PROBABLE, INCONCLUSIVE or UNKNOWN outcomes. Confidence is an evidence-weighted heuristic, not a statistically calibrated probability. The benchmark does not calibrate it.

## Boundaries and limitations

The included service maps and canonical scenarios are illustrative. Prometheus and OTLP adapters do not by themselves establish complete end-to-end production coverage. The current planner prioritises evidence already collected; it does not dynamically create new source connectors. Live LLM planning is optional and must be explicitly configured. Production use requires independently labelled incident datasets, real trace/log/change integrations, authentication/TLS, operational monitoring and a formal security review.
