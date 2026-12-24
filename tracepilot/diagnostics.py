"""Read-only multi-signal adapter and verifier. No simulator or scenario imports."""
import math
import re
from time import perf_counter

from tracepilot.engine import (clean_alert, clean_record, identifier, confidence_for, DuplicateID,
                    claim, ids, alt, explain_event)
from tracepilot.temporal import Lineage, paths, utc

# Normalized signals have a unit and a direct measurement from the target.
# The comparator and threshold belong to the supplied service objective.
SIGNALS = {
    "delivery_delay_seconds": ("s", lambda m: utc(m["at"]) - utc(m["last_write_utc"])),
    "loss_percent": ("%", lambda m: 100 * (m["expected"]-m["delivered"]) / m["expected"]),
    "error_percent": ("%", lambda m: 100 * m["errors"] / m["requests"]),
    "latency_ms": ("ms", lambda m: m["duration_ms"]),
}
SOURCES = {
    "metrics": "Compare the alert with independently recorded target counters.",
    "lineage": "Establish dependency links valid during the affected batch.",
    "runs": "Trace the target batch backwards through observed waits and outcomes.",
    "resources": "Check the failing operation against its capacity, request or write counters.",
    "changes": "Replay the observed input under the previous and applied rules.",
    "contracts": "Compare delivered fields with the active consumer contract.",
}
METRICS = {"expected", "delivered", "requests", "errors", "duration_ms"}
COUNTERS = {"requests", "errors", "status", "response_ms", "network_ms", "service_ms",
            "timeouts", "deadline_ms", "endpoints", "lookup_errors", "cpu_pct", "runnable",
            "throttled_ms", "pool_size", "leased", "sessions_free", "wait_ms",
            "connect_errors", "requested", "committed", "rejected"}
FIELDS = {
    "lineage": {"downstream", "valid_until"}, "metrics": {"last_write_utc"},
    "resources": set(), "contracts": {"fields", "required"}, "changes": {"allowed", "field"},
    "runs": {"outcome", "rows_in", "rows_out", "http_status", "applied_filter",
             "received_fields", "dimensions", "expected_rows_out"},
}


def normalize_alert(raw):
    if raw["metric"] == "reported_lag_minutes":
        return clean_alert(raw)
    metric = raw["metric"]
    if not isinstance(metric, str) or metric not in SIGNALS or raw["comparator"] != ">=":
        raise ValueError("Unsupported signal")
    start = raw.get("window_start", raw["at"])
    if utc(start) > utc(raw["at"]):
        raise ValueError("Invalid observation window")
    limit = 100 if SIGNALS[metric][0] == "%" else 10**9
    if not all(type(raw[k]) in (int, float) and 0 <= raw[k] <= limit
               for k in ("observed", "threshold")) or raw["threshold"] == 0:
        raise ValueError("Invalid signal value")
    if raw["observed"] < raw["threshold"]:
        raise ValueError("Expected an objective breach")
    return dict(target=identifier(raw["target"]), at=raw["at"], window_start=start,
                metric=metric, observed=raw["observed"], threshold=raw["threshold"], comparator=">=")


def normalize(source, raw):
    # Unknown fields, including all free text, never reach reports or the planner.
    allowed = FIELDS[source] | {"id", "component", "at"}
    fields = {k: v for k, v in raw.items() if k in allowed}
    rec = clean_record(fields)
    if fields != rec:
        raise ValueError("Malformed record")
    if source in ("metrics", "resources", "runs"):
        if not re.fullmatch(r"B-[0-9a-f]{12}", raw["batch"]):
            raise ValueError("Invalid batch reference")
        rec["batch"] = raw["batch"]
    counters = METRICS if source == "metrics" else COUNTERS if source == "resources" else ()
    for key in sorted(counters):
        if key in raw:
            value = raw[key]
            if type(value) is not int or not 0 <= value < 10**9:
                raise ValueError("Invalid counter")
            rec[key] = value
    if source == "runs":
        waiting = raw["waiting_for"]
        if (not isinstance(waiting, list) or len(waiting) > 16 or len(set(waiting)) != len(waiting)
                or not {"outcome", "rows_in", "rows_out"} <= rec.keys()):
            raise ValueError("Incomplete trace")
        rec["waiting_for"] = [identifier(x) for x in waiting]
    if source == "lineage" and "downstream" not in rec:
        raise ValueError("Missing dependency")
    if source == "changes" and not FIELDS[source] <= rec.keys():
        raise ValueError("Missing version")
    return rec


