"""Read-only checks for a normalized freshness alert. No simulator dependency."""
from __future__ import annotations

from tracepilot.temporal import Lineage, paths, utc, throughput, publications
from tracepilot.attribution import decompose
from collections import Counter, defaultdict
from itertools import groupby
import re
import hashlib
import json
import math

TOOLS = ("metrics", "lineage", "runs", "contracts", "changes")
PURPOSE = {
    "metrics": "Compare the monitor with the latest database write.",
    "lineage": "Identify which components can affect this target.",
    "runs": "Locate the transition from normal flow to blocked or empty output.",
    "contracts": "Compare producer fields with consumer requirements at failure time.",
    "changes": "Test versioned settings against the affected batch."
}


def identifier(s):
    # The synthetic connector only accepts short structural identifiers.
    if (not isinstance(s, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,47}", s)
        or re.search(r"(?i)(secret|password|private_key|sk-|token|AIza|bearer|ghp_|github_pat_|AKIA|api_key|\d{7})", s)):
        raise ValueError("Unsupported identifier in telemetry. Redact at the connector.")
    return s


def clean_alert(raw):
    utc(raw["at"])
    if raw["comparator"] != ">=" or raw["metric"] != "reported_lag_minutes":
        raise ValueError("This prototype expects a normalized freshness signal.")
    if not all(type(raw[k]) in (int,float) and 0 <= raw[k] < 10**9 and math.isfinite(raw[k])
               for k in ("observed","threshold")) or not raw["threshold"]:
        raise ValueError("Invalid lag threshold")
    return dict(at=raw["at"],target=identifier(raw["target"]),metric=raw["metric"],
                observed=raw["observed"],threshold=raw["threshold"],comparator=">=")


def clean_record(r):
    """Allowlist data types. Never use raw errors, tickets or messages as commands."""
    if not re.fullmatch("E-[0-9a-f]{12}",r["id"]):
        raise ValueError("The lab adapter expects opaque telemetry IDs")
    out = dict(id=r["id"],at=r["at"],component=identifier(r["component"]))
    for k in ("downstream","field"):
        if k in r:
            out[k]=identifier(r[k])
    for k in ("rows_in","rows_out","expected_rows_out","http_status","current_minutes","previous_minutes"):
        if k in r and type(r[k]) is int and 0<=r[k]<10**9:
            out[k]=r[k]
    if "valid_until" in r:
        if "downstream" not in out or utc(r["valid_until"]) <= utc(r["at"]):
            raise ValueError("Invalid dependency interval")
        out["valid_until"] = r["valid_until"]
    if "http_status" in r and not 100 <= out.get("http_status",0) <= 599:
        raise ValueError("Invalid status")
    for k in ("rows_in","rows_out","expected_rows_out"):
        if k in r and k not in out:
            raise ValueError("Invalid count")
    if "outcome" in r and r["outcome"] not in ("success","blocked","failed"):
        raise ValueError("Invalid run outcome")
    if "outcome" in r:
        out["outcome"]=r["outcome"]
    for k in ("received_fields","fields","required","allowed"):
        if k in r and not isinstance(r[k],list):
            raise ValueError("Expected a list")
        if k in r:
            out[k]=[identifier(v) for v in r[k]]
    for k in ("last_write_utc","latest_observed_write_utc"):
        if k in r:
            utc(r[k])
            out[k]=r[k]
    if re.fullmatch(r"[0-9a-f]{12}", r.get("applied_filter","")):
        out["applied_filter"]=r["applied_filter"]
    if isinstance(r.get("retry_of"), str) and re.fullmatch("E-[0-9a-f]{12}", r["retry_of"]):
        out["retry_of"] = r["retry_of"]
    if "dimensions" in r:
        dimensions = {}
        for field, hist in r["dimensions"].items():
            if any(type(n) is not int or not 0 <= n < 10**9 for n in hist.values()):
                raise ValueError("Invalid histogram count")
            if "rows_in" in out and sum(hist.values()) != out["rows_in"]:
                raise ValueError("Histogram does not account for the input batch")
            dimensions[identifier(field)] = {identifier(v): n for v, n in hist.items()}
        out["dimensions"] = dimensions
    if (out.get("outcome") in ("failed","blocked") and out.get("rows_out",0) > 0 or
        out.get("outcome") == "success" and out.get("http_status",0) >= 400):
        raise ValueError("Inconsistent run outcome")
    return out


