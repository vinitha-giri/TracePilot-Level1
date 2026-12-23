# TracePilot — Read-only Agentic Root-Cause Investigation

**TracePilot detects an abnormal signal, investigates competing explanations, and produces an evidence-backed diagnosis — without writing to the systems it observes.**

> **Level 1 hackathon prototype.** Synthetic scenarios are used for reproducible demos. Live source adapters are available, but production readiness and real-world diagnostic accuracy have not been established.

## What it does

- **Observe:** streaming synthetic telemetry, OpenTelemetry (OTLP/HTTP) metrics ingestion, and optional Prometheus query adapter.
- **Detect:** threshold and stream-integrity checks identify abnormal signals.
- **Investigate:** evidence records are validated for freshness, timestamp, unit, range, provenance and conflicts; evidence is prioritised adaptively.
- **Plan:** optional bounded LLM-assisted evidence prioritisation. The model receives only an allowlisted evidence index (IDs, kinds, hypothesis references and signal names), never raw telemetry values or credentials. It cannot call tools or set a verdict. Offline deterministic policy is the default.
- **Diagnose:** candidate causes are compared against positive and negative evidence. Unknown, missing, stale or conflicting evidence can produce `UNKNOWN` / `INCONCLUSIVE` / `ABSTAIN` rather than forced blame.
- **Verify:** a conservative deterministic gate requires at least 3 independent supporting signals, evidence score ≥ 0.65, margin ≥ 0.15, at least 2 evidence types, and no material contradiction. The displayed score is explicitly a heuristic, not a calibrated probability.
- **Report:** dashboard, evidence provenance, agent trace, investigation history and downloadable report.

## Quick start

Python 3.10+; no third-party packages required.

### Windows

```bat
py ops_center.py
```

### macOS / Linux

```bash
python3 ops_center.py
```

Open **http://127.0.0.1:8787**. Select a service and use the case controls to demonstrate normal, known-fault, unknown, lookalike, contradictory and missing-evidence behaviour. The **Readiness and integration status** panel and `/api/preflight` endpoint show whether the planner and external sources are configured, without exposing credentials or sending test requests.

Run the complete automated suite:

```bash
python -B -m unittest discover -v
```

Run the synthetic stress benchmark:

```bash
python -B holdout_benchmark.py > HOLDOUT_RESULTS.json
```


## Generic unseen-incident investigation (new)

TracePilot now includes a provider-independent generic bundle investigator for incidents
outside the three original illustrative service scenarios. It does not use incident IDs,
known error strings, or a scenario lookup table to select a diagnosis. It validates a
portable incident bundle, normalises evidence from logs, metrics, changes, commits,
tickets, health and traces, groups observations by component, compares pre-alert evidence,
and abstains when the evidence is insufficient.

Run the included example:

```bash
python -B generic_investigator.py examples/generic_sql_incident.json
```

The accepted bundle shape is illustrated in `examples/generic_sql_incident.json`.
Evidence is assigned content-derived IDs; report claims cite those IDs. Text from logs,
tickets and commits is treated as untrusted data, prompt-injection-like text is flagged,
and common credential/PII patterns are masked. The module performs no network calls,
subprocess execution, or target-system writes. `--output` writes only the local report.

**Important limitation:** this is a generic evidence-correlation fallback, not a universal
causal reasoner. A probable candidate requires pre-alert evidence across at least two
evidence types, multiple records and separation from competing components. Correlation
does not prove causality; the report says this explicitly. Missing logs, metrics, changes
or topology are listed. The generic investigator is separately callable and is not yet
wired into the legacy scenario dashboard's three-scenario deterministic verifier. For a
live environment, implement and validate source-specific read-only adapters and supply
evidence with trustworthy timestamps and provenance before claiming live integration.

Run its tests with:

```bash
python -B -m unittest test_generic_investigator -v
```

## Optional LLM-assisted planner

The app works offline by default. To enable optional model-assisted evidence ordering, configure a supported provider in the environment before starting the server. The model cannot access the telemetry platform, invoke tools, modify evidence, or determine the final diagnosis.

Example for Gemini-compatible endpoint:

```powershell
$env:TRACEPILOT_REASONING_MODE="gemini"
$env:GEMINI_API_KEY="YOUR_KEY"
$env:TRACEPILOT_MODEL="YOUR_SUPPORTED_MODEL_ID"
py ops_center.py
```

For an OpenAI-compatible HTTPS endpoint, set `TRACEPILOT_REASONING_MODE=openai`, `TRACEPILOT_BASE_URL`, `TRACEPILOT_API_KEY`, and `TRACEPILOT_MODEL`. For an authorised loopback gateway, use `TRACEPILOT_REASONING_MODE=local`, `TRACEPILOT_LOCAL_PORT`, `TRACEPILOT_LOCAL_KEY`, and `TRACEPILOT_MODEL`.

If the provider is unavailable, misconfigured or returns an invalid plan, TracePilot falls back to deterministic evidence prioritisation. The dashboard readiness panel distinguishes offline, missing credentials, invalid configuration and locally configured-but-not-yet-tested states. The verifier remains independent of the model.

## Live telemetry integrations

### OpenTelemetry

The built-in OTLP/HTTP receiver accepts metrics at `/v1/metrics`. Configure a token before binding beyond loopback. The receiver stores a bounded in-memory metric snapshot; the diagnosis path consumes only mapped, validated metric names and units. It does not write back to the sending collector.

