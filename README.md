# TracePilot · Level 1

**Autonomous, read-only, evidence-grounded incident investigation and counterfactual root-cause diagnosis.**

When a shipment dashboard falls behind, is the monitor stale, a database pool exhausted, or a filter silently dropping records? TracePilot detects sustained breaches, follows time-valid dependencies, tests competing hypotheses, replays counterfactual filter versions, and cites exact observations for every claim—leaving every operational decision to a human.

*IIT Madras FedEx SMART Center Hackathon 2027 (SHAASTRA 2027) · Repository: `https://github.com/vinitha-giri/TracePilot-Level1` (`main`)*

![Live shipment monitoring with a simulated incident](docs/screenshots/incident.png)

## Key Innovations

- **Counterfactual 2×2 replay & exact Shapley attribution:** Separates overlapping filter changes from input drift (`[[120, 35], [85, 0]]` → 85 rows filter + 35 rows input) and preserves order-sensitivity warnings when effects interact.
- **Automatic evidence withdrawal:** Drops individual sources (`Operation counters`, `Change history`, etc.) and re-runs the verifier locally so judges can verify that unsupported claims are cleanly removed.
- **Valid-time lineage & multi-period diagnosis:** Only edges active during the affected batch can mint citations; initiating and sustaining causes receive separate replay episodes.
- **Honest abstention & strict safety:** Returns `false_alarm`, `UNKNOWN`, `INCONCLUSIVE`, or `root_cause: null` when evidence is contradicted or missing. Read-only by construction—no remediation endpoints exist.

## Quick Start (One Command, Zero Dependencies)

**Requirements:** Windows/Linux/macOS with **Python 3.10+** (verified on CPython 3.13.12) and SQLite support. **No pip packages, API keys, or cloud services are required.**

```powershell
# Windows PowerShell (from repository root)
py -3.13 -B service.py
```