def retrieve(read, source, alert, seen):
    if source not in SOURCES:
        raise ValueError("Disallowed source")
    envelope = read(source)
    end = utc(alert["at"])
    if (envelope["source"] != source or utc(envelope["as_of"]) != end or
            envelope.get("unavailable_after") and utc(envelope["unavailable_after"]) < end):
        raise ValueError("Incomplete snapshot")
    records = envelope["records"]
    if not isinstance(records, list) or len(records) > 256:
        raise ValueError("Invalid batch")
    rows = [normalize(source, r) for r in records if utc(r["at"]) <= end]
    found = {r["id"] for r in rows}
    if len(found) != len(rows) or found & seen:
        raise DuplicateID("Ambiguous citation")
    seen.update(found)
    return sorted(rows, key=lambda r: (utc(r["at"]), r["id"]))


def confirmation(alert, data):
    direct = [m for m in data.get("metrics", []) if m["component"] == alert["target"]
              and utc(m["at"]) == utc(alert["at"])]
    if len(direct) == 1:
        unit, measure = SIGNALS[alert["metric"]]
        try:
            value = measure(direct[0])
            if 0 <= value <= (100 if unit == "%" else 10**9):
                return direct[0], value
        except (KeyError, ZeroDivisionError):
            pass
    return None, None


def trace(alert, measured, data):
    """Follow explicit parent waits, not every unhealthy node on a possible path."""
    end = utc(alert["at"])
    graph = Lineage(data.get("lineage", []), alert["target"])
    edges, _ = graph.at(end)
    frame = [r for r in data.get("runs", []) if utc(r["at"]) == end and r["batch"] == measured["batch"]]
    by_node = {r["component"]: r for r in frame}
    target = by_node.get(alert["target"])
    if not target or len(by_node) != len(frame):
        return []
    metric = alert["metric"]
    if metric == "delivery_delay_seconds" and target["rows_out"] != 0:
        return []
    if metric == "loss_percent" and (target["rows_out"] != measured["delivered"] or
                                     target.get("expected_rows_out") != measured["expected"]):
        return []
    if metric == "error_percent" and (target["rows_in"] != measured["requests"] or
                                      target["rows_in"] - target["rows_out"] != measured["errors"]):
        return []
    queue = [(target, [target])]
    visited, leaves = set(), []
    while queue:
        step, proof = queue.pop()
        node = step["component"]
        if node in visited:
            return []  # unresolved cycles or converging traces
        visited.add(node)
        if not step["waiting_for"]:
            if step["outcome"] == "blocked":
                return []
            leaves.append((step, proof))
            continue
        if step["outcome"] != "blocked" and step["rows_out"] >= step.get("expected_rows_out", 0):
            return []
        for parent in step["waiting_for"]:
            links = [e for e in edges if e["component"] == parent and e["downstream"] == node]
            source = by_node.get(parent)
            if len(links) != 1 or not source or source["rows_out"] != step["rows_out"]:
                return []
            queue.append((source, [source, links[0], *proof]))
    return leaves


