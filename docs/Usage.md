# TracePilot usage declaration

## Verified offline demonstration

Use the Git revision returned by `git rev-parse HEAD` on the submitted branch. The reference run used Windows 11, CPython 3.13.12 and SQLite 3.50.4. All runtime dependencies are in the standard library. Run from the checkout root.

```powershell
py -3.13 -B -m tracepilot.demo --case joint --at 2026-12-17T12:00:00Z --seed 17 --tool-budget 5
```

| Field | Observed value |
|---|---|
| Source | Synthetic joint incident, local child process, simulation seed 17 |
| Decisions | Offline rules, replay enabled, four of five evidence reads |
| Reads | One alert plus one each for metrics, lineage, runs and changes |
| Replay | Previous/current inputs by previous/current filters, [[120, 35], [85, 0]] |
| Runtime AI | No model, provider, endpoint, model seed or submitted prompt |
| Attempts and tokens | 0 attempts, 0 input tokens, 0 output tokens, no fallback |
| External connections | 0 production reads, 0 Prometheus requests, 0 OTLP submissions, 0 target writes |
| Trace | Timestamped local output directory contains usage.json, observations.json, report.json and index.html |

The live dashboard uses a separate synthetic platform, initially seed 17 at 5×. Fresh labs vary their inputs. Save the exported usage and decision trace for the actual demonstration. The recorded scripted example uses a stub. Adapter checks used loopback fixtures. No live provider was called during integration and billing was unchanged.

## Optional future model evaluation

Use only with separate authorization and a permitted account. In an isolated shell provision `GEMINI_API_KEY` via a secret manager and set `TRACEPILOT_MODEL` to the exact permitted model ID. Start `py -3.13 -B service.py --authorize-gemini-attempts 1`. Select Gemini for a **synthetic** new investigation or synthetic profile, run once, export the result and stop the server. Record the returned model, attempts, token fields, decisions and fallback. Missing provider usage remains unknown. Repeat the same fixture offline for comparison where available. No live quality claim is made here.

The shared service allowance is one or two attempts, with zero by default. The shipment planner ranks hypotheses and selects allowed reads (`compose-4`). The profile planner orders evidence (`profile-order-1`). The Gemini chat transport limits the serialized request to 48,000 bytes, requests at most 1,536 output tokens and reads up to 128 KiB of response data. Default socket timeout is 15 seconds. Local verification controls all findings. Uploaded data is excluded from model planning.

## Team confirmation required before submission

- Codex assisted with integration, testing, review and documentation. The [earlier declaration](https://github.com/vinitha-giri/TracePilot-Level1/blob/b6987d8/SUBMISSION_USAGE_DECLARATION_TEMPLATE.md) reports Anthropic Claude usage. Confirm the exact historical models, versions, dates, tools, prompts, usage and costs with both authors. Development token counts are unavailable here. Runtime zeros apply only to the stated execution.
- Confirm team details, authorship, permissions, build dates, eligibility and required attribution. Identify any dependencies or assistance outside this checkout. The sources are credited in the [comparison](Verification.md). No new distribution license is asserted.
- Record the submitted commit and any different demo configuration, tool counts and usage from the final exports. Confirm the organizer’s form and presentation requirements before submitting both links.

Optional QA used Playwright for Python (Apache-2.0), jsonschema (MIT) and installed Chrome. PDF preparation used local tools including ReportLab (BSD). These tools and their binaries are excluded from the application distribution.
