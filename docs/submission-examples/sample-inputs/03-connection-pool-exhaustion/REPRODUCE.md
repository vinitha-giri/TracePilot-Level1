# Reproduce: Connection pool exhaustion (11-component live platform)

```powershell
py -3.13 -B -c "from tracepilot.monitoring import Session, diagnose, complete; s=Session(seed=17, automatic=False); [s.source.inject('pool', 16) if i==12 else None for i in range(13)]; jobs=[j for _ in range(36) for j in s.step()]; case,snap=jobs[0]; b=diagnose(case['alert'], snap, case['id'], case['events'].append); print(b['report']['verdict'], b['report']['diagnosis'], b['report']['confidence'])"
```

Autonomous detector catches sustained delivery delay (seed 17) and isolates warehouse client pool lease exhaustion while rejecting DB refusal.
