"""Read-only checks for a normalized freshness alert. No simulator dependency."""
from __future__ import annotations

from collections import deque
from attribution import decompose
from datetime import datetime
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


def utc(s):
    if not isinstance(s,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[.]\d{1,6})?(?:Z|[+]00:00)",s):
        raise ValueError("Expected a normalized UTC timestamp")
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Expected a UTC offset")
    return dt.timestamp()


def identifier(s):
    # The synthetic connector only accepts short structural identifiers.
    if (not isinstance(s, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,47}", s)
        or re.search(r"(?i)(secret|password|private_key|sk-|token|AIza|bearer|\d{7})", s)):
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
    for k in ("rows_in","rows_out","http_status","current_minutes","previous_minutes"):
        if k in r and type(r[k]) is int and 0<=r[k]<10**9:
            out[k]=r[k]
    if "http_status" in r and not 100 <= out.get("http_status",0) <= 599:
        raise ValueError("Invalid status")
    for k in ("rows_in","rows_out"):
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


def paths(edges,target):
    """Return one shortest upstream path per component, even in cyclic graphs."""
    found={target:[]}
    incoming={}
    for e in edges:
        incoming.setdefault(e.get("downstream"),[]).append(e)
    queue=deque([target])
    while queue:
        curr=queue.popleft()
        for edge in incoming.get(curr,()):
            node=edge["component"]
            if edge.get("downstream")==curr and node not in found:
                found[node]=[edge]+found[curr]
                queue.append(node)
    return found


def ids(*recs):
    return list(dict.fromkeys(r["id"] for r in recs))


def claim(statement,*recs):
    return dict(statement=statement,evidence_ids=ids(*recs))


def alt(hypothesis,assessment,*recs):
    return dict(hypothesis=hypothesis,assessment=assessment,evidence_ids=ids(*recs))


def is_bad(row):
    return (row.get("outcome") in {"blocked","failed"} or row.get("http_status",0)>=400
            or (row.get("rows_in",0)>0 and row.get("rows_out")==0))


def replay(run,good,versions):
    """Count matching rows under two observed allowlists. Never execute SQL or log text."""
    if not good or run.get("outcome")!="success" or run.get("rows_out")!=0:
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
    runs = data.get("runs", [])
    failed = {r["id"]: r for r in runs if r.get("outcome") == "failed"}
    for row in runs:
        prior = failed.get(row.get("retry_of"))
        if not prior or prior["component"] != row["component"]:
            continue
        if not utc(prior["at"]) < utc(row["at"]) <= last:
            continue
        path = paths([e for e in data.get("lineage", []) if utc(e["at"]) <= utc(prior["at"])],
                     target).get(row["component"])
        if path is not None and row.get("outcome") == "success" and row.get("rows_out", 0) > 0:
            return [claim(f"Update failed at {prior['at'][11:19]} UTC.", prior, *path),
                    claim(f"Linked retry produced {row['rows_out']} rows at {row['at'][11:19]} UTC.",
                          prior, row, *path)]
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
        if len(fields)<2 or len(sent)!=1 or not required or utc(required[-1]["at"])>utc(fields[-1]["at"]):
            continue
        before,after=fields[-2:]
        if any(utc(c["at"])==utc(before["at"]) and set(c["fields"])!=set(before["fields"])
               for c in fields):
            continue
        if any(utc(c["at"])==utc(required[-1]["at"]) and c["required"]!=required[-1]["required"]
               for c in required):
            continue
        if set(sent[0]["received_fields"]) != set(after["fields"]):
            continue
        removed=(set(required[-1]["required"]) & set(before["fields"])) - set(after["fields"]) - set(sent[-1]["received_fields"])
        if removed and utc(before["at"])<utc(after["at"]):
            answers.append((sorted(removed),[e,required[-1],before,after,sent[-1]]))
    return answers


