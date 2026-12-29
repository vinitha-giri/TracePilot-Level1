# Reproduce: Unsafe full recovery (`03-unsafe-full-recovery`)

1. Start the unified dashboard from the repository root:
   ```powershell
   py -3.13 -B service.py
   ```
2. Open `http://127.0.0.1:8766/`.
3. In dashboard: **Remediation → Unsafe full recovery**, inspect red CRITICAL integrity failure (4 unintended rows), enter `demo-reviewer-1`, click **Reject**.
4. Verify outputs match `06-Generated-Outputs/03-unsafe-full-recovery/` (timestamps, session IDs, and review timings will differ).

> Note: Demonstration reviewer alias `demo-reviewer-1` is simulated. No change is ever executed.
