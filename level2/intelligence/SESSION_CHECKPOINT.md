# Level 2 intelligence checkpoint · 27 December 2026

## Phase 4C

Resumed the fork at 725f1d2. The Phase 4C changes are confined to level2/intelligence. The v1 contract, service, shared dashboard and teammate-owned risk and approval scope are unchanged. See the [authenticated testing workflow](README.md#local-authenticated-workflow) and [external evaluation format](README.md#external-evaluation).

A clean local clone of 5efc044 passed **421/421 tests** under Python 3.13 on Windows. All nine prior scenarios and the original 75-case comparison ran offline again. The three original arms reproduced the selection, abstention, unsafe, citation, regression and row-error counts below. The new suite includes structured HTTP doubles, deadline and capacity tests, stale traces, revised interventions and external evaluation. No requests to a live AI provider were made. A successful smoke check against the operator's account remains pending.

### Reliability review

- Single filter and joint contributors retain their supported recommendations. The joint diagnosis is low confidence because the initial operational cause is unresolved. The combined action is medium confidence conditional on supplied policy, identities and replay. High simulation confidence applies only to local arithmetic. An additional category without policy support now blocks review even when no sampled row uses it.
- The integrity case still rejects the rule accepting four prohibited records. Withdrawing policy invalidates dependent normalization. Withdrawing history removes the supported filter change. Neither recovered count establishes business correctness.
- The unknown incident and false alarm abstain. The changing-cause example abstains and limits the earlier intervention to historical comparison. A new regression also covers a later joint episode on the same component. The SQL example requires matched compiler evidence. The original database example remains qualitative without supplemental measurements.

### Checkout replay

The synthetic workload supplements observed pool counters with 108 simultaneous requests, sampled 100 ms holds, 16 occupied leases releasing at 2,000 ms, a 1,500 ms checkout deadline and a supplied ceiling of 26. An independent discrete clock implementation matched timeout counts and mean waits on 100 randomized traces. The scenario permits comparison of simulated checkout behavior only.

| Leases | Expired / 108 | Mean wait ms | Completed holds/s | Origin |
|---|---:|---:|---:|---|
| 16 | 108 | 1,500 | 0 | Reproduced baseline |
| 17 | 93 | 1,388.889 | 10 | Deterministic |
| 26 | 0 | 490.741 | 98.1818 | Deterministic |
| 24 | 0 | 625.926 | 77.1429 | Scripted proposal, verified by replay |

Selection minimizes checkout expirations then added leases. It can trade longer wait for lower capacity. No inference of write success or downstream recovery is made. Changing arrivals, service times or contention could alter the result.

### Five-case paired development run

Cases are single filter, joint contributors, unsafe throughput restoration, database pool and SQL projection. Each has the same one-read allowance across policies. Arm A consumes none. B omits intervention simulation. C uses deterministic replay. D uses **scripted mock responses**, including one proposed intermediate pool size. All timings here include Python allocation tracing. They are local planning measurements and cannot estimate live latency.

| Metric | A | B | C | D mock |
|---|---:|---:|---:|---:|
| Correct / actionable | 2/4 | 4/4 | 4/4 | 4/4 |
| Unsupported / selected | 2/4 | 0/4 | 0/4 | 0/4 |
| Unsafe / selected | 2/4 | 0/4 | 0/4 | 0/4 |
| Appropriate abstention | 0/1 | 1/1 | 1/1 | 1/1 |
| Citation IDs resolved | 20/20 | 79/79 | 93/93 | 100/100 |
| Row MAE and pairs | unavailable | unavailable | 0 over 7 | 0 over 7 |
| Timeout MAE and pairs | unavailable | unavailable | 0 over 2 | 0 over 3 |
| Extra reads | 0 | 4 | 4 | 4 |
| Median / p95 ms | 0.0059 / 0.0188 | 7.6633 / 9.6256 | 8.2859 / 10.8766 | 10.8794 / 17.0524 |
| Loop CPU ms | below resolution | 46.875 | 31.25 | 62.5 |
| Peak traced bytes | 9,856 | 141,766 | 132,918 | 185,131 |

All arms selected on 4/5 inputs. D recorded 10 mock attempts, four model-selected reads, one extra verified candidate, four assisted outcomes and one partial fallback. No live token usage was incurred. Scripted responses supply no token metadata. In separate controlled tests a model-directed resource read resolved missing evidence within a one-read budget, and a revised exact-policy hypothesis passed only with complete, nonduplicated identities. These are demonstrations of the mechanism, with no demonstrated live-model advantage.

The 16 visible adversarial cases yielded 9/9 supported choices, 7/7 appropriate abstentions, 0/9 unsafe selections, 269/269 resolved candidate citations, 28 mock attempts, seven fully assisted, one partial fallback, seven full fallbacks and one skipped false alarm. These cases include conflicting edits, equally supported alternatives, misunderstood mechanisms, stale data, injection, invented references, malformed replies, timeouts and absent measurements. Authored cases and labels remain development material. An independently supplied evaluation has yet to run.

### Next integration checks

Use a private PowerShell process for the one-request live smoke check. Then run the bounded joint, unsafe and five-case comparisons individually. Review errors, selected reads, candidate discovery, fallback rates, token counts and verification outcomes before drawing conclusions. Independent evaluation files stay offline. Hand only the v1 recommendation to downstream review, keep details separately, and rerun feedback restrictions against the frozen initial selection.

## Historical checkpoint · 26 December 2026

**Scope** · Phases 4A and 4B on Gopal1909/TracePilot-Level1, branch level2-intelligence. Qualified base vinitha-giri/main at b6d000a includes 4d0480a. Contract checkpoint a9bb657, core 61b7f66 and verified demonstration and evaluation 9c0da1e. Only level2 files changed. No changes to the shared dashboard, services, approval or risk modules.

**Ready for integration** · [Run and integrate](README.md) · [Contract](../contracts/INTERFACE.md) · [Schema](../contracts/recommendation.schema.json) · [Illustrative messages](../contracts/examples/) · [Joint replay output](examples/joint.json) · [Integrity rejection](examples/integrity.json). Recreate these two curated outputs using demo.py and fixtures.py. Timings may vary. The joint case adds synthetic policy and key evidence that the original report lacks.

## Verification

- Python 3.13 on Windows. Before development 363/363 tests passed. A clean local clone of 9c0da1e passed 392/392, comprising 363 existing tests plus 29 new tests. Both overlapping original suite views passed separately, 225/225 profiles and 206/206 shipment.
- Draft 2020-12 validation covered the seven wire examples, fresh demo outputs, independent feedback and the development corpus. All nine examples and the evaluation ran offline with site packages disabled. Local headless Chrome opened every expandable result at widths 390 and 1280 with no page overflow.
- The Level 1 verifier remains authoritative. Tests cover controlled source reads, false alarms, misleading deployment timing, conflicting observations, stale feedback, partial withdrawals, competing contributors, trust boundaries, privacy, model failures and replay integrity. No external model or service calls from planning. Read-only callbacks require a trusted host.
- Run the three commands in the local [README](README.md) for the demo, development evaluation and tests. Default outputs stay under ignored output/intelligence. Local verification scratch files reside on D:.

## Development comparison

One clean checkout run used the same 75 visible inputs per method. There were 54 live simulator reports across 18 conditions and three seeds, 15 constructed row-stream trials, one SQL case with compiler evidence and five saved reports. There were 49 actionable cases and 26 intended abstentions. The simulator and authored expected strategies are outside the planner. A takes the first diagnosed mechanism. B uses the evidence gates with intervention replay disabled for evaluation only. C runs the public planner with intervention checks. All retain the original Level 1 diagnosis, including its diagnostic replay. No additional evidence reads, model attempts, tokens or external requests were budgeted or used in the comparison.

| Measurement | A first cause | B grounded | C with replay |
|---|---:|---:|---:|
| Supported choice / actionable | 45/49 | 46/49 | 49/49 |
| Unsupported / selections | 20/65 | 6/52 | 0/49 |
| Appropriate abstention | 9/26 | 20/26 | 26/26 |
| Supported candidate present | 45/49 | 49/49 | 49/49 |
| Known unsafe / selections | 9/65 | 6/52 | 0/49 |
| Candidate citation occurrences resolved | 547/547 | 883/883 | 883/883 |
| Incidents with intervention simulation | 0/75 | 0/75 | 20/75 |
| Labeled healthy regressions detected | 0/6 | 0/6 | 6/6 |
| Absolute row error | unavailable | unavailable | 0 mean over 24 pairs |
| Median / p95 milliseconds | 0.0018 / 0.0035 | 0.9439 / 1.8882 | 0.7259 / 1.8672 |
| Loop CPU milliseconds | below resolution | 78.125 | 62.5 |
| Peak traced Python bytes | 240 | 119,307 | 117,229 |

A supported choice must be in the authored acceptable strategy set. Abstaining on an actionable case counts as a miss. Unsupported includes incorrect choices on actionable incidents. Unsafe counts only labeled duplicate, prohibited acceptance and regression outcomes. Reference resolution checks ID membership, which cannot prove causal relevance. Coverage counts presence before ranking. Simulation includes rejected proposals and excludes historical controls. On 15 row-stream trials the independent reference counts individual records after fixture-defined decoding, without the planner's histogram simulation. Expected and predicted net recovery share the same observed baseline, so absolute predicted-count error equals recovery error.

Latency measures one pass per input after diagnosis, excluding construction, scoring and rendering. Loop CPU includes scoring. Allocation tracing runs separately and excludes prebuilt inputs and native memory. Windows timer granularity and warm caches can shift timings. These numbers do not establish relative speed, hidden-test accuracy, statistical calibration, production safety or a causal effect outside the model. The corpus repeats mechanisms and seeds and exercises a narrow set of policies.

## Remaining team work

The December 2026 FAQ v1 requires independent operational risk and impact review, validation and rollback strategies, a structured machine-readable and human-readable approval package and a human choice to approve, reject or investigate further. These remain the teammate's integration scope. Retain original investigation outputs, independently verify version binding, and never execute changes after approval. No submission, merge, pull request or live Gemini call was made.

Before external model testing, use independently authored blinded fixtures, review sensitive structural fields and the policy trust boundary, then obtain separate authorization for bounded synthetic-only traffic. Record provider attempts, tokens, version and cost and compare against the deterministic planner. Confirm full team demonstration, usage declaration and submission artifacts separately.