See [TELEMETRY_SETUP.md](TELEMETRY_SETUP.md), [SECURITY.md](SECURITY.md), and `send_sample_otlp.py`.

### Prometheus

The Prometheus adapter issues read-only query requests to an operator-configured, allowlisted endpoint. See [CONFIGURATION.md](CONFIGURATION.md) and `prometheus_queries.example.json`. Do not expose credentials in screenshots, source control or demo logs.

**Integration limitation:** the supplied demo scenarios and service topology are illustrative. A live end-to-end deployment should be tested against the hackathon's target platform and real trace/log/change sources before claiming production integration.

## Read-only safety boundary

- No remediation, restart, rollback, deploy, configuration-write or database-write tool exists in the investigation pipeline.
- Prometheus access is query-only; OTLP is an inbound metrics receiver, not a write-back path.
- The optional LLM receives a minimised evidence index and can return only an ordering of existing evidence IDs.
- Model output is schema-validated and cannot change the final verifier verdict.
- Dashboard mutation methods are rejected; evidence withdrawal changes only the local demo investigation snapshot.

See [THREAT_MODEL.md](THREAT_MODEL.md), [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md) and [PRODUCTION_READINESS_CHECKLIST.md](PRODUCTION_READINESS_CHECKLIST.md).

## Evaluation

`holdout_benchmark.py` runs reproducible synthetic stress cases over clean, moderate-noise, severe-noise and unknown-cause conditions. Unknown-cause cases are out-of-vocabulary observations with no valid mapping to the current candidate set; they are not randomly relabelled as support for known causes.

See [BENCHMARK.md](BENCHMARK.md) and [HOLDOUT_RESULTS.json](HOLDOUT_RESULTS.json). These are synthetic engineering checks, not independent real-world validation or a claim of production accuracy. Confidence remains a heuristic until calibrated on an independently labelled dataset.

## Project structure

| File | Responsibility |
|---|---|
| `ops_center.py` | HTTP API and dashboard server |
| `ops_center.html` | Animated operations command center |
| `telemetry_runtime.py` | Streaming demo telemetry and detector |
| `otel_adapter.py` | Bounded OTLP/HTTP metrics receiver |
| `prometheus.py` | Read-only Prometheus query adapter |
| `agentic.py` | Observer, investigator, hypothesis and verifier workflow |
| `reasoning_planner.py` | Optional constrained LLM evidence-prioritisation planner |
| `preflight.py` | Safe configuration/readiness summary (no secrets) |
| `signature.py` | Evidence validation and causal-signature assessment |
| `agents.py` | Supporting investigation checks |
| `runs.py` | Unified run snapshots and history |
| `report.py` | Investigation report rendering |
| `holdout_benchmark.py` | Reproducible synthetic stress benchmark |

## Submission/demo materials

- [Judge demonstration script](JUDGE_DEMO.md)
- [Judge Q&A](JUDGE_QA.md)
- [Architecture](ARCHITECTURE.md)
- [Configuration](CONFIGURATION.md)
- [Limitations](KNOWN_LIMITATIONS.md)

## Team note

TracePilot is designed to support incident responders, not replace them. It reports what the available evidence supports, shows what is missing, and abstains when the evidence does not justify a root-cause claim.

## Unified generic investigator in the dashboard (integration update)

The generic bundle investigator is now exposed inside the Operations Center under
**Generic incident investigation · Unseen incident lab**. The UI loads the included
example bundle or accepts a pasted JSON bundle and sends it to the local
`POST /api/generic-investigation` analysis endpoint. The endpoint calls the same
`investigate_bundle()` implementation as the CLI. It has a 1 MB request limit,
returns a structured JSON result, does not persist the submitted bundle, does not
open target-system connections, and does not perform target writes. `GET
/api/generic-example` serves the bundled synthetic example. Other POST routes remain
rejected; PUT/PATCH/DELETE remain rejected.

Run the integrated dashboard with `py ops_center.py`, then use the generic lab near
the bottom of the page. This is local JSON-bundle analysis, not an automatic live
connector to arbitrary platforms. Live sources still require explicit, separately
configured and validated read-only adapters. Do not claim live integrations unless
you have configured and demonstrated them against an authorised environment.

Run the dashboard integration tests with:

```powershell
py -B -m unittest test_generic_dashboard -v
```

## Generic incident investigator
Analyses a local JSON evidence bundle (not a live integration): `py generic_investigator.py examples\generic_sql_incident.json`, or use the dashboard section. Rules and limits: `DESIGN_DOCUMENT_LEVEL1.md` section 7. Changes: `RELEASE_NOTES.md`.
Test: `py -B -m unittest discover -v`. No third-party packages are required.

Unfamiliar incident wording often returns INCONCLUSIVE: see `GENERALISATION_RESULTS.md`.

## Quick start
`py ops_center.py`, then open http://127.0.0.1:8787.
Approval package: `py approval_package.py examples\generic_sql_incident.json package`
Generic analysis reads local JSON bundles only. The Operations Center has optional OTLP and Prometheus inputs, not demonstrated against a real platform.
Results and limits: `GENERALISATION_RESULTS.md` (supersedes earlier 1-of-7 figures).
