"""Deterministic causal-signature assessment over metric observations (synthetic or OTLP).

A cause is verified only when its symptom and every cause-specific condition are observed.
A failed condition refutes it. If every listed cause is refuted, the outcome is UNKNOWN.
"""
from __future__ import annotations
import time
from html import escape
from telemetry_runtime import SCHEMAS
# Compatibility exports for callers selecting a demo. assess() consumes only readings.
from profile_fixtures import CASES, synthetic, stream_confirmers

STALE_SECONDS, FUTURE_SECONDS = 300, 60
ALIGN_SECONDS = 120  # readings behind one VERIFIED cause must describe the same moment
SERVICES = {"payment": "payment-api", "freshness": "inventory-sync", "deploy": "checkout-api"}
UNITS = {m.name: m.unit for defs in SCHEMAS.values() for m in defs}
UNITS.update(fraud_latency_p95="ms", loader_failures="count")

# Required unit and source family for each independently measured signal.
CONFIRMERS = {
    "payment": {name: ("%", "request traces") for name in
                ("pool_acquire_trace_share", "db_query_trace_share", "fraud_trace_share")},
    "freshness": {"source_unpublished_changes": ("count", "source database"),
                  "consumer_backlog_growth": ("rows/min", "message broker"),
                  "loader_pending_rows": ("count", "warehouse staging")},
    "deploy": {name: ("%", "request traces") for name in
               ("tax_error_trace_share", "orders_db_trace_share", "payment_trace_share")},
}
UNITS.update(pool_wait_p95="ms", release_lead="sec", watermark_age="sec", source_writers="count",
             route_change_lead="sec", changed_route_probe_failures="count")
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
def profile_metrics(profile):
    """Only mechanism-specific metrics are accepted through external adapters."""
    return ({m.name for m in SCHEMAS[profile]} | set(CONFIRMERS[profile]) |
            {name for rules in CAUSES[profile].values() for name, _, _ in rules})


def from_otlp(scenario: str, snapshot: dict) -> list[dict]:
    if scenario not in SYMPTOM:
        raise ValueError("unknown scenario")
    mapped = profile_metrics(scenario)
    return [{"name": s["name"], "value": s["value"], "unit": s["unit"], "time": int(s["time_unix_nano"]) / 1e9,
             "source": "otlp:" + s["series"]} for s in snapshot["series"]
            if s["service"] == SERVICES[scenario] and s["name"] in mapped]

def problem(o: dict, now: float) -> str | None:
    """Why a reading cannot be used as evidence, or None."""
    if type(o["time"]) not in (float, int) or not -1e300 < o["time"] < 1e300:
        return "invalid timestamp"
    age = now - o["time"]
    return ("unknown metric" if o["name"] not in UNITS else
            "unit mismatch" if o["unit"] != UNITS.get(o["name"]) else
            "not finite" if type(o["value"]) not in (float, int) or not -1e300 < o["value"] < 1e300 else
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
            times = [r["time"] for n in [SYMPTOM[scenario][0], *(x[0] for x in rules), CONFIRM[scenario][title][0]] for r in usable.get(n, [])]
            if max(times) - min(times) > ALIGN_SECONDS:
                status, why = "PROBABLE", f"Not verified: the supporting readings are more than {ALIGN_SECONDS}s apart."
        causes.append({"cause": title, "status": status, "explanation": why, "conditions": checks + [confirm]})
    verified = [c["cause"] for c in causes if c["status"] == "VERIFIED"]
    probable = [c["cause"] for c in causes if c["status"] == "PROBABLE"]
    shares = [min(r["value"] for r in usable[n]) for title in verified
              if (n := CONFIRM[scenario][title][0]).endswith("_share")]
    all_shares = sum(max(r["value"] for r in rows) for n, rows in usable.items() if n in CONFIRMERS[scenario] and n.endswith("_share"))
    conflicted = [c["condition"] for h in causes if h["status"] != "REFUTED" for c in h["conditions"] if c["state"] == "conflicting"]
    if symptom["state"] == "failed":
        outcome, found, reason = "NO_ANOMALY", [], "The symptom is within its threshold."
    elif symptom["state"] != "met":
        outcome, found, reason = "INCONCLUSIVE", [], f"The symptom metric is {symptom['state']}."
    elif all_shares > 100:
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
    if outcome != "VERIFIED":
        for h in causes:
            if h["status"] == "VERIFIED":
                h["status"], h["explanation"] = "PROBABLE", "Conditions match, but no verdict is possible: " + reason
    required = {c["condition"]: c["state"] for h in causes for c in h["conditions"]}
    required[symptom["condition"]] = symptom["state"]
    quality = {"required_conditions": len(required), "judgeable": sum(s in ("met", "failed") for s in required.values()),
               "excluded_readings": len(issues)}
    gaps = sorted({c["condition"] for h in causes if h["status"] != "REFUTED" for c in h["conditions"] if c["state"] != "met"})
    if symptom["state"] in ("missing", "conflicting"):
        gaps.insert(0, symptom["condition"])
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
