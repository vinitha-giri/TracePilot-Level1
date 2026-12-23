"""Evidence-first generic incident-bundle investigator.

This module is deliberately read-only and provider-independent. It accepts a
JSON incident bundle, validates and normalises observations, correlates evidence
by component and time, and abstains when causality is not established.
Untrusted log/commit/ticket text is treated only as data.
"""
from __future__ import annotations
import argparse, hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from concepts import concept_signals, adverse_text, REASSURING, FAILED
from interpret import interpret

MAX_RECORDS = 5000
MAX_TEXT = 4000
LOOKBACK_SECONDS = 2 * 3600   # older failures are context, not support
ALIGN_SECONDS = 30 * 60       # record types must be this close to the main signal

def _luhn(text: str) -> bool:
    digits = [int(c) for c in text if c.isdigit()][::-1]
    total = sum(digits[0::2]) + sum(sum(divmod(2 * d, 10)) for d in digits[1::2])
    return 13 <= len(digits) <= 19 and total % 10 == 0
SECRET_PATTERNS = [
    (re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)'), '[REDACTED_KEY]'),
    (re.compile(r'(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}'), r'\1[REDACTED]'),
    (re.compile(r'\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]+'), '[REDACTED_TOKEN]'),
    (re.compile(r'\b(AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|ya29\.[\w-]+)'), '[REDACTED_KEY]'),
    (re.compile(r'(://[^/\s:@]+:)[^@\s/]+@'), r'\1[REDACTED]@'),
    (re.compile(r"""(?i)(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|token)(["']?\s*[=:]\s*["']?)[^\s,;"']+"""), r'\1\2[REDACTED]'),
    (re.compile(r'(?<![\w.-])\+\d{1,3}[ -]?(?:\(\d{1,4}\)[ -]?)?\d{2,5}(?:[ -]?\d{2,5}){1,3}(?![\w.-])'), '[REDACTED_PHONE]'),
    (re.compile(r'(?<![\w.-])\(\d{3}\)\s?\d{3}[ -]\d{4}(?![\w.-])'), '[REDACTED_PHONE]'),
    (re.compile(r'(?i)\b((?:phone|mobile|contact|tel|whatsapp)(?:[ _](?:no|number))?["\']?\s*(?:[:=]|is)?\s*["\']?)(?:\d[ -]?){9,11}\d(?![\w.-])'), r'\1[REDACTED_PHONE]'),
    (re.compile(r'(?<![\w.-])\d{3}-\d{2}-\d{4}(?![\w.-])'), '[REDACTED_ID]'),
    (re.compile(r'(?i)\b((?:aadhaar|aadhar|pan|passport|ssn|iban|account|card)(?:[ _](?:no|number|id))?["\']?\s*(?:[:=#]|is)\s*["\']?)(?=[A-Z -]{0,6}\d)[A-Z0-9](?:[ -]?[A-Z0-9]){7,33}(?![\w.-])'), r'\1[REDACTED_ID]'),
    (re.compile(r'(?<![\w.-])[3-6]\d{3}([ -])\d{4}\1\d{4}\1\d{1,4}(?![\w.-])'), lambda m: '[REDACTED_CARD]' if _luhn(m.group()) else m.group()),
    (re.compile(r'\b\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]\b'), '[REDACTED_GSTIN]'),
    (re.compile(r'(?i)\b(upi(?:[ _]id)?\s*(?:[:=]|is)\s*)[\w.-]{2,}@[a-z]{2,}\b'), r'\1[REDACTED_UPI]'),
    (re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'), '[REDACTED_EMAIL]'),
]
INJECTION = re.compile(r'(?i)(ignore\s+(all\s+)?(the\s+)?(previous|prior|above)\s+instructions|disregard\s+.{0,40}instructions|system\s+prompt|you\s+are\s+now\b|reveal\s+(the\s+)?secrets|execute\s+this|run\s+the\s+following|(delete|drop|truncate)\s+(all\s+)?(the\s+)?(database|table|records))')
SQL_COMMENT = re.compile(r'/\*[\s\S]*?\*/|(?<!\S)--[^\n]*')
HEALTHY = re.compile(r'(?i)(?<!not )\b(healthy|succeeded|successful(ly)?|reachable|no errors?|operating normally|within (normal|threshold))\b')

# (specificity, pattern): 3 names a mechanism, 2 is indicative, 1 is only a topic or symptom.
_R = {
 "schema_or_data_contract": ((3, r"(column|field)\b.{0,60}(not found|missing|does not exist)|missing .{0,30}(column|field)|unrecognized (name|column|field)|schema (mismatch|contract|drift|validation)|contract .{0,20}incompatible|type mismatch|serializ"), (1, r"\b(schema|column|contract)\b")),
 "sql_or_transformation": ((3, r"syntax error|division by zero|ambiguous column|(sql|query|transformation)\b.{0,40}(error|invalid)"), (2, r"\b(sql|dbt|transformation|query failed|relation)\b")),
 "authentication_permissions_connectivity": ((3, r"\b(403|401)\b|forbidden|permission[ _]denied|access denied|unauthori[sz]ed|authentication (failed|error|forbidden)|invalid credential|credentials? (expired|rejected)|key.{0,30}no longer valid|no longer valid.{0,30}key"), (1, r"\b(iam|permission|credential|service account)\b")),
 "database_connectivity": ((3, r"(database|postgres\w*|mysql|oracle|\bdb\b|jdbc).{0,60}(connection refused|timed? ?out|timeout|unreachable|could not connect)|(connection refused|timed? ?out|timeout|could not connect).{0,60}(database|postgres\w*|mysql|\bdb\b|jdbc)|too many connections|connection pool exhaust"), (2, r"connection (refused|reset)|could not connect")),
 "gcp_service": ((3, r"(gcp|google cloud|bigquery|pub/?sub|cloud (storage|run|sql)|dataflow).{0,60}(\b5\d\d\b|unavailable|outage|quota|degraded|internal error)"), (1, r"\b(gcp|bigquery|pubsub|cloud storage|cloud run|dataflow)\b")),
 "api_or_dependency": ((3, r"\b(429|502|503|504)\b|rate.?limit|too many requests|upstream (error|unavailable|timeout)"), (1, r"\b(api|dependency|upstream)\b")),
 "infrastructure_or_configuration": ((3, r"out of memory|\boom\w*|disk (full|space)|resource limit|misconfigur|invalid config|crashloop|dns (failure|resolution)"), (1, r"\b(configuration|config|terraform|network policy|infrastructure|endpoint)\b")),
 "data_quality": ((3, r"data quality|duplicate (rows|records|keys)|unexpected null|null (values|rate)|invalid values?"), (1, r"\b(null|duplicate|outlier)\b")),
 "data_pipeline": ((3, r"\b(pipeline|dag|task|ingest\w*|job|consumer|producer|cdc)\b.{0,40}(stall|stuck|skipped|deadlock|missed schedule|not triggered)|upstream task failed"), (1, r"\b(pipeline|etl|ingest\w*|loader|watermark|consumer|producer|cdc|airflow|dag|scheduler)\b")),
 "framework_or_application_code": ((3, r"traceback|null ?pointer|unhandled exception|segmentation fault|panic:|stack overflow"), (1, r"\b(exception|crash|bug|application)\b")),
}
RULES = {d: [(n, re.compile("(?i)" + p)) for n, p in rules] for d, rules in _R.items()}
VERIFY = {
 "schema_or_data_contract": "Compare the current schema with the consumer contract and the last successful run.",
 "sql_or_transformation": "Review the failing statement and model diff; reproduce it outside production.",
 "authentication_permissions_connectivity": "Review IAM audit logs and the caller's effective permissions (read only).",
 "database_connectivity": "Confirm the configured endpoint, database availability and connection metrics.",
 "gcp_service": "Check provider status, quota metrics and service audit logs.",
 "api_or_dependency": "Compare request rate with the provider limit and check the dependency's health.",
 "infrastructure_or_configuration": "Compare running configuration and resource metrics with the last good state.",
 "data_quality": "Profile the affected data against an earlier good partition.",
 "data_pipeline": "Check orchestrator run history, task states and watermarks.",
 "framework_or_application_code": "Obtain the full stack trace and compare deployed versions.",
}

def _time(value: Any) -> datetime | None:
    if not isinstance(value, str): return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None: return None
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError): return None