def resource_proof(run, m, alert, measured):
    """Require an operation-specific constraint and an observed effect in the same span."""
    failed = (alert["metric"] in ("delivery_delay_seconds", "error_percent")
              and run["outcome"] == "failed" and run["rows_in"] > 0 and run["rows_out"] == 0)
    code = run.get("http_status")
    if (failed and code and m.get("status") == code and
            m.get("requests") == m.get("errors") == run["rows_in"]):
        cause = {401: "authentication", 403: "permission", 429: "rate_limiting"}.get(code)
        if cause or code >= 500:
            yield cause or "api_failure", "API access", f"HTTP {code} on all {run['rows_in']} requests"
    if failed and m.get("deadline_ms", 0) > 0:
        deadline = m["deadline_ms"]
        if (m.get("cpu_pct") == 100 and m.get("runnable") == run["rows_in"]
                and m.get("throttled_ms", 0) >= deadline):
            yield "cpu_saturation", "Compute", f"runnable work throttled for the full {deadline} ms budget"
        if (m.get("pool_size", 0) > 0 and m.get("sessions_free", 0) > 0
                and m.get("leased") == m["pool_size"] and m.get("wait_ms", 0) >= deadline
                and m.get("requested") == run["rows_in"] and m.get("committed") == 0):
            yield "pool_exhaustion", "Database", f"all {m['leased']} leases held past the {deadline:,} ms checkout deadline"
        if (m.get("sessions_free") == 0 and m.get("connect_errors", 0) > 0
                and m.get("leased", -1) >= 0 and m["leased"] < m.get("pool_size", 0)
                and m.get("requested") == run["rows_in"] and m.get("committed") == 0):
            yield "connection_failure", "Database", "server connections refused despite client pool headroom"
        if (m.get("network_ms", 0) >= deadline > m.get("service_ms", deadline)
                and m.get("timeouts") == run["rows_in"]):
            yield "network_timeout", "Network", f"transit alone exceeded the {deadline} ms request deadline"
    if failed and m.get("endpoints") == 0 and m.get("lookup_errors") == run["rows_in"]:
        yield "discovery_failure", "Dependency", "no healthy endpoint returned for the required lookup"
    if (alert["metric"] == "latency_ms" and run["component"] == alert["target"]
            and m.get("network_ms", 0) >= alert["threshold"] > m.get("service_ms", math.inf)
            and m["network_ms"] + m["service_ms"] == measured["duration_ms"] == m.get("response_ms")):
        yield "network_latency", "Network", f"transit consumed {m['network_ms']} ms of {m['response_ms']} ms"
    if (alert["metric"] == "loss_percent" and run["outcome"] == "success" and m.get("rejected", 0) > 0
            and m.get("committed") == run["rows_out"] > 0
            and m.get("requested") == run["rows_in"] == run.get("expected_rows_out")
            and m["committed"] + m["rejected"] == m["requested"]):
        yield "write_rejection", "Storage", f"{m['rejected']} rejected writes account for the entire shortfall"


def explanation(run, alert, measured, data, replay_enabled):
    """Return verified factors, supporting IDs, description and optional replay."""
    node = run["component"]
    end = utc(run["at"])
    resources = [m for m in data.get("resources", []) if m["batch"] == run["batch"]
                 and m["component"] == node and utc(m["at"]) == end]
    if len(resources) == 1:
        matches = list(resource_proof(run, resources[0], alert, measured))
        if len(matches) > 1:
            return None
        if matches:
            cause, domain, text = matches[0]
            return [cause], domain, f"{node} · {text}.", ids(resources[0]), None
    # Reuse the original time-valid contract checker and 2x2 filter experiment.
    if (alert["metric"] not in ("delivery_delay_seconds", "loss_percent") or run.get("http_status")
            or not (run.get("applied_filter") or run["outcome"] == "failed")):
        return None
    graph = Lineage(data.get("lineage", []), alert["target"])
    earlier = [r for r in data["runs"] if r["component"] == node and utc(r["at"]) < utc(alert["window_start"])
               and r["outcome"] == "success" and r["rows_out"]]
    good = earlier[-1] if earlier else None
    if not good or graph.baseline_path(good, run) is None:
        return None
    batch = [r for r in data["runs"] if r["batch"] == run["batch"] and utc(r["at"]) == end]
    detail, replay = explain_event(run, good, graph, batch, batch, data, replay_enabled)
    diagnosis = detail["diagnosis"]
    if diagnosis["causes"]:
        text = (detail["root_cause"] or detail["chain"][-1])["statement"]
        return diagnosis["causes"], detail["domain"], text, diagnosis["evidence_ids"], replay

# Candidate families are derived from the observed operation. Proposals are
# acquisition hints. Only the verifier above can promote them to diagnoses.
PREDICTIONS = {
    "dependency": "A blocked batch links the target to a failed request.",
    "capacity": "A resource was unavailable for the duration of a failed operation.",
    "pool_exhaustion": "Lease requests wait beyond their deadline while server sessions remain available.",
    "connection_failure": "The server refuses new connections while the client still has spare leases.",
    "cpu_saturation": "Runnable work loses its entire scheduling budget.",
    "rate_limiting": "The failing request and response counter both show HTTP 429.",
    "authentication": "A failed request and its operation counter both show HTTP 401.",
    "permission": "A failed request and its operation counter both show HTTP 403.",
    "api_failure": "The server returns 5xx on the blocked requests.",
    "configuration": "Applied filter versions admit different counts on the same input.",
    "input_shift": "A previous rule rejects new values.",
    "contract": "A delivered field required by the consumer disappeared.",
    "write_rejection": "Rejected and committed counts account for all input rows.",
    "network_latency": "Measured transit accounts for the response budget overrun.",
    "service_latency": "Server processing exceeds the objective.",
    "unclassified": "None of the available mechanisms accounts for the effect.",
}


