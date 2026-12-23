"""Deterministic causal-signature assessment over metric observations (synthetic or OTLP).

A cause is verified only when its symptom and every cause-specific condition are observed.
A failed condition refutes it. If every listed cause is refuted, the outcome is UNKNOWN.
"""
from __future__ import annotations
import math, time
from html import escape
from telemetry_runtime import SCHEMAS, FAULT_VALUES

STALE_SECONDS, FUTURE_SECONDS = 300, 60
ALIGN_SECONDS = 120  # readings behind one VERIFIED cause must describe the same moment
SERVICES = {"payment": "payment-api", "freshness": "inventory-sync", "deploy": "checkout-api"}
UNITS = {m.name: m.unit for defs in SCHEMAS.values() for m in defs}
UNITS.update(fraud_latency_p95="ms", loader_failures="count")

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
UNITS.update({name: spec[0] for defs in CONFIRMERS.values() for name, spec in defs.items()})
# A trace share is the percentage of slow or failed requests attributed to one dependency.
CONFIRM = {
    "payment": {"Connection pool exhaustion": ("pool_acquire_trace_share", ">", 25), "Slow database queries": ("db_query_trace_share", ">", 25),
                "Fraud provider degradation": ("fraud_trace_share", ">", 25)},
    "freshness": {"CDC producer stalled": ("source_unpublished_changes", ">", 0), "Consumer overload": ("consumer_backlog_growth", ">", 0),
                  "Warehouse loader failure": ("loader_pending_rows", ">", 0)},
    "deploy": {"Tax dependency failure (metrics cannot show a config change)": ("tax_error_trace_share", ">", 25),
               "Orders database degradation": ("orders_db_trace_share", ">", 25),
               "Payment dependency degradation": ("payment_trace_share", ">", 25)},
}
SYMPTOM = {"payment": ("api_latency_p95", ">", 1000), "freshness": ("freshness_lag", ">", 10), "deploy": ("http_5xx_rate", ">", 1)}
CAUSES = {
    "payment": {"Connection pool exhaustion": [("pool_utilization", ">", 85), ("db_query_p95", "<", 250)],
                "Slow database queries": [("db_query_p95", ">", 250)],
                "Fraud provider degradation": [("fraud_latency_p95", ">", 500)]},
    "freshness": {"CDC producer stalled": [("producer_heartbeat_age", ">", 90), ("ingest_rate", "<", 100)],
                  "Consumer overload": [("consumer_cpu", ">", 85)],
                  "Warehouse loader failure": [("loader_failures", ">", 0)]},
    "deploy": {"Tax dependency failure (metrics cannot show a config change)": [("tax_dependency_errors", ">", 100)],
               "Orders database degradation": [("orders_db_p95", ">", 250)],
               "Payment dependency degradation": [("payment_dependency_p95", ">", 500)]},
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
    if scenario not in SYMPTOM or case not in CASES:
        raise ValueError("unknown scenario or case")
    if case == "multiple" and scenario not in CASES[case]:
        raise ValueError("the multiple case exists for deploy only")
    values = dict(FAULT_VALUES[scenario], fraud_latency_p95=90, loader_failures=0)
    values.update({k: v[2] for k, v in CONFIRMERS[scenario].items()})
    values.update(CASES[case].get(scenario, {}))
    if case == "normal":
        values = dict({m.name: m.baseline for m in SCHEMAS[scenario]}, fraud_latency_p95=90, loader_failures=0)
        values.update({k: v[3] for k, v in CONFIRMERS[scenario].items()})
    rows = [{"name": k, "value": v, "unit": UNITS[k], "time": now, "source": "synthetic"}
            for k, v in values.items() if v is not None]
    if case == "conflict":
        name = next(iter(CAUSES[scenario].values()))[0][0]
        baseline = next((m.baseline for m in SCHEMAS[scenario] if m.name == name), 0)
        rows.append({"name": name, "value": baseline, "unit": UNITS[name], "time": now, "source": "synthetic-second-reading"})
    return rows

def stream_confirmers(scenario: str, incident: bool, now: float) -> list[dict]:
    return [{"name": k, "value": v[2 if incident else 3], "unit": v[0], "time": now, "source": "synthetic-stream"}
            for k, v in CONFIRMERS[scenario].items()]

def from_otlp(scenario: str, snapshot: dict) -> list[dict]:
    if scenario not in SYMPTOM:
        raise ValueError("unknown scenario")
    return [{"name": s["name"], "value": s["value"], "unit": s["unit"], "time": int(s["time_unix_nano"]) / 1e9,
             "source": "otlp:" + s["series"]} for s in snapshot["series"]
            if s["service"] == SERVICES[scenario] and s["name"] in UNITS]

def problem(o: dict, now: float) -> str | None:
    """Why a reading cannot be used as evidence, or None."""
    if not math.isfinite(o["time"]):
        return "invalid timestamp"
    age = now - o["time"]
    return ("unit mismatch" if o["unit"] != UNITS.get(o["name"]) else
            "not finite" if not math.isfinite(o["value"]) else
            "out of range" if o["value"] < 0 or (o["unit"] == "%" and o["value"] > 100) else
            "stale" if age > STALE_SECONDS else "future timestamp" if age < -FUTURE_SECONDS else None)

def assess(scenario: str, observations: list[dict], now: float | None = None) -> dict:
    now = time.time() if now is None else now
    usable, issues = {}, []
    for o in observations:
        reason_excluded = problem(o, now)
        if reason_excluded:
            issues.append(f"{o['name']} from {o['source']}: {reason_excluded}")
        else:
            usable.setdefault(o["name"], []).append(o)
    # History is not contradiction: keep each source's latest reading (all of them if they share that time).
    for name, rows in usable.items():
        latest = {}
        for r in rows:
            latest[r["source"]] = max(r["time"], latest.get(r["source"], r["time"]))
        usable[name] = [r for r in rows if r["time"] == latest[r["source"]]]

    def check(name, op, limit):
        rows = usable.get(name, [])
        results = {(r["value"] > limit) if op == ">" else (r["value"] < limit) for r in rows}
        state = "missing" if not results else "conflicting" if len(results) > 1 else "met" if True in results else "failed"
        return {"condition": f"{name} {op} {limit}", "state": state,
                "evidence": [f"{r['source']} {name}={r['value']}{r['unit']} age={max(0, int(now - r['time']))}s" for r in rows]}

    symptom = check(*SYMPTOM[scenario])
    causes = []
    for title, rules in CAUSES[scenario].items():
        checks = [check(*r) for r in rules]
        states = [c["state"] for c in checks]
        confirm = check(*CONFIRM[scenario][title])
        family = CONFIRMERS[scenario][CONFIRM[scenario][title][0]][1]
        confirm["family"] = family
        everything = states + [confirm["state"]]
        if "failed" in states:
            status, why = "REFUTED", "Rejected: " + ", ".join(c["condition"] for c in checks if c["state"] == "failed") + " was not observed."
        elif confirm["state"] == "failed":
            status, why = "REFUTED", f"Rejected: the {family} do not show this mechanism ({confirm['condition']} failed), although other signals may resemble it."
        elif all(s == "met" for s in everything):
            status, why = "VERIFIED", f"Accepted: the metric conditions hold and {family} independently confirm the mechanism."
        elif "met" in everything:
            status = "PROBABLE"
            why = "Not verified: " + "; ".join(f"{c['condition']} is {c['state']}" for c in checks + [confirm] if c["state"] != "met") + "."
        else:
            status, why = "OPEN", "Cannot be judged: the required readings are missing or conflicting."
        if status == "VERIFIED":
            times = [r["time"] for n in [SYMPTOM[scenario][0], *(x[0] for x in rules), CONFIRM[scenario][title][0]] for r in usable[n]]
            if max(times) - min(times) > ALIGN_SECONDS:
                status, why = "PROBABLE", f"Not verified: the supporting readings are more than {ALIGN_SECONDS}s apart."
        causes.append({"cause": title, "status": status, "explanation": why, "conditions": checks + [confirm]})
    verified = [c["cause"] for c in causes if c["status"] == "VERIFIED"]
    probable = [c["cause"] for c in causes if c["status"] == "PROBABLE"]
    shares = [r["value"] for title in verified if (n := CONFIRM[scenario][title][0]).endswith("_share")
              for r in usable.get(n, [])[:1]]
    all_shares = sum(max(r["value"] for r in rows) for n, rows in usable.items() if n.endswith("_share"))
    conflicted = [c["condition"] for h in causes if h["status"] != "REFUTED" for c in h["conditions"] if c["state"] == "conflicting"]
    if symptom["state"] == "failed":
        outcome, found, reason = "NO_ANOMALY", [], "The symptom is within its threshold."
    elif symptom["state"] != "met":
        outcome, found, reason = "INCONCLUSIVE", [], f"The symptom metric is {symptom['state']}."
    elif all_shares > 105:
        outcome, found, reason = "INCONCLUSIVE", [], "Trace shares add up to more than 100%, so the trace data contradicts itself."
    elif verified and conflicted:
        outcome, found, reason = "PROBABLE", verified + probable, "Sources disagree about another candidate: " + ", ".join(conflicted) + "."
    elif verified and shares and sum(shares) < 50:
        outcome, found, reason = "PROBABLE", verified, "The confirmed causes account for under half of affected requests."
    elif verified:
        outcome, found, reason = "VERIFIED", verified, "Metric conditions and an independent confirming signal hold for each listed cause."
        if probable:
            reason += " Not ruled out as additional causes: " + ", ".join(probable) + "."
    elif probable:
        outcome, found, reason = "PROBABLE", probable, "Partial support only; independent confirmation or a required reading is missing or conflicting."
    elif all(c["status"] == "REFUTED" for c in causes):
        outcome, found, reason = "UNKNOWN", [], "The symptom is present but every listed cause is refuted."
    else:
        outcome, found, reason = "INCONCLUSIVE", [], "Data needed to judge the remaining causes is missing."
    unassessed = [c["cause"] for c in causes if c["status"] == "OPEN"]
    if outcome in ("VERIFIED", "PROBABLE") and unassessed:
        reason += " Could not be assessed: " + ", ".join(unassessed) + "."
    if outcome in ("NO_ANOMALY", "INCONCLUSIVE"):
        for h in causes:
            if h["status"] == "VERIFIED":
                h["status"], h["explanation"] = "PROBABLE", "Conditions match, but no verdict is possible: " + reason
    required = {c["condition"]: c["state"] for h in causes for c in h["conditions"]}
    required[symptom["condition"]] = symptom["state"]
    quality = {"required_conditions": len(required), "judgeable": sum(s in ("met", "failed") for s in required.values()),
               "excluded_readings": len(issues)}
    gaps = sorted({c["condition"] for h in causes if h["status"] != "REFUTED" for c in h["conditions"] if c["state"] != "met"})
    return {"scenario": scenario, "outcome": outcome, "causes": found, "reason": reason, "symptom": symptom,
            "hypotheses": causes, "data_issues": issues, "data_quality": quality, "missing_evidence": gaps,
            "data": sorted({o["source"].split(":")[0] for o in observations}) or ["none"],
            "confidence": "not scored; outcome reflects rule conditions, not a probability",
            "next_step": "Collect: " + ", ".join(gaps) if gaps else
                         "Investigate causes outside the listed set." if outcome == "UNKNOWN" else "Confirm with the service owner."}

def render(r: dict) -> str:
    e = lambda x: escape(str(x))
    body = "".join(f"<h2>{e(h['cause'])}: {e(h['status'])}</h2><p>{e(h['explanation'])}</p><ul>" + "".join(
        f"<li>{e(c['condition'])}: <b>{e(c['state'])}</b> {e('; '.join(c['evidence']))}</li>" for c in h["conditions"]) + "</ul>"
        for h in r["hypotheses"])
    return ("<!doctype html><meta charset='utf-8'><title>TracePilot assessment</title>"
            f"<body style='font:15px system-ui;max-width:52rem;margin:2rem auto'><h1>{e(r['scenario'])}: {e(r['outcome'])}</h1>"
            f"<p>Data source: {e(', '.join(r['data']))}. {e(r['reason'])}</p><p>Symptom: {e(r['symptom'])}</p>{body}"
            f"<p>Data issues: {e(r['data_issues'])}</p><p>Confidence: {e(r['confidence'])}</p><p>Next: {e(r['next_step'])}</p>")
