# TracePilot Level 2 — Final Usage Declaration

**Hackathon:** IIT Madras FedEx SMART Center Hackathon 2027 (SHAASTRA 2027)  
**Project:** TracePilot  
**Official Team Repository:** https://github.com/vinitha-giri/TracePilot-Level1 (branch `main`; PR #3 merged at `5ad2f2f85ae8d96275e4b77dcda52c0f5639a351`, latest verified `main` `e648b888114fafd1861975675e37a4a225a7e44c`)  
**Team Members:** Vishwanath Venugopal & Vinitha Giri  
**Declaration Date:** 29 December 2026  

> **Summary:** TracePilot defaults to **100% offline deterministic execution** (`0` AI calls, `0` tokens, `0` external requests, `$0` cost). Separately, four preserved historical runs against `gemini-3.5-flash-lite` (Phase 4C, synthetic examples only) recorded **14 attempts** (13 structured responses, 1 HTTP 503) and a **known partial subtotal of 5,666 tokens** (`4,736` input + `930` output). Complete lifetime token consumption remains **`null` / unknown** due to missing usage metadata on the failed HTTP 503 attempt, unreported thinking tokens, and the possibility of earlier unrecorded exploratory runs. No new external Gemini API calls were made during submission packaging.

---

## 1. Offline Investigation & Level 2 Review Runtime (Default Mode)

The unified application runs via pure Python 3.13.12 standard library modules + SQLite (`py -3.13 -B service.py`). No API keys, pip packages, or cloud services are required.

### 1A. Measured Level 2 `ReviewDesk` Scenarios (28 December 2026)

Generated directly from `level2.integration.desk.ReviewDesk` (`0` AI calls, `0` tokens, `$0` cost). Host: Windows 11, CPython 3.13.12, SQLite 3.50.4, 12 logical CPUs (`psutil 7.2.2`).

| Sample Scenario | Simulated Outcome (`demo-reviewer-1`) | Candidates | Evidence Records | Review Time (ms) | Traced Open (ms) | Traced CPU (ms) | Peak Python (bytes) | AI Calls / Tokens |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `01-configuration-regression` | `APPROVED` | 1 | 8 | 9.82 | 14.41 | 15.63 | 96,001 | 0 / 0 |
| `02-joint-contributors` | `APPROVED` | 5 | 8 | 37.04 | 50.70 | 62.50 | 244,146 | 0 / 0 |
| `03-unsafe-full-recovery` | `REJECTED` | 2 | 8 | 12.75 | 20.58 | 15.63 | 122,535 | 0 / 0 |
| `04-database-pool-exhaustion` | `INVESTIGATION_REQUESTED` | 4 | 9 | 16.55 | 29.67 | 15.63 | 207,935 | 0 / 0 |
| `06-unknown-insufficient-evidence` | `INVESTIGATION_REQUESTED` | 0 | 10 | 9.11 | 11.92 | 15.63 | 38,197 | 0 / 0 |
| `07-false-alarm` | `PENDING_VALIDATION` (open abstention) | 0 | 2 | 2.57 | 4.23 | 15.63 | 25,222 | 0 / 0 |

*Note:* Case `05-evidence-withdrawal-invalidation` runs the 3-step lifecycle on `example/joint` (approve → withdraw `region-policy` → restore), also with `0` AI calls, `0` tokens, and `$0` cost. Windows `process_time()` has ~15.625 ms tick resolution. Peak memory is unmeasured inside the interactive HTTP service; traced bytes come from isolated `tracemalloc` calls.

### 1B. Historical Offline Benchmarks

| Benchmark | Conditions | Tool Reads | AI / Tokens | Elapsed | CPU | Peak Traced |
|---|---|---:|---:|---:|---:|---:|
| Autonomous Monitor (`evaluation.evaluate_monitor`) | 24 conditions × seeds `[17, 91, 453]` (72 trials, 288 windows, 63 reports) | 252 (mean 4.0) | 0 / 0 | 0.80 s total (2.65 ms mean) | 780 ms | 2.06 MiB |
| L2 Dev Comparison (`level2.intelligence.evaluate`) | 75 cases (Arm C deterministic + replay) | 0 extra | 0 / 0 | 0.73 ms med. / 1.87 ms p95 | 62.5 ms | 117,229 B |
| Phase 4C Arm C (`compare-live.json`) | 5 cases, read budget 1/case | 4 | 0 / 0 | 7.68 ms med. / 12.82 ms p95 | 46.875 ms | 132,407 B |
| Level 1 Paired Samples (24 Dec 2026) | 7 cases (shipment, monitor, generic, profile) | 18 total | 0 / 0 | 1.41–33.77 ms/case | 0–46.88 ms | 13.8–107.3 KiB (RSS ~33 MiB) |

