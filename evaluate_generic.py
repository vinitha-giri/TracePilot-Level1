"""Score the generic investigator on a case file. Do not tune against a holdout file."""
import json, sys
from generic_investigator import investigate_bundle

T = "2026-12-23T10:%02d:00Z"

def build(case):
    sources = {k: [{"timestamp": T % row[1], "component": row[0], "message": row[2], **(row[3] if len(row) > 3 else {})}
                   for row in case.get(k, [])] for k in ("logs", "health", "changes")}
    sources["metrics"] = [{"timestamp": T % 4, "component": c, "name": "failed_requests", "value": 30, "baseline": 1}
                          for c in sorted({row[0] for row in case.get("logs", [])})]
    if "metrics" in case:  # explicit [component, minute, value, baseline] rows replace the automatic spike
        sources["metrics"] = [{"timestamp": T % m, "component": c, "name": "failed_requests", "value": v, "baseline": b}
                              for c, m, v, b in case["metrics"]]
    return {"incident": {"id": case["id"], "observed": case.get("observed", 30), "threshold": 1, "detected_at": T % 10}, "sources": sources}

def evaluate(cases):
    rows = []
    judged = right = attributed = placed = 0
    for c in cases:
        bundle = build(c)
        r = investigate_bundle(bundle)
        used = {i for h in r.get("hypotheses", []) for i in h["evidence_ids"]}
        logs = [e for e in r["evidence"] if e["source"] == "logs"]
        if "relevant" in c:  # indices of log records that should count; records are matched by position
            for index, e in enumerate(logs):
                judged += 1
                right += (e["id"] in used) == (index in c["relevant"])
        if c.get("component") and r["status"] == "PROBABLE_RCA" and c["expect"]:
            placed += 1
            attributed += r["root_cause"]["component"] == c["component"]
        ids = {e["id"] for e in r["evidence"]}
        cited = all(s["evidence_ids"] and set(s["evidence_ids"]) <= ids for s in r.get("explanation", {}).get("causal_chain", []))
        rows.append({"id": c["id"], "kind": c.get("kind") or ("clear" if c["expect"] else "ambiguous"), "expect": c["expect"],
                     "status": r["status"], "domain": r["classification"]["failure_domain"], "citations_ok": cited})
    clear = [x for x in rows if x["kind"] == "clear"]
    other = [x for x in rows if x["kind"] == "ambiguous"]
    alarms = [x for x in rows if x["kind"] == "false_alarm"]
    said = [x for x in rows if x["status"] == "PROBABLE_RCA"]
    div = lambda a, b: round(a / b, 3) if b else None
    good = sum(x["status"] == "PROBABLE_RCA" and x["domain"] == x["expect"] for x in clear)
    benign = [x for x in rows if not x["expect"]]
    incidents = [x for x in rows if x["kind"] != "false_alarm"]
    return {"cases": len(rows), "clear_cases": len(clear),
            "clear_incident_recall": div(good, len(clear)),
            "diagnosis_precision": div(sum(x["domain"] == x["expect"] for x in said), len(said)),
            "benign_false_positive_rate": div(sum(x["status"] == "PROBABLE_RCA" for x in benign), len(benign)),
            "abstention_rate": div(sum(x["status"] == "INCONCLUSIVE" for x in incidents), len(incidents)),
            "evidence_relevance_accuracy": div(right, judged), "evidence_records_judged": judged,
            "root_cause_attribution_accuracy": div(attributed, placed),
            "clear_correct_diagnosis": sum(x["status"] == "PROBABLE_RCA" and x["domain"] == x["expect"] for x in clear),
            "clear_abstained": sum(x["status"] != "PROBABLE_RCA" for x in clear),
            "incorrect_diagnoses": sum(x["domain"] != x["expect"] for x in said),
            "ambiguous_cases": len(other), "ambiguous_abstained": sum(x["status"] != "PROBABLE_RCA" for x in other),
            "false_alarm_cases": len(alarms), "false_positives": sum(x["status"] != "NO_INCIDENT" for x in alarms),
            "citations_correct": sum(x["citations_ok"] for x in rows), "results": rows}

if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        print(json.dumps(evaluate(json.load(f)), indent=2))