def candidates(alert, leaves):
    if alert["metric"] == "latency_ms":
        return ["network_latency", "service_latency"]
    if alert["metric"] == "loss_percent":
        return ["write_rejection", "configuration", "input_shift"]
    if any(step.get("applied_filter") for step, _ in leaves):
        return ["configuration", "input_shift"]
    if any(step.get("http_status") for step, _ in leaves):
        return ["dependency", "rate_limiting", "authentication", "permission", "api_failure"]
    if leaves:
        return ["capacity", "contract", "cpu_saturation", "pool_exhaustion", "connection_failure"]
    return ["dependency", "capacity", "configuration", "contract"]


def contradictions(leaves, data):
    """Negative findings require actual counters. Missing data cannot eliminate a rival."""
    against = {}
    for step, _ in leaves:
        matched = [m for m in data.get("resources", []) if m["batch"] == step["batch"]
                   and m["component"] == step["component"] and utc(m["at"]) == utc(step["at"])]
        if len(matched) != 1:
            continue
        counters = matched[0]
        refs = ids(step, counters)
        if counters.get("sessions_free", 0) > 0 and counters.get("connect_errors") == 0:
            against["connection_failure"] = refs
        if (0 <= counters.get("leased", -1) < counters.get("pool_size", 0)
                and counters.get("wait_ms", math.inf) < counters.get("deadline_ms", 0)):
            against["pool_exhaustion"] = refs
        if counters.get("throttled_ms") == 0:
            against["cpu_saturation"] = refs
        status = step.get("http_status")
        if status and status == counters.get("status"):
            for rival, code in [("authentication", 401), ("permission", 403), ("rate_limiting", 429)]:
                if code != status:
                    against[rival] = refs
            if status < 500:
                against["api_failure"] = refs
    return against


