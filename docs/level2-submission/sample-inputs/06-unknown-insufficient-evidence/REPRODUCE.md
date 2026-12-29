# Reproduce: Unknown incident (`06-unknown-insufficient-evidence`)

1. Start the unified dashboard from the repository root:
   ```powershell
   py -3.13 -B service.py
   ```
2. Open `http://127.0.0.1:8766/`.
3. In dashboard: **Remediation → Unknown incident**, verify Approve is disabled, enter `demo-reviewer-1`, click **Request further investigation**.
4. Verify outputs match `06-Generated-Outputs/06-unknown-insufficient-evidence/` (timestamps, session IDs, and review timings will differ).

> Note: Demonstration reviewer alias `demo-reviewer-1` is simulated. No change is ever executed.
