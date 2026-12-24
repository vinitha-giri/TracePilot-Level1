"""Choose tools, freeze the retrieved observations and test sensitivity to withdrawal."""
from time import perf_counter
from typing import Protocol
from http.client import HTTPException
from tracepilot.engine import is_bad, ids, DuplicateID, baseline
from tracepilot import diagnostics
from tracepilot.engine import retrieve,verify,paths,PURPOSE,utc,TOOLS
from tracepilot.planner import Planner
from tracepilot.temporal import Lineage, throughput


def assess_hypotheses(report, data):
    """Rank by observed support, independently of any planner or withdrawn source."""
    if report["verdict"] != "incident":
        return []
    facts = observations(report["alert"], data)
    supported = {}
    for factor in report["confidence_detail"]["factors"]:
        supported.setdefault(factor["factor"], []).extend(factor["evidence_ids"])
    ranked = []
    for name in dict.fromkeys([*supported, "configuration", "input_shift", "contract", "refusal",
                               "throughput", "unclassified"]):
        if name == "refusal" and set(supported) & {"authorization", "dependency"}:
            continue
        pro = list(dict.fromkeys(supported.get(name, [])))
        against = [] if pro else facts["against"].get(name, [])
        if name == "throughput":
            pro = list(dict.fromkeys(i for row in report["throughput"] if row["kind"] == "partial_loss"
                                     for i in row["evidence_ids"]))
        if name == "unclassified" and report["diagnosis"]["causes"]:
            continue
        ranked.append(dict(hypothesis_id=name, support=pro, counterevidence=against,
                           assessment="supported" if pro else "weakened" if against else "open"))
    return sorted(ranked, key=lambda h: ("supported", "open", "weakened").index(h["assessment"]))


def publish(report, data, decisions):
    report["hypotheses"] = assess_hypotheses(report, data)
    cited = {i for d in decisions for h in d["hypotheses"] for i in h["cited_ids"]}
    cited.update(i for d in decisions for i in d["revision"]["counterevidence"])
    cited.update(i for h in report["hypotheses"] for i in h["support"] + h["counterevidence"])
    cited -= {e["record"]["id"] for e in report["evidence"]}
    report["evidence"].extend(dict(source=k, record=r) for k, rows in data.items()
                              for r in rows if r["id"] in cited)


def challenge(alert,data, *, replay_enabled=True, record=False, verifier=verify, purposes=PURPOSE):
    """Rerun just the verifier. No model requests, simulator controls or writes."""
    def result(trimmed):
        report,replay=verifier(alert,trimmed,replay_enabled=replay_enabled)
        if verifier is verify:
            publish(report, trimmed, [])
        report["actions"] = [dict(tool=k, purpose=purposes[k], result=f"{len(v)} retained records")
                             for k, v in trimmed.items()]
        # Never replay the original provider conversation, actions, or citations.
        usage = dict(mode="withdrawal", execution="reverification", decisions=[], proposal_review=None,
                     tool_calls=0, model_calls=0, provider_attempts=0, accepted_choices=0,
                     total_tokens=0, replay_enabled=replay_enabled)
        cause=report["root_cause"]
        view = dict(report=report, usage=usage, experiment=replay, verdict=report["verdict"],
                    domain=report["domain"], confidence=report["confidence"],
                    cause=cause["statement"] if cause else None, missing=report["missing"],
                    finding=report["finding"]["statement"], replay=replay, diagnosis=report["diagnosis"])
        if record:
            view["observations"] = trimmed
        return view
    variants={}
    all_paths=paths(data.get("lineage",[]),alert["target"])
    if any(r["component"] not in all_paths for r in data.get("changes",[])):
        relevant=[c for c in data["changes"] if c["component"] in all_paths]
        variants["Unrelated changes"]=result(dict(data,changes=relevant))
    for source in ("changes","runs","contracts","lineage","metrics","resources"):
        if source in data:
            variants[source]=result({k:v for k,v in data.items() if k!=source})
    return variants


class AlertSource(Protocol):
    def __call__(self) -> dict: ...


class ReadSource(Protocol):
    def __call__(self, source: str) -> dict: ...