class DuplicateID(ValueError):
    """Duplicate IDs make citation resolution unsafe across the entire snapshot."""


def retrieve(read, source, alert, seen):
    raw=read(source)
    if raw["source"]!=source or utc(raw["as_of"])!=utc(alert["at"]):
        raise ValueError("Evidence snapshots disagree on time or source")
    if raw.get("unavailable_after") is not None and utc(raw["unavailable_after"]) < utc(alert["at"]):
        raise ValueError("Partial snapshot")
    rows=[]
    pending=set()
    if not isinstance(raw["records"],list) or len(raw["records"]) > 4096:
        raise ValueError("Invalid record batch")
    for r in raw["records"]:
        if utc(r["at"])>utc(alert["at"]):
            continue
        row=clean_record(r)
        if row["id"] in seen or row["id"] in pending:
            raise DuplicateID("Ambiguous evidence ID")
        pending.add(row["id"])
        rows.append(row)
    seen.update(pending)
    return sorted(rows,key=lambda r:(utc(r["at"]),r["id"]))


def ids(*recs):
    return list(dict.fromkeys(r["id"] for r in recs))


def claim(statement,*recs):
    return dict(statement=statement,evidence_ids=ids(*recs))


def alt(hypothesis,assessment,*recs):
    return dict(hypothesis=hypothesis,assessment=assessment,evidence_ids=ids(*recs))


def is_bad(row):
    return (row.get("outcome") in {"blocked","failed"} or row.get("http_status",0)>=400
            or (row.get("rows_in",0)>0 and row.get("rows_out")==0 and row.get("expected_rows_out") != 0))


def replay(run,good,versions):
    """Count matching rows under two observed allowlists. Never execute SQL or log text."""
    if not good or run.get("outcome")!="success" or not 0 <= run.get("rows_out", -1) < good["rows_out"]:
        return []
    answers = []
    for field, hist in run.get("dimensions", {}).items():
        earlier = good.get("dimensions", {}).get(field)
        if not earlier or not hist or sum(hist.values()) != run.get("rows_in"):
            continue
        if sum(earlier.values()) != good.get("rows_in"):
            continue
        history = [v for v in versions if v["component"] == run["component"]
                   and v.get("field") == field and "allowed" in v]
        rules = []
        for batch in (good, run):
            active = [v for v in history if utc(v["at"]) <= utc(batch["at"])]
            if not active:
                break
            rule = max(active, key=lambda v: utc(v["at"]))
            if any(utc(v["at"]) == utc(rule["at"]) and v["allowed"] != rule["allowed"]
                   for v in active):
                break
            digest = hashlib.sha256(json.dumps(rule["allowed"]).encode()).hexdigest()[:12]
            if digest != batch.get("applied_filter"):
                break
            rules.append(rule)
        if len(rules) != 2:
            continue
        old, new = rules
        matrix = [[sum(n for v,n in batch.items() if v in rule["allowed"])
                   for rule in rules] for batch in (earlier, hist)]
        if matrix[0][0] != good["rows_out"] or matrix[1][1] != run["rows_out"]:
            continue
        attr = decompose(matrix)
        same = set(old["allowed"]) == set(new["allowed"])
        mode = "inputs" if same else "filters" if earlier == hist else "joint"
        answers.append((dict(mode=mode, matrix=matrix, attribution=attr, field=field, counts=hist,
                             previous_counts=earlier, previous_rows=sum(earlier.values()),
                             rows=sum(hist.values()), previous=old["allowed"], current=new["allowed"],
                             before=matrix[0 if same else 1][0], after=matrix[1][1],
                             at=run["at"], evidence_ids=ids(good,run,old,new)), old, new))
    return answers


