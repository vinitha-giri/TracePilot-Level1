# Reproduce: Generic external JSON bundle (orders-loader schema/SQL)

```powershell
py -3.13 -B generic_investigator.py examples/generic_sql_incident.json --output output-generic.json
```

Provider-independent JSON bundle analysis demonstrating cross-source correlation, secret masking, and cautious PROBABLE_RCA (never verified by correlation alone).
