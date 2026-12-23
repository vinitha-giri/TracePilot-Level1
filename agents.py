"""Seven investigation agents over one run's evidence. They explain and time-order the
deterministic assessment (signature.py); they never upgrade a verdict."""
import json, math, os, time
from datetime import datetime, timezone
import signature

def load_events(service, synthetic, now):
    """Change events: a labelled fixture for synthetic runs, else TRACEPILOT_CHANGE_EVENTS (JSON list)."""
    if synthetic:
        first = {"payment-api": ("deployment", "synthetic payment-api v2.8.4 release"),
                 "checkout-api": ("configuration", "synthetic config revision 7 (tax_endpoint)")}.get(service)
        before = [{"service": service, "type": first[0], "description": first[1], "time": now - 120, "source": "synthetic"}] if first else []
        return before + [{"service": service, "type": "deployment", "description": "synthetic later release", "time": now, "source": "synthetic"}]
    path = os.environ.get("TRACEPILOT_CHANGE_EVENTS")
    if not path:
        return None
    with open(path, encoding="utf-8") as handle:
        return [dict(e, source="change-file") for e in json.load(handle) if e.get("service") == service]

def _condition_statuses(hypotheses):
    """Return separate lists for genuinely missing and conflicting readings."""
    conditions = [c for h in hypotheses for c in h.get("conditions", [])]
    missing = sorted({c["condition"] for c in conditions if c.get("state") == "missing"})
    conflicting = sorted({c["condition"] for c in conditions if c.get("state") == "conflicting"})
    return missing, conflicting


