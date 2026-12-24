"""Public report projections. Only a domain verifier may assign a cause.

The source report stays intact for replay and specialist tools. The common
representation is deliberately smaller and never escalates a correlation.
"""
import json
from datetime import datetime, timezone


def envelope(origin, alert, verdict, domain, severity, diagnosis, confidence,
             missing, evidence, hypotheses, timeline, usage):
    """Validate claim references within this run, never against prior runs."""
    known = {row["id"] for row in evidence}
    referenced = set(diagnosis["evidence_ids"])
    for item in hypotheses:
        referenced.update(item["support"])
        referenced.update(item["counterevidence"])
    if not referenced <= known or (diagnosis["verified"] and not diagnosis["evidence_ids"]):
        raise ValueError("The report has insufficient citation provenance")
    return dict(version=1, origin=origin, alert=alert, verdict=verdict, domain=domain,
                severity=severity, diagnosis=diagnosis, confidence=confidence, missing=missing,
                evidence=evidence, hypotheses=hypotheses, timeline=timeline, usage=usage,
                safety=dict(read_only=True, target_writes=0, human_approval_required=True))


def accounting(usage, reads=0):
    return dict(execution=usage.get("execution", "offline_rules"),
                tool_calls=usage.get("tool_calls", reads),
                provider_attempts=usage.get("provider_attempts", 0),
                total_tokens=usage.get("total_tokens", 0),
                model=usage.get("requested_model"), fallback=usage.get("fallback", False),
                request_budget=usage.get("request_budget", 0))


def shipment(bundle, origin):
    report = bundle["report"]
    diagnosis = report["diagnosis"]
    grades = report["confidence_detail"]
    evidence = []
    for item in report["evidence"]:
        record = item["record"]
        evidence.append(dict(id=record["id"], source=item["source"], kind=item["source"],
                             at=record["at"], detail=json.dumps(record, sort_keys=True)))
    claim = report["root_cause"] or report["finding"]
    statement = claim["statement"]
    refs = claim["evidence_ids"]
    if not report["root_cause"] and diagnosis["causes"]:
        statement += " Supported factors: " + ", ".join(diagnosis["causes"]) + "."
        refs = list(dict.fromkeys([*refs, *diagnosis["evidence_ids"]]))
    hypotheses = [dict(title=h["hypothesis_id"], support=h["support"],
                       counterevidence=h["counterevidence"], assessment=h["assessment"])
                  for h in report["hypotheses"]]
    timeline = [dict(at=e["at"], stage=e["stage"], detail=e["detail"])
                for e in bundle.get("events", [])]
    if not timeline:
        timeline = [dict(at=None, stage=a["tool"], detail=a["result"]) for a in report["actions"]]
    return envelope(origin, report["alert"], report["verdict"], report["domain"], report["severity"],
                    dict(statement=statement, evidence_ids=refs, verified=bool(report["root_cause"])),
                    dict(value=report["confidence"], explanation=grades["incident"]["reason"] + " " +
                         grades["root_cause"]["reason"]), report["missing"], evidence,
                    hypotheses, timeline, accounting(bundle["usage"]))


def generic(result):
    classification = result["classification"]
    cause = result["root_cause"] or {}
    evidence = [dict(id=e["id"], kind=e["kind"], source=e["source"], at=e["timestamp"],
                     detail=e["description"]) for e in result["evidence"]]
    hypotheses = [dict(title=h["component"], support=h["evidence_ids"],
                       counterevidence=(result["explanation"]["contradicting_evidence_ids"]
                                        if h["component"] == result["explanation"]["leading_component"] else []),
                       assessment=h["causal_status"]) for h in result["hypotheses"]]
    timeline = [dict(at=e["time"], stage=e["kind"], detail=e["component"] + " · " + e["evidence_id"])
                for e in result.get("explanation", {}).get("timeline", [])]
    return envelope("Local JSON evidence bundle", result["alert"], result["status"],
                    classification["failure_domain"], classification["severity"],
                    dict(statement=cause.get("statement") or ("The supplied measurement is within its threshold."
                         if result["status"] == "NO_INCIDENT" else "No supported causal attribution."),
                         evidence_ids=cause.get("evidence_ids", []), verified=False),
                    dict(value=result["confidence"]["score"], explanation=result["confidence"].get("explanation", "Threshold not breached.")),
                    result["missing_evidence"], evidence, hypotheses, timeline, accounting({}))


def profile(view):
    result, state = view["result"], view["state"]
    obs, assessment = result["observation"], result["assessment"]
    alert = dict(target=state["service"], metric=obs["signal"], at=datetime.fromtimestamp(result["as_of"], timezone.utc).isoformat(),
                 comparator=obs["threshold"].split()[0], threshold=float(obs["threshold"].split()[-1]),
                 observed=state["value"])
    severity = obs["severity"]
    evidence = [dict(id=e["id"], kind=e["kind"], source=e["source"], at=e["observed_at"] or None,
                     detail=e["observation"]) for e in result["evidence"]]
    hypotheses = [dict(title=h["title"], support=h["supporting_evidence"],
                       counterevidence=h["contradicting_evidence"],
                       assessment=h["status"])
                  for h in result["hypotheses"]]
    timeline = [dict(at=a["started_at"], stage=a["agent"], detail=a["observations"])
                for a in result["agents"]]
    diagnosis = result["diagnosis"] or {}
    verified = result["outcome"] == "VERIFIED" and bool(diagnosis)
    missing = [*assessment["data_issues"], *assessment.get("missing_evidence", []), *result["verification"].get("failed_requirements", [])]
    if not verified and severity != "none":
        missing.append(result["next_step"])
    # Count source reads, not evidence rows, aliases, or verifier steps.
    queries = result["safety"].get("prometheus_requests", 0)
    reads = queries + int(state["source"] == "otlp" and not result.get("snapshot_of"))
    usage = accounting(result["planner"].get("usage", {}), reads)
    usage["prometheus_requests"] = queries
    usage["fallback"] = usage["execution"] == "fallback"
    domain = {"api_latency_p95": "Service latency", "http_5xx_rate": "Service errors",
              "freshness_lag": "Data freshness"}.get(alert["metric"], alert["metric"])
    return envelope(state["source"], alert, result["outcome"], domain, severity,
                    dict(statement=diagnosis.get("cause") or assessment["reason"],
                         evidence_ids=diagnosis.get("supporting_evidence", []), verified=verified),
                    dict(value=result["confidence"], explanation=result["verification"]["reason"]),
                    missing, evidence, hypotheses, timeline, usage)