def retry_chain(data, target, last):
    graph = Lineage(data.get("lineage", []), target)
    runs = data.get("runs", [])
    failed = {r["id"]: r for r in runs if r.get("outcome") == "failed"}
    for row in runs:
        prior = failed.get(row.get("retry_of"))
        if not prior or prior["component"] != row["component"]:
            continue
        if not utc(prior["at"]) < utc(row["at"]) <= last:
            continue
        path = graph.at(utc(prior["at"]))[1].get(row["component"])
        retry_path = graph.at(utc(row["at"]))[1].get(row["component"])
        if path is None or retry_path is None:
            continue
        if row.get("outcome") == "success" and row.get("rows_out", 0) > 0:
            return [claim(f"Update failed at {prior['at'][11:19]} UTC.", prior, *path),
                    claim(f"Linked retry produced {row['rows_out']} rows at {row['at'][11:19]} UTC.",
                          prior, row, *path, *retry_path)]
    return []


def changes_for(contracts,edges,run,runs):
    """Look for an observed breaking producer change on a direct input edge."""
    answers=[]
    if run.get("outcome")!="failed":
        return answers
    when=utc(run["at"])
    for e in edges:
        if e.get("downstream")!=run["component"]:
            continue
        upstream=e["component"]
        required=[c for c in contracts if c["component"]==run["component"] and
                  "required" in c and utc(c["at"])<=when]
        fields=[c for c in contracts if c["component"]==upstream and
                "fields" in c and utc(c["at"])<=when]
        sent=[r for r in runs if r["component"]==upstream and utc(r["at"])==when and
              200<=r.get("http_status",0)<300 and "received_fields" in r]
        fields = publications(fields, "fields")
        required = publications(required, "required")
        if len(fields)<2 or len(sent)!=1 or not required or utc(required[-1]["at"])>utc(fields[-1]["at"]):
            continue
        before,after=fields[-2:]
        if set(sent[0]["received_fields"]) != set(after["fields"]):
            continue
        removed=(set(required[-1]["required"]) & set(before["fields"])) - set(after["fields"]) - set(sent[-1]["received_fields"])
        if removed and utc(before["at"])<utc(after["at"]):
            answers.append((sorted(removed),[e,required[-1],before,after,sent[-1]]))
    return answers