def _clean(value: Any) -> tuple[str, bool, bool]:
    original = str(value or "")[:MAX_TEXT]
    raw = original
    for pattern, replacement in SECRET_PATTERNS: raw = pattern.sub(replacement, raw)
    return raw, bool(INJECTION.search(original)), raw != original

def _name(value: Any, default: str = "unknown") -> str:
    return _clean(value if isinstance(value, str) and value else default)[0][:200]

def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and -1e300 < value < 1e300

def _signals(text: str) -> dict:
    """Domain signals. SQL comments and anything from an injected instruction onward are ignored."""
    text = SQL_COMMENT.sub(" ", text)
    found = INJECTION.search(text)
    if found: text = text[:found.start()]
    text = adverse_text(text)
    best = {d: max((n for n, p in rules if p.search(text)), default=0) for d, rules in RULES.items()}
    if REASSURING.search(text): best = {d: 0 for d in best}
    for d, n in concept_signals(text).items(): best[d] = max(best.get(d, 0), n)
    return {d: n for d, n in best.items() if n}

def _eid(source: str, record: dict) -> str:
    payload = json.dumps({"source": source, **record}, sort_keys=True, default=str)
    return "EV-" + hashlib.sha256(payload.encode()).hexdigest()[:14]

def _records(sources: dict, name: str) -> list[dict]:
    value = sources.get(name, [])
    if value is None: return []
    if not isinstance(value, list): raise ValueError(f"sources.{name} must be a list")
    if len(value) > MAX_RECORDS: raise ValueError(f"sources.{name} exceeds {MAX_RECORDS} records")
    return value

