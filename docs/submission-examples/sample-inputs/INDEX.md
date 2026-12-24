# TracePilot Level 1 — Paired Sample Inputs & Generated Outputs

| Folder | Scenario | Engine Verdict | Causes / Domain | Tool Calls | Model Calls | Wall (ms) |
|---|---|---|---|---:|---:|---:|
| `01-joint-contributors` | Joint contributors (counterfactual replay) | `incident` | input_shift, configuration | 4 | 0 | 33.77 |
| `02-changing-root-causes` | Changing root causes (multi-period) | `incident` | configuration, input_shift | 4 | 0 | 31.66 |
| `03-connection-pool-exhaustion` | Connection pool exhaustion (11-component live platform) | `incident` | pool_exhaustion | 4 | 0 | 14.49 |
| `04-false-alarm-stale-monitor` | False alarm / stale monitor dismissal | `false_alarm` | None (abstained/dismissed) | 1 | 0 | 1.41 |
| `05-unknown-insufficient-evidence` | Unknown mechanism / insufficient evidence abstention | `incident` | None (abstained/dismissed) | 5 | 0 | 19.82 |
| `06-generic-json-sql-schema` | Generic external JSON bundle (orders-loader schema/SQL) | `PROBABLE_RCA` | schema_or_data_contract | 0 | 0 | 4.63 |
| `07-profile-lookalike-abstention` | Synthetic service profile lookalike abstention | `UNKNOWN` | None (abstained/dismissed) | 0 | 0 | 3.19 |