def explain_event(run, good, graph, failing, runs, data, replay_enabled):
    """Test one observed transition. No single event can explain a later event by fiat."""
    diagnosis = dict(kind="insufficient", causes=[], evidence_ids=[])
    report = dict(chain=[], alternatives=[], missing=[], diagnosis=diagnosis,
                  domain="Pipeline", root_cause=None)
    experiment = None
    node = run["component"]
    edges, upstream = graph.at(utc(run["at"]))
    path = upstream[node]
    if good and run.get("http_status", 0) < 400:
        common = graph.baseline_path(good, run)
        if common is None:
            good = None
            report["missing"].append("Establish a continuous dependency path between the productive and affected batches.")
        else:
            path = common
    when = run["at"][11:19]
    blocked = {e["downstream"] for e in edges if e["component"] == node and
               e.get("downstream") in upstream}
    links=[node]+[p["downstream"] for p in path]
    chain=report["chain"]
    cause=None
    domain="Pipeline"
    mechanism=None
    if run.get("http_status",0)>=400:
        status=run["http_status"]
        name={429:"rate limiting",401:"authentication failure",403:"access refusal"}.get(status,"upstream request failure")
        down=[r for r in failing if r["component"] in blocked and r.get("outcome")=="blocked"]
        if down:
            edge=next(e for e in edges if e["component"]==node and e.get("downstream")==down[0]["component"])
            path=[edge]+upstream[down[0]["component"]]
            if any(e["downstream"]==node for e in path):
                diagnosis["kind"]="ambiguous"
                report["missing"]=["Resolve circular propagation with request traces."]
                return report, None
            links=[node]+[p["downstream"] for p in path]
        chain.append(claim(f"{node} returned HTTP {status} at {when} UTC.",run))
        if len(down)==1:
            mechanism="authorization" if status in (401,403) else "dependency"
            domain="Authorization" if status in (401,403) else "API dependency"
            cause=claim(f"{node} returned HTTP {status} ({name}) as the downstream batch was blocked.",run,*down,*path)
            chain.append(claim(f"{down[0]['component']} was blocked in that batch.",*down))
            report["missing"].append("Check provider-side records to explain the refusal itself.")
        else:
            report["missing"].append("Confirm the effect of the HTTP failure on the downstream batch.")
    elif run.get("outcome")=="success" and run.get("rows_in",0)>0 and "rows_out" in run:
        chain.append(claim(f"{node} reported success at {when} UTC, yet {run['rows_in']} input rows produced {run['rows_out']} output rows.",run))
        options=replay(run,good,data.get("changes",[])) if replay_enabled else []
        if len(options)==1:
            experiment,prior,now=options[0]
            attr=experiment["attribution"]
            refs=[good,run,prior,now]
            field=experiment["field"]
            if attr["kind"] == "single":
                if attr["contributors"] == ["input"]:
                    domain="Source data"
                    mechanism="input_shift"
                    cause=claim(f"The incoming {field} distribution accounts for the replayed loss on {node}.",*refs,*path)
                    chain.append(claim("Both allowlists reproduce the same loss when the input changes.",*refs))
                    report["alternatives"].append(alt("Filter effect","weakened",*refs))
                    report["missing"].append("Confirm why the upstream values changed with the producer.")
                else:
                    domain="Configuration"
                    mechanism="configuration"
                    cause=claim(f"The {field} filter on {node} reduced accepted rows from {experiment['before']} to {experiment['after']} on this batch.",*refs,*path)
                    chain.insert(0,claim(f"The allowed values changed at {now['at'][11:19]} UTC, after the last productive run.",prior,now,good))
                    chain.append(claim(f"On the same batch the old filter admits {experiment['before']} rows. The new filter admits {experiment['after']}.",prior,now,run))
            else:
                chain.insert(0,claim("Both the incoming distribution and the filter changed.",*refs))
                shares=attr["loss_shapley"]
                chain.append(claim(f"Within this filter replay, the average marginal losses are {shares['input']:g} rows for input and {shares['filter']:g} for configuration. The loss interaction is {attr['interaction_loss']:+g} rows.",*refs))
                causes=[] if attr["kind"]=="ambiguous" else [
                    {"filter":"configuration","input":"input_shift"}[k] for k in attr["contributors"]]
                diagnosis.update(kind=attr["kind"],causes=causes,evidence_ids=ids(*refs,*path))
                report["alternatives"].extend([
                    alt("An unintended deployment initiated the incident","open",*refs),
                    alt("An upstream data change initiated the incident","open",*refs)])
                report["missing"].append("Obtain independent evidence of intended values, filter policy and downstream delivery before assigning a unique operational cause.")
            report["alternatives"].append(alt("An empty input batch","weakened",run))
        elif len(options)>1:
            diagnosis["kind"]="ambiguous"
            report["missing"].append("Multiple dimensions reproduce the counts. Identify the deployed filter field.")
        elif not replay_enabled:
            report["missing"].append("Counterfactual replay disabled for comparison.")
        else:
            report["missing"].append("Get consistent filter settings, a productive run and the affected batch distribution.")
    elif run.get("outcome")=="failed":
        chain.append(claim(f"{node} failed at {when} UTC after the last write.",run))
        options=changes_for(data.get("contracts",[]),edges,run,runs)
        compatible = False
        if len(options) == 1 and good:
            edge, consumer, before, after, _ = options[0][1]
            at = utc(good["at"])
            compatible = (utc(edge["at"]) <= at and utc(consumer["at"]) <= at
                          and utc(before["at"]) <= at < utc(after["at"]))
            if utc(edge["at"]) > at:
                report["missing"].append("Verify which producer supplied the last productive batch.")
        if compatible:
            fields,support=options[0]
            mechanism="contract"
            domain="Data contract"
            cause=claim(f"The producer dropped a required field used by {node} ({', '.join(fields)}). The first failing input lacks it.",*support,good,run,*path)
            chain.insert(0,claim("The producer contract changed while the consumer still required the old field.",*support))
            report["alternatives"].append(alt("The source refused that request","weakened",support[-1]))
        else:
            report["missing"].append("Compare the delivered fields with versioned contracts and inspect the failure record.")
    else:
        report["missing"].append("Recover the first upstream error and its batch identifier.")
    if path:
        chain.append(claim("The affected path is "+" → ".join(links)+".",*path))
    report["domain"]=domain
    if cause:
        diagnosis.update(kind="single",causes=[mechanism],evidence_ids=cause["evidence_ids"])
        report.update(root_cause=cause)
    return report, experiment


