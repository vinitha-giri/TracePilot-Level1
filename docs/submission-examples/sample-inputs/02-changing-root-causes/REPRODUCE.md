# Reproduce: Changing root causes (multi-period)

```powershell
py -3.13 -B -c "import json; from tracepilot import lab, investigation, planner; s=lab.Lab('changing', end=lab.parse_time('2026-12-17T12:00:00Z'), seed=17, vary=True).snapshot; r=investigation.investigate(s.__getitem__, planner.Planner(), alert_source=lambda: s['alert'], tool_budget=5, record=True); print(r['report']['verdict'], r['report']['diagnosis'])"
```

Initiating filter change and later sustaining input shift occur in separate periods with distinct evidence citations.
