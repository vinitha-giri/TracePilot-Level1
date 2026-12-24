# TracePilot Level 1 — Usage Declaration

**Hackathon:** IIT Madras FedEx SMART Center Hackathon 2027 (SHAASTRA 2027)  
**Project:** TracePilot (`Gopal1909/TracePilot-Level1`, branch `tracepilot-unified`)  
**Team Members:** Vishwanath Venugopal & Vinitha Giri *(verify spelling & eligibility prior to submission)*  
**Base Verified Commit:** `ddc4e9f2afcaba76a51be21265df99e46c12e281` *(update if a newer commit is submitted)*  
**Runtime Environment:** Windows 11, CPython 3.13.12, SQLite 3.50.4, pure Python standard library (zero third-party runtime packages)

---

## A. Runtime Usage of the Submitted Solution (Measured Offline Execution)

TracePilot defaults to **deterministic, offline, read-only investigation**. No AI model, commercial API, cloud service, or external telemetry backend is contacted during the standard demonstration or automated evaluation.

### A.1 Per-Case Measured Runtime Statistics (24 December 2026)

All seven paired submission examples were executed directly via the actual TracePilot investigation engines using Python 3.13.12 with `time.perf_counter()`, `time.process_time()`, `tracemalloc`, and `psutil 7.2.2` (12 logical CPUs reported on host). Expected answers and fault labels were never passed to any investigator.

| Sample Case | Engine | Verdict | Mode | AI Calls | Tokens (In / Out) | Tool Reads | Evidence Records | External Calls | Wall (ms) | CPU (ms) | Peak Python (KiB) | RSS After (MiB) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `01-joint-contributors` (seed 17) | Shipment investigator | `incident` (`multiple`) | `offline_rules` | 0 | 0 / 0 | 4 / 5 | 7 | 0 | 33.77 | 46.88 | 84.5 | 32.43 |
| `02-changing-root-causes` (seed 17, varied) | Shipment investigator | `incident` (`multiple`) | `offline_rules` | 0 | 0 / 0 | 4 / 5 | 9 | 0 | 31.67 | 46.88 | 92.8 | 33.09 |
| `03-connection-pool-exhaustion` (seed 17) | Autonomous monitor | `incident` (`single`) | `offline_rules` | 0 | 0 / 0 | 4 / 5 | 8 | 0 | 14.49 | 15.63 | 94.5 | 33.43 |
| `04-false-alarm-stale-monitor` (seed 17) | Autonomous monitor | `false_alarm` | `offline_rules` | 0 | 0 / 0 | 1 / 5 | 2 | 0 | 1.41 | 0.00 | 16.2 | 33.00 |
| `05-unknown-insufficient-evidence` (seed 17) | Autonomous monitor | `incident` (`insufficient`) | `offline_rules` | 0 | 0 / 0 | 5 / 5 | 10 | 0 | 19.82 | 31.25 | 107.3 | 33.43 |
| `06-generic-json-sql-schema` | Generic JSON bundle | `PROBABLE_RCA` | `offline_rules` | 0 | 0 / 0 | 0 | 4 | 0 | 4.63 | 15.63 | 13.8 | 32.91 |
| `07-profile-lookalike-abstention` | Profile verifier (`payment`) | `UNKNOWN` | `offline_rules` | 0 | 0 / 0 | 0 | 9 | 0 | 3.19 | 0.00 | 39.1 | 32.93 |

*Notes on measurements:*
- **CPU utilization:** Windows `process_time()` has ~15.625 ms timer granularity; for runs completing in under 15 ms, CPU time may report `0.00 ms` or step in 15.625 ms increments (exact sub-tick CPU % is unavailable on Windows without sampling profilers).
- **Evidence counts:** Exact counts reflect records included in each run's generated report (verifiable in `06-Generated-Outputs/<case>/usage-and-config.json`).
- **Model & token usage:** Verified `0` model invocations, `0` input tokens, `0` output tokens, `0` USD estimated API cost, and `0` fallbacks across all offline demonstrations.
- **External services & target writes:** `0` production reads, `0` Prometheus HTTP requests, `0` OTLP transmissions, and `0` write operations against investigated targets.

### A.2 Autonomous Monitoring Benchmark Usage (72 Trials / 288 Windows)

Reproduced live via `py -3.13 -B -m evaluation.evaluate_monitor`:

| Metric | Measured Value |
|---|---|
| Conditions × Seeds | 24 conditions × seeds `[17, 91, 453]` = 72 trials (288 monitoring windows) |
| Total evidence reads | 252 reads across 63 generated reports (mean 4.0 reads/report) |
| AI model invocations / Tokens | 0 calls / 0 tokens |
| Mean diagnosis wall time | 2.65 ms per incident |
| Total benchmark wall / CPU time | 0.80 s wall / 0.78 s process CPU |
| Peak traced Python retention | 2.06 MiB |
| External network calls / Target writes | 0 / 0 |

