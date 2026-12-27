# TracePilot remediation intelligence

This Python 3.13 library takes Level 1 observations through verification, candidate generation, local replay, comparison and an advisory handoff. Its default path is offline. It has no action executor, deployment, approval store or write-capable target connector. The optional provider path only uses named synthetic examples. Keep the original investigation, independent risk assessment, operational validation and rollback plans with the downstream human review package. Execution remains outside this workflow after human review.

## Run offline from the repository root

```powershell
py -3.13 -B -S -m level2.intelligence.demo
Start-Process .\output\intelligence\report.html
py -3.13 -B -S -m level2.intelligence.evaluate
py -3.13 -B -m unittest discover
```

The first command writes nine individual v1 handoffs and one standalone, script-free HTML report. The evaluation writes evaluation.json. Runtime uses the standard library and local Level 1 modules. Install jsonschema 4.18+ for the schema-dependent tests. Running tests with -S hides site packages and skips those checks. No service, API key or live model is required.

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

Evidence gates precede ranking. Unsupported mechanisms, unresolved contradictions, harmful regressions, integrity failures, nonpositive gains and disqualification cannot win. Only sustaining interventions can address a later diagnosed period. Independent incomparable targets and exact ties abstain. Eligible alternatives are compared lexicographically by external downgrade, integrity coverage, simulation availability, modeled checkout timeouts, pool size for equal timeout counts, outstanding evidence, assumptions, residual deficit, edit count and demonstrated reversibility. Per-candidate rationale identifies the first distinguishing criterion. Diagnosis strength follows independent operation confirmation versus conditional attribution. Recommendation confidence is low for conditional unvalidated advice and at most medium for a replay with tested integrity. Simulation confidence concerns the local calculation only. No confidence is a calibrated probability.

## Extension and optional Gemini planning

Extend the source verifier with independently testable observations, then add a strategy in strategies.py or a pure simulator in replay.py. Add withheld, noisy, changed-name and contradictory cases independently of the planner. Avoid using simulator labels in runtime code. The demo and evaluation own their synthetic controls.

The original mock_transport interface is retained for compatibility. Use the Phase 4C lab below for structured planning. The public plan function stays deterministic and cannot disable validation.

## Phase 4C · Run without a credential

```powershell
Set-Location D:\TracePilot-Level1
py -3.13 -B -S -m level2.intelligence.lab pool
py -3.13 -B -S -m level2.intelligence.lab joint --mode mock
py -3.13 -B -S -m level2.intelligence.lab compare --mode mock
py -3.13 -B -S -m level2.intelligence.lab challenges --mode mock
```

The lab exports JSON under output/intelligence/phase4c. Each step and mode has a distinct filename. Repeating a step replaces that step's local export. Each single-case lab export contains result.recommendation, result.details and usage. Only result.recommendation is the shared v1 message. Result details include the checkout calculations and the model audit. File-based inputs are restricted to offline external evaluation.

## Local authenticated workflow

