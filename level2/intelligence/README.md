# TracePilot remediation intelligence

This Python 3.13 library takes Level 1 observations through verification, candidate generation, local replay, comparison and an advisory handoff. It has no action executor, network transport, deployment, approval store or write-capable target connector. Keep the original investigation, independent risk assessment, operational validation and rollback plans with the downstream human review package. Execution remains outside this workflow after human review.

## Run offline from the repository root

```powershell
py -3.13 -B -S -m level2.intelligence.demo
Start-Process .\output\intelligence\report.html
py -3.13 -B -S -m level2.intelligence.evaluate
py -3.13 -B -m unittest discover
```

The first command writes nine individual v1 handoffs and one standalone, script-free HTML report. The evaluation writes evaluation.json. Runtime uses the standard library and local Level 1 modules. Install jsonschema 4.18+ for the three schema-dependent tests. Running tests with -S hides site packages and skips those checks. No service, API key or live model is required.

## Integration

Use the [v1 contract](../contracts/INTERFACE.md). The following works from the repository root with jsonschema installed. The sample is the existing Level 1 database incident. Its proposed client-side concurrency change has no quantitative prediction.

```python
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from level2.intelligence import handoff_key, plan

schema = json.loads(Path("level2/contracts/recommendation.schema.json").read_bytes())
validate = Draft202012Validator(schema).validate
path = next(Path("docs/submission-examples/generated-outputs").glob("03-*/diagnosis-report.json"))
report = json.loads(path.read_bytes())
options = dict(incident_id="case-db", investigation_id="investigation-db")
initial = plan(report, **options)
validate(initial)
key = handoff_key(initial)
if key:
    candidate = next(c for c in initial["candidates"] if c["id"] == initial["selected_id"])
    print(candidate["target"], candidate["change"], candidate["risk_refs"])
```

For independent feedback, supply the complete list of restrictions on the original handoff. Here is a synthetic veto demonstrating the wire format.

```python
feedback = {
    "snapshot_id": initial["snapshot_id"],
    "base_revision": initial["revision"],
    "decisions": [{"candidate_id": initial["selected_id"], "effect": "disqualify",
                   "assessment_ref": "assessment-a"}],
}
revised = plan(report, **options, risk_feedback=feedback)
validate(revised)
assert handoff_key(revised) is None

withdrawn = plan(report, **options, previous=initial, withdraw=["resources"])
validate(withdrawn)
assert initial["selected_id"] in withdrawn["invalidated_ids"]
```

1. Keep the same trusted frozen inputs and stable incident and investigation IDs. Pass fresh observations explicitly with each replan. Preserve the Level 1 report and policy records under access control so every reference resolves.
2. Validate schema and run handoff_key on the latest trusted output. A null key stops routing. Compare every key field and the independent assessment version before using any prior review. Even when the same candidate survives, a changed key invalidates the old review. Treat malformed inputs, errors or stale feedback as a stop. Never fall back to a prior selection.
3. Feedback can only downgrade or disqualify. Recompute the initial unrestricted recommendation when evidence changes, then reassess it independently. Submit a complete fresh set of restrictions against that new revision. Do not carry earlier feedback across snapshots. Approval state belongs entirely to the downstream owner.
4. Pass previous and cumulative withdraw entries when testing sensitivity. Use exact source names, record IDs, policy IDs or policies. New investigation IDs start a separate history. Invalidated IDs describe previously eligible proposals that lost support. Compare full keys for edits to surviving proposals.

## Input boundary

