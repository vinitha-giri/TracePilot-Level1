# TracePilot · Level 1

When a shipment dashboard falls behind, is the monitor wrong, a job blocked, or a filter dropping records? TracePilot follows the dependencies that were active at the time, tests competing explanations and shows which observations support each claim. It leaves every operational decision to a human.

## Start locally

From the repository root with Python 3.10+ and SQLite support, run this in Windows PowerShell.

```powershell
py -3.13 -B service.py
```

Open [127.0.0.1:8766](http://127.0.0.1:8766/). Stop with Ctrl+C. The command uses Python 3.13 on Windows. With another supported installation use `python -B service.py`. No packages, keys or hosted services are required. The eleven-component shipment platform is simulated. Monitoring starts automatically.

## Five minutes with the dashboard

1. **Live monitoring** · Watch alerts open automatically. Open a report, trace the highlighted dependencies, withdraw **Operation counters** and restore the original. Check recovery history.
2. **Recorded demonstration** · Select **Joint contributors → Replay lab**. Compare the four input/filter combinations. Withdraw **Change history** to see what can still be established.
3. **New investigation** · Choose **Changing root causes** with five reads. Start, inspect the initiating and sustaining factors, then save JSON or standalone HTML.
4. **External telemetry** · Choose **Synthetic profile lab → Inventory sync → Lookalike**. Inspect why the verifier returns `UNKNOWN`.
5. **Generic JSON** · Load the example, investigate the bundle, open a citation and export the review package. Correlation alone cannot verify a cause.

![Live shipment monitoring with a simulated incident](docs/screenshots/incident.png)

## Inside the submission

Vinitha’s telemetry adapters, profile verification and generic investigation complement Venugopal’s autonomous platform, timed lineage, counterfactual replay and report explorer. A single local service routes evidence to the appropriate verifier and validates shared report citations. Model planning is opt-in for synthetic runs. There is no remediation endpoint.

**363 tests passed.** Offline replay matched 9/9 development and 44/44 robustness fixtures. Monitoring caught 60/60 incident windows with three false alerts. These are controlled results. Unknown mechanisms, missing evidence and unfamiliar vocabulary can cause abstention.

[Design](docs/TracePilot-Design.pdf) · [Presentation](docs/TracePilot-Presentation.pdf) · [Verification and screenshots](docs/Verification.md) · [Usage declaration](docs/Usage.md)
