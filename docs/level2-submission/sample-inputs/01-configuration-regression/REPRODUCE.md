# Reproduce: Configuration regression (`01-configuration-regression`)

1. Start the unified dashboard from the repository root:
   ```powershell
   py -3.13 -B service.py
   ```
2. Open `http://127.0.0.1:8766/`.
3. In dashboard: **Remediation → Configuration regression**, enter `demo-reviewer-1`, check preconditions, click **Approve**, export JSON & HTML.
4. Verify outputs match `06-Generated-Outputs/01-configuration-regression/` (timestamps, session IDs, and review timings will differ).

> Note: Demonstration reviewer alias `demo-reviewer-1` is simulated. No change is ever executed.
