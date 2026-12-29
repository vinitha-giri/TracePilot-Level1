# Reproduce: Database pool exhaustion (`04-database-pool-exhaustion`)

1. Start the unified dashboard from the repository root:
   ```powershell
   py -3.13 -B service.py
   ```
2. Open `http://127.0.0.1:8766/`.
3. In dashboard: **Remediation → Database pool exhaustion**, select **Pool 26**, inspect queue simulation (108→0 timeouts) and CRITICAL integrity-unknown block, enter `demo-reviewer-1`, click **Request further investigation**.
4. Verify outputs match `06-Generated-Outputs/04-database-pool-exhaustion/` (timestamps, session IDs, and review timings will differ).

> Note: Demonstration reviewer alias `demo-reviewer-1` is simulated. No change is ever executed.