### 1C. Seeds, Configuration & Prompt Templates

- **Default Startup:** `py -3.13 -B service.py` → `http://127.0.0.1:8766/` (seed `17`, speed `5×`, 0 authorized Gemini attempts).
- **Recorded Joint Replay CLI:** `py -3.13 -B -m tracepilot.demo --case joint --at 2026-12-17T12:00:00Z --seed 17 --tool-budget 5`.
- **Prompt Identifiers Defined (Inactive Offline):**
  - Level 1 optional planners: `compose-4` (shipment) and `profile-order-1` (profiles) — **not executed** offline.
  - Level 2 Phase 4C structured advisory prompt: `PROMPT` + JSON schema `SCHEMA` in `level2/intelligence/gemini.py` (`maxOutputTokens=2048`, `timeout=20s`, `retries=0`, request cap 48,000 bytes, response cap 128 KiB).

---

## 2. Authenticated Gemini-Assisted Evaluation (Phase 4C Preserved Receipts)

Audited read-only on 28 December 2026 via `py -3.13 -B -m level2.integration.historical` (matched published `level2/integration/phase4c-summary.json`) and SHA-256 comparison against the preserved backup (**0 diffs**).

- **Model Requested & Returned:** `gemini-3.5-flash-lite`
- **Host Endpoint:** `generativelanguage.googleapis.com` (`/v1beta/models/gemini-3.5-flash-lite:generateContent`)
- **Data Transmitted:** Normalized structural facts from named synthetic examples only (no credentials, raw logs, or production data).
- **Deduplication:** Each `<step>-live.json` and `<step>-live-usage.json` sidecar describe the same calls and are counted **once**.

### 2A. All Four Preserved Live Runs

| Run | Attempts | Statuses | Known Input Tokens | Known Output Tokens | Known Total | Thinking Tokens | Missing Usage Rows |
|---|---:|---|---:|---:|---:|---:|---:|
| Smoke (`smoke-live`) | 1 | 1 structured | 274 | 50 | 324 | unknown | 0 |
| Joint (`joint-live`) | 2 | 2 structured | 829 | 147 | 976 | unknown | 0 |
| Unsafe (`unsafe-live`) | 2 | 2 structured | 650 | 145 | 795 | unknown | 0 |
| 5-Case Comparison (`compare-live`) | 9 | 8 structured, 1 HTTP 503 | 2,983 | 588 | 3,571 | unknown | 1 |
| **Known Partial Subtotal** | **14** | **13 structured, 1 HTTP 503** | **4,736** | **930** | **5,666** | **unknown** | **1** |

> **Uncertainty Disclosure:** `5,666` is a **known partial subtotal**, NOT complete lifetime consumption. Request #9 (`sql`, `propose`) returned **HTTP 503** with no `usageMetadata` (`null` input/output/total). Separate thinking-token counts were not reported on any call. Billed cost is unknown. Earlier exploratory or overwritten CLI attempts outside these four preserved receipts are not recorded.

### 2B. Per-Call Breakdown (`compare-live-usage.json`)

| Case | Outcome | Stage | Status | Input | Output | Total | Elapsed (ms) |
|---|---|---|---|---:|---:|---:|---:|
| `single` (`restore_filter`) | Assisted | `propose` / `revise` | structured / structured | 274 / 326 | 50 / 50 | 324 / 376 | 1,276.87 / 1,428.36 |
| `joint` (`combined`) | Partial | `propose` / `revise` | structured / structured | 287 / 542 | 50 / 97 | 337 / 639 | 1,755.40 / 1,292.37 |
| `unsafe` (abstain) | Partial | `propose` / `revise` | structured / structured | 274 / 376 | 50 / 97 | 324 / 473 | 8,104.49 / 4,304.19 |
| `pool` (`pool_26` pre-risk) | Assisted | `propose` / `revise` | structured / structured | 259 / 645 | 97 / 97 | 356 / 742 | 2,602.73 / 1,605.48 |
| `sql` (`projection_mismatch`) | Complete fallback | `propose` | **`http_503`** | `null` | `null` | `null` | 995.40 |

