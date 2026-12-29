# Reproduce: False alarm (`07-false-alarm`)

1. Start the unified dashboard from the repository root:
   ```powershell
   py -3.13 -B service.py
   ```
2. Open `http://127.0.0.1:8766/`.
3. In dashboard: **Remediation → False alarm**, verify abstention (`selected_candidate: null`), zero candidates, and disabled Approve button.
4. Verify outputs match `06-Generated-Outputs/07-false-alarm/` (timestamps, session IDs, and review timings will differ).

> Note: Demonstration reviewer alias `demo-reviewer-1` is simulated. No change is ever executed.