def verify(alert,data, *, replay_enabled=True):
    """Recompute a diagnosis using only the supplied evidence. Also used for withdrawals."""
    target=alert["target"]
    end=utc(alert["at"])
    alarm=dict(alert,component=target,id="alert")
    recs={"alert":[alarm], **data}
    observation=claim(f"The monitor reported a {alert['observed']:g}-minute lag.",alarm)
    report=dict(alert=alert,verdict="undetermined",domain="Freshness",severity="unknown",
                finding=observation,root_cause=None,confidence="unresolved",chain=[],
                alternatives=[],missing=[],actions=[],evidence=[],episodes=[],throughput=[],
                safety={"mode":"read_only", "remediation":"disabled", "human_approval_required":True})
    experiment=None
    diagnosis = dict(kind="insufficient", causes=[], evidence_ids=[])
    report["diagnosis"] = diagnosis

    def finish():
        relevant={i for step in [report["finding"],report["root_cause"],*report["chain"],
                                *report["alternatives"]] if step for i in step["evidence_ids"]}
        report["confidence_detail"] = confidence_for(report)
        for item in [diagnosis, *report["episodes"], *report["throughput"]]:
            relevant.update(item["evidence_ids"])
        report["evidence"]=[{"source":src,"record":r} for src,rr in recs.items()
                            for r in rr if r["id"] in relevant]
        if relevant!={x["record"]["id"] for x in report["evidence"]}:
            raise ValueError("A claim lacks retrieved evidence")
        return report,experiment

    direct=[r for r in data.get("metrics",[]) if r["component"]==target and
            utc(r["at"])==end and "last_write_utc" in r]
    if len({utc(r["last_write_utc"]) for r in direct})!=1 or utc(direct[0]["last_write_utc"])>end:
        if direct:
            report["alternatives"].append(alt("Inconsistent direct freshness evidence", "open", *direct))
        report["missing"]=["Get a consistent direct watermark for the target at alert time."]
        return finish()
    measured=direct[0]
    last=utc(measured["last_write_utc"])
    lag=(end-last)/60
    if lag<alert["threshold"]:
        if alert["observed"]>=alert["threshold"]:
            diagnosis["kind"]="false_alarm"
            report.update(chain=retry_chain(data,target,last),verdict="false_alarm",confidence="high",domain="Monitoring",severity="none",
                          finding=claim(f"Direct lag is {lag:g} min, below the {alert['threshold']:g}-minute threshold. The reported lag overstates the delay.",measured,alarm))
            # A fresh watermark rules out the lag signal only. Check the latest
            # timestamp for a separately observed shortfall without blaming delay.
            if data.get("lineage") and data.get("runs"):
                graph = Lineage(data["lineage"], target)
                current = [r for r in data["runs"] if utc(r["at"]) == last and graph.linked(r)]
                history = [r for r in data["runs"] if utc(r["at"]) < last]
                cutoff = max((utc(r["at"]) for r in history), default=-math.inf)
                for flow in throughput(history + current, cutoff).values():
                    if flow["kind"] == "partial_loss":
                        report["throughput"].append(flow)
                        report["alternatives"].append(alt("Fresh output with a separate yield shortfall",
                            "supported", *(r for r in data["runs"] if r["id"] in flow["evidence_ids"]),
                            *graph.at(last)[1][flow["component"]]))
                        report["missing"].append("Investigate the output shortfall separately from the lag alarm.")
            if report["chain"]:
                step = report["chain"][-1]
                retry = next(r for r in data["runs"] if r["id"] == step["evidence_ids"][1])
                report["episodes"].append(dict(at=retry["at"], component=retry["component"],
                    role="recovered", causes=[], **step))
        else:
            report["missing"]=["Verify why a below-threshold signal triggered an alert."]
        return finish()
    report.update(verdict="incident",severity="medium" if lag<2*alert["threshold"] else "high",
                  finding=claim(f"Direct lag is {lag:g} min. The last write was at {measured['last_write_utc'][11:16]} UTC.",measured,alarm))
    report["alternatives"].append(alt("A stale monitor alone", "weakened", measured))
    if not data.get("lineage"):
        report["missing"].append("Retrieve historical dependency links for the affected target.")
        return finish()
    experiment = investigate_window(report, data, last, replay_enabled)
    return finish()