- Shipment input accepts the full result of tracepilot.investigation.investigate with record=True, a diagnosis report, or a shipment unified envelope containing normalized JSON evidence details. Prefer the full result because a citation subset may omit competing evidence. observations may contain retained source lists or Level 1 source envelopes. It replaces the report's embedded observations. The engine reruns the original time-valid verifier or live multi-signal verifier. Duplicate IDs, malformed counters and incompatible times fail closed.
- Optional reader(source) is a trusted read-only function over the same frozen snapshot. Set read_budget from 0 to 6. Missing measurement, lineage, operation, rule, counter and contract evidence is requested as indicated by the unresolved mechanism. Never give callbacks write capabilities. Injected functions are trusted host code. Logs cannot choose tools. Each JSON input is capped at two million serialized characters, with source-specific Level 1 limits and a 32-episode cap.
- Profiles accept agentic investigation reports with observations, assessment.scenario and as_of in Unix seconds or observation ages. Freshness, conflicting signals, units, time alignment and independent confirmation are reassessed by signature.assess. No deployment inferred from timing. Generic reports remain investigative when they offer only correlations.
- For SQL projection failures a trusted supplemental observations.projection record must match the component, log_id and UTC timestamp, identify an undefined_column compiler error, and provide previous, current and delivered column lists and the missing_column. The older projection must be compatible and exactly the reported column absent from the new projection's inputs. See fixtures.sql for the complete synthetic supplemental format. No SQL is evaluated.
- For filters, policies is a list of independent, trusted attestations. Each must name a unique id, the exact affected run_id, component, field and permitted canonical values. Optional aliases map observed values to historically observed, permitted canonical values. Optional keys provides a complete category-to-list mapping of pseudonymous record identities matching current histogram counts. Optional reversible is a boolean attestation about the proposed edits for this batch. Supply it only when established for every edit. These records must come from trusted sources outside incident text. No authenticity proof is supplied by this library.
- Use opaque structural identifiers in the Level 1 vocabulary. Keep PII out of component names, policy names and category labels. Unstructured evidence is never echoed or sent to a model. Sensitive-looking identifiers are rejected or masked. Structural filters cannot recognize every confidential name. Treat all exports as private until inspected.

## Validation and selection

The Level 1 verifier matches the observed outputs and active filter fingerprints before recomputing the two-by-two experiment. This is conditional evidence of a mechanism. Without policy intent the planner withholds selection of a filter edit. Historical input is a comparison only. No operational recovery is inferred from replacing today's data with yesterday's.

The joint demo adds a synthetic region policy, a producer-confirmed SGP to SG mapping and synthetic identities to the original Level 1 histograms. With the observed zero-row failure, the previous rule passes 85 current rows. Historical input with the current rule passes 35. Normalization alone passes 35 but regresses the prior productive batch. Together normalization and rule restoration pass 120 in this local model. The integrity example recovers 10 rows and rejects the proposal because four are outside the supplied policy. Counts never prove complete correctness.

Checks cover category acceptance and transformations on up to 16 productive historical batches sharing the prior rule fingerprint and a continuous path. Identity duplication and unintended categories are measured where evidence permits. A pass applies only to sampled records and tested fields. Residual rows use the productive reference count. Volume shifts can also affect this gap. There is no end-to-end delivery, causal service recovery or future traffic model.

Evidence gates precede ranking. Unsupported mechanisms, unresolved contradictions, harmful regressions, integrity failures, nonpositive gains and disqualification cannot win. Only sustaining interventions can address a later diagnosed period. Independent incomparable targets and exact ties abstain. Eligible alternatives are compared lexicographically by external downgrade, integrity coverage, simulation availability, outstanding evidence, assumptions, residual deficit, edit count and demonstrated reversibility. Per-candidate rationale identifies the first distinguishing criterion. Diagnosis strength follows independent operation confirmation versus conditional attribution. Recommendation confidence is low for conditional unvalidated advice and at most medium for a replay with tested integrity. Simulation confidence concerns the local calculation only. No confidence is a calibrated probability.

## Extension and optional Gemini planning

Extend the source verifier with independently testable observations, then add a strategy in strategies.py or a pure simulator in replay.py. Add withheld, noisy, changed-name and contradictory cases independently of the planner. Avoid using simulator labels in runtime code. The demo and evaluation own their synthetic controls.

The optional mock_transport receives one bounded provider request containing only allowlisted strategy names. It can propose which intervention to check first via a single consider field. Provider errors and invalid replies fall back to deterministic comparison. No endpoint selection, live requests, model-written changes or tool commands are implemented. Before live testing, separately authorize a synthetic-only transport, enforce provider quotas and redaction, record model version and costs, and compare coverage, abstention and latency against this deterministic reference on new blinded incidents.

See [measured results and limitations](SESSION_CHECKPOINT.md).
