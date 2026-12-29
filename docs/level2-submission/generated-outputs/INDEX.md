# TracePilot Level 2 — Sample Inputs & Generated Approval Packages

All **7 paired scenarios** were generated directly from the unified Level 2 backend (`level2.integration.desk.ReviewDesk`, commit `d49f66a`, branch `level2-unified`) in **100% offline mode** (`0` AI calls, `0` tokens, `0` target writes).

> **Reviewer attribution:** Human decisions use simulated demonstration alias `demo-reviewer-1`. No remediation or rollback was executed.

| # | Scenario Folder | Origin | Selected Candidate | Final Review Status | Key Demonstration |
|---|---|---|---|---|---|
| 1 | `01-configuration-regression` | Synthetic lab (`example/single`) | `restore_filter` (10 rows) | `APPROVED` (simulated) | Clean configuration regression with verified policy |
| 2 | `02-joint-contributors` | Recorded Level 1 + synthetic policy (`example/joint`) | `combined` (120 rows) | `APPROVED` (simulated) | `120 / 35 / 85 / 0` matrix; 85 vs 120; HIGH risk downgrade |
| 3 | `03-unsafe-full-recovery` | Synthetic lab (`example/unsafe`) | `null` (abstained) | `REJECTED` (simulated) | 10 rows restored but 4 unintended → CRITICAL rejection |
| 4 | `04-database-pool-exhaustion` | Synthetic lab + checkout trace (`example/pool`) | `null` (abstained) | `INVESTIGATION_REQUESTED` (simulated) | Queue model `16→108`, `17→93`, `26→0` timeouts; integrity unknown |
| 5 | `05-evidence-withdrawal-invalidation` | Lifecycle of `example/joint` | `combined` → `null` → `combined` | `APPROVED` → `PENDING_VALIDATION` (prior `Invalidated`) → `PENDING_VALIDATION` | Withdrawing `region-policy` invalidates approval; restoring never reactivates |
| 6 | `06-unknown-insufficient-evidence` | Synthetic lab (`example/unknown`) | `null` (abstained) | `INVESTIGATION_REQUESTED` (simulated) | Honest abstention — no approval fabricated |
| 7 | `07-false-alarm` | Synthetic lab (`example/false`) | `null` (abstained) | `PENDING_VALIDATION` (open abstention) | Disproven alert — zero candidates, Approve disabled |

Additional built-in dashboard cases not duplicated here: `Changing root causes` (`example/changing`) and `SQL projection mismatch` (`example/sql`).

## Per-Scenario Artifacts

Each folder in `06-Generated-Outputs/<case>/` contains:
- `approval-package.json` — full `tracepilot-approval/1.0` machine-readable package
- `approval-package.html` — standalone, script-free, printable human-readable report
- `approval-package.md` — Markdown equivalent
- `recommendation-v1-handoff.json` — Draft 2020-12 validated internal `recommendation 1.0` handoff
- `diagnosis-report.json`, `investigation-decision-trace.json`, `remediation-candidates.json`
- `counterfactual-validation.json`, `risk-and-impact.json`, `validation-and-rollback-plans.json`
- `supporting-evidence.json`, `decision-history.json`, `usage-records.json`

Case `05-evidence-withdrawal-invalidation/` preserves all three lifecycle snapshots (`01-before-approval/`, `02-after-policy-withdrawal/`, `03-after-policy-restore/`) plus `before-after-invalidation-summary.json`.
