# TracePilot · Level 2 Submission Artifacts

**Official Team Repository:** https://github.com/vinitha-giri/TracePilot-Level1 (`main`; PR #3 merged at `5ad2f2f`, latest verified `main` `e648b88`)  
**Team Members:** Vishwanath Venugopal & Vinitha Giri  
**Hackathon:** IIT Madras FedEx SMART Center Hackathon 2027 (SHAASTRA 2027)

> **Human approval records advice only.** TracePilot is strictly read-only and has no remediation executor. Reviewer decisions inside these sample packages use simulated demonstration alias `demo-reviewer-1`.

## Contents

| Artifact | Link | Description |
|---|---|---|
| **Technical Design Document** | [TracePilot-Technical-Design.pdf](TracePilot-Technical-Design.pdf) | 4-page architecture, autonomous investigation, counterfactual replay (`tracepilot/engine.py`, `level2/intelligence/replay.py`), queue simulation, risk, approval lifecycle, and failure-class extension guide. |
| **Usage Declaration (PDF)** | [TracePilot-Usage-Declaration.pdf](TracePilot-Usage-Declaration.pdf) | 3-page declaration covering offline runtime, authenticated Gemini Phase 4C receipts (`14` attempts, `13` structured, `1` HTTP 503, `5,666` known token subtotal), and development tooling. |
| **Usage Declaration (Markdown)** | [TracePilot-Usage-Declaration.md](TracePilot-Usage-Declaration.md) | Searchable Markdown version of the final usage declaration. |
| **Sample Incident Inputs** | [sample-inputs/INDEX.md](sample-inputs/INDEX.md) | 7 paired scenario inputs (`scenario-config.json`, `input-data.json`, `abnormal-signal.json`, `REPRODUCE.md`). |
| **Generated Outputs & Approval Packages** | [generated-outputs/INDEX.md](generated-outputs/INDEX.md) | Matching diagnosis reports, `recommendation-v1-handoff.json`, `investigation-decision-trace.json`, counterfactual/queue validations, risk & impact, validation/rollback plans, JSON/MD/script-free HTML approval packages, withdrawal before/after/restored lifecycle, decision history, and usage records. |

## Scenarios Included (7 Paired Cases)

1. `01-configuration-regression` — Verified 10-row filter regression (`APPROVED`, simulated)
2. `02-joint-contributors` — Recorded 120→0 incident, 85 vs. 120 comparison (`APPROVED`, simulated)
3. `03-unsafe-full-recovery` — 10 rows recovered with 4 unintended records → CRITICAL rejection (`REJECTED`, simulated)
4. `04-database-pool-exhaustion` — Queue model 108→93→0 timeouts, integrity unknown → CRITICAL block (`INVESTIGATION_REQUESTED`, simulated)
5. `05-evidence-withdrawal-invalidation` — Before approval → `region-policy` withdrawn (`Invalidated`) → restored (never reactivates)
6. `06-unknown-insufficient-evidence` — Honest abstention (`INVESTIGATION_REQUESTED`, simulated; no change-authorizing approval)
7. `07-false-alarm` — Disproven alert, zero candidates (`PENDING_VALIDATION`, open abstention)

*Note: Large demonstration videos are kept outside Git. Level 1 materials remain preserved separately under [`docs/`](../).*
