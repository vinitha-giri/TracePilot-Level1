# Reproduce: Synthetic service profile lookalike abstention

```powershell
py -3.13 -B -c "import runs; from telemetry_catalog import SCENARIOS; v=runs.create('payment', SCENARIOS['payment'], 'lookalike', 'synthetic'); print(v['result']['outcome'], v['result']['verification']['reason'])"
```

High API latency and 99% pool utilization appear suspicious, yet low trace confirmation share (4%) prevents false verification -> UNKNOWN.
