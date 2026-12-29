# Reproduce: Evidence Withdrawal & Approval Invalidation

1. Start `py -3.13 -B service.py` and open `http://127.0.0.1:8766/`.
2. Open **Remediation → Joint contributors**.
3. Enter `demo-reviewer-1`, check preconditions, click **Approve** → inspect `01-before-approval/`.
4. Open **Evidence** tab, withdraw `region-policy` → open **Activity** tab → old approval is **Invalidated** and **Approve** is closed (`02-after-policy-withdrawal/`).
5. Click **Restore evidence** → old approval remains **Invalidated** (never reactivated) (`03-after-policy-restore/`).
