"""Rebuild findings from frozen Level 1 observations. Never trust supplied verdict text."""
from collections import defaultdict
from hashlib import sha256
import json
import re

import signature
from generic_investigator import INJECTION
from tracepilot import diagnostics, engine
from tracepilot.investigation import assess_hypotheses
from tracepilot.providers import strict_json


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def freeze(value):
    text = encode(value)
    if len(text) > 2_000_000:
        raise ValueError("Snapshot exceeds the planning budget")
    return strict_json(text)


def opaque(value):
    if isinstance(value, str) and re.fullmatch(r"(?:E-[a-f0-9]{12}|EV-[a-f0-9]{14}|RUN-[a-f0-9]{12})", value):
        return value
    try:
        return engine.identifier(value)
    except ValueError:
        return "masked-" + digest(value)[:12]


def base(target, domain, severity, summary, refs):
    return dict(affected_components=[target], domain=domain, severity=severity, summary=summary[:512],
                verified_causes=[], contributors=[], relationships=[], evidence_refs=sorted(refs),
                contradictions=[], diagnosis_confidence="none", candidates=[], uncertainty=[],
                missing=[], decisions=[], abstention=None)


def shipment(report, observations, removed, reader, budget, usage, diagnosis):
    alert = diagnostics.normalize_alert(report["alert"])
    legacy = alert["metric"] == "reported_lag_minutes"
    verifier = engine if legacy else diagnostics
    sources = engine.TOOLS if legacy else diagnostics.SOURCES
    raw = defaultdict(list)
    if observations is None:
        for item in report["evidence"]:
            if item["source"] in sources:
                raw[item["source"]].append(item["record"] if "record" in item else strict_json(item["detail"]))
    else:
        raw.update(observations)
    data, seen, steps = {}, set(), []

    def collect(source, payload):
        if isinstance(payload, list):
            payload = dict(source=source, as_of=alert["at"], records=payload)
        entries = verifier.retrieve(lambda _: payload, source, alert, seen)
        data[source] = [r for r in entries if r["id"] not in removed]

    for source in sources:
        if source in raw and source not in removed:
            collect(source, raw[source])
    for _ in range(budget + 1):
        checked, _ = verifier.verify(alert, data)
        if (not reader or usage["evidence_reads"] >= budget or
                checked["verdict"] == "false_alarm" or checked["diagnosis"]["kind"] in ("single", "multiple")):
            break
        filtered = any("applied_filter" in r for r in data.get("runs", []))
        order = ["metrics", "lineage", "runs", "changes" if filtered else "resources", "contracts"]
        key = next((k for k in order if k in sources and k not in data and k not in removed), None)
        if not key:
            break
        usage["evidence_reads"] += 1
        try:
            collect(key, freeze(reader(key)))
            steps.append(f"Read {key} to resolve missing causal evidence and reran verification.")
        except (LookupError, OSError, ValueError, TypeError):
            steps.append(f"Could not validate {key}. Stopped additional reads.")
            break

    hypotheses = assess_hypotheses(checked, data) if legacy else checked["hypotheses"]
    diagnosis.update(outcome=checked["verdict"], hypotheses=hypotheses,
                     episodes=[{key: event[key] for key in ("at", "component", "role", "causes", "evidence_ids")}
                               for event in checked["episodes"]])
    index = {r["id"]: r for rows in data.values() for r in rows}
    out = base(alert["target"], checked["domain"], checked["severity"],
               checked["finding"]["statement"], ["alert", *index])
    out["decisions"] = steps + ["Recomputed incident and causal support from retained Level 1 observations."]
    out["missing"] = checked["missing"]
    kind = checked["diagnosis"]["kind"]
    if checked["verdict"] == "false_alarm":
        out.update(abstention="False alarm. No operational change.", diagnosis_confidence="high")
    elif not legacy and kind == "ambiguous" and checked["episodes"]:
        # Independent live leaves can retain their own matched operation proofs.
        out["diagnosis_confidence"] = "low"
        out["uncertainty"].append("Only a subset of concurrent failures remains explained. Other paths may still block delivery.")
    elif kind not in ("single", "multiple"):
        out["abstention"] = "Investigate further. No unambiguous supported mechanism."
        if kind == "ambiguous" or any("Inconsistent" in a.get("hypothesis", "") for a in checked["alternatives"]):
            out["contradictions"].append("Competing observations or unresolved recovery.")
    else:
        out["diagnosis_confidence"] = "medium" if checked["root_cause"] else "low"
    if any("conflicting" in m for m in checked["missing"]):
        out["contradictions"].append("Earlier window measurements disagree or are incomplete.")
    proof = set(checked["diagnosis"]["evidence_ids"])
    for row in data.get("lineage", []):
        if row["id"] in proof:
            out["relationships"].append(dict(source=row["component"], target=row["downstream"],
                                              relation="feeds", evidence_refs=[row["id"]]))
            if "valid_until" in row and engine.utc(row["valid_until"]) <= engine.utc(alert["at"]):
                out["contradictions"].append("Causal path expired before the alert.")
    out["affected_components"] = sorted({alert["target"]} | {index[i]["component"] for i in proof}
                                        | {link["target"] for link in out["relationships"]})
    episodes = [] if out["abstention"] else checked["episodes"]
    for event in episodes:
        refs = event["evidence_ids"]
        event["evidence_ids"] = list(dict.fromkeys(refs + checked["finding"]["evidence_ids"]))
        event["reason"] = event["statement"][:512]
        status = next((index[i]["http_status"] for i in refs if "http_status" in index[i]
                       and index[i]["component"] == event["component"]), None)
        if event["causes"] in (["authorization"], ["dependency"]):
            event["causes"] = [{401: "authentication", 403: "permission", 429: "rate_limiting"}.get(
                status, "api_failure" if status and status >= 500 else "dependency")]
        if "contract" in event["causes"]:
            producer = next((index[i]["component"] for i in refs if "fields" in index[i]), None)
            if producer:
                event["producer"] = producer
        if "replay" in event:
            event["run_id"] = next(i for i in event["replay"]["evidence_ids"]
                                   if "dimensions" in index[i] and index[i]["at"] == event["at"])
            # Additional productive batches must reproduce their observed counts under
            # the same filter fingerprint and share a time-valid path to this target.
            replay = event["replay"]
            graph = engine.Lineage(data.get("lineage", []), alert["target"])
            good = next(index[i] for i in replay["evidence_ids"]
                        if i != event["run_id"] and "dimensions" in index[i])
            event["healthy"] = [replay["previous_counts"]]
            for row in reversed(data["runs"]):
                if len(event["healthy"]) == 16:
                    break
                if (row["component"] != event["component"] or row.get("outcome") != "success"
                        or engine.utc(row["at"]) >= engine.utc(good["at"])
                        or row.get("applied_filter") != good.get("applied_filter")
                        or row.get("rows_out", 0) <= 0 or graph.baseline_path(row, good) is None):
                    continue
                hist = row.get("dimensions", {}).get(replay["field"])
                if hist and sum(hist.get(v, 0) for v in set(replay["previous"])) == row["rows_out"]:
                    event["healthy"].append(hist)
                    event["evidence_ids"].append(row["id"])
        out["decisions"].append(f"{event['role'].capitalize()} at {event['at']} on {event['component']} "
                     + ", ".join(event["causes"]))
    return out, episodes, dict(alert=alert, data=data)


