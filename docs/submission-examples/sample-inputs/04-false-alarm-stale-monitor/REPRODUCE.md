# Reproduce: False alarm / stale monitor dismissal

```powershell
py -3.13 -B -c "from tracepilot.monitoring import Session, diagnose, complete; s=Session(seed=17, automatic=False); [s.source.inject('stale', 16) if i==12 else None for i in range(13)]; jobs=[j for _ in range(36) for j in s.step()]; case,snap=jobs[0]; b=diagnose(case['alert'], snap, case['id'], case['events'].append); print(b['report']['verdict'], b['report']['diagnosis'], b['report']['confidence'])"
```

Direct target counter measurement contradicts the stale freshness alert and classifies the event as false_alarm.
