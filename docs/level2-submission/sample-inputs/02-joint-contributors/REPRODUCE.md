# Reproduce: Joint contributors (`02-joint-contributors`)

1. Start the unified dashboard from the repository root:
   ```powershell
   py -3.13 -B service.py
   ```
2. Open `http://127.0.0.1:8766/`.
3. CLI Level 1 replay: `py -3.13 -B -m tracepilot.demo --case joint --at 2026-12-17T12:00:00Z --seed 17 --tool-budget 5`. In dashboard: **Remediation → Joint contributors**, inspect Compare / Risk & impact / Plan / Evidence, confirm preconditions, click **Approve**.
4. Verify outputs match `06-Generated-Outputs/02-joint-contributors/` (timestamps, session IDs, and review timings will differ).

> Note: Demonstration reviewer alias `demo-reviewer-1` is simulated. No change is ever executed.