Google lists [gemini-3.5-flash-lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) with structured output support. The lab uses [generateContent](https://ai.google.dev/api/generate-content) with a strict response schema over the fixed Gemini HTTPS host. Access, quota and live response compatibility must be checked locally. Each live command explicitly authorizes its own maximum number of HTTP requests. Calls may incur provider charges. No automatic billing configuration or alternative model selection exists.

**1.** From a private PowerShell session, set the process-only environment variable with masked input. Child processes in this session can read it. Avoid transcripts, persistent environment settings and unrelated commands while configured.

```powershell
Set-Location D:\TracePilot-Level1
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Gemini credential' -AsSecureString)).Password
$model = 'gemini-3.5-flash-lite'
```

**2.** Run one structured generation as the availability check. This also tests connectivity. No extra metadata call is made. Require a successful exit and a passed smoke check. A successful live smoke records only model, timestamp, mode and success under availability.json. Further live commands require a successful smoke for the same model less than 30 minutes old. Recheck after changing credentials. A mock check cannot clear this gate.

```powershell
py -3.13 -B -S -m level2.intelligence.lab smoke --mode live --model $model --authorize-requests 1
```

**3.** Investigate the joint contributors with up to two requests. The first proposes hypotheses and chooses an evidence read. The second receives replay checks and can revise proposals.

```powershell
py -3.13 -B -S -m level2.intelligence.lab joint --mode live --model $model --authorize-requests 2
```

**4.** Run the unsafe filter case. Inspect the deterministic rejection even if the model proposes restoring all rows.

```powershell
py -3.13 -B -S -m level2.intelligence.lab unsafe --mode live --model $model --authorize-requests 2
```

**5.** Compare the five bundled cases under one shared maximum of ten provider requests. A smaller positive cap is allowed. The planner stops sending at exhaustion and records deterministic fallback for remaining cases. A–C stay offline. All four live steps together authorize at most 15 requests per complete sequence.

```powershell
py -3.13 -B -S -m level2.intelligence.lab compare --mode live --model $model --authorize-requests 10
```

**6.** Remove the process credential, then inspect the automatically exported comparison and per-request usage.

```powershell
Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
$dir = '.\output\intelligence\phase4c'
Get-Content "$dir\compare-live-usage.json" -Raw
(Get-Content "$dir\compare-live.json" -Raw | ConvertFrom-Json).result.summary.D
```

The default socket timeout is 20 seconds, configurable with --timeout from 1 to 60. Set --retries 1 for a single transient retry, disabled by default. A retry consumes the same per-case and global allowance and can use the revision slot. Safety stops, incomplete JSON, duplicate fields, unrecognized vocabulary, invalid parameters and function calls cannot authorize actions. HTTP errors, timeout, connection failure and invalid responses are reported without provider exception text. Unknown token counts are null. Token totals use provider metadata, including any reported thinking tokens. No model thoughts, credentials, raw responses or incident text are recorded by the provider adapter.

## How Phase 4C makes decisions

- Reverify the incident. Only named local synthetic cases may use the live path. The model receives normalized mechanism names, local fact handles, previous/current count matrices, permitted sources and bounded measurements. It cannot choose an endpoint or arbitrary tool. It returns constrained intervention, reason, evidence, method, missing evidence and challenge fields. Justifications are rendered from these fields to avoid exporting untrusted prose.
- Choose at most one supplemental read in the comparison. When the proposed source is absent or disallowed, the planner can use its deterministic priority within the same budget. The local API permits up to three reads with at most two planning stages. Record which reads came from the provider.
- Apply the local verifier and run fixed, isolated validation. Send numerical outcomes, dispositions and policy gaps for revision. Recheck new proposals, including an exact observed policy filter or a different pool capacity. Neither can bypass policy, evidence, historical regression, deadline or capacity checks. Retain independently supported alternatives. Model output cannot force selection, disqualification or approval.
- The audit distinguishes offline, mock and live transports. Outcomes are assisted, partial, fallback or skipped. Partial means only part of the planning exchange contributed. A syntactically valid proposal may still be rejected. Inspect the per-proposal evidence references, rejection reasons, read choices, provider calls and discoveries. The original model hint interface remains separate.
- Use level2.intelligence.assisted.restrict(recommendation, details, feedback) for frozen assisted outputs, including after a stochastic live run. This avoids paying for a new generation or relying on identical responses. Keep the trusted original details for the checkout ranking. The returned v1 message requires a fresh handoff key. Never apply an old review after evidence or selection changes.

## Quantitative checkout model

Use `from level2.intelligence import analyze`, then `message, details = analyze(report, workload=trace)`. See fixtures.workload for a synthetic example. A trace has an opaque id, component, batch, UTC at and counter_id matching the verified pool constraint. It supplies max_pool, observed timeouts, remaining releases_ms for each occupied lease, sorted arrivals_ms starting at zero, and a corresponding holds_ms service-duration sample for every request. All times are integer milliseconds relative to trace start. For timed-out requests, durations must be explicitly supplied from comparable service measurements or clearly declared synthetic inputs. Never infer these durations from an error counter.

The model checks observed saturation, server headroom, timing, identity, cardinality and agreement with observed timeouts. It simulates FCFS, fixed service durations, no retries and initially idle additional leases. Requests unable to acquire strictly before the checkout deadline expire without consuming a lease. Throughput counts completed holds until the last completion or expiration. It does not predict successful writes or downstream delivery. A missing or inconsistent trace leaves only qualitative guidance. The v1 row metrics remain null. Read details.queue for numeric timeout, wait, completion, duration and throughput comparisons. The recommendation describes the result in its existing expected_effect field.

## External evaluation

Prepare two local JSON objects keyed by identical opaque case IDs. The input side contains a Level 1 report under report and optional observations, policies, workload, withdraw, incident_id, investigation_id or available. The available inventory maps permitted source names to frozen evidence and excludes expected outcomes. The label side requires supported, an array of acceptable strategy names, empty for required abstention. Optional unsafe names explicitly label unsafe choices. Optional predicted_rows and timeouts are maps of strategy to independent nonnegative integer outcomes. For example, a label can be `{"batch-a":{"supported":["restore_filter"],"unsafe":["extend_filter"],"predicted_rows":{"restore_filter":10}}}`. Define labels and hold them separately before testing. No labels are supplied to the planner.

```powershell
py -3.13 -B -S -m level2.intelligence.lab external --inputs D:\evaluation\inputs.json --expected D:\evaluation\expected.json
```

The CLI accepts up to 500 cases, 8 MB per file and the standard per-case snapshot limit. It scores A–C offline after predictions finish. For a local scripted D arm, use comparison.compare_external(inputs, expected, mock_session=...) with a trusted in-memory Session test double. No live provider is allowed for external reports. Treat any untrusted file or custom transport as private and pre-redact inputs. These utilities support a separate evaluator. No independently authored or hidden set is bundled.

See [measured results and limitations](SESSION_CHECKPOINT.md).