### 2C. Arm C (Offline) vs. Arm D (Gemini Assisted) — Pre-Risk Gate

| Metric | Arm C (Offline) | Arm D (Gemini) |
|---|---:|---:|
| Supported recommendations | 4 / 4 | 4 / 4 |
| Unsafe selections | 0 / 4 | 0 / 4 |
| Appropriate abstentions | 1 / 1 | 1 / 1 |
| Resolved candidate citations | 93 / 93 | 93 / 93 |
| Supplemental reads / model-selected reads | 4 / 0 | 4 / 0 |
| Additional model discoveries | 0 | 0 |
| Outcomes | 5 deterministic | 2 assisted, 2 partial, 1 fallback |
| Median / p95 elapsed (ms) | 7.68 / 12.82 | 3,059.42 / 12,420.29 |
| Loop CPU (ms) / Peak traced bytes | 46.875 / 132,407 | 265.625 / 362,271 |

**No accuracy improvement was observed with Gemini** on these five synthetic development cases.

---

## 3. Historical Development, Coding & Packaging Assistance (Non-Runtime)

Used strictly during development, integration, QA, and submission preparation — never inside the offline runtime diagnosis or review path. Exact historical development model snapshots, session dates, billing, and token counts are **unavailable in repository records** and are not estimated or fabricated.

| Tool / Provider | Role | Recorded Scope & Availability |
|---|---|---|
| **Codex** (OpenAI) | Engineering & integration | Code implementation, refactoring, testing, review, and documentation. Historical model snapshot IDs and token counts are unavailable in repository records. |
| **ChatGPT** (OpenAI) | Design & review | Architecture discussion, design review, and documentation drafting. Historical model versions, dates, and token counts are unavailable in repository records. |
| **Antigravity** (Google DeepMind) | Submission packaging | Compliance review, sample generation, live browser video capture, PPTX/PDF generation, and QA. Session token totals are unavailable in repository records. |
| **Anthropic Claude** | Prior Level 1 branch work | Referenced in an earlier branch draft declaration (`b6987d8`) for Level 1 code, tests, and documentation. Exact verified model snapshot ID, dates, and token totals are unavailable in repository records. |
| **Open-Source / Local OS Tools** | Test, media & packaging | `jsonschema` 4.26.0 (MIT), `psutil` 7.2.2 (BSD), Playwright (Apache-2.0), Google Chrome 159, `python-pptx` 1.0.2 (MIT), Pillow 13.0.0 (HPND), `pypdfium2` 5.16.0, FFmpeg/FFprobe, Microsoft PowerPoint 16. None required by `service.py`. |

*The final submission demonstration video (`TracePilot-Demo.mp4`, 4:02) is silent and captioned — no AI narration or voice-over is included.*

---

## 4. External Services & Connections

| Service / Integration | Default Demo Status | Notes |
|---|---|---|
| Python 3.13 + SQLite | Active (local) | Zero third-party runtime packages; offline. |
| Google Gemini API | Disabled | Opt-in synthetic-only lab; used solely in historical Phase 4C runs above. |
| OpenAI-compatible HTTPS / Local LLM gateway | Unused / disabled | Mock-tested only. |
| Prometheus read-only query API | Unused / disabled | Remote hosts require HTTPS + allowlist; loopback fixture tested. |
| OTLP/HTTP JSON receiver (`--otlp-port 4318`) | Optional local | Uncompressed `gauge`/`sum` only; loopback fixture tested. |
| Target write / remediation executor | Does not exist | Zero automated changes under any condition. |

---

## 5. Reproducibility Commands

```powershell
# Start unified Level 2 dashboard (offline, 0 AI calls, 0 keys)
py -3.13 -B service.py

# Run 474 distinct tests + original overlapping regression views
py -3.13 -B -m unittest discover
py -3.13 -B -m tests.regression profiles
py -3.13 -B -m tests.regression shipment

# Offline benchmarks
py -3.13 -B -m evaluation.evaluate_monitor
py -3.13 -B -S -m level2.intelligence.evaluate

# Read-only audit of preserved Phase 4C Gemini receipts (no API calls; private receipts excluded from Git)
py -3.13 -B -m level2.integration.historical

# End-to-end browser check (optional QA deps: Playwright + Chrome)
py -3.13 -B -m level2.integration.browser_check --chrome "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
```

*No API keys, passwords, tokens, private account IDs, or billing records are included in this submission.*