### A.3 CLI Configuration, Seeds & Prompt Versions

- **Recorded Joint Replay Reference Command:** `py -3.13 -B -m tracepilot.demo --case joint --at 2026-12-17T12:00:00Z --seed 17 --tool-budget 5`
- **Live Monitoring Default:** `py -3.13 -B service.py` → seed `17`, speed `5×`, automatic mode selectable, 0 authorized Gemini attempts.
- **Runtime Prompt Versions:** None executed offline. When optional model planning is explicitly enabled, the codebase defines two versioned prompt identifiers: `compose-4` (shipment hypothesis ranking and read selection) and `profile-order-1` (synthetic profile evidence ordering).
- **Runtime Dependencies:** Python 3.10+ standard library only (`http.server`, `http.client`, `sqlite3`, `json`, `hashlib`, `threading`, `re`, `datetime`, `collections`, `statistics`, `argparse`).
- **Provider Fallback Behaviour:** Offline mode has no provider fallback. When an optional provider is explicitly authorized and fails validation, times out, hits HTTP 429/503, or exceeds the request budget, TracePilot records the failed status in `usage.json` and deterministically falls back to offline rules. The verifier always controls final diagnostic claims.

---

## B. Development, Testing & Packaging Assistance

AI coding assistants and local open-source tools were used during **development, integration, verification, and submission preparation** — never inside the offline runtime diagnosis path:

| Tool / Library | Role | Scope & Notes |
|---|---|---|
| **Codex** (OpenAI) | Development assistance | Integration, refactoring, testing, review, and documentation for the unified branch. Historical session token counts and exact model snapshots are unavailable in repository records. |
| **ChatGPT** (OpenAI) | Development assistance | Design discussion, architecture review, and documentation drafting assistance reported by the team. Exact historical token counts, dates, and prompt logs are unavailable in repository records. |
| **Antigravity** (Google DeepMind) | Submission preparation | Final compliance audit, sample generation, demonstration video recording, presentation creation, design/usage document updates, and packaging on 24 December 2026. Session token counts are unavailable here. |
| **Anthropic Claude** *(author confirmation required)* | Prior teammate branch | Teammate's earlier template (`vinitha-giri/TracePilot-Level1@b6987d8`) lists `Claude (claude-sonnet-5-6, Anthropic)` for writing code, tests, evaluation cases, and documentation. **Exact model ID, version, dates, and usage must be confirmed by Vinitha Giri.** |
| **Local QA & Packaging Tools** | Non-runtime tooling | Playwright for Python (Apache-2.0), Chromium, `jsonschema` (MIT), `psutil`, `python-pptx` (MIT), `Pillow` (HPND), `ReportLab` (BSD), `pypdfium2`, `ffmpeg`, Microsoft PowerPoint (for PDF rendering/QA). None are imported or required by `service.py`. |

No private conversations, account IDs, API keys, subscription tiers, or billing details are disclosed in this document.

---

## C. Optional Integrations Not Used During Demonstration

| Integration | Status in Level 1 Demo | Configuration & Safeguards |
|---|---|---|
| **Google Gemini API** (`generativelanguage.googleapis.com`) | **NOT executed / untested live** | Disabled by default (`--authorize-gemini-attempts 0`). When explicitly authorized (cap 1 or 2 requests/session) on **synthetic runs only**, limits serialized request to 48,000 bytes, `max_tokens` to 1,536, response to 128 KiB, and socket timeout to 15 s. Verified via **mock transports only** in `tests/test_providers.py`. |
| **OpenAI-compatible HTTPS Endpoint** | **NOT executed / untested live** | Disabled by default. Operator supplies `TRACEPILOT_BASE_URL` (HTTPS only, no query/userinfo/fragment), `TRACEPILOT_API_KEY`, and `TRACEPILOT_MODEL`. Tested via mocks only. |
| **Loopback Local LLM Gateway** | **NOT executed / untested live** | Disabled by default. Requires operator-set `TRACEPILOT_LOCAL_PORT`. Tested via mocks only. |
| **Live Prometheus Endpoint** | **NOT queried against production** | Disabled by default. Read-only query API only; remote hosts require HTTPS and explicit allowlisting in `TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS`. Verified via loopback fixtures. |
| **External OTLP/HTTP Collector** | **NOT connected to production** | Optional local receiver enabled only with `--otlp-port 4318`. Accepts uncompressed OTLP/HTTP JSON gauge and sum points. Verified via loopback `send_sample_otlp.py` fixture. |

*Honesty statement:* This submission makes **zero claims** regarding live Gemini/LLM accuracy, production telemetry accuracy, or unseen organizer hidden-test performance.
