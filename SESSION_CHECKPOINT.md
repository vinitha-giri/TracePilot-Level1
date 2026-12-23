> Historical note from an earlier stage. Current facts: README.md, KNOWN_LIMITATIONS.md, FINAL_TEST_REPORT.md.

# TracePilot | Phase 2A complete

The working project is `D:\Projects\TracePilot` on local branch `main`. Baseline `c182bd9` contains the 45-test Level 1 prototype. The Phase 2A implementation, tests and documentation are in the commit containing this checkpoint. Run `git log -2 --oneline` to see both IDs. No remote or publication is needed.

## Current scope

- The simulator is the only component that writes to the synthetic pipeline. The investigator consumes a normalized alert and up to five read-only sources. No repair actions or Level 2 operations are available.
- [AUDIT.md](AUDIT.md) records failure cases, function references and the two-factor derivation. [EVALUATION.md](EVALUATION.md) defines public cases, private proofs, metrics and budgets. [README.md](README.md) contains setup, offline demonstrations and the separate one-request Gemini procedure for a later authorized session.
- Codex assisted with engineering, regression testing and documentation. Runtime tests used deterministic rules, mocked transports, scripted replies and loopback HTTP. No live API credentials, external inference, paid evaluation, billing setup, production data or independent holdout were used.

## Verification record

All generated commands, demos and scores used the installed Python 3.13.12 interpreter with bytecode disabled and temporary paths on D:. The standard-library test suite requires no pip install. The original files `test_investigator.py`, `test_lab.py` and `test_revision.py` are unchanged against the baseline.

| Check | Result |
| --- | --- |
| Baseline before Phase 2A | 45/45 tests passed |
| Initial audit on baseline | 11 probes, 7 failures, 3 errors, 1 pass |
| Original suite after changes | 45/45 passed |
| Complete suite after changes | 90/90 passed in 1.125 s |
| Additional final regression | Malformed histogram previously bypassed failed-run validation. Reproduced and fixed. |
| Offline demonstrations | All nine named cases, seeded blind, joint without replay and the scripted ranking example |
| Generated artifacts | 12 reports checked for required fields, data consistency and citation resolution. Zero provider attempts. |
| Local JavaScript harness | 62 views and 240 citation links exercised. No visual browser review. |
| Prediction and scoring CLIs | Both offline arms matched the in-process comparison apart from measured time. The external example in EVALUATION.md also passed. |

Baseline logs are in `output/phase2a`. Final logs are in `output/phase2a/final`, including `suite.txt`, `original.txt`, `histogram-before.txt`, `compare.json`, separate A and D_rules predictions and scorecards, demo paths, `ui-check.log` and `reports.log`. Generated artifacts stay outside version control. The latest `output/index.html` shows joint attribution. The scripted demonstration is in `output/scripted/index.html`.

### Results on the nine known development fixtures

The original evaluation scored 9/9 supported verdicts, 5/5 known single causes and 4/4 abstentions. Its abstention denominator included two false alarms and one supported joint case. The current scorer separates these categories, so the old and new abstention rates answer different questions.

| Measure | A, deterministic with replay | D_rules, deterministic without replay |
| --- | ---: | ---: |
| Detection precision, recall, F1 | 1.00, 1.00, 1.00 | 1.00, 1.00, 1.00 |
| True positives, false positives, false negatives | 7, 0, 0 | 7, 0, 0 |
| Correct false alarms | 2/2 | 2/2 |
| Supported verdicts | 9/9 | 9/9 |
| Exact diagnoses with proof | 9/9 | 6/9 |
| Supported single causes | 5/5 | 3/5 |
| Multi-cause precision, recall, F1 | 1.00, 1.00, 1.00 | undefined, 0, 0 |
| Joint contributors in one case | 2/2 | 0/2 |
| Valid citations / relevant citations | 48/48 and 48/48 | 34/34 and 34/34 |
| False blame | 0/9 | 0/9 |
| Appropriate abstention on insufficient evidence | 1/1 | 1/1 |
| Evidence reads plus alert reads | 33 + 9 | 36 + 9 |
| Median in-memory time per case | 0.82 ms | 0.63 ms |
| Provider attempts, tokens, estimated cost | 0, 0, USD 0 | 0, 0, USD 0 |

The comparison used seed 17 and alert time 2026-12-17T12:00:00Z. The original in-memory median was 0.85 ms. These short runs vary between executions and exclude startup, rendering and grading. They cannot establish a speedup. B, C and D have no live results. D_rules isolates replay from A and cannot estimate model benefit.

## Contributions and findings

- `engine.py` and `attribution.py` check temporal paths, competing failures, contradictory telemetry and replay consistency. The joint matrix gives 35 lost rows for input and 85 for configuration, with zero interaction. No unique operational cause was established.
- `investigation.py`, `planner.py`, `providers.py`, `probe.py`, `demo.py` and `smoke.py` implement the read budget, structured proposals and revision, temporary aliases, validation, independent review, request limits and explicit fallback. A four-read scripted test showed that a poorly chosen read can prevent diagnosis. The scripted drift example changed its initial configuration guess to input shift when the filter fingerprint stayed constant.
- `benchmark.py`, `single_prompt.py`, `scorecard.py` and `evaluate.py` separate prediction and grading. A real blind evaluation requires keeping the answer file off the prediction machine. `report.schema.json` and `view.html` expose typed diagnoses and quantified replay without a frontend redesign.
- New coverage is in `test_attribution.py`, `test_audit.py`, `test_providers.py` and `test_benchmark.py`. The source and artifact pattern scan found the original synthetic redaction sentinel in a test. No real credential was identified. Pattern scanning cannot guarantee absence of every secret.

## Next phase

Freeze independent sanitized cases and gold proof sets under separate custody. Include partial losses, concurrent faults, time-varying graphs and noisy measurements. Run A and D_rules first. After explicit authorization, use the one-attempt smoke procedure, then predeclare model comparison budgets and rerun B, C and D. Measure failure and fallback rates separately. Confidence remains heuristic, graph reachability does not prove delivery, and replay assumes a complete, deterministic categorical filter.

## Historical context

The earlier prototype grew from 28 to 45 tests. That session added joint and retry controls, independent alert and read adapters, evidence withdrawal, a bounded ranking protocol and the first development scorer. It also renamed the existing folder in place to TracePilot. Older offline results remain under `output/verification`. No official organizer interface was present during either review.
