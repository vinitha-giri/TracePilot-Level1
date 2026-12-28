# TracePilot Level 2 review guide

The default workflow runs on loopback. Start it with `py -3.13 -B service.py` and open [the console](http://127.0.0.1:8766/). Follow the [five-minute demonstration](../README.md#five-minute-judge-demonstration) for a repeatable path through the gate.

## From an abnormal signal to review

1. **Investigate.** The monitor detects sustained breaches in its synthetic platform. Manual and recorded shipment cases use alert, metric, lineage, run, change, resource and contract evidence as available. Metric profiles support synthetic, OTLP and query-only Prometheus inputs. Generic JSON uses bounded local analysis. The operator controls simulation separately.
2. **Freeze.** The local service resolves a report by its server-held reference. The browser cannot submit a trusted handoff, policy, reviewer status, model choice or risk rating. A generic review retains a structural projection of the already analyzed report. Free-text descriptions and log origins are omitted.
3. **Verify.** The planner recomputes support from retained evidence. A generic correlation alone cannot justify an operational repair. Observations that are missing, contradictory or withdrawn can remove support. A historical episode can explain an initiating fault without fixing a later sustaining fault.
4. **Compare.** The engine tests alternatives against the same snapshot. Historical replay isolates a factor. Simulated results depend on explicit assumptions. Estimated values are conditional. Unvalidated advice has no demonstrated recovery. Unknown values stay unknown. A higher projected row count cannot compensate for an integrity failure.
5. **Screen.** The independent assessor checks risk factors and traverses only evidenced dependency edges. Feedback can downgrade or disqualify. The pipeline applies feedback to the frozen proposal and its bound queue measurements, then reassesses. It never asks a model to regenerate that proposal. [Review pipeline](../level2/integration/review_pipeline.py) also accepts a trusted assisted run through `review_frozen`.
6. **Decide.** Use an alias beginning with a letter and containing 2–24 letters, numbers, underscores or hyphens. Inspect the policy, run and assumptions before checking the precondition box. Only a unique, eligible, supported top candidate can advance. A reviewer cannot waive failed validation, gaps required by the candidate, unresolved references, risk disqualification or contradictory evidence. A high risk label can reduce action confidence. Critical risk blocks approval.
7. **Export.** Choose JSON or HTML report. Review exports are local downloads. The standalone HTML is printable and script-free. The existing Level 1 reports and diagnosis notes remain available separately.

## Reading the cases

| Case | Evidence and expected behavior |
|---|---|
| Joint contributors | Recorded shipment investigation with a synthetic region policy and 120 row identities. Previous filter alone predicts 85 accepted rows. Canonicalization and restoration predict 120 with zero duplicates, zero unintended acceptances and one unchanged healthy batch. This does not verify delivery. |
| Configuration regression | A ten-row synthetic batch supports filter restoration after scope and policy review. |
| Unsafe full recovery | Restoring the previous filter accepts ten rows, including four outside the current policy. Reject it. The narrower alternative regresses a healthy batch. |
| Database pool exhaustion | A synthetic trace augments observed counters. The queue model reproduces 108 checkout expirations at 16 leases. It predicts 93 at 17 leases and zero at 26. Contention and commit integrity are unknown, so independent risk blocks approval. |
| Changing causes | The initiating configuration failure and sustaining input shift are separate episodes. A historical control cannot fix both. |
| Unknown and false alarm | Inconclusive evidence and a disproven alert have different explanations. Both withhold a remediation. |
| SQL projection | A synthetic compiler trace identifies a mismatched column. The transformation change remains unvalidated and cannot be approved. |

A reviewed synthetic supplement is shown as **Synthetic** in Evidence. The recorded joint case receives its supplement only when the entire bundled report matches the corresponding fixture. Uploads, live runs and the ordinary generic example receive no such enrichment. A live saturation incident can therefore show fewer alternatives than the separate synthetic queue example. The application does not infer a consumer policy from frequencies or manufacture a session trace.

## Approval package

The [recommendation schema](../level2/contracts/recommendation.schema.json) and [handoff guide](../level2/contracts/INTERFACE.md) define the internal, unexecuted 1.0 recommendation. The service exports an enriched `tracepilot-approval/1.0` JSON object. The printable report summarizes the same revision.

| Field | Meaning |
|---|---|
| `title`, `origin`, `signal`, `generated_at` | Investigation label, source, alert or profile and review generation time. Incident and simulation time may differ from review time. |
| `binding`, `review_number` | Incident, investigation, recommendation, snapshot and revision identifiers, plus a session sequence. Hashes detect changes. They do not authenticate reviewers. |
| `incident`, `diagnosis` | Domain, severity, affected components, findings, confidence, contributors, competing hypotheses, episodes when available, uncertainty, missing observations and contradictions. |
| `evidence_catalog`, `timeline` | Retained observation IDs, typed facts and timestamps. The timeline orders dated records. Untimed supplements stay in the catalogue. |
| `recommendation_state`, `selected_candidate` | Selection, action confidence or reason for abstention. Null selection blocks approval. |
| `candidates[]` | Recommendation and target, proposed change, rationale, assumptions, scope, references, validation, disposition and rank. Each has a separate risk assessment, downstream impact, validation plan and rollback plan. |
| `measurements`, `decisions` | Replay matrices, queue baselines and interventions where supported, and the planner's decision trace. Row and timeout counts are conditional on the tested inputs. |
| `initial_assessment`, `restrictions_applied`, `assessment`, `assessment_digest` | Initial risk factors, independent restrictions, final risk results and the binding used for decisions. |
| `human_review`, `history[]` | Readiness, blockers, precondition confirmation and recorded status. Decisions include alias, UTC timestamp, exact binding, evidence references, current state and any invalidation time. |
| `withdrawn_refs`, `invalidated_ids` | Excluded evidence and prior proposals that lost support. |
| `investigation_usage`, `planning_usage`, `review_usage` | Available investigation reads and model usage, planning counters, and total review timing including planning. CPU is process time. Peak memory is unmeasured for interactive reviews. Offline provider cost is zero. |
| `safety`, `limitations` | Read-only guarantees and scope limits. No proposal or rollback is applied. |

The service accepts same-origin JSON on `POST /review` with the dashboard header. It resolves evidence locally. Versioned decisions and exports are checked under a lock. An expired or changed version returns HTTP 409. A duplicate cannot replace a recorded decision. A withdrawal triggers a new review. Restoring observations never reactivates an old approval. Decisions of `approve`, `reject` and `request_investigation` are terminal for that review revision. A request for investigation records the handoff to an engineer. It does not initiate remediation.

Reviews are process-local and bounded to 32 recent cases. A restarted service or evicted case requires fresh review. The optional Level 1 run archive is separate. This is a demo decision log with self-reported aliases. Production use would require authenticated reviewers, durable access-controlled history and organization-specific validation policies.

## Historical Gemini usage

[Recorded aggregates](../level2/integration/phase4c-summary.json) come from previously authenticated `gemini-3.5-flash-lite` runs on synthetic examples. The Activity tab displays the five-case comparison separately from the current offline review. No new provider requests were made during integration.

| Saved run | Attempts | Reported input | Reported output | Known tokens | Missing totals |
|---|---:|---:|---:|---:|---:|
| Smoke | 1 | 274 | 50 | 324 | 0 |
| Joint | 2 | 829 | 147 | 976 | 0 |
| Unsafe | 2 | 650 | 145 | 795 | 0 |
| Five-case comparison | 9 | 2,983 | 588 | 3,571 | 1 |
| All four separate runs | 14 | 4,736 | 930 | 5,666 | 1 |

The comparison received eight structured replies and one HTTP 503 with no usage metadata. Two cases were fully assisted, two partially assisted and one fell back entirely. The complete token sum remains null because the failed request has unknown consumption. Separate thinking counts and billed cost are unknown. The result and its usage sidecar describe the same calls and are counted once. With the original local receipts present, `py -3.13 -B -m level2.integration.historical` compares the published aggregates with both copies without invoking a provider. The private receipts are excluded from Git.

| Planner measurement | Offline C | Assisted D |
|---|---:|---:|
| Supported recommendations | 4/4 | 4/4 |
| Unsafe selections | 0/4 | 0/4 |
| Correct abstentions | 1/1 | 1/1 |
| Resolved candidate citations | 93/93 | 93/93 |
| Supplemental evidence reads | 4 | 4 |
| Additional model discoveries / model-selected reads | 0 / 0 | 0 / 0 |
| Median / p95 elapsed, ms | 7.68 / 12.82 | 3,059.42 / 12,420.29 |
| Run CPU time, ms | 46.875 | 265.625 |
| Peak traced Python bytes | 132,407 | 362,271 |

These development cases measured planner output before the independent risk gate. A supported suggestion can still be disqualified. There was no observed accuracy improvement with Gemini. The sample cannot establish production reliability or accuracy on unseen incidents.

## Official FAQ review

Reviewed against the supplied SHAASTRA 2027 Self-Healing Platform FAQ. This records project coverage, without claiming official certification.

| FAQ | Implementation and limits |
|---|---|
| Q4, Q49, Q59–60 | Signal, autonomous diagnosis, evidence timeline, hypotheses, uncertainty and affected components flow into a targeted proposal, alternatives, impact, validation and rollback. Cause confidence and action confidence are distinct. |
| Q50–58 | Investigation is read-only. Simulation controls are separate. Text is treated as data, suspicious evidence is flagged, and credentials and arbitrary commands have no role in the review API. All three human outcomes end without execution. Redact sensitive information before upload. Pattern masking cannot identify every confidential value. |
| Q61–65 | The UI supports a live demonstration and repeatable synthetic cases. The documented JSON package and standalone HTML share a review revision. |
| Q74–76, Q85 | Offline tests cover evidence changes, unknowns, malicious text, provider failure and adverse outcomes. No incident names are used to determine recommendations. Usage and failure counts remain visible. Generalization beyond documented mechanisms is unmeasured. |

## Verification

Run from the checkout root. Python 3.13 with `jsonschema` installed enables all contract checks. Browser automation additionally needs Playwright and an installed Chrome or Chromium executable. Neither is a dashboard runtime dependency.

```powershell
py -3.13 -B -m unittest discover
py -3.13 -B -m tests.regression profiles
py -3.13 -B -m tests.regression shipment
py -3.13 -B -m level2.integration.browser_check --chrome "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
```

The browser check starts an isolated loopback service on a temporary port. It follows the recorded diagnosis to approval, tests stale tabs, downloads and reopens reports, withdraws evidence, exercises rejection and investigation requests, and opens live, manual, uploaded, profile and generic reviews. It also checks responsive layouts from 320 to 1,440 pixels. Screenshots go to `output/browser-review` by default. The original regression suites overlap with discovery and each other.