def observations(alert, data):
    """Only the direct target and a time-valid upstream transition can mint citations."""
    end = utc(alert["at"])
    metric = next(m for m in data["metrics"] if m["component"] == alert["target"]
                  and utc(m["at"]) == end and "last_write_utc" in m)
    last = utc(metric["last_write_utc"])
    facts = dict(cited_ids=ids(metric), against={}, confirmed_lag=True,
                 retrieved=list(data), failed_runs=0, refusals=0, input_without_output=0)
    runs = data.get("runs", [])
    graph = Lineage(data.get("lineage", []), alert["target"])
    for source, key in (("changes","allowed"), ("contracts","fields")):
        if source in data:
            facts[source + "_updates"] = sum(
                key in row and last < utc(row["at"]) <= end and graph.linked(row)
                for row in data[source])
    flows = throughput(runs, last)
    bad = [r for r in runs if last < utc(r["at"]) <= end and graph.linked(r)
           and (is_bad(r) or flows.get(r["id"], {}).get("kind") == "partial_loss")]
    if not bad:
        return facts
    first = utc(bad[0]["at"])
    rows = [r for r in bad if utc(r["at"]) == first]
    facts.update(failed_runs=sum(r.get("outcome") == "failed" for r in rows),
                 refusals=sum(r.get("http_status",0) >= 400 for r in rows))
    if len(rows) != 1:
        return facts
    run = rows[0]
    facts["cited_ids"] += ids(run)
    if run.get("outcome") == "failed":
        facts["against"] = {k:ids(run) for k in ("configuration","input_shift")}
    if run.get("outcome") != "success" or not run.get("rows_in") or "rows_out" not in run:
        return facts
    facts.update(input_without_output=int(run["rows_out"] == 0), partial_loss=run["rows_out"] > 0,
                 rows_in=run["rows_in"], rows_out=run["rows_out"])
    facts["against"]["contract"] = ids(run)
    good = baseline([r for r in runs if r["component"] == run["component"]], graph, last)
    if good and graph.baseline_path(good, run) is not None:
        facts["cited_ids"] += ids(good)
        if good.get("applied_filter") and run.get("applied_filter"):
            facts["filter_changed"] = good["applied_filter"] != run["applied_filter"]
            if not facts["filter_changed"]:
                facts["against"]["configuration"] = ids(good,run)
        a,b = good.get("dimensions",{}), run.get("dimensions",{})
        if a and a.keys()==b.keys() and all(sum(h.values())==r.get("rows_in")
                for d,r in ((a,good),(b,run)) for h in d.values()):
            facts["distribution_changed"] = a != b
            if a == b:
                facts["against"]["input_shift"] = ids(good,run)
    return facts