def confidence_for(report):
    """Grades describe the evidence for each claim, never probabilities."""
    def grade(level, reason, evidence_ids, needed):
        return dict(level=level, reason=reason, evidence_ids=evidence_ids, needed=needed)

    known = report["verdict"] != "undetermined"
    root = report["root_cause"]
    incident = grade("high" if known else "unresolved",
                     "Direct target watermark compared with the alert threshold." if known
                     else "The available readings cannot resolve this signal.",
                     report["finding"]["evidence_ids"], [] if known else report["missing"])
    if report["verdict"] == "false_alarm":
        unique = grade("not_applicable", "No current delay requires a cause.", [], [])
    elif root:
        unique = grade("medium", "One mechanism fits the observed transition on a time-valid path.",
                       root["evidence_ids"], ["Confirm end-to-end delivery with linked batch traces."])
    else:
        unique = grade("unresolved", "A unique cause has not been established.",
                       report["diagnosis"]["evidence_ids"], report["missing"])
    factors = []
    for event in report["episodes"]:
        for factor in event["causes"]:
            reason = ("Both observed counts match the versioned filter replay."
                      if "replay" in event else "A matching run and dependency observation support this mechanism.")
            factors.append(dict(factor=factor, at=event["at"], role=event["role"],
                                **grade("medium", reason, event["evidence_ids"],
                                        ["Verify propagation and exclude other changes for this batch."])))
    return dict(incident=incident, root_cause=unique, factors=factors)


def baseline(rows, graph, last):
    """Require an unambiguous productive run and historical linkage at the baseline."""
    previous = [r for r in rows if utc(r["at"]) <= last]
    if not previous:
        return None
    good = previous[-1]
    if (good.get("outcome") != "success" or not good.get("rows_out") or
            len(previous) > 1 and utc(previous[-2]["at"]) == utc(good["at"]) or
            not graph.linked(good)):
        return None
    return good


def flow_claim(flow, path):
    if flow["kind"] == "partial_loss":
        statement = (f"Partial output loss on {flow['component']}. Observed {flow['rows_out']} "
                     f"against {flow['expected']:g} expected for {flow['rows_in']} inputs.")
    elif flow["kind"] == "lower_input":
        statement = "Lower input volume accounts for the reduced output at the observed yield."
    else:
        statement = "Output is below a possible reference, but the expected yield is unknown."
    return dict(statement=statement, evidence_ids=flow["evidence_ids"] + ids(*path))