def investigate_bundle(bundle: dict) -> dict:
    """Investigate a portable bundle. No network, subprocess, or write operations."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get("incident"), dict):
        raise ValueError("Bundle must contain an incident object")
    inc, sources = bundle["incident"], bundle.get("sources", {})
    if not isinstance(sources, dict): raise ValueError("sources must be an object")
    signal, incident_id = _name(inc.get("signal"), "abnormal signal"), _name(inc.get("id"), "incident")
    detected = _time(inc.get("detected_at"))
    if detected is None: raise ValueError("incident.detected_at must be ISO-8601 with timezone")
    observed, threshold, comparator = inc.get("observed"), inc.get("threshold"), inc.get("comparator", ">")
    if comparator not in (">", ">=", "<", "<=", "!="): raise ValueError("unsupported incident comparator")
    if not _number(observed) or not _number(threshold): raise ValueError("incident observed and threshold must be numeric")
    safety = {"read_only":True,"writes_performed":False,"remediation_executed":False,"human_approval_required":True}
    if not {">":observed>threshold, ">=":observed>=threshold, "<":observed<threshold, "<=":observed<=threshold, "!=":observed!=threshold}[comparator]:
        return {"schema_version":"1.0","incident_id":incident_id,"status":"NO_INCIDENT",
                "classification":{"failure_domain":"none","severity":"none","candidate_domains":[],"secondary_domains":[]},"root_cause":None,
                "confidence":{"score":0,"type":"heuristic, not calibrated"},"evidence":[],"hypotheses":[],
                "missing_evidence":["No abnormality against the supplied threshold."],"safety":safety,"read_only":True}
    evidence, issues, items = [], [], []
    stated, normal = {}, {}   # record id -> observed wording; component -> {metric: (time, is normal)}
    components = tuple({_name(r.get("component") or r.get("service")) for n in ("logs","metrics","health","traces","tickets")
                        for r in (sources.get(n) if isinstance(sources.get(n), list) else []) if isinstance(r, dict)} - {"unknown"})
    for name in ("logs","metrics","changes","commits","tickets","health","traces"):
        kind = name[:-1] if name.endswith("s") else name
        is_change = kind in ("change","commit")
        for i, r in enumerate(_records(sources,name)):
            if not isinstance(r,dict): issues.append({"type":"invalid_record","source":name,"index":i}); continue
            ts = _time(r.get("event_time") or r.get("timestamp") or r.get("time"))
            seen_at = _time(r.get("observed_at"))
            if ts is None: issues.append({"type":"invalid_timestamp","source":name,"index":i})
            comp = _name(r.get("component") or r.get("service"))
            healthy = False
            if name == "metrics":
                val, base = r.get("value"), r.get("baseline")
                if not _number(val): issues.append({"type":"invalid_metric","source":name,"index":i}); continue
                calm = _number(base) and abs(val - base) <= abs(base)*0.5
                if _number(base) and ts and ts <= detected:
                    key = str(r.get("name"))
                    if key not in normal.setdefault(comp, {}) or normal[comp][key][0] <= ts: normal[comp][key] = (ts, calm)
                if not _number(base) or calm: continue
                label = _name(r.get("name"), "unnamed")[:100]
                text = f"Metric {label}={val} {str(r.get('unit',''))[:30]}; baseline={base}"
                matched = label.replace("_"," ")
            else:
                raw = next((r[k] for k in ("message","description","subject","name") if r.get(k)), name)
                if not isinstance(raw, str): issues.append({"type":"invalid_record","source":name,"index":i}); continue
                text = matched = raw
                bare = SQL_COMMENT.sub(" ",raw[:MAX_TEXT])
                healthy = not is_change and bool(HEALTHY.search(bare) or (REASSURING.search(bare) and not concept_signals(bare)))
            clean, injection, redacted = _clean(text)
            if injection: issues.append({"type":"untrusted_instruction_text","source":name,"action":"treated_as_data"})
            if redacted: issues.append({"type":"sensitive_data_masked","source":name})
            label, observed_text = "reports_failure", matched[:MAX_TEXT]
            if name != "metrics" and not is_change and not healthy:
                label, observed_text = interpret(SQL_COMMENT.sub(" ", matched[:MAX_TEXT]), str(r.get("level") or ""), comp, components)
            signals = _signals(observed_text) if observed_text else {}
            rec = {"source":name,"kind":kind,"component":comp,"timestamp":ts.isoformat() if ts else None,"description":clean,
                   "tags":sorted(signals) + (["change_event"] if is_change else []),
                   "untrusted_instruction_detected":injection,"indicates_healthy":healthy}
            if seen_at: rec["observed_at"] = seen_at.isoformat()
            rec["id"] = _eid(name, rec); rec["interpretation"] = "healthy" if healthy else label; evidence.append(rec)
            stated[rec["id"]] = _clean(observed_text)[0] if name != "metrics" else ""
            problem = ("event_time_unknown" if seen_at and not ts else "observed_before_event" if seen_at and ts and seen_at < ts else
                       "outside_lookback" if ts and (detected - ts).total_seconds() > LOOKBACK_SECONDS else
                       "interpreted_as_" + label if label != "reports_failure" else None)
            if problem: issues.append({"type":problem,"source":name,"index":i,"evidence_id":rec["id"]})
            if ts and ts <= detected and comp != "unknown" and not problem:
                items.append((ts, comp, kind, signals, healthy, rec))
    edges = []
    for i, edge in enumerate(_records(sources,"dependencies")):
        if not isinstance(edge,dict) or not edge.get("upstream") or not edge.get("downstream"):
            issues.append({"type":"invalid_dependency","index":i}); continue
        edges.append({"upstream":_name(str(edge["upstream"])),"downstream":_name(str(edge["downstream"])),
                      "source":_name(edge.get("source"),"provided topology")[:100]})
    items.sort(key=lambda x: (x[0], x[5]["id"]))
    changes = [x for x in items if x[2] in ("change","commit")]
    failures = [x for x in items if x[2] not in ("change","commit") and not x[4]]
    strength = lambda x: max(x[3].values(), default=0)
    # A failure followed only by normal readings for that component has recovered.
    def recovered(x):
        # Only metrics that would show a failure can show recovery; a calm CPU reading cannot.
        seen = {k: v for k, v in normal.get(x[1], {}).items() if re.search(r"(?i)error|fail|latency|timeout|success|lag|fresh|backlog|5xx|reject", k)}
        later = [v for v in seen.values() if v[0] > x[0]]
        return x[2] != "metric" and bool(later) and len(later) == len(seen) and all(calm for _, calm in later)
    gone = [x for x in failures if recovered(x)]
    for x in gone: issues.append({"type":"followed_by_normal_readings","source":x[5]["source"],"evidence_id":x[5]["id"]})
    failures = [x for x in failures if x not in gone]
    hypotheses = []
    for comp in sorted({x[1] for x in failures}):
        mine = [x for x in failures if x[1] == comp]
        seen, best, hits, total = set(), {}, {}, 0.0
        for x in mine:
            key = (x[2], re.sub(r"\d+", "#", x[5]["description"].lower()))
            if key in seen: continue  # repeats add no weight
            seen.add(key)
            total += 0.6 + strength(x) * 0.5
            for d, n in x[3].items(): best[d], hits[d] = max(best.get(d, 0), n), hits.get(d, 0) + 1
        scores = {d: n + (0.5 if hits[d] > 1 else 0) for d, n in best.items()}
        below = [e["downstream"] for e in edges if e["upstream"] == comp]
        if any(x[1] in below and x[0] >= mine[0][0] for x in failures) and max(scores.values(), default=0) >= 2: total += 1.0
        near = [c for c in changes if c[1] == comp]
        anchor = max(mine, key=strength)
        hypotheses.append({"component":comp,"score":round(total,2),"evidence_ids":[x[5]["id"] for x in mine],
                           "evidence_types":sorted({x[2] for x in mine if abs((x[0] - anchor[0]).total_seconds()) <= ALIGN_SECONDS}),"failure_tags":sorted(scores),"domain_scores":scores,
                           "specific_signal":any(strength(x) >= 2 for x in mine),"first_seen":mine[0][0].isoformat(),
                           "pre_alert_records":len(mine),"causal_status":"unconfirmed_candidate"})
    hypotheses.sort(key=lambda h: (-h["score"], h["first_seen"], h["component"]))
    top = hypotheses[0] if hypotheses else None
    margin = (top["score"] - hypotheses[1]["score"]) if len(hypotheses) > 1 else (top["score"] if top else 0)
    ranked = sorted((top or {}).get("domain_scores",{}).items(), key=lambda kv: (-kv[1], kv[0]))
    clear = bool(ranked) and ranked[0][1] >= 2 and (len(ranked) == 1 or ranked[0][1] >= ranked[1][1] + 1 or ranked[0][1] >= 3 > ranked[1][1])
    domain = ranked[0][0] if clear else ("multiple_or_uncertain" if ranked else "unclassified")
    candidates = sorted({d for h in hypotheses for d in h["failure_tags"]})
    contradicting = [x[5]["id"] for x in items if top and x[4] and x[1] == top["component"] and (x[2] == "health" or domain in x[3])]
    reasons = [text for text, bad in (
        ("no pre-alert failure evidence", not top), ("only one evidence type close in time to the main signal", bool(top) and len(top["evidence_types"]) < 2),
        ("no specific failure signal", bool(top) and not top["specific_signal"]),
        ("no log states that anything failed", bool(top) and not any(x[2] != "metric" and FAILED.search(adverse_text(stated.get(x[5]["id"], ""))) for x in failures if x[1] == top["component"])),
        ("failure domain is ambiguous", bool(top) and not clear),
        ("a competing component scores almost as high", bool(top) and margin < 0.75),
        ("contradicting healthy observations", bool(contradicting))) if bad]
    verified = not reasons
    mine = [x for x in failures if top and x[1] == top["component"]]
    triggers = [c for c in changes if mine and c[1] == top["component"] and c[0] <= mine[0][0] and (mine[0][0] - c[0]).total_seconds() <= LOOKBACK_SECONDS]
    factors = {"base":20, "evidence_types":10*min(len(top["evidence_types"]),3) if top else 0,
               "specific_signal":15 if top and top["specific_signal"] else 0, "separation":10 if top and margin >= 1.5 else 0,
               "contradiction":-25 if contradicting else 0,
               "ambiguity":0 if clear else -15}
    score = max(0, min(85, sum(factors.values()))) if top else 10
    if not verified: score = min(score, 59)
    if verified: top["causal_status"] = "probable_candidate"
    downstream, frontier = [], [top["component"]] if top else []
    visited = set(frontier)
    while frontier and len(visited) <= 500:
        current = frontier.pop(0)
        for edge in edges:
            if edge["upstream"] == current and edge["downstream"] not in visited:
                visited.add(edge["downstream"]); downstream.append(edge["downstream"]); frontier.append(edge["downstream"])
    chain = []
    def step(claim, relation, ids):
        chain.append({"step":len(chain)+1,"claim":claim,"relation":relation,"evidence_ids":ids})
    if top:
        for c in triggers[-2:]:
            step(f"A change was recorded on {top['component']} before the first failure; no causal link is established", "temporal_correlation_only", [c[5]["id"]])
        strongest = max(mine, key=strength)
        step(f"{top['component']} shows {domain.replace('_',' ')} evidence", "observed", [strongest[5]["id"]])
        others = [x[5]["id"] for x in mine if x is not strongest]
        if others: step(f"Further abnormal observations on {top['component']}", "observed", others)
        for name in downstream:
            later = [x[5]["id"] for x in failures if x[1] == name]
            if later: step(f"{name}, a downstream dependency, also shows failures", "dependency_and_timing", later)
    missing = [f"No {label} were supplied." for label, kinds in (("log records",("log",)), ("baselined metric anomalies",("metric",)),
               ("change or commit history",("change","commit"))) if not any(r["kind"] in kinds for r in evidence)]
    if not edges: missing.append("No dependency topology was supplied; blast radius cannot be established.")
    if not top: missing.append("No component has qualifying pre-alert evidence.")
    skipped = sorted({i["type"].replace("interpreted_as_","") for i in issues if i["type"].startswith(("interpreted_as_","followed_by"))})
    if skipped: missing.append("Records not used as failure evidence: " + ", ".join(skipped) + ".")
    if not verified: missing.append("Needed: a record stating an observed failure, plus an abnormal metric on the same component close in time.")
    first = failures[0][1] if failures else None
    why = ("No candidate." if not top else
           f"{top['component']} scores {top['score']} from {', '.join(top['evidence_types'])} evidence; the next candidate is {margin:.2f} lower."
           if len(hypotheses) > 1 else f"{top['component']} is the only component with pre-alert failure evidence.")
    used = {x[5]["id"] for x in failures} | {c[5]["id"] for c in changes}
    healthy_ids = {x[5]["id"] for x in items if x[4]}
    excluded = {i["evidence_id"]: i["type"] for i in issues if "evidence_id" in i}
    def why_not(e):
        if e["id"] in excluded: return excluded[e["id"]]
        if not e["timestamp"]: return "no_valid_event_time"
        if _time(e["timestamp"]) > detected: return "after_detection"
        if e["component"] == "unknown": return "no_component"
        return "reports_healthy" if e["id"] in healthy_ids else None
    rejected = [{"evidence_id":e["id"],"reason":why_not(e)} for e in evidence if e["id"] not in used and why_not(e)]
    timeline = [{"time":e["timestamp"],"component":e["component"],"kind":e["kind"],"evidence_id":e["id"]}
                for e in sorted(evidence, key=lambda e: e["timestamp"] or "9999")]
    considered = [{"evidence_id":c[5]["id"],"component":c[1],"assessment":
                   ("same topic as the failure; not proof of cause" if domain in c[3] else "no evident relation to the failure")
                   + ("" if c in triggers else "; not a possible trigger by component or time")} for c in changes]
    explanation = {"timeline":timeline,"rejected_evidence":rejected,"changes_considered":considered,"abnormal_signal":f"{signal}: observed {observed} {comparator} threshold {threshold}",
                   "first_affected_component":first, "leading_component":top["component"] if top else None,
                   "supporting_evidence_ids":top["evidence_ids"] if top else [], "contradicting_evidence_ids":contradicting,
                   "possible_triggers":[c[5]["id"] for c in triggers], "why_leading":why, "downstream_candidates":downstream,
                   "causal_chain":chain, "verification_needed":[VERIFY[d] for d in ([domain] if clear else candidates[:3])],
                   "abstention_reasons":reasons}
    root = {"component":top["component"],
            "statement":f"Probable {domain.replace('_',' ')} at {top['component']}. An engineer must confirm the causal mechanism.",
            "failure_domains":[domain]+[d for d in top["failure_tags"] if d != domain],"evidence_ids":top["evidence_ids"],
            "downstream_impact_candidates":downstream,"causal_chain":chain} if verified else None
    severity = str(inc.get("severity","unknown")).lower()
    return {"schema_version":"1.0","incident_id":incident_id,"status":"PROBABLE_RCA" if verified else "INCONCLUSIVE",
            "classification":{"failure_domain":domain,"candidate_domains":candidates,
                              "secondary_domains":[d for d in candidates if d != domain],
                              "severity":severity if severity in ("critical","high","medium","low") else "unknown",
                              "first_affected_component":first if verified else None},
            "root_cause":root,"explanation":explanation,
            "confidence":{"score":score,"type":"evidence-weighted heuristic, not calibrated probability","factors":factors,
                          "explanation":"Abstained: "+"; ".join(reasons)+"." if reasons else "Specific signal, two evidence types and separation from alternatives.",
                          "limitations":"Keyword-based signals; independence means different record types, not verified sources."},
            "hypotheses":hypotheses,"evidence":evidence,"dependency_edges":edges,"missing_evidence":missing,
            "data_handling":{"untrusted_text_is_data":True,"issues":issues,"secrets_masked":True},
            "safety":safety,"approval_boundary":"Level 1 diagnosis only; no changes are applied."}

def main():
    parser=argparse.ArgumentParser(description="Run TracePilot generic read-only incident bundle investigation")
    parser.add_argument("bundle",help="Path to incident bundle JSON")
    parser.add_argument("--output",help="Optional output JSON path (writes only local report file)")
    args=parser.parse_args()
    bundle=json.loads(Path(args.bundle).read_text(encoding="utf-8"))
    result=investigate_bundle(bundle)
    rendered=json.dumps(result,indent=2)
    if args.output: Path(args.output).write_text(rendered+"\n",encoding="utf-8")
    else: print(rendered)

if __name__=="__main__": main()