def investigate(read: ReadSource, planner=None, *, alert_source: AlertSource | None=None,
                replay_enabled=True, tool_budget=5, record=False, on_event=None):
    """For local reports only, retain the normalized reads separately from claim citations."""
    if type(tool_budget) is not int or not 3 <= tool_budget <= len(TOOLS):
        raise ValueError("Tool budget must be 3 to 5")
    start=perf_counter()
    policy=planner or Planner()
    if policy.calls or policy.decisions:
        raise ValueError("Use a fresh planner for each alert")
    alert=diagnostics.normalize_alert(alert_source() if alert_source else read("alert"))

    def emit(stage, detail, **fields):
        if on_event is not None:
            on_event(stage, detail, **fields)

    if alert["metric"] != "reported_lag_minutes":
        return diagnostics.run(read, alert, policy, tool_budget, replay_enabled, record, emit, challenge)

    emit("alert", f"{alert['target']} · reported lag {alert['observed']} min")
    data={}
    used=set()
    actions=[]
    def collect(name,by="policy"):
        if name not in TOOLS or name in data:
            raise ValueError("Unauthorized or duplicate inspection")
        unavailable=False
        try:
            rows=retrieve(read,name,alert,used)
        except DuplicateID:
            raise
        except (OSError, HTTPException, KeyError, TypeError, AttributeError, ValueError, OverflowError):
            rows=[]
            unavailable=True
        data[name]=rows
        actions.append(dict(tool=name,purpose=PURPOSE[name],
             result=("Unavailable" if unavailable else f"{len(rows)} records at or before the alert")+f" ({by})"))
        emit("dependencies" if name == "lineage" else "read",
             f"{name} · {actions[-1]['result']}", source=name, reads=len(actions))
    collect("metrics")
    report,exp=verify(alert,data,replay_enabled=replay_enabled)
    emit("signal", report["finding"]["statement"], verdict=report["verdict"])
    if report["verdict"]=="false_alarm":
        collect("lineage")
        collect("runs")
        report,exp=verify(alert,data,replay_enabled=replay_enabled)
    if report["verdict"]=="incident":
        collect("lineage")

        while True:
            report,exp=verify(alert,data,replay_enabled=replay_enabled)
            if report["diagnosis"]["causes"] or len(data)>=tool_budget:
                break
            remaining=[k for k in ("runs","changes","contracts") if k not in data]
            features=observations(alert,data)
            if "runs" not in data:
                default="runs"
            elif features["failed_runs"] and "contracts" in remaining:
                default="contracts"
            else:
                default=remaining[0]
            tool,by=policy.choose(features,remaining,default)
            decision = policy.decisions[-1]
            revision = decision["revision"]
            leading = revision["current"]
            if revision["previous"]:
                leading = f"{revision['previous']} → {leading} ({revision['change']})"
            emit("revision" if revision["previous"] else "hypotheses",
                 f"{leading} · {decision['reason']}", source=tool, selection=by,
                 ranking=[h["hypothesis_id"] for h in decision["hypotheses"]])
            collect(tool,by)
            after = observations(alert, data)
            decision["observation"] = dict(source=tool, result=actions[-1]["result"],
                signals={k: after[k] for k in ("failed_runs", "refusals", "partial_loss",
                    "input_without_output", "filter_changed", "distribution_changed",
                    "contracts_updates", "changes_updates") if k in after})
    for episode in report["episodes"]:
        if episode.get("replay"):
            replay = episode["replay"]
            (before, rule_only), (input_only, after_count) = replay["matrix"]
            emit("replay", f"{episode['component']} · {before} → {after_count} rows observed. "
                 f"Changing only the filter gives {rule_only}, only the input gives {input_only}.",
                 evidence_ids=replay["evidence_ids"])
    publish(report, data, policy.decisions)
    emit("verification", f"{report['verdict']} · {report['diagnosis']['kind']}")
    if policy.decisions:
        policy.decisions[-1]["verified_causes"] = report["diagnosis"]["causes"]
    report["actions"]=actions
    withdrawals=challenge(alert,data,replay_enabled=replay_enabled,record=record)
    totals=policy.summary()
    # Record whether the last proposed leader survived independent verification.
    rankings=[d for d in policy.decisions if d["by"] in ("stub","provider")]
    totals["proposal_review"]=None
    if rankings:
        proposed=rankings[-1]["hypotheses"][0]["hypothesis_id"].split("+")
        observed=report["diagnosis"]["causes"]
        expected={"refusal" if factor in ("authorization","dependency") else factor for factor in observed}
        totals["proposal_review"]=dict(proposed=proposed, verified=observed,
            outcome="unsupported" if not expected else "consistent" if set(proposed)==expected else "rejected",
            evidence_ids=report["diagnosis"]["evidence_ids"])
    totals["read_calls_including_alert"]=1+len(actions)
    totals.update(tool_budget=tool_budget,replay_enabled=replay_enabled,tool_calls=len(actions),signal_reads=1,connector="normalized freshness v4",
                  duration_ms=round((perf_counter()-start)*1000,2))
    bundle = dict(report=report,experiment=exp,withdrawals=withdrawals,usage=totals)
    if record:
        bundle["observations"] = data
    causes = " + ".join(report["diagnosis"]["causes"])
    detail = f"{report['verdict']} · {causes or report['diagnosis']['kind']}"
    emit("diagnosis", detail.replace("_", " "),
         execution=totals["execution"], reads=len(actions), provider_attempts=totals["provider_attempts"])
    return bundle
