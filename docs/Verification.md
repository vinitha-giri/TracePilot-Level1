# Level 1 verification · 24 December 2026

## Source comparison

| Area | [Vinitha’s implementation](https://github.com/vinitha-giri/TracePilot-Level1/tree/b6987d8) | [Venugopal’s implementation](https://github.com/Gopal1909/Tracepilot/tree/da163f0) | Unified branch |
|---|---|---|---|
| Inputs | OTLP/HTTP, Prometheus, profiles, generic bundles | Shipment simulator, normalized snapshots | One console distinguishes external data, live simulation, fresh runs and recordings |
| Investigation | Signal rules, contradiction checks, evidence ranking | Autonomous detection, valid-time lineage, hypothesis revision, replay | Specialist verification with a shared citation, provenance, safety and usage record |
| Review | Approval package, telemetry history | Interactive graph, timelines, withdrawal, exports | Frozen evidence for rechecking, recovery history and local downloads |
| Reliability | Profile fixture coupling risk | Windows HTTP resets on rejected requests | Separate fixtures, bounded request consumption before rejection, shared planner allowance |

The original sources remain at the linked revisions. Root compatibility modules forward shared imports to `tracepilot/`. Removed historical reports remain in source history. The older `ops_center.py` entry point serves the same console on port 8787. Use a fresh private `TRACEPILOT_HISTORY_DIR` if enabling persistence. Old records may lack snapshot timestamps. History defaults to memory.

## Regression and interaction checks

On Windows 11, the original profile suite passed 225/225. The original shipment suite passed 205/206 on each of two runs with a Windows socket abort on different rejected requests. The integrated suites passed **225/225** and **206/206**. Seven overlapping modules contained 90 shared tests with equivalent assertions. The union plus 13 bundle safety and nine integration tests passed **363/363** from a clean export. Imports and fixture paths follow the unified layout.

```powershell
py -3.13 -B -m tests.regression profiles
py -3.13 -B -m tests.regression shipment
py -3.13 -B -S -m unittest discover -v
```

Headless Chrome passed fresh and uploaded runs, the live 11-node map, concurrent incidents, archive and recovery, recorded playback, counterfactual cells, withdrawal and restoration, citation navigation, file upload, loopback telemetry and HTML, JSON and Markdown exports. Layout checks included widths of 320, 390, 820 and 1440 pixels. Schema and browser checks covered 54 HTML files, 330 views and 11,793 citation clicks.

[Monitor](screenshots/incident.png) · [Diagnosis](screenshots/overview.png) · [Replay](screenshots/replay.png) · [OTLP](screenshots/otlp.png) · [Mobile bundle](screenshots/bundle-mobile.png)

## Results by method

| Evaluation | Observed result |
|---|---|
| Shipment development and robustness, five reads | Exact verdict, cause and proof on 9/9 and 44/44. Disabling replay gave 6/9 and 32/44 |
| Autonomous monitor, 24 conditions × seeds 17, 91 and 453 | 288 windows, 60 true positives, 225 true negatives, three false alerts, zero misses. Precision 95.2%, recall 100%, mean detection 14 simulated seconds |
| Monitor investigation | Direct measurements dismissed all three stale alerts. 54/54 attributable roots, 6/6 correct abstentions, 63/63 recoveries, no duplicate openings. 252 tool reads in 63 reports |
| Profile stream and written cases | 48 true positives and 12 true negatives on 60 samples. Eight of eight written cases matched |
| Profile support gate, seed 2026 | 600 constructed cases. Verified 150/150 clean, 93/150 moderate, 15/150 severe and 0/150 unknown. Precision 1.00, recall 0.5733, F1 0.7288. This isolates the gate |
| Generic development and holdout | Clear cases 7/7 and 9/10 with one abstention. Ambiguous cases 5/5 and 5/5 abstained. One false alarm dismissed |
| Adversarial development and fresh | Clear cases 5/5 and 8/8. Ambiguous cases 8/8 and 10/10 abstained. One false alarm dismissed |
| Benign fresh and probe | 6/6 and 6/6 abstained |

These are visible, controlled fixtures. The denominators differ. Generic scores measure domain matches. Production accuracy, unseen organizer data and real model performance remain untested.

```powershell
py -3.13 -B holdout_benchmark.py
py -3.13 -B benchmark_stream.py
py -3.13 -B evaluate_cases.py eval_cases_example.json
foreach ($set in 'eval_dev','eval_holdout','adversarial_dev','adversarial_fresh','benign_fresh','benign_probe') { py -3.13 -B evaluate_generic.py "examples/$set.json" }
py -3.13 -B -m evaluation.evaluate_monitor
py -3.13 -B -m evaluation.evaluate --export-dev --reports
py -3.13 -B -m evaluation.evaluate --suite robustness --export-dev --reports
py -3.13 -B dashboard.py
# Optional QA requires Playwright, Chromium or TRACE_CHROME pointing to Chrome, and jsonschema
py -3.13 -B -m tests.check_service
py -3.13 -B -m tests.check_monitor
py -3.13 -B -m tests.check_intake
py -3.13 -B -m tests.check_reports output/dashboard.html output/development/reports output/robustness/reports --schema --browser
```

## Level 1 review

- **Read-only boundary.** Investigation reads only permitted sources. Controls change the simulator alone. The report proposes human review. There is no operational action executor.
- **Autonomy.** A sustained breach starts an investigation of a frozen snapshot. Direct measurements can overturn an alert. Detectors track duplicates and recovery. External ingest and file investigations are operator initiated.
- **Reasoning.** Domain, severity, competing hypotheses, time-valid dependencies, counterevidence, missing data and evidence IDs accompany findings where supported. Generic analysis accepts logs, metrics, traces, changes, commits, tickets and dependencies. A probable association can still be wrong.
- **Generalization.** Lab selectors, fault labels and gold answers stay outside the shipment investigator. Profile rules use measured quantities and independent confirmation. Tests vary inputs and names, remove evidence and introduce contradictions. Supported metrics and mechanisms remain finite.
- **Privacy and reproducibility.** Strict input checks, escaped rendering, masking, offline defaults, budget tests with mocked providers, seeds, decision traces and usage records cover the tested paths. Redact sensitive inputs before use and review exports. Pattern masking cannot guarantee complete removal.
- **External fixtures.** Start with `py -3.13 -B service.py --otlp-port 4318` and run `py -3.13 -B send_sample_otlp.py` in another shell. Choose OTLP and Payment API. The sample lacks a confirming trace. Only uncompressed OTLP/HTTP JSON gauge and sum points are supported. For Prometheus set `TRACEPILOT_PROMETHEUS_URL` and `TRACEPILOT_PROMETHEUS_QUERIES` using [the example](../prometheus_queries.example.json). Remote hosts require HTTPS and `TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS`. Keep credentials outside Git.
- **Submission.** See the [organizer listing](https://api.unstop.com/hackathons/shaastra-fedex-hackathon-2027-iit-madras-1866058) and [usage declaration](Usage.md). The team must confirm eligibility, build history and submission links. This review cannot certify organizer acceptance.
