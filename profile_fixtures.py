"""Synthetic profile lab. Only this producer knows case names and injected values.

Diagnostic code reasons over numeric observations. Display references link a
second view of a reading to its original evidence. They carry no support labels.
"""
# Values are generated as an evolving stream, with a normal warm-up and an injected
# incident phase. The detector sees values only; it does not receive the phase label.
FAULT_VALUES = {
    "payment": {"api_latency_p95": 4820, "pool_utilization": 100, "http_5xx_rate": 8.7, "db_query_p95": 41},
    "freshness": {"freshness_lag": 47, "producer_heartbeat_age": 2820, "ingest_rate": 0, "consumer_cpu": 8},
    "deploy": {"http_5xx_rate": 12.4, "tax_dependency_errors": 1842, "orders_db_p95": 32, "payment_dependency_p95": 110},
}

# Confirming signals observe the mechanism through a different kind of source than the metric signature.
# name: (unit, source family, synthetic fault value, synthetic normal value)
CONFIRMERS = {
    "payment": {"pool_acquire_trace_share": ("%", "request traces", 71, 3), "db_query_trace_share": ("%", "request traces", 4, 6),
                "fraud_trace_share": ("%", "request traces", 3, 5)},
    "freshness": {"source_unpublished_changes": ("count", "source database", 5200, 0),
                  "consumer_backlog_growth": ("rows/min", "message broker", 0, 0),
                  "loader_pending_rows": ("count", "warehouse staging", 0, 0)},
    "deploy": {"tax_error_trace_share": ("%", "request traces", 86, 2), "orders_db_trace_share": ("%", "request traces", 3, 4),
               "payment_trace_share": ("%", "request traces", 4, 5)},
}

# Additional measurements from the demonstration log, lineage and health probes.
# A preceding change is context and is insufficient to establish any cause.
CONTEXT = {
    "payment": {"pool_wait_p95": (2410, "ms"), "release_lead": (16, "sec")},
    "freshness": {"watermark_age": (2820, "sec"), "source_writers": (1, "count")},
    "deploy": {"route_change_lead": (24, "sec"), "changed_route_probe_failures": (1, "count")},
}
DISPLAY_REFS = {
    "payment": {"pool_utilization": "E-101", "pool_wait_p95": "E-102",
                "db_query_p95": "E-103", "release_lead": "E-104",
                "pool_acquire_trace_share": "E-105"},
    "freshness": {"watermark_age": "E-201", "producer_heartbeat_age": "E-202",
                  "loader_failures": "E-203", "source_writers": "E-204", "consumer_cpu": "E-205"},
    "deploy": {"tax_dependency_errors": "E-301", "route_change_lead": "E-302",
               "tax_error_trace_share": "E-303", "orders_db_p95": "E-304",
               "changed_route_probe_failures": "E-305"},
}

# Named synthetic cases: overrides on the fault values; None means the metric is missing.
CASES = {
    "fault": {},
    "unknown": {"payment": {"pool_utilization": 40}, "freshness": {"producer_heartbeat_age": 20, "ingest_rate": 2400},
                "deploy": {"tax_dependency_errors": 2}},
    "missing": {"payment": {"db_query_p95": None}, "freshness": {"ingest_rate": None}, "deploy": {"tax_dependency_errors": None}},
    "multiple": {"deploy": {"orders_db_p95": 900, "tax_error_trace_share": 55, "orders_db_trace_share": 38}},
    "normal": {}, "conflict": {},
    # Same metrics as the known fault, but the confirming signals show the mechanism is absent.
    "lookalike": {"payment": {"pool_acquire_trace_share": 5}, "freshness": {"source_unpublished_changes": 0},
                  "deploy": {"tax_error_trace_share": 4}},
}

def synthetic(scenario: str, case: str, now: float) -> list[dict]:
    from telemetry_runtime import SCHEMAS
    if scenario not in SCHEMAS or case not in CASES:
        raise ValueError("unknown scenario or case")
    if case == "multiple" and scenario not in CASES[case]:
        raise ValueError("the multiple case exists for deploy only")
    values = dict(FAULT_VALUES[scenario], fraud_latency_p95=90, loader_failures=0)
    values.update({k: v[2] for k, v in CONFIRMERS[scenario].items()})
    values.update(CASES[case].get(scenario, {}))
    if case == "normal":
        values = dict({m.name: m.baseline for m in SCHEMAS[scenario]}, fraud_latency_p95=90, loader_failures=0)
        values.update({k: v[3] for k, v in CONFIRMERS[scenario].items()})
    units = {m.name: m.unit for m in SCHEMAS[scenario]}
    units.update(fraud_latency_p95="ms", loader_failures="count")
    units.update({k: v[0] for k, v in CONFIRMERS[scenario].items()})
    if case == "fault":
        for name, (value, unit) in CONTEXT[scenario].items():
            values[name], units[name] = value, unit
    rows = [{"name": k, "value": v, "unit": units[k], "time": now, "source": "synthetic"}
            for k, v in values.items() if v is not None]
    if case == "fault":
        for row in rows:
            if row["name"] in DISPLAY_REFS[scenario]:
                row["display_ref"] = DISPLAY_REFS[scenario][row["name"]]
    if case == "conflict":
        name = {"payment": "pool_utilization", "freshness": "producer_heartbeat_age",
                "deploy": "tax_dependency_errors"}[scenario]
        baseline = next((m.baseline for m in SCHEMAS[scenario] if m.name == name), 0)
        rows.append({"name": name, "value": baseline, "unit": units[name], "time": now, "source": "synthetic-second-reading"})
    return rows

def stream_confirmers(scenario: str, incident: bool, now: float) -> list[dict]:
    return [{"name": k, "value": v[2 if incident else 3], "unit": v[0], "time": now, "source": "synthetic-stream"}
            for k, v in CONFIRMERS[scenario].items()]


def change_events(service, now, observations):
    """Emit release timing only when the corresponding observation is available."""
    types = {"release_lead": "deployment", "route_change_lead": "configuration"}
    before = [{"service": service, "type": types[o["name"]], "description": "synthetic prior revision",
               "time": now - o["value"], "source": "synthetic"} for o in observations
              if o["name"] in types and not o.get("withdrawn") and not o.get("excluded")]
    return before + [{"service": service, "type": "deployment", "description": "synthetic later release",
                      "time": now, "source": "synthetic"}]
