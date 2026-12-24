# Reproduce: Unknown mechanism / insufficient evidence abstention

```powershell
py -3.13 -B -c "from tracepilot.monitoring import Session, diagnose, complete; s=Session(seed=17, automatic=False); [s.source.inject('opaque', 16) if i==12 else None for i in range(13)]; jobs=[j for _ in range(36) for j in s.step()]; case,snap=jobs[0]; b=diagnose(case['alert'], snap, case['id'], case['events'].append); print(b['report']['verdict'], b['report']['diagnosis'], b['report']['confidence'])"
```

Confirmed incident with opaque worker failure; verifier abstains from naming a cause (root_cause=null, confidence=unresolved) and lists missing evidence.