def investigate_window(report, data, last, replay_enabled):
    """Follow evidence by event time. Repeated observations of one state form one episode."""
    graph = Lineage(data["lineage"], report["alert"]["target"])
    runs = data.get("runs", [])
    history = defaultdict(list)
    for r in runs:
        history[r["component"]].append(r)
    prior = {k: baseline(rows, graph, last) for k, rows in history.items()}
    flows = throughput(runs, last)
    events = [r for r in runs if utc(r["at"]) > last and graph.linked(r)]
    episodes = report["episodes"]
    observed_flows = set()
    last_state = {}
    active = {}
    explanations = []
    experiments = []
    conflict = False
    for when, group in groupby(events, key=lambda r: utc(r["at"])):
        rows = list(group)
        edges, upstream = graph.at(when)
        failures = []
        counts = Counter(r["component"] for r in rows)
        for row in rows:
            node = row["component"]
            flow = flows.get(row["id"])
            if flow:
                key = (node, flow["kind"], flow["basis"], flow["rows_in"], flow["rows_out"], flow["expected"])
                if key not in observed_flows:
                    observed_flows.add(key)
                    report["throughput"].append(flow)
                    report["chain"].append(flow_claim(flow, upstream[node]))
            if is_bad(row) or flow and flow["kind"] == "partial_loss":
                failures.append(row)
            elif node in active and counts[node] == 1 and (
                    row.get("outcome") == "success" and row.get("rows_out") or
                    "outcome" not in row and 200 <= row.get("http_status", 0) < 300):
                previous = active.pop(node)
                last_state.pop(node, None)
                step = claim(f"{node} returned a successful result at {row['at'][11:19]} UTC. "
                             "Delivery to the target is unconfirmed.", previous, row, *upstream[node])
                episodes.append(dict(at=row["at"], component=node, role="recovered", causes=[], **step))
                report["chain"].append(step)
                report["missing"].append("Trace the later successful batches to the target.")
        refused = {r["component"] for r in failures if r.get("http_status", 0) >= 400}
        parents = defaultdict(set)
        for edge in edges:
            if edge["component"] in refused:
                parents[edge.get("downstream")].add(edge["component"])
        blocked = [r for r in failures if r.get("outcome") == "blocked" and parents[r["component"]]]
        ambiguous = set()
        for child in blocked:
            node = child["component"]
            if len(parents[node]) != 1 or counts[node] != 1:
                ambiguous.update(parents[node])
                conflict = True
                report["alternatives"].append(alt("Ambiguous refusal and blocked request", "open",
                                                    child, *(r for r in rows if r["component"] in parents[node])))
            else:
                active[node] = child
        roots = [r for r in failures if r not in blocked and r["component"] not in ambiguous]
        for run in roots:
            node = run["component"]
            # One reading cannot disambiguate two unlinked requests on the same node.
            if counts[node] != 1:
                conflict = True
                report["alternatives"].append(alt("Concurrent observations on one component", "open",
                                                    *(r for r in rows if r["component"] == node)))
                continue
            detail, exp = explain_event(run, prior[node], graph, failures, rows, data, replay_enabled)
            d = detail["diagnosis"]
            support = d["evidence_ids"] or ids(run, *upstream[node])
            if run["id"] in flows:
                support = list(dict.fromkeys(support + flows[run["id"]]["evidence_ids"]))
                d["evidence_ids"] = support
                if detail["root_cause"]:
                    detail["root_cause"]["evidence_ids"] = support
            state = (run.get("outcome"), run.get("http_status"), run.get("applied_filter"),
                     run.get("dimensions"), run.get("rows_in"), run.get("rows_out"), d["kind"],
                     d["causes"], ids(*upstream[node]), exp and exp["matrix"])
            if last_state.get(node) == state:
                continue
            last_state[node] = state
            active[node] = run
            role = ("contributing" if len(roots) > 1 or len(d["causes"]) > 1 else
                    "sustaining" if explanations else "initiating")
            cause = detail["root_cause"]
            description = (cause["statement"] if cause else
                           "Multiple factors account for the replayed loss." if d["causes"] else
                           "The observation does not establish a unique mechanism.")
            episode = dict(at=run["at"], component=node, role=role, causes=d["causes"],
                           statement=description, evidence_ids=support)
            if exp:
                episode["replay"] = exp
                experiments.append(exp)
            episodes.append(episode)
            explanations.append(detail)
            for field in ("chain", "alternatives", "missing"):
                report[field].extend(detail[field])

    diagnosis = report["diagnosis"]
    if conflict or any(e["role"] == "recovered" for e in episodes):
        diagnosis["kind"] = "ambiguous"
        report["missing"].append("Separate concurrent failures and recoveries with per-request traces.")
    elif not explanations:
        report["missing"].append(
            "Check expected yield, historical links and batch delivery to the target." if runs else
            "Retrieve upstream job outcomes and row counts after the last good write.")
    elif len(explanations) == 1:
        detail = explanations[0]
        diagnosis.update(detail["diagnosis"])
        report.update(domain=detail["domain"], root_cause=detail["root_cause"])
        if any("valid_until" in e and e["id"] in diagnosis["evidence_ids"]
               and utc(e["valid_until"]) <= utc(report["alert"]["at"]) for e in data["lineage"]):
            report["missing"].append("The historical path expired. Verify delivery after the route change.")
        if report["root_cause"]:
            report["confidence"] = "medium"
    else:
        factors = list(dict.fromkeys(c for ep in episodes for c in ep["causes"]))
        if len(factors) > 1 and all(ep["causes"] for ep in episodes):
            diagnosis.update(kind="multiple", causes=factors,
                             evidence_ids=list(dict.fromkeys(i for e in episodes for i in e["evidence_ids"])))
        else:
            diagnosis["kind"] = "ambiguous"
        report["domain"] = "Pipeline"
        report["missing"].append("Link each period or concurrent component to target delivery before assigning one cause.")
    report["missing"] = list(dict.fromkeys(report["missing"]))
    return experiments[0] if experiments else None