*(On Linux/macOS or non-Windows Python: `python -B service.py`)*  
Open **[http://127.0.0.1:8766/](http://127.0.0.1:8766/)** in your browser. Press `Ctrl+C` to stop.

## Dashboard Modes (5-Minute Walkthrough)

1. **Live monitoring** — 11-component simulated shipment platform (`seed 17`, `5×` clock). Inject a fault or let automatic scheduling trigger a sustained breach, inspect the autonomous report, withdraw *Operation counters*, and restore.
2. **Recorded demonstration** — Select **Joint contributors → Replay lab**. Inspect the `120 / 35 / 85 / 0` matrix, then withdraw *Change history* to observe honest abstention.
3. **New investigation** — Run **Changing root causes** (3, 4, or 5-read budget) to inspect initiating vs. sustaining factors and export JSON or standalone HTML.
4. **External telemetry** — Run **Synthetic profile lab → Inventory sync → Lookalike** to verify `UNKNOWN` abstention. Also accepts OTLP/HTTP JSON (`--otlp-port 4318`) and query-only Prometheus (`TRACEPILOT_PROMETHEUS_URL`).
5. **Generic JSON** — Click **Load example → Investigate bundle** to analyze unfamiliar systems (`orders-loader` → `PROBABLE_RCA`), inspect citations, masking, and export the review package.

## Input & Output Formats

| Path | Input Format | Output Format |
|---|---|---|
| **Shipment platform** | Live simulator, lab runs, or normalized JSON snapshot (≤256 KiB) | Schema-validated JSON ([`web/report.schema.json`](web/report.schema.json)) + standalone offline HTML |
| **Service profiles** | OTLP/HTTP JSON (`gauge`/`sum`), query-only Prometheus, or synthetic fixtures | Unified v1 JSON envelope + HTML review report (`VERIFIED`, `PROBABLE`, `UNKNOWN`, `INCONCLUSIVE`) |
| **Generic bundles** | Local JSON bundle (≤1 MB): `logs`, `metrics`, `changes`, `commits`, `tickets`, `health`, `traces`, `dependencies` | `PROBABLE_RCA` / `INCONCLUSIVE` JSON + Markdown review package |

*See [`examples/generic_sql_incident.json`](examples/generic_sql_incident.json) and [`prometheus_queries.example.json`](prometheus_queries.example.json).*

## Sample Investigation & Reproduction

```powershell
# Reproduce recorded Joint contributors replay (offline, seed 17)
py -3.13 -B -m tracepilot.demo --case joint --at 2026-12-17T12:00:00Z --seed 17 --tool-budget 5

# Analyze a generic JSON incident bundle
py -3.13 -B generic_investigator.py examples/generic_sql_incident.json

# Run all 363 distinct automated tests + both original regression suites
py -3.13 -B -S -m unittest discover
py -3.13 -B -m tests.regression profiles
py -3.13 -B -m tests.regression shipment

# Reproduce autonomous monitoring benchmark (72 trials, 288 windows)
py -3.13 -B -m evaluation.evaluate_monitor
```

## Optional AI & Environment Configuration

TracePilot defaults to **100% offline deterministic rules** (`0` AI calls, `0` tokens). Optional configuration variables (keep secrets outside Git):

- `TRACEPILOT_API_TOKEN` — optional Bearer/Basic auth token (≥16 chars) for the local server.
- `TRACEPILOT_OTLP_TOKEN` — optional auth token for the local OTLP receiver (`--otlp-port 4318`).
- `TRACEPILOT_PROMETHEUS_URL`, `TRACEPILOT_PROMETHEUS_QUERIES`, `TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS` — optional query-only Prometheus connection (HTTPS required for remote hosts).
- `GEMINI_API_KEY`, `TRACEPILOT_MODEL`, `--authorize-gemini-attempts 1|2` — optional, **synthetic-only** model planning (`compose-4` / `profile-order-1`), verified with mocks only; **not executed during offline demonstrations**. See [`docs/Usage.md`](docs/Usage.md).

## Controlled Evaluation Results

| Evaluation | Observed Result |
|---|---|
| Unified test suite & regressions | **363/363** distinct tests passed (**225/225** profile + **206/206** shipment) |
| Shipment replay (dev & robustness) | **9/9** dev & **44/44** robustness exact verdict/cause/proof (vs 6/9 & 32/44 without replay) |
| Autonomous monitor (72 trials / 288 windows) | **60/60** incident windows detected (100% recall), **60/63** precision (3 stale alerts dismissed), **54/54** exact root-cause sets, **6/6** abstentions, **63/63** recoveries, **0** duplicates |
| Runtime efficiency (offline) | **2.65 ms** mean diagnosis time, **252** total reads (mean 4.0), **0** AI calls, **0** target writes |

*These are controlled development and synthetic evaluation results—not hidden-test accuracy or production performance.*

## Known Limitations

- Rules cover documented shipment counters, 3 metric profiles, and keyword-based generic domains; unfamiliar mechanisms trigger abstention.
- Generic bundle correlation is capped at `PROBABLE_RCA` (never `VERIFIED`). Confidence scores are documented heuristics, not calibrated probabilities.
- OTLP receiver supports uncompressed OTLP/HTTP JSON `gauge` and `sum` points only.
- Regex-based masking reduces secret/PII leakage risk but cannot guarantee complete removal; review exports before sharing.
- Optional Gemini integration is tested with mock transports only (live model performance untested).
- Level 1 stops at diagnosis and human review packaging—no automatic remediation is implemented.

## Team Contributions

- **Vinitha Giri** (`vinitha-giri/TracePilot-Level1@b6987d8`): OTLP/HTTP & Prometheus adapters, metric-profile verification, generic JSON bundle investigator, secret masking/injection checks, and review package.
- **Vishwanath Venugopal** (`Gopal1909/Tracepilot@da163f0`): 11-component shipment simulator, autonomous monitoring, valid-time lineage, counterfactual replay & Shapley attribution, withdrawal explorer, and unified console.

## Documentation

- [Technical Design Document (4 pages)](docs/TracePilot-Design.pdf)
- [Presentation Deck](docs/TracePilot-Presentation.pdf)
- [Sample Inputs, Approval Packages & Reasoning Traces (7 cases)](docs/submission-examples/generated-outputs/INDEX.md)
- [Verification & Evaluation Details](docs/Verification.md)
- [Usage Declaration](docs/Usage.md)
