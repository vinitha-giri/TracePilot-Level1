# Incident approval package: `demo-sql-001`

Read-only diagnosis. Human approval required (PENDING). No remediation was executed.

## Status
`PROBABLE_RCA`

## Alert
`{"target": "orders-loader", "metric": "orders transformation failures", "at": "2026-12-23T10:10:00+00:00", "observed": 42, "comparator": ">", "threshold": 5}`

## Detection
`orders transformation failures: observed 42 > threshold 5`

## Severity
`high`

## Failure Domain
`schema_or_data_contract`

## Affected Component
`orders-loader`

## Downstream Components
- `orders-dashboard`

## Timeline
- `{"time": "2026-12-23T10:01:00+00:00", "component": "orders-loader", "kind": "change", "evidence_id": "EV-c791f2fa17dd4f"}`
- `{"time": "2026-12-23T10:04:00+00:00", "component": "orders-loader", "kind": "metric", "evidence_id": "EV-a8903188a223c5"}`
- `{"time": "2026-12-23T10:05:00+00:00", "component": "orders-loader", "kind": "log", "evidence_id": "EV-483bc5cce9b64a"}`
- `{"time": "2026-12-23T10:06:00+00:00", "component": "orders-loader", "kind": "log", "evidence_id": "EV-42b6ae7d47d2c0"}`

## Hypotheses
- `{"component": "orders-loader", "score": 4.3, "evidence_ids": \["EV-a8903188a223c5", "EV-483bc5cce9b64a", "EV-42b6ae7d47d2c0"], "evidence_types": \["log", "metric"], "failure_tags": \["schema_or_data_contract", "sql_or_transformation"], "domain_scores": {"schema_or_data_contract": 3, "sql_or_transformation": 2.5}, "specific_signal": true, "first_seen": "2026-12-23T10:04:00+00:00", "pre_alert_records": 3, "causal_status": "probable_candidate"}`

## Diagnosis
`Probable schema or data contract at orders-loader. An engineer must confirm the causal mechanism.`

## Confidence
`{"score": 65, "type": "evidence-weighted heuristic, not calibrated probability", "factors": {"base": 20, "evidence_types": 20, "specific_signal": 15, "separation": 10, "contradiction": 0, "ambiguity": 0}, "explanation": "Specific signal, two evidence types and separation from alternatives.", "limitations": "Keyword-based signals; independence means different record types, not verified sources."}`

## Evidence
- `{"id": "EV-483bc5cce9b64a", "source": "logs", "origin": "demo-log-store", "component": "orders-loader", "timestamp": "2026-12-23T10:05:00+00:00", "description": "SQL transformation failed: column customer_region not found"}`
- `{"id": "EV-42b6ae7d47d2c0", "source": "logs", "origin": "demo-log-store", "component": "orders-loader", "timestamp": "2026-12-23T10:06:00+00:00", "description": "Retry exhausted after relation lookup error"}`
- `{"id": "EV-a8903188a223c5", "source": "metrics", "component": "orders-loader", "timestamp": "2026-12-23T10:04:00+00:00", "description": "Metric failed_rows=42 rows; baseline=1"}`
- `{"id": "EV-c791f2fa17dd4f", "source": "changes", "origin": "demo-git-history", "component": "orders-loader", "timestamp": "2026-12-23T10:01:00+00:00", "description": "Deployment changed dbt model projection"}`

## Supporting Evidence
- `EV-a8903188a223c5`
- `EV-483bc5cce9b64a`
- `EV-42b6ae7d47d2c0`

## Contradicting Evidence
None.

## Rejected Evidence
None.

## Changes Considered
- `{"evidence_id": "EV-c791f2fa17dd4f", "component": "orders-loader", "assessment": "no evident relation to the failure"}`

## Causal Chain
- `{"step": 1, "claim": "A change was recorded on orders-loader before the first failure; no causal link is established", "relation": "temporal_correlation_only", "evidence_ids": \["EV-c791f2fa17dd4f"]}`
- `{"step": 2, "claim": "orders-loader shows schema or data contract evidence", "relation": "observed", "evidence_ids": \["EV-483bc5cce9b64a"]}`
- `{"step": 3, "claim": "Further abnormal observations on orders-loader", "relation": "observed", "evidence_ids": \["EV-a8903188a223c5", "EV-42b6ae7d47d2c0"]}`

## Dependencies
- `{"upstream": "crm-source", "downstream": "orders-loader", "source": "demo-lineage"}`
- `{"upstream": "orders-loader", "downstream": "orders-dashboard", "source": "demo-lineage"}`

## Missing Evidence
None.

## Next Checks
- `Compare the current schema with the consumer contract and the last successful run.`

## Execution
`{"engine": "generic_investigator (deterministic, no AI model)", "python": "3.13.12", "generated_at": "2026-12-24T05:30:51.300872+00:00"}`