def profile(report, removed, diagnosis):
    name = report["assessment"]["scenario"]
    now = report.get("as_of")
    if now is None:
        now = max(r["time"] + r["age_seconds"] for r in report["observations"]
                  if r.get("age_seconds") is not None)
    rows = [r for r in report["observations"] if not r.get("withdrawn") and not r.get("excluded")
            and r["id"] not in removed and r["source"] not in removed and "observations" not in removed]
    rows = [r for r in rows if not signature.problem(r, now)]
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Ambiguous observation")
    verified = signature.assess(name, rows, now)
    diagnosis.update(outcome=verified["outcome"], hypotheses=[
        dict(hypothesis_id=h["cause"], assessment=h["status"],
             conditions=[dict(condition=c["condition"], state=c["state"]) for c in h["conditions"]])
        for h in verified["hypotheses"]])
    target = signature.SERVICES[name]
    out = base(target, "Service", "unknown", "Metric profile " + verified["outcome"],
               [opaque(r["id"]) for r in rows])
    out["missing"] = verified["missing_evidence"]
    episodes = []
    out["decisions"].append("Reassessed fresh profile measurements and required independent confirmation.")
    if verified["outcome"] != "VERIFIED":
        out["abstention"] = ("False alarm. No operational change." if verified["outcome"] == "NO_ANOMALY"
                             else "Independent service confirmation is insufficient.")
        if "conflict" in verified["reason"] or "disagree" in verified["reason"] or "contradict" in verified["reason"]:
            out["contradictions"].append("Profile evidence conflicts.")
    else:
        out["diagnosis_confidence"] = "medium"
        for cause in verified["causes"]:
            signal = signature.CONFIRM[name][cause][0]
            keys = {signature.SYMPTOM[name][0], signal, *(x[0] for x in signature.CAUSES[name][cause])}
            refs = [opaque(r["id"]) for r in rows if r["name"] in keys and
                    r["time"] == max(x["time"] for x in rows if (x["name"], x["source"]) == (r["name"], r["source"]))]
            mechanism = {"pool_acquire_trace_share": "pool_exhaustion", "consumer_backlog_growth": "overload",
                         "db_query_trace_share": "slow_queries", "loader_pending_rows": "loader_failure",
                         "source_unpublished_changes": "stalled_source"}.get(signal, "dependency")
            episodes.append(dict(component=target, evidence_ids=refs, causes=[mechanism], at=now, reason=cause))
    return out, episodes, dict(profile=name, as_of=now, rows=rows)