def verify(alert, data, *, replay_enabled=True):
    alarm = dict(alert, id="alert", component=alert["target"])
    direct, value = confirmation(alert, data)
    unit = SIGNALS[alert["metric"]][0]
    name = alert["metric"].replace("_", " ")
    diagnosis = dict(kind="insufficient", causes=[], evidence_ids=[])
    report = dict(alert=alert, verdict="undetermined", domain="Monitoring", severity="unknown",
                  finding=claim(f"Reported {name} was {alert['observed']:g} {unit}.", alarm),
                  diagnosis=diagnosis, confidence="unresolved", root_cause=None, chain=[],
                  alternatives=[], missing=[], actions=[], episodes=[], throughput=[], hypotheses=[],
                  safety=dict(mode="read_only", remediation="disabled", human_approval_required=True))
    replay = None
    if direct is None:
        report["missing"].append("Obtain a unique direct target measurement for the exact alert time.")
    else:
        report["finding"] = claim(f"Direct {name} was {value:.2f} {unit} against a {alert['threshold']:g} "
                                  f"{unit} limit. Signal window {alert['window_start'][11:19]}–{alert['at'][11:19]} UTC.",
                                  alarm, direct)
        if value < alert["threshold"]:
            report.update(verdict="false_alarm", confidence="high", severity="none")
            diagnosis["kind"] = "false_alarm"
        else:
            report.update(verdict="incident", severity="high" if value >= 2*alert["threshold"] else "medium")
            # A current direct reading resolves the current signal. Prior samples
            # can independently corroborate the window without implying a cause.
            readings = [m for m in data.get("metrics", []) if m["component"] == alert["target"]
                        and utc(alert["window_start"]) <= utc(m["at"]) < utc(alert["at"])]
            times = sorted({m["at"] for m in readings}, key=utc)
            checked = [confirmation(dict(alert, at=t), data) for t in times]
            if checked and all(m and v >= alert["threshold"] for m, v in checked):
                report["chain"].append(claim(
                    f"{len(checked)} earlier direct readings in the signal window also breached the objective.",
                    *(m for m, _ in checked)))
            elif times:
                report["missing"].append("Resolve conflicting or incomplete earlier measurements in the signal window.")
            leaves = trace(alert, direct, data)
            if not leaves:
                report["missing"].append("Get an unbroken batch trace with matching IDs, counts and time-valid links.")
            factors = {}
            domains = []
            for step, proof in leaves:
                path = " → ".join(r["component"] for r in proof if "outcome" in r)
                report["chain"].append(claim(f"Observed operation path · {path}.", *proof))
                result = explanation(step, alert, direct, data, replay_enabled)
                if result is None:
                    report["missing"].append(f"Recover operation counters or versioned contracts and applied rules "
                                             f"for {step['component']}. The trace alone cannot identify the mechanism.")
                    continue
                causes, domain, text, refs, experiment = result
                support = list(dict.fromkeys(ids(direct, *proof) + refs))
                entry = dict(component=step["component"], at=step["at"], statement=text,
                             role="contributing", causes=causes, evidence_ids=support)
                if experiment:
                    entry["replay"] = experiment
                    replay = replay or experiment
                report["episodes"].append(entry)
                domains.append(domain)
                for cause in causes:
                    factors.setdefault(cause, []).extend(support)
                if "write_rejection" in causes:
                    report["throughput"].append(dict(kind="partial_loss", basis="declared",
                        component=step["component"], at=step["at"], rows_in=step["rows_in"],
                        rows_out=step["rows_out"], expected=step["expected_rows_out"], evidence_ids=support))
            for cause, support in factors.items():
                report["hypotheses"].append(dict(hypothesis_id=cause, assessment="supported",
                                                 support=list(dict.fromkeys(support)), counterevidence=[]))
            weakened = contradictions(leaves, data)
            for cause in dict.fromkeys([*candidates(alert, leaves), *weakened]):
                if cause in factors:
                    continue
                against = weakened.get(cause, [])
                if cause == "service_latency" and "network_latency" in factors:
                    against = factors["network_latency"]
                if cause == "contract":
                    against = [step["id"] for step, _ in leaves if step.get("http_status", 0) >= 400]
                if cause in ("configuration", "input_shift") and "write_rejection" in factors:
                    against = factors["write_rejection"]
                report["hypotheses"].append(dict(hypothesis_id=cause, assessment="weakened" if against else "open",
                                                 support=[], counterevidence=against))
            if leaves:
                report["alternatives"].append(alt("Only a monitor error", "weakened", direct))
            if factors:
                report["domain"] = domains[0] if len(set(domains)) == 1 else "Multiple domains"
                complete = len(leaves) == len(report["episodes"])
                diagnosis.update(kind=("multiple" if len(factors)>1 else "single") if complete else "ambiguous",
                                 causes=list(factors), evidence_ids=list(dict.fromkeys(
                                     i for refs in factors.values() for i in refs)))
                if diagnosis["kind"] == "single" and len(leaves) == 1:
                    event = report["episodes"][0]
                    report["root_cause"] = dict(statement=event["statement"], evidence_ids=event["evidence_ids"])
                    report["confidence"] = "medium"
                else:
                    report["missing"].append("Isolate the effects of concurrent constraints before choosing one cause.")
    grades = report["confidence_detail"] = confidence_for(report)
    if direct:
        grades["incident"]["reason"] = "Direct target measurement compared with the service objective."
    if report["root_cause"]:
        grades["root_cause"].update(reason="An operation-level constraint matches the affected trace at alert time.",
                                    needed=["Confirm how the constraint arose and whether it persisted across batches."])
    for factor in grades["factors"]:
        if factor["factor"] not in ("configuration", "input_shift", "contract"):
            factor.update(reason="A matching operation counter and trace explain the observed effect.",
                          needed=["Check independent records from the affected service."])
    if report["verdict"] == "false_alarm":
        grades["root_cause"]["reason"] = "The direct reading is within the objective."
    cited = {i for c in [report["finding"], *report["chain"], *report["episodes"], *report["alternatives"]]
             for i in c["evidence_ids"]}
    cited.update(i for h in report["hypotheses"] for i in h["counterevidence"])
    report["evidence"] = [dict(source=source, record=row) for source, rows in {"alert": [alarm], **data}.items()
                          for row in rows if row["id"] in cited]
    if len(report["evidence"]) != len(cited):
        raise ValueError("Unresolved citation")
    return report, replay