def verify(alert,data, *, replay_enabled=True):
    """Recompute a diagnosis using only the supplied evidence. Also used for withdrawals."""
    target=alert["target"]
    end=utc(alert["at"])
    alarm=dict(alert,component=target,id="alert")
    recs={"alert":[alarm], **data}
    observation=claim(f"The monitor reported a {alert['observed']:g}-minute lag.",alarm)
    report=dict(alert=alert,verdict="undetermined",domain="Freshness",severity="unknown",
                finding=observation,root_cause=None,confidence="unresolved",chain=[],
                alternatives=[],missing=[],actions=[],evidence=[])
    experiment=None
    diagnosis = dict(kind="insufficient", causes=[], evidence_ids=[])
    report["diagnosis"] = diagnosis

    def finish():
        relevant={i for step in [report["finding"],report["root_cause"],*report["chain"],
                                *report["alternatives"]] if step for i in step["evidence_ids"]}
        relevant.update(diagnosis["evidence_ids"])
        report["evidence"]=[{"source":src,"record":r} for src,rr in recs.items()
                            for r in rr if r["id"] in relevant]
        if relevant!={x["record"]["id"] for x in report["evidence"]}:
            raise ValueError("A claim lacks retrieved evidence")
        return report,experiment

    direct=[r for r in data.get("metrics",[]) if r["component"]==target and
            utc(r["at"])==end and "last_write_utc" in r]
    if len({utc(r["last_write_utc"]) for r in direct})!=1 or utc(direct[0]["last_write_utc"])>end:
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
        else:
            report["missing"]=["Verify why a below-threshold signal triggered an alert."]
        return finish()
    report.update(verdict="incident",severity="medium" if lag<2*alert["threshold"] else "high",
                  finding=claim(f"Direct lag is {lag:g} min. The last write was at {measured['last_write_utc'][11:16]} UTC.",measured,alarm))
    report["alternatives"].append(alt("A stale monitor alone", "weakened", measured))
    edges=data.get("lineage",[])
    upstream=paths(edges,target)
    runs=[r for r in data.get("runs",[]) if r["component"] in upstream]
    bad=[r for r in runs if last<utc(r["at"])<=end and is_bad(r)]
    if not edges:
        report["missing"].append("Retrieve dependency links for the affected target.")
        return finish()
    if not bad:
        report["missing"].append("Retrieve upstream job outcomes and row counts after the last good write.")
        return finish()
    first=min(utc(r["at"]) for r in bad)
    edges=[e for e in edges if utc(e["at"])<=first]
    upstream=paths(edges,target)
    failing=[r for r in bad if utc(r["at"])==first and r["component"] in upstream]
    if not failing:
        report["missing"]=["Verify the dependency path at the time of failure."]
        return finish()
    # A path by itself does not prove propagation. Only collapse an observed
    # refusal with a simultaneous, directly connected blocked consumer.
    blocked = {e["downstream"] for e in edges if e.get("downstream") in upstream
               and any(f["component"]==e["component"] and f.get("http_status",0)>=400
                       for f in failing)}
    roots=[r for r in failing if not (r["component"] in blocked and r.get("outcome")=="blocked")]
    if len(roots)!=1:
        diagnosis["kind"]="ambiguous"
        report["missing"]=["Separate concurrent failures with per-request dependency traces."]
        return finish()
    run=roots[0]
    node=run["component"]
    path=upstream[node]
    if any(r["component"] != node and not (r["component"] in blocked and
           r.get("outcome")=="blocked" and run.get("http_status",0)>=400) for r in bad):
        diagnosis["kind"]="ambiguous"
        report["missing"]=["Separate failures on different components before assigning one cause."]
        return finish()
    # Do not let one early event explain a later, distinct failure on the same node.
    def symptom(r):
        return r.get("outcome"), r.get("http_status")
    if any(r["component"]==node and symptom(r)!=symptom(run) for r in bad):
        diagnosis["kind"]="ambiguous"
        report["missing"]=["Separate distinct failure modes on the same component."]
        return finish()
    when=run["at"][11:16]
    previous=[r for r in runs if r["component"]==node and utc(r["at"])<=last and
              r.get("outcome")=="success" and r.get("rows_out",0)>0]
    good=previous[-1] if previous else None
    if good and any(p is not good and p["component"]==node and
                    utc(good["at"]) <= utc(p["at"]) < first for p in runs):
        good=None
    if any(r["component"] in {node,*blocked} and utc(r["at"])>=first and
           (r.get("rows_out",0)>0 or 200<=r.get("http_status",0)<300) and
           not is_bad(r) for r in runs):
        report["missing"]=["The component recovered. Trace the later successful batches to the target."]
        return finish()
    links=[node]+[p["downstream"] for p in path]
    chain=report["chain"]
    cause=None
    domain="Pipeline"
    confidence="medium"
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
                return finish()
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
    elif run.get("outcome")=="success" and run.get("rows_in",0)>0 and run.get("rows_out")==0:
        chain.append(claim(f"{node} reported success at {when} UTC, yet {run['rows_in']} input rows produced zero output.",run))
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
                    cause=claim(f"The {field} filter on {node} excluded every value in the first empty batch.",*refs,*path)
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
            report["missing"].append("Get consistent filter settings, a productive run and the first empty batch distribution.")
    elif run.get("outcome")=="failed":
        chain.append(claim(f"{node} first failed at {when} UTC after the last write.",run))
        options=changes_for(data.get("contracts",[]),edges,run,runs)
        if (len(options)==1 and good and
            utc(options[0][1][2]["at"])<=utc(good["at"])<utc(options[0][1][3]["at"]) and
            utc(options[0][1][1]["at"])<=utc(good["at"])):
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
        report.update(root_cause=cause,confidence=confidence)
    return finish()
