# Independent evaluation specification

**Reviewer:** do not open `signature.py`, `agentic.py`, the existing cases or the tests. Write cases from your own operational knowledge and record the truth before running anything.

Who writes the cases matters most. Cases written by someone who knows the rules only show the code agrees with itself. Use an outside author, record the expected answer before any run, and keep the file away from the developers until it is scored. The tool cannot detect or certify independence.

File: a JSON list. Every case needs:

- `scenario`, `category`, and `metrics` or `readings` (`id` recommended, must be unique).
- `truth`: the causes the given evidence establishes. Leave it empty if the evidence does not establish one, even if you know what happened.
- `expected_verdict`: required. A verdict, or a list of every verdict you accept (most expected first).

Rules enforced by the tool: non-empty `truth` means exactly `VERIFIED`; empty `truth` cannot expect `VERIFIED`. `known` needs a truth cause. `multiple` needs two or more. `normal` expects only `NO_ANOMALY`. `unknown` and `lookalike` need empty `truth` and expect only `UNKNOWN`, `INCONCLUSIVE` or `PROBABLE`. List `INCONCLUSIVE` only if you really accept it. A lookalike whose real cause is one of the listed labels belongs in `misleading`.

```json
{"id": "r-01", "category": "contradictory", "scenario": "payment", "truth": [],
 "expected_verdict": ["PROBABLE", "INCONCLUSIVE"],
 "readings": [{"metric": "pool_utilization", "value": 99, "unit": "%", "age_seconds": 10, "source": "a"},
              {"metric": "pool_utilization", "value": 20, "unit": "%", "age_seconds": 5, "source": "b"}]}
```
Negative `age_seconds` means future-dated. A non-numeric `value` tests invalid input. The older `metrics` object still works.

Verdicts: VERIFIED (cause established), PROBABLE (partial support), INCONCLUSIVE (not enough usable data), UNKNOWN (no listed cause fits), NO_ANOMALY (normal). List every verdict you would accept.

Scoring: verdict match and cause match are reported separately; a case is exact only if both hold. Only VERIFIED causes count, and a partial set of causes is not a match. Metric denominators are in the report under `definitions`; `null` means not applicable. Invalid cases are listed, left out of every metric, and make the exit code 2. Fix them and report how many there were.

Scenarios and candidate cause labels (copy exactly):
- payment: Connection pool exhaustion; Slow database queries; Fraud provider degradation
- freshness: CDC producer stalled; Consumer overload; Warehouse loader failure
- deploy: Tax dependency failure (metrics cannot show a config change); Orders database degradation; Payment dependency degradation

Metrics (units):
- payment: api_latency_p95 (ms), pool_utilization (%), http_5xx_rate (%), db_query_p95 (ms), fraud_latency_p95 (ms)
- freshness: freshness_lag (min), producer_heartbeat_age (sec), ingest_rate (rows/min), consumer_cpu (%), loader_failures (count)
- deploy: http_5xx_rate (%), tax_dependency_errors (errors/min), orders_db_p95 (ms), payment_dependency_p95 (ms)

Confirming signals (units), from a different kind of source than the metrics above:
- payment: pool_acquire_trace_share, db_query_trace_share, fraud_trace_share (%, share of slow requests spent there)
- freshness: source_unpublished_changes (count), consumer_backlog_growth (rows/min), loader_pending_rows (count)
- deploy: tax_error_trace_share, orders_db_trace_share, payment_trace_share (%, share of failed or slow requests)

Categories (exact spelling): known, normal, unknown, multiple, misleading, contradictory, missing, delayed, gradual, stale, future, incorrect-units, lookalike, deployment, configuration, pipeline. Aim for 5 or more of each. Omit a metric to make it missing; use `age_seconds` for delayed or stale data.

Run once: `py evaluate_cases.py cases.json` (Linux: `python3`). Publish every metric. If rules change afterwards, the file becomes development data and a new one is needed.