def run(read, alert, policy, tool_budget, replay_enabled, record, emit, challenge):
    if policy.mode != "offline":
        raise ValueError("Continuous observations require offline rules")
    start = perf_counter()
    data, actions, seen = {}, [], set()
    emit("alert", f"{alert['target']} · {alert['metric'].replace('_',' ')} {alert['observed']:.2f}")

    def collect(source):
        if source in data or len(data) >= tool_budget:
            raise ValueError("Read budget exceeded")
        try:
            rows = retrieve(read, source, alert, seen)
            # Keep each alert's local measurements, reachable subgraph and the
            # matching operation counters. Reads remain charged before scoping.
            if source == "metrics":
                rows = [r for r in rows if r["component"] == alert["target"]]
            elif source == "lineage":
                upstream = paths(rows, alert["target"])
                rows = [r for r in rows if r["downstream"] in upstream]
            elif source == "runs":
                graph = Lineage(data["lineage"], alert["target"])
                rows = [r for r in rows if graph.linked(r)]
            elif source == "resources":
                spans = {(r["component"], r["batch"], utc(r["at"])) for r, _ in leaves}
                rows = [r for r in rows if (r["component"],r["batch"],utc(r["at"])) in spans]
            summary = f"{len(rows)} retained observations"
        except DuplicateID:
            raise
        except (KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError):
            rows, summary = [], "Unavailable"
        data[source] = rows
        actions.append(dict(tool=source, purpose=SOURCES[source], result=summary))
        emit("dependencies" if source == "lineage" else "read", f"{source} · {summary}",
             source=source, reads=len(actions))

    collect("metrics")
    direct, value = confirmation(alert, data)
    emit("signal", "No direct reading" if direct is None else f"Direct target measurement · {value:.2f}")
    if direct and value >= alert["threshold"]:
        collect("lineage")
        leaves = []
        while len(data) < tool_budget:
            if "runs" not in data:
                source = "runs"
            else:
                leaves = trace(alert, direct, data)
                if not leaves:
                    break
                if any(step.get("applied_filter") for step, _ in leaves):
                    source = "changes"
                elif "resources" not in data:
                    source = "resources"
                elif any(step["outcome"] == "failed" and not step.get("http_status")
                         and not explanation(step, alert, direct, data, replay_enabled) for step, _ in leaves):
                    source = "contracts"
                else:
                    break
                if source in data:
                    break
            ranking = candidates(alert, leaves)
            previous = policy.decisions[-1]["revision"]["current"] if policy.decisions else None
            if source == "contracts":
                ranking = ["contract", "unclassified"]
            basis = ids(direct, *(step for step, _ in leaves))
            revision = dict(previous=previous, current=ranking[0], counterevidence=[],
                            change="initial" if not previous else "retained" if previous == ranking[0] else "reordered")
            decision = dict(by="policy", reason=SOURCES[source], revision=revision, tool=source,
                            hypotheses=[dict(hypothesis_id=h, expected_observation=PREDICTIONS[h],
                                             cited_ids=basis, counterevidence=[]) for h in ranking])
            policy.decisions.append(decision)
            emit("revision" if previous else "hypotheses", SOURCES[source], ranking=ranking,
                 selection="policy", source=source)
            collect(source)
            decision["observation"] = dict(source=source, result=actions[-1]["result"],
                                           signals={"records": len(data[source])})
    report, replay = verify(alert, data, replay_enabled=replay_enabled)
    if replay:
        emit("replay", "Both observed counts reproduced by the versioned rules.",
             evidence_ids=replay["evidence_ids"])
    report["actions"] = actions
    emit("verification", f"{report['verdict']} · {report['diagnosis']['kind']}")
    prior = {x["record"]["id"] for x in report["evidence"]}
    extra = {i for d in policy.decisions for h in d["hypotheses"] for i in h["cited_ids"]} - prior
    report["evidence"].extend(dict(source=s, record=r) for s, rows in data.items() for r in rows if r["id"] in extra)
    variants = challenge(alert, data, record=record, replay_enabled=replay_enabled,
                         verifier=verify, purposes=SOURCES)
    usage = policy.summary()
    usage.pop("system_prompt", None)
    usage.update(tool_calls=len(actions), tool_budget=tool_budget, signal_reads=1,
                 read_calls_including_alert=1+len(actions), replay_enabled=replay_enabled, proposal_review=None,
                 connector="normalized operation traces", duration_ms=round((perf_counter()-start)*1000, 3))
    bundle = dict(report=report, experiment=replay, usage=usage, withdrawals=variants)
    if record:
        bundle["observations"] = data
    emit("diagnosis", report["root_cause"]["statement"] if report["root_cause"] else
         f"{report['verdict']} · {' + '.join(report['diagnosis']['causes']) or report['diagnosis']['kind']}",
         reads=len(actions), execution=usage["execution"], provider_attempts=0)
    return bundle
