# TracePilot · Level 2

TracePilot investigates an abnormal signal, compares repairs against retained evidence and asks a human to decide. **Approval records advice only.** The application has no remediation executor.

IIT Madras FedEx SMART Center Hackathon · SHAASTRA 2027 · [Official repository](https://github.com/vinitha-giri/TracePilot-Level1) (`main` · PR #3 merged at `5ad2f2f`, latest verified `main` `e648b88`)

## Start the dashboard

From the repository root on Windows, run

```powershell
py -3.13 -B service.py
```

Open [127.0.0.1:8766](http://127.0.0.1:8766/). The normal demo uses Python 3.13 with SQLite, offline rules and synthetic evidence. No keys, pip packages or cloud services are needed. On Linux or macOS use `python3.13 -B service.py`. Stop with Ctrl+C. A restart clears local review decisions.

![Review of five interventions for the same delayed shipment batch](docs/screenshots/level2-review.png)

## Five-minute judge demonstration

| Time | Show | What to check |
|---|---|---|
| 0:00–0:45 | **Live monitoring** → **Inject fault** with connection pool exhaustion | Watch the simulated breach trigger investigation. Open **Review remediation** on the completed incident. Counters alone cannot establish a safe pool size. |
| 0:45–1:40 | **Recorded demonstration** → **Joint contributors** → **Replay lab** | The monitor reports a 15-minute lag. The batch produced 0 of 120 rows. Compare previous and current inputs under both filters. |
| 1:40–2:35 | **Review remediation** → **Compare** | Restoring only the filter predicts 85 rows. Normalizing aliases and restoring the filter predicts 120. Inspect the synthetic policy and batch identity evidence under **Evidence**. |
| 2:35–3:25 | **Risk & impact** → **Plan** | Follow the link from normalize to shipment_view. Explain high risk, low action confidence, the healthy-batch check, untested delivery and owner rollback prerequisites. |
| 3:25–4:10 | Enter a reviewer alias, confirm the checks, choose **Approve** and export **JSON** and **HTML report** | **Activity** shows the decision and usage. Withdraw the synthetic policy in **Evidence**. The old decision is invalidated and approval closes. |
| 4:10–5:00 | Use the review selector for **Unsafe full recovery** and **Database pool exhaustion** | Reject the ten-row repair that admits four unintended rows. Request further investigation when 108 simulated timeouts fall to zero but integrity and write success remain unknown. |

Each example is a separate investigation. The review selector also covers a single configuration regression, changing causes, false alarms, unknown incidents and a SQL projection mismatch. Restart the local service to repeat the demonstration with a blank review history.

[Review guide, FAQ assessment and package fields](docs/Level2.md) · [Diagnosis](docs/screenshots/level2-diagnosis.png) · [Risk](docs/screenshots/level2-risk.png) · [Unsafe repair](docs/screenshots/level2-unsafe.png) · [Queue simulation](docs/screenshots/level2-pool.png) · [Decision history](docs/screenshots/level2-approved.png) · [Mobile](docs/screenshots/level2-mobile.png)

## Investigation modes

1. **Live monitoring** — 11-component simulated shipment platform (`seed 17`, `5×` clock). Inject a fault or let automatic scheduling trigger a sustained breach, inspect the autonomous report, withdraw *Operation counters*, and restore.
2. **Recorded demonstration** — Select **Joint contributors → Replay lab**. Inspect the `120 / 35 / 85 / 0` matrix, then withdraw *Change history* to observe honest abstention.
3. **New investigation** — Run **Changing root causes** (3, 4, or 5-read budget) to inspect initiating vs. sustaining factors and export JSON or standalone HTML.
4. **External telemetry** — Run **Synthetic profile lab → Inventory sync → Lookalike** to verify `UNKNOWN` abstention. Also accepts OTLP/HTTP JSON (`--otlp-port 4318`) and query-only Prometheus (`TRACEPILOT_PROMETHEUS_URL`).
5. **Generic JSON** — Click **Load example → Investigate bundle** to analyze unfamiliar systems (`orders-loader` → `PROBABLE_RCA`), inspect citations, masking, and export the review package.

6. **Remediation** opens the review desk. Each investigation mode also links to **Review remediation**. Evidence, decisions and exports stay tied to the selected investigation. The service keeps up to 32 reviews in memory. Export before restarting or opening many new cases.

## Input & Output Formats

| Path | Input Format | Output Format |
|---|---|---|
| **Shipment platform** | Live simulator, lab runs, or normalized JSON snapshot (≤256 KiB) | Schema-validated JSON ([`web/report.schema.json`](web/report.schema.json)) + standalone offline HTML |
| **Service profiles** | OTLP/HTTP JSON (`gauge`/`sum`), query-only Prometheus, or synthetic fixtures | Unified v1 JSON envelope + HTML review report (`VERIFIED`, `PROBABLE`, `UNKNOWN`, `INCONCLUSIVE`) |
| **Generic bundles** | Local JSON bundle (≤1 MB): `logs`, `metrics`, `changes`, `commits`, `tickets`, `health`, `traces`, `dependencies` | `PROBABLE_RCA` / `INCONCLUSIVE` JSON + Markdown review package |

*See [`examples/generic_sql_incident.json`](examples/generic_sql_incident.json) and [`prometheus_queries.example.json`](prometheus_queries.example.json).*

The Level 2 review adds a revision-bound approval package with evidence, competing candidates, measured and simulated outcomes, impact, validation, rollback and decision history. Its [JSON and printable HTML](docs/Level2.md) can be downloaded while the review is current.

## Sample Investigation & Reproduction

```powershell
# Reproduce recorded Joint contributors replay (offline, seed 17)
py -3.13 -B -m tracepilot.demo --case joint --at 2026-12-17T12:00:00Z --seed 17 --tool-budget 5

# Analyze a generic JSON incident bundle
py -3.13 -B generic_investigator.py examples/generic_sql_incident.json

# Run all tests, then run the original overlapping regression suites separately
py -3.13 -B -m unittest discover
py -3.13 -B -m tests.regression profiles
py -3.13 -B -m tests.regression shipment

# Reproduce autonomous monitoring benchmark (72 trials, 288 windows)
py -3.13 -B -m evaluation.evaluate_monitor
```

The full suite includes optional contract checks using `jsonschema`. The browser regression uses Playwright and Chrome. These are test-only dependencies. See [verification instructions](docs/Level2.md#verification).

## Optional AI & Environment Configuration

TracePilot defaults to **100% offline deterministic rules** (`0` AI calls, `0` tokens). Optional configuration variables (keep secrets outside Git):

- `TRACEPILOT_API_TOKEN` — optional Bearer/Basic auth token (≥16 chars) for the local server.
- `TRACEPILOT_OTLP_TOKEN` — optional auth token for the local OTLP receiver (`--otlp-port 4318`).
- `TRACEPILOT_PROMETHEUS_URL`, `TRACEPILOT_PROMETHEUS_QUERIES`, `TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS` — optional query-only Prometheus connection (HTTPS required for remote hosts).
- `GEMINI_API_KEY`, `TRACEPILOT_MODEL`, `--authorize-gemini-attempts 1|2` — optional, **synthetic-only** model planning (`compose-4` / `profile-order-1`), tested with mock transports in automation. See [Level 1 usage](docs/Usage.md).

The [Level 2 planning lab](level2/intelligence/README.md) supports structured model proposals for named synthetic examples. The dashboard performs offline remediation planning. **Activity** shows the preserved authenticated Gemini comparison separately from the current review.

## Controlled Evaluation Results

The saved five-case Phase 4C comparison found **equal measured outcomes** for offline and assisted planning. Both supported 4/4 expected recommendations, made 0/4 unsafe selections, abstained correctly in 1/1 case and resolved 93/93 citations. The assisted run recorded nine attempts, eight structured replies, one HTTP 503 and 3,571 known tokens. The failed attempt has unknown usage. No additional discoveries or model-selected reads were measured. These were planner results before independent risk review. [Usage and latency breakdown](docs/Level2.md#historical-gemini-usage).

| Evaluation | Observed Result |
|---|---|
| Unified Level 2 suite | **490/490** passed on `main` (`e648b88`, including PR #4 approval tests); **474/474** on PR #3 (`5ad2f2f`, comprising 421 existing, 26 teammate, and 27 integration tests) |
| Original regression suites | **225/225** profile and **206/206** shipment, with overlap |
| Shipment replay (dev & robustness) | **9/9** dev & **44/44** robustness exact verdict/cause/proof (vs 6/9 & 32/44 without replay) |
| Autonomous monitor (72 trials / 288 windows) | **60/60** incident windows detected (100% recall), **60/63** precision (3 stale alerts dismissed), **54/54** exact root-cause sets, **6/6** abstentions, **63/63** recoveries, **0** duplicates |
| Runtime efficiency (offline) | **2.65 ms** mean diagnosis time, **252** total reads (mean 4.0), **0** AI calls, **0** target writes |

*These measurements cover controlled development and synthetic evaluations. Performance on unseen incidents and production systems is unknown.*

## Known Limitations

- Rules cover documented shipment counters, 3 metric profiles, and keyword-based generic domains; unfamiliar mechanisms trigger abstention.
- Generic bundle correlation is capped at `PROBABLE_RCA` (never `VERIFIED`). Confidence scores are documented heuristics, not calibrated probabilities.
- OTLP receiver supports uncompressed OTLP/HTTP JSON `gauge` and `sum` points only.
- Regex-based masking reduces secret/PII leakage risk but cannot guarantee complete removal; review exports before sharing.
- Only synthetic review examples provide independent policy attestations, batch identities or full checkout traces through the dashboard. External inputs cannot supply their own approval flags or trusted supplements.
- Local aliases are self-reported. Decisions persist only in the bounded service session and exported reports. A human decision grants no permission to execute.
- Model assistance may fail or fall back. Five historical cases cannot establish general accuracy or a benefit over offline planning.

## Team Contributions

Level 2 combines the remediation planner, counterfactual and queue simulations and assisted-planning lab from `Gopal1909/level2-intelligence` with the independent risk, impact, validation, rollback and approval modules from `vinitha-giri/level2-approval`. Both histories are retained. The unified branch connects them to the shared service, dashboard and end-to-end checks.

Original Level 1 contributions follow.

- **Vinitha Giri** (`vinitha-giri/TracePilot-Level1@b6987d8`): OTLP/HTTP & Prometheus adapters, metric-profile verification, generic JSON bundle investigator, secret masking/injection checks, and review package.
- **Vishwanath Venugopal** (`Gopal1909/Tracepilot@da163f0`): 11-component shipment simulator, autonomous monitoring, valid-time lineage, counterfactual replay & Shapley attribution, withdrawal explorer, and unified console.

## Level 2 submission package (Final)

- [Level 2 Submission Index](docs/level2-submission/INDEX.md)
- [Technical Design Document — Level 2 (4 pages)](docs/level2-submission/TracePilot-Technical-Design.pdf)
- [Usage Declaration — Level 2 (PDF)](docs/level2-submission/TracePilot-Usage-Declaration.pdf) · [Markdown](docs/level2-submission/TracePilot-Usage-Declaration.md)
- [Sample Incident Inputs (7 paired scenarios)](docs/level2-submission/sample-inputs/INDEX.md)
- [Generated Approval Packages (JSON & script-free HTML), Diagnoses & Decision Traces (7 cases)](docs/level2-submission/generated-outputs/INDEX.md)
- [Interactive Review Guide, FAQ Assessment & Package Fields](docs/Level2.md)

*Large demonstration videos are distributed outside Git.*

## Level 1 documentation (Archived Baseline)

- [Technical Design Document (4 pages)](docs/TracePilot-Design.pdf)
- [Presentation Deck](docs/TracePilot-Presentation.pdf)
- [Sample Inputs, Approval Packages & Reasoning Traces (7 cases)](docs/submission-examples/generated-outputs/INDEX.md)
- [Verification & Evaluation Details](docs/Verification.md)
- [Usage Declaration](docs/Usage.md)
