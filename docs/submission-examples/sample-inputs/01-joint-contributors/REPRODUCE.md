# Reproduce: Joint contributors (counterfactual replay)

```powershell
py -3.13 -B -m tracepilot.demo --case joint --at 2026-12-17T12:00:00Z --seed 17 --tool-budget 5
```

Both the region filter and incoming data distribution changed. Replay yields [[120, 35], [85, 0]] (85-row filter loss + 35-row input-shift loss). Withdrawing Change history removes both attributions.