def generic(report, removed, observations, diagnosis):
    # Correlation alone cannot qualify a proposed edit. Accept only structural tags for investigation.
    root = report.get("root_cause") or {}
    target = opaque(root.get("component", "unknown"))
    rows = [r for r in report.get("evidence", []) if r["id"] not in removed and r["source"] not in removed]
    diagnosis.update(outcome="correlation_only", hypotheses=[
        dict(hypothesis_id=tag, assessment="unverified",
             support=[opaque(r["id"]) for r in rows if tag in r.get("tags", []) and
                      not r.get("untrusted_instruction_detected")])
        for tag in sorted({t for r in rows if not r.get("untrusted_instruction_detected")
                           for t in r.get("tags", []) if opaque(t) == t})])
    out = base(target, "Generic", "unknown", "Generic incident requires independent verification.",
               [opaque(r["id"]) for r in rows])
    if report.get("classification", {}).get("severity") in ("low", "medium", "high", "critical"):
        out["severity"] = report["classification"]["severity"]
    out["decisions"].append("Checked corroboration and limited generic correlations to investigation.")
    out["abstention"] = "No verified cause. Acquire independent evidence."
    if report.get("status") in ("FALSE_ALARM", "NO_ANOMALY"):
        out["abstention"] = "False alarm. No operational change."
        return out, [], rows
    linked = [r for r in rows if r["id"] in root.get("evidence_ids", []) and r.get("component") == target
              and r.get("interpretation") == "reports_failure" and not r.get("untrusted_instruction_detected")]
    if any(r.get("indicates_healthy") and r.get("component") == target for r in rows):
        out["contradictions"].append("Conflicting health observations require reconciliation.")
    if report.get("status") == "PROBABLE_RCA" and len({r["source"] for r in linked}) >= 2:
        out["diagnosis_confidence"] = "low"
        tags = {t for r in linked for t in r.get("tags", [])}
        if "sql_or_transformation" in tags:
            out["missing"].append("Compare the failed transformation projection with the delivered columns and required schema.")
        if "schema_or_data_contract" in tags:
            out["missing"].append("Retrieve both contract versions and the actual failing input.")
        # A trusted structured compiler observation can confirm a narrow projection fault.
        # Never parse SQL or elevate log wording into an executable change.
        proof = (observations or {}).get("projection")
        if (proof and "projection" not in removed and proof["id"] not in removed
                and "sql_or_transformation" in tags and not out["contradictions"]):
            key = engine.identifier(proof["id"])
            logs = [r for r in linked if r["source"] == "logs" and r["id"] == proof["log_id"]
                    and "sql_or_transformation" in r.get("tags", [])]
            columns = []
            for field in ("previous", "current", "delivered"):
                if not isinstance(proof[field], list) or not proof[field]:
                    raise ValueError("Expected column list")
                columns.append({engine.identifier(v) for v in proof[field]})
            before, after, delivered = columns
            if (len(logs) == 1 and proof["component"] == target == report["alert"]["target"]
                    and proof["at"] == logs[0]["timestamp"]
                    and 0 <= engine.utc(report["alert"]["at"]) - engine.utc(proof["at"]) <= 1800
                    and proof["error"] == "undefined_column" and key not in out["evidence_refs"]
                    and before <= delivered and after - delivered == {proof["missing_column"]}):
                out["evidence_refs"].append(key)
                out.update(domain="Transformation", diagnosis_confidence="medium", abstention=None,
                           summary="The new projection requires a column absent from the delivered schema.",
                           missing=["Confirm the intended transformation semantics."])
                refs = [key] + [opaque(r["id"]) for r in linked]
                event = dict(component=target, at=proof["at"], causes=["projection_mismatch"],
                             evidence_ids=refs, reason=out["summary"])
                return out, [event], [rows, proof]
    return out, [], rows


def diagnose(report, observations, removed, reader, budget, usage, diagnosis=None):
    diagnosis = {} if diagnosis is None else diagnosis
    if "assessment" in report and "observations" in report:
        result = profile(report, removed, diagnosis)
    elif "classification" in report:
        result = generic(report, removed, observations, diagnosis)
    else:
        result = shipment(report, observations, removed, reader, budget, usage, diagnosis)
    out = result[0]
    if any(INJECTION.search(t) or '"untrusted_instruction_detected":true' in t
           for t in (encode(report.get("evidence", [])), encode(observations), encode(report.get("alert")))):
        out["decisions"].append("Flagged instruction-like evidence. Free text excluded from decisions and model input.")
    return result