def investigate(key, result, graph, events_loader, now):
    a, obs = result["assessment"], result["observations"]
    usable = [o for o in obs if not signature.problem(o, now) and "OBS-" + o["name"] not in result["withdrawn_evidence"]]
    checks = {c["condition"]: c for h in a["hypotheses"] for c in h["conditions"]}

    def look(conditions):
        found = [checks[c] for c in conditions if c in checks]
        return {"inputs": [c["condition"] for c in found],
                "evidence": [e for c in found for e in c["evidence"]],
                "findings": [f"{c['condition']}: {c['state']}" for c in found],
                "contradictions": [c["condition"] for c in found if c["state"] == "conflicting"],
                "missing": [c["condition"] for c in found if c["state"] == "missing"]}

    def alert():
        s = a["symptom"]
        return {"inputs": [s["condition"]], "evidence": s["evidence"], "findings": [f"symptom {s['state']}"],
                "missing": [s["condition"]] if s["state"] == "missing" else [], "next_action": "Test the candidate causes."}

    def metrics():
        return look(f"{n} {op} {v}" for rules in signature.CAUSES[key].values() for n, op, v in rules)

    def confirm(family):
        return look(f"{n} {op} {v}" for n, op, v in signature.CONFIRM[key].values() if signature.CONFIRMERS[key][n][1] == family)

    def dependency():
        out = confirm("request traces")
        out["findings"] += [f"configured (not measured) edge: {e[0]} -> {e[1]}" for e in graph]
        if not out["evidence"]:
            out["status"] = "UNAVAILABLE"
        return out

    def lineage():
        out = look(f"{n} {op} {v}" for n, op, v in signature.CONFIRM[key].values()
                   if signature.CONFIRMERS[key][n][1] != "request traces")
        if not out["evidence"]:
            out["status"] = "UNAVAILABLE"
        return out

    def deployment():
        events = events_loader()
        if events is None:
            return {"status": "UNAVAILABLE", "missing": ["no change-event source configured"]}
        symptom_name, op, limit = signature.SYMPTOM[key]
        breaches = [o["time"] for o in usable if o["name"] == symptom_name and (o["value"] > limit if op == ">" else o["value"] < limit)]
        onset = min(breaches, default=None)
        out = {"inputs": [f"{len(events)} change events"], "findings": [], "rejected": [], "evidence": [], "missing": [],
               "timeline": []}
        for e in events:
            t = e.get("time")
            label = f"{e.get('type')} from {e.get('source')}: {e.get('description')}"
            if not isinstance(t, (int, float)) or not math.isfinite(t) or t > now + signature.FUTURE_SECONDS:
                out["rejected"].append(label + " (invalid or future timestamp)")
                continue
            out["evidence"].append(label)
            if onset is None:
                relation = "cannot be ordered: no breaching sample"
            elif t < onset:
                relation = f"{int(onset - t)}s before the first breaching sample; consistent with a trigger, not proof"
                out["findings"].append(f"{label}: {relation}")
            else:
                relation = "not before the first breaching sample"
                out["rejected"].append(f"{label} as trigger: {relation}")
            out["timeline"].append({"time": t, "event": label, "relation": relation})
        if onset is not None:
            out["timeline"].append({"time": onset, "event": "first breaching sample", "relation": "true onset may be earlier"})
        out["timeline"].sort(key=lambda x: x["time"])
        return out

    def verification():
        # Keep unavailable evidence distinct from contradictory readings.  The
        # assessment's aggregate missing_evidence list intentionally includes
        # both, so derive the agent fields from the underlying condition states.
        missing, conflicting = _condition_statuses(a["hypotheses"])
        return {"inputs": [h["cause"] for h in a["hypotheses"]],
                "findings": [f"{h['cause']}: {h['status']}. {h['explanation']}" for h in a["hypotheses"]],
                "rejected": [h["cause"] for h in a["hypotheses"] if h["status"] == "REFUTED"],
                "missing": missing, "contradictions": conflicting,
                "data_issues": a.get("data_issues", [])}

    def summary():
        gaps = [r["agent"] for r in reports if r["status"] != "COMPLETED"]
        return {"inputs": [f"{len(reports)} agent reports"],
                "findings": [f"{result['outcome']}: {a['reason']}", "Not completed: " + (", ".join(gaps) or "none")]}

    reports = []
    for name, job in (("Alert Analysis", alert), ("Metrics Investigation", metrics), ("Service Dependency", dependency),
                      ("Data Lineage", lineage), ("Deployment and Configuration", deployment),
                      ("Root Cause Verification", verification), ("Investigation Summary", summary)):
        started, clock = datetime.now(timezone.utc).isoformat(), time.perf_counter()
        report = {"agent": name, "status": "COMPLETED", "inputs": [], "evidence": [], "findings": [], "rejected": [],
                  "contradictions": [], "missing": [], "next_action": a["next_step"]}
        try:
            report.update(job())
        except Exception as exc:  # isolate the agent; never expose messages or paths
            report.update(status="FAILED", findings=[f"agent failed ({type(exc).__name__})"])
        found = "; ".join(report["findings"][:2]) or "no usable evidence"
        report.update(started_at=started, completed_at=datetime.now(timezone.utc).isoformat(),
                      duration_ms=round((time.perf_counter() - clock) * 1000, 3), summary=f"{report['status']}: {found}")
        reports.append(report)
    return reports

def apply(key, result, graph, synthetic, now):
    service = signature.SERVICES[key]
    reports = investigate(key, result, graph, lambda: load_events(service, synthetic, now), now)
    failed = [r["agent"] for r in reports if r["status"] == "FAILED"]
    result.update(agent_reports=reports, investigation_complete=all(r["status"] == "COMPLETED" for r in reports))
    if failed and result["outcome"] == "VERIFIED":
        reason = "Investigation incomplete; failed: " + ", ".join(failed)
        result.update(outcome="INCONCLUSIVE", status="ABSTAIN", diagnosis=None, causes=[], confidence=None)
        result["assessment"].update(outcome="INCONCLUSIVE", causes=[], reason=reason)
        result["verification"].update(status="ABSTAIN", reason=reason, confidence=None, winning_hypothesis=None)
        for h in result["assessment"]["hypotheses"] + result["hypotheses"]:
            if h["status"] == "VERIFIED":
                h.update(status="PROBABLE", explanation=reason)
