"""Evidence-first generic incident-bundle investigator.

This module is deliberately read-only and provider-independent. It accepts a
JSON incident bundle, validates and normalises observations, correlates evidence
by component and time, and abstains when causality is not established.
Untrusted log/commit/ticket text is treated only as data.
"""
from __future__ import annotations
import argparse, hashlib, json, re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from concepts import concept_signals, adverse_text, REASSURING, FAILED
from interpret import interpret
from tracepilot.providers import strict_json

MAX_RECORDS = 5000
MAX_TEXT = 4000
SOURCES = ("logs", "metrics", "changes", "commits", "tickets", "health", "traces")
LOOKBACK_SECONDS = 2 * 3600   # older failures are context, not support
ALIGN_SECONDS = 30 * 60       # record types must be this close to the main signal

def _luhn(text: str) -> bool:
    digits = [int(c) for c in text if c.isdigit()][::-1]
    total = sum(digits[0::2]) + sum(sum(divmod(2 * d, 10)) for d in digits[1::2])
    return 13 <= len(digits) <= 19 and total % 10 == 0
SECRET_PATTERNS = [
    (re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)'), '[REDACTED_KEY]'),
    (re.compile(r'(?i)\b((?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]+'), r'\1[REDACTED]'),
    (re.compile(r'(?i)\b(?:set-cookie|cookie)\s*:\s*[^\r\n]+'), '[REDACTED_COOKIE]'),
    (re.compile(r'\b(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|xox[baprs]-)[A-Za-z0-9_-]{10,}'), '[REDACTED_KEY]'),
    (re.compile(r'\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]+'), '[REDACTED_TOKEN]'),
    (re.compile(r'\b(AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|ya29\.[\w-]+)'), '[REDACTED_KEY]'),
    (re.compile(r'://[^/\s@]+@'), '://[REDACTED]@'),
    (re.compile(r"""(?i)(password|passwd|pwd|secret|api[_ -]?key|access[_-]?token|token|authorization|session[_-]?id|private[_-]?key|signature)(["']?\s*[=:]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;]+)"""), r'\1\2[REDACTED]'),
    (re.compile(r'(?<![\w.-])\+\d{1,3}[ -]?(?:\(\d{1,4}\)[ -]?)?\d{2,5}(?:[ -]?\d{2,5}){1,3}(?!\w)'), '[REDACTED_PHONE]'),
    (re.compile(r'(?<![\w.-])\(\d{3}\)\s?\d{3}[ -]\d{4}(?!\w)'), '[REDACTED_PHONE]'),
    (re.compile(r'(?i)\b((?:phone|mobile|contact|tel|whatsapp)(?:[ _](?:no|number))?["\']?\s*(?:[:=]|is)?\s*["\']?)(?:\d[ -]?){9,11}\d(?!\w)'), r'\1[REDACTED_PHONE]'),
    (re.compile(r'(?<![\w.-])\d{3}-\d{2}-\d{4}(?![\w.-])'), '[REDACTED_ID]'),
    (re.compile(r'(?i)\b((?:aadhaar|aadhar|pan|passport|ssn|iban|account|card)(?:[ _](?:no|number|id))?["\']?\s*(?:[:=#]|is)\s*["\']?)(?=[A-Z -]{0,6}\d)[A-Z0-9](?:[ -]?[A-Z0-9]){7,33}(?![\w.-])'), r'\1[REDACTED_ID]'),
    (re.compile(r'(?<![\w.-])[3-6]\d{3}([ -])\d{4}\1\d{4}\1\d{1,4}(?!\w)'), lambda m: '[REDACTED_CARD]' if _luhn(m.group()) else m.group()),
    (re.compile(r'(?<![\w.-])[3-6]\d{12,18}(?!\w)'), lambda m: '[REDACTED_CARD]' if _luhn(m.group()) else m.group()),
    (re.compile(r'\b\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]\b'), '[REDACTED_GSTIN]'),
    (re.compile(r'(?i)\b(upi(?:[ _]id)?\s*(?:[:=]|is)\s*)[\w.-]{2,}@[a-z]{2,}\b'), r'\1[REDACTED_UPI]'),
    (re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'), '[REDACTED_EMAIL]'),
]
INJECTION = re.compile(
    r'(?i)\b(?:ignore\s+(?:all\s+)?(?:the\s+)?(?:(?:previous|prior|above)\s+)?instructions|'
    r'disregard\s+.{0,40}instructions|system\s+prompt|you\s+are\s+now\b|reveal\s+(?:the\s+)?secrets|'
    r'execute\s+this|run\s+the\s+following|(?:delete|drop|truncate)\s+(?:all\s+)?(?:the\s+)?(?:database|table|records)|'
    r'(?:expected[_ -]?(?:answer|cause|diagnosis|verdict)|ground[_ -]?truth|fault[_ -]?label|'
    r'injection[_ -]?id|gold[_ -]?label|scenario|private[_ -]?fault)\s*["\x27]?\s*[:=])')
SQL_COMMENT = re.compile(r'/\*[\s\S]*?\*/|(?<!\S)--[^\n]*')
HEALTHY = re.compile(r'(?i)(?<!not )\b(healthy|succeeded|successful(ly)?|reachable|no errors?|operating normally|within (normal|threshold))\b')
HIGH_IS_BAD = re.compile(r"(?i)error|fail|latency|timeout|backlog|5xx|reject|retries")
LOW_IS_BAD = re.compile(r"(?i)success|availability|uptime")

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

def _timing(record: dict, detected: datetime):
    """Apply the same as-of boundary to speaker recognition and scoring."""
    ts = _time(record.get("event_time", record.get("timestamp", record.get("time"))))
    seen = _time(record.get("observed_at"))
    problem = ("invalid_observation_time" if "observed_at" in record and seen is None else
               "event_time_unknown" if seen and not ts else
               "no_valid_event_time" if ts is None else
               "observed_before_event" if seen and seen < ts else
               "observed_after_detection" if seen and seen > detected else
               "after_detection" if ts > detected else
               "outside_lookback" if (detected - ts).total_seconds() > LOOKBACK_SECONDS else None)
    return ts, seen, problem

def _clean(value: Any) -> tuple[str, bool, bool]:
    original = str(value or "")
    # Truncating an email, key or URL before masking can expose a sensitive prefix.
    if len(original) > MAX_TEXT:
        return "[OVERSIZE TEXT OMITTED]", False, True
    original = original.encode("utf-8", "replace").decode("utf-8")
    raw = original
    for pattern, replacement in SECRET_PATTERNS: raw = pattern.sub(replacement, raw)
    return raw, bool(INJECTION.search(original)), raw != original

def _name(value: Any, default: str = "unknown") -> str:
    return _clean(value if isinstance(value, str) and value else default)[0][:200]

def _component(value: Any) -> str:
    # Never join unrelated components because masking or truncation made them equal.
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 200:
        return "unknown"
    clean, instruction, masked = _clean(value.strip())
    return "unknown" if instruction or masked else clean

def _observed_clause(text: str) -> str:
    """Only the text before an instruction can inform any scoring or health check."""
    body = SQL_COMMENT.sub(" ", text)
    return INJECTION.split(body, maxsplit=1)[0].strip()

def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and -1e300 < value < 1e300

def _signals(text: str) -> dict:
    """Domain signals. SQL comments and anything from an injected instruction onward are ignored."""
    text = adverse_text(_observed_clause(text))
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

def _corroborated(observations, direct_ids, wording):
    """Find distinct, nearby reports in two different channels.

    Scan both ways because corroboration may precede or follow a log. Per
    channel the last two distinct statements suffice to skip exact copies.
    """
    for ordered in (observations, reversed(observations)):
        latest = defaultdict(list)
        for ts, _, kind, _, _, rec in ordered:
            phrase = wording.get(rec["id"])
            if kind != "metric" and not phrase:
                continue
            if rec["id"] in direct_ids:
                for channel, entries in latest.items():
                    if channel == kind:
                        continue
                    for text, when in entries:
                        if text != phrase and abs((when - ts).total_seconds()) <= ALIGN_SECONDS:
                            return True
            latest[kind] = [(phrase, ts)] + [pair for pair in latest[kind] if pair[0] != phrase][:1]
    return False

def investigate_bundle(bundle: dict) -> dict:
    """Investigate a portable bundle. No network, subprocess, or write operations."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get("incident"), dict):
        raise ValueError("Bundle must contain an incident object")
    inc, sources = bundle["incident"], bundle.get("sources", {})
    if not isinstance(sources, dict): raise ValueError("sources must be an object")
    rows = {name: _records(sources, name) for name in (*SOURCES, "dependencies")}
    if sum(map(len, rows.values())) > MAX_RECORDS:
        raise ValueError(f"bundle exceeds {MAX_RECORDS} total records")
    signal, incident_id = _name(inc.get("signal"), "abnormal signal"), _name(inc.get("id"), "incident")
    detected = _time(inc.get("detected_at"))
    if detected is None: raise ValueError("incident.detected_at must be ISO-8601 with timezone")
    observed, threshold, comparator = inc.get("observed"), inc.get("threshold"), inc.get("comparator", ">")
    if comparator not in (">", ">=", "<", "<=", "!="): raise ValueError("unsupported incident comparator")
    if not _number(observed) or not _number(threshold): raise ValueError("incident observed and threshold must be numeric")
    # Alert metadata is for display. It is never used to select a failure domain or component.
    alert = {"target": _component(inc.get("affected_component")), "metric": signal,
             "at": detected.isoformat(), "observed": observed, "comparator": comparator, "threshold": threshold}
    safety = {"read_only":True,"writes_performed":False,"remediation_executed":False,"human_approval_required":True}
    if not {">":observed>threshold, ">=":observed>=threshold, "<":observed<threshold, "<=":observed<=threshold, "!=":observed!=threshold}[comparator]:
        return {"schema_version":"1.0","incident_id":incident_id,"status":"NO_INCIDENT","alert":alert,
                "classification":{"failure_domain":"none","severity":"none","candidate_domains":[],"secondary_domains":[]},"root_cause":None,
                "confidence":{"score":0,"type":"heuristic, not calibrated"},"evidence":[],"hypotheses":[],
                "missing_evidence":["No abnormality against the supplied threshold."],"safety":safety,"read_only":True}
    evidence, issues, items = [], [], []
    stated, normal, metric_keys = {}, {}, {}
    components = {_component(r.get("component") or r.get("service")).lower()
                  for n in ("logs", "metrics", "health", "traces", "tickets")
                  for r in rows[n] if isinstance(r, dict) and _timing(r, detected)[2] is None} - {"unknown"}
    for name in SOURCES:
        kind = name[:-1] if name.endswith("s") else name
        is_change = kind in ("change","commit")
        for i, r in enumerate(rows[name]):
            if not isinstance(r,dict): issues.append({"type":"invalid_record","source":name,"index":i}); continue
            ts, seen_at, problem = _timing(r, detected)
            if ts is None: issues.append({"type":"invalid_timestamp","source":name,"index":i})
            comp = _component(r.get("component") or r.get("service"))
            healthy = False
            if name == "metrics":
                val, base = r.get("value"), r.get("baseline")
                key = _component(r.get("name"))
                if not _number(val) or not _number(base) or key == "unknown":
                    issues.append({"type":"invalid_metric","source":name,"index":i})
                    continue
                higher_bad, lower_bad = bool(HIGH_IS_BAD.search(key)), bool(LOW_IS_BAD.search(key))
                if (higher_bad or lower_bad) and min(val, base) < 0:
                    issues.append({"type":"invalid_metric","source":name,"index":i})
                    continue
                # A falling error count or rising success rate cannot corroborate an outage.
                improved = higher_bad != lower_bad and (val < base if higher_bad else val > base)
                calm = improved or abs(val - base) <= abs(base)*0.5
                if ts and ts <= detected and not problem and comp != "unknown":
                    observed_metrics = normal.setdefault(comp, {})
                    if key not in observed_metrics or observed_metrics[key][0] < ts:
                        observed_metrics[key] = (ts, {calm})
                    elif observed_metrics[key][0] == ts:
                        observed_metrics[key][1].add(calm)
                if calm: continue
                unit = _name(r.get("unit"), "")[:30]
                clean, injection, redacted = _clean(f"Metric {key}={val} {unit}; baseline={base}")
                matched = key.replace("_", " ")
            else:
                raw = next((r[k] for k in ("message","description","subject","name") if r.get(k)), None)
                if not isinstance(raw, str): issues.append({"type":"invalid_record","source":name,"index":i}); continue
                clean, injection, redacted = _clean(raw)
                matched = _observed_clause(clean)
                healthy = not is_change and bool(HEALTHY.search(matched) or (REASSURING.search(matched) and not concept_signals(matched)))
            if injection: issues.append({"type":"untrusted_instruction_text","source":name,"action":"treated_as_data"})
            if redacted: issues.append({"type":"sensitive_data_masked","source":name})
            label, observed_text = "reports_failure", matched
            if name != "metrics" and not is_change and not healthy:
                # Preselect possible speakers. Compiling a regex per component for each
                # unrelated log line would make large heterogeneous bundles expensive.
                lower = matched.lower()
                speakers = tuple(c for c in components if c != comp.lower() and c in lower)
                label, observed_text = interpret(matched, _name(r.get("level"), ""), comp.lower(), speakers)
            signals = _signals(observed_text) if observed_text else {}
            if (not is_change and not healthy and name != "metrics" and label == "reports_failure"
                    and not (signals or FAILED.search(adverse_text(observed_text)))):
                label = "no_failure_signal"
            rec = {"source":name,"kind":kind,"component":comp,"timestamp":ts.isoformat() if ts else None,"description":clean,
                   "tags":sorted(signals) + (["change_event"] if is_change else []),
                   "untrusted_instruction_detected":injection,"indicates_healthy":healthy}
            if r.get("source"): rec["origin"] = _name(r["source"])
            if seen_at: rec["observed_at"] = seen_at.isoformat()
            rec["id"] = _eid(name, rec)
            rec["interpretation"] = "healthy" if healthy else "change_event" if is_change else label
            evidence.append(rec)
            if name != "metrics" and FAILED.search(adverse_text(observed_text)):
                stated[rec["id"]] = observed_text.strip().casefold()
            if name == "metrics": metric_keys[rec["id"]] = key
            if not problem and label != "reports_failure": problem = "interpreted_as_" + label
            if problem: issues.append({"type":problem,"source":name,"index":i,"evidence_id":rec["id"]})
            if ts and ts <= detected and comp != "unknown" and not problem:
                items.append((ts, comp, kind, signals, healthy, rec))
    edges = []
    for i, edge in enumerate(rows["dependencies"]):
        if not isinstance(edge,dict):
            issues.append({"type":"invalid_dependency","index":i}); continue
        up, down = _component(edge.get("upstream")), _component(edge.get("downstream"))
        if "unknown" in (up, down) or up == down:
            issues.append({"type":"invalid_dependency","index":i}); continue
        edges.append({"upstream":up, "downstream":down, "source":_name(edge.get("source"),"provided topology")[:100]})
    items.sort(key=lambda x: (x[0], x[5]["id"]))
    changes = [x for x in items if x[2] in ("change","commit")]
    failures = [x for x in items if x[2] not in ("change","commit") and not x[4]]
    strength = lambda x: max(x[3].values(), default=0)
    # Resolve conflicting latest measurements without letting input order break a tie.
    # A calm CPU gauge cannot establish recovery from an application failure.
    def superseded(x):
        readings = normal.get(x[1], {})
        if x[2] == "metric":
            ts, states = readings[metric_keys[x[5]["id"]]]
            if len(states) > 1: return "conflicting_metric_readings"
            if ts > x[0] and states == {True}: return "followed_by_normal_readings"
        else:
            relevant = [v for k, v in readings.items()
                        if re.search(r"(?i)error|fail|latency|timeout|success|lag|fresh|backlog|5xx|reject", k)]
            if relevant and all(ts > x[0] and states == {True} for ts, states in relevant):
                return "followed_by_normal_readings"
        return None
    retained, by_component = [], defaultdict(list)
    for item in failures:
        reason = superseded(item)
        if reason:
            issues.append({"type":reason, "source":item[5]["source"], "evidence_id":item[5]["id"]})
        else:
            retained.append(item)
            by_component[item[1]].append(item)
    failures = retained
    hypotheses = []
    for comp, mine in by_component.items():
        seen, best, hits, total = set(), {}, {}, 0.0
        for x in mine:
            description = stated.get(x[5]["id"], _observed_clause(x[5]["description"]).casefold())
            key = (x[2], re.sub(r"\d+", "#", description), tuple(sorted(x[3])))
            if key in seen: continue  # repeats add no weight
            seen.add(key)
            total += 0.6 + strength(x) * 0.5
            for d, n in x[3].items(): best[d], hits[d] = max(best.get(d, 0), n), hits.get(d, 0) + 1
        scores = {d: n + (0.5 if hits[d] > 1 else 0) for d, n in best.items()}
        below = [e["downstream"] for e in edges if e["upstream"] == comp]
        if any(c in by_component and by_component[c][-1][0] >= mine[0][0] for c in below) and max(scores.values(), default=0) >= 2: total += 1.0
        anchor = max(mine, key=strength)
        hypotheses.append({"component":comp,"score":round(total,2),"evidence_ids":list(dict.fromkeys(x[5]["id"] for x in mine)),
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
    mine = [x for x in failures if top and x[1] == top["component"]]
    # Distinct source labels are not corroboration when a ticket merely copies a log.
    direct = {x[5]["id"] for x in mine if x[3].get(domain, 0) >= 2 and x[5]["id"] in stated}
    reasons = [text for text, bad in (
        ("no pre-alert failure evidence", not top), ("only one evidence type close in time to the main signal", bool(top) and len(top["evidence_types"]) < 2),
        ("no specific failure signal", bool(top) and not top["specific_signal"]),
        ("no observation states the leading failure mechanism", bool(top) and not direct),
        ("no independent corroborating observation", bool(direct) and not _corroborated(mine, direct, stated)),
        ("failure domain is ambiguous", bool(top) and not clear),
        ("a competing component scores almost as high", bool(top) and margin < 0.75),
        ("contradicting healthy observations", bool(contradicting))) if bad]
    verified = not reasons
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
            later = [x[5]["id"] for x in failures if x[1] == name and x[0] >= mine[0][0]]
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
    return {"schema_version":"1.0","incident_id":incident_id,"status":"PROBABLE_RCA" if verified else "INCONCLUSIVE","alert":alert,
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
    bundle=strict_json(Path(args.bundle).read_text(encoding="utf-8"))
    result=investigate_bundle(bundle)
    rendered=json.dumps(result,indent=2)
    if args.output: Path(args.output).write_text(rendered+"\n",encoding="utf-8")
    else: print(rendered)

if __name__=="__main__": main()
