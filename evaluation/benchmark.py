"""Label-blind prediction runner. One JSONL of public snapshots in, one predictions stream out.

Keep gold on a different machine or account. This module has no grader/lab imports.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from tracepilot.engine import TOOLS, clean_alert, retrieve, DuplicateID
from tracepilot.investigation import investigate
from tracepilot.planner import Planner
from tracepilot.providers import MODES, strict_json
from evaluation.single_prompt import SinglePrompt, claims

REQUEST_CAP = {"A":0,"B":1,"C":2,"D":2,"D_rules":0}
ARMS = tuple(REQUEST_CAP)


def validate_budget(arm, tool_budget):
    if type(tool_budget) is not int or tool_budget not in (3, 4, 5):
        raise ValueError("Expected a tool budget of 3, 4 or 5")
    if arm == "B" and tool_budget != 5:
        raise ValueError("One-shot B uses all five sources. Compare it at budget 5.")


def records(path):
    seen=set()
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            if len(line)>4_000_000:
                raise ValueError("Oversize evaluation line")
            record=strict_json(line)
            key=record["id"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",key) or key in seen:
                raise ValueError("Invalid or duplicate case ID")
            seen.add(key)
            yield record
    if not seen:
        raise ValueError("No evaluation rows")


def digest(snapshot):
    return hashlib.sha256(json.dumps(snapshot,sort_keys=True,allow_nan=False).encode()).hexdigest()


def public(case):
    if set(case)!={"id","snapshot"}:
        raise ValueError("Only the public snapshot is permitted")
    d=case["snapshot"]
    if not {"alert"} <= d.keys() <= {"alert",*TOOLS}:
        raise ValueError("Unexpected source or missing alert")
    if set(d["alert"])!={"at","target","observed","threshold","metric","comparator"}:
        raise ValueError("Invalid alert envelope")
    for k in d.keys()-{"alert"}:
        if not {"as_of","source","records"} <= d[k].keys() <= {"as_of","source","records","unavailable_after"}:
            raise ValueError("Invalid telemetry envelope")
        if d[k]["source"]!=k or len(d[k]["records"])>4096:
            raise ValueError("Invalid source or record count")
        if any(set(row) & {"gold","label","truth","answer","case","expected"} for row in d[k]["records"]):
            raise ValueError("Reserved evaluation metadata in evidence")
    return d


def available_records(snapshot):
    """Use the same source quarantine and as-of rules on the evaluator side."""
    alert = clean_alert(snapshot["alert"])
    seen = set()
    for name in TOOLS:
        if name not in snapshot:
            continue
        try:
            rows = retrieve(snapshot.__getitem__, name, alert, seen)
        except DuplicateID:
            raise
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
            continue
        for record in rows:
            yield name, record


def run_case(case,arm,provider="offline",transport=None, *, tool_budget=5):
    validate_budget(arm, tool_budget)
    if arm not in ARMS or (arm in ("A","D_rules")) != (provider=="offline"):
        raise ValueError("Arm and provider do not match")
    snapshot=public(case)
    calls=[]
    def read(source):
        if source not in ("alert",*TOOLS) or source in calls:
            raise ValueError("Unknown or repeated source")
        calls.append(source)
        return snapshot[source]
    if arm=="B":
        prediction,approved,usage=SinglePrompt(provider,transport).run(read)
    else:
        planner=Planner(provider,transport=transport)
        result=investigate(read,planner,replay_enabled=arm not in ("D","D_rules"),tool_budget=tool_budget)
        prediction=claims(result["report"])
        approved=True
        usage=result["usage"]
        published={e["record"]["id"] for e in result["report"]["evidence"]}
        if not set(prediction["finding_ids"]+prediction["cause_ids"])<=published:
            raise ValueError("Unpublished evidence")
    if len(calls)!=1+usage["tool_calls"]:
        raise ValueError("Inconsistent read accounting")
    # Keep only a small timing/usage record. No prompts, raw logs or lab fields.
    attempts=[{k:v for k,v in a.items() if k!="input"} for a in usage["calls"]]
    usage={k:v for k,v in usage.items() if k not in ("system_prompt","decisions","calls")}
    usage["attempts"]=attempts
    return dict(id=case["id"],sha256=digest(snapshot),arm=arm,reads=calls,
                prediction=prediction,verifier_approved=approved,usage=usage)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_cases")
    parser.add_argument("--arm",choices=ARMS,required=True)
    parser.add_argument("--tool-budget",type=int,choices=(3,4,5),default=5)
    parser.add_argument("--provider",choices=("offline",*MODES),default="offline")
    parser.add_argument("--authorize-provider-attempts",type=int,default=0)
    args=parser.parse_args()
    try:
        validate_budget(args.arm, args.tool_budget)
    except ValueError as error:
        parser.error(str(error))
    cases=list(records(args.public_cases))
    for case in cases:
        # Validate the entire file before spending any provider attempts.
        snapshot = public(case)
        digest(snapshot)
        list(available_records(snapshot))
    per_case=REQUEST_CAP[args.arm]
    if args.authorize_provider_attempts != per_case*len(cases):
        parser.error("Explicitly authorize the exact maximum attempt count for this file")
    for case in cases:
        print(json.dumps(run_case(case,args.arm,args.provider,tool_budget=args.tool_budget),allow_nan=False),flush=True)


if __name__=="__main__":
    main()
