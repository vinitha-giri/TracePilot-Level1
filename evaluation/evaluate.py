"""Development-only benchmark and data exporter. Never import this module into the solver."""
import argparse
import json
from pathlib import Path
from evaluation.benchmark import run_case, digest
from tracepilot.lab import Lab, parse_time
from evaluation.scorecard import compare, grade
from evaluation.single_prompt import claims

AT="2026-12-17T12:00:00Z"
SEED=17
EXPECTED={
    "silent": ("incident","single",["configuration"]),
    "drift": ("incident","single",["input_shift"]),
    "schema": ("incident","single",["contract"]),
    "denied": ("incident","single",["authorization"]),
    "throttle": ("incident","single",["dependency"]),
    "missing": ("incident","insufficient",[]),
    "joint": ("incident","multiple",["configuration","input_shift"]),
    "monitor": ("false_alarm","false_alarm",[]),
    "retry": ("false_alarm","false_alarm",[]),
}


def annotate(name,d,key):
    """Fixture author annotations, independent of solver output. Use external gold for other data."""
    verdict,kind,causes=EXPECTED[name]
    metric=next(r for r in d["metrics"]["records"] if r["component"]==d["alert"]["target"]
                and "last_write_utc" in r)
    refs=[]
    if causes:
        runs=d["runs"]["records"]
        last=metric["last_write_utc"]
        first=min(r["at"] for r in runs if r["at"]>last)
        refs.extend(r for r in d["lineage"]["records"] if r["downstream"]==d["alert"]["target"]
                    or (r["component"]=="scan_api" and name in ("denied","throttle","schema")))
        refs.extend(r for r in runs if r["at"]==first and
                    (r["component"]=="normalize" or name in ("denied","throttle","schema")))
        if name in ("silent","drift","joint","schema"):
            refs.extend(r for r in runs if r["component"]=="normalize" and r["at"]==last)
        if name=="schema":
            refs.extend(d["contracts"]["records"])
        elif name in ("silent","drift","joint"):
            refs.extend(r for r in d["changes"]["records"] if "allowed" in r)
    return dict(id=key,verdict=verdict,kind=kind,causes=causes,
                finding_proofs=[["alert",metric["id"]]],
                cause_proofs=[[r["id"] for r in refs]] if refs else [])


def fixtures():
    cases=[]
    labels=[]
    for i,name in enumerate(EXPECTED):
        key=f"dev{i+1:02d}"
        lab=Lab(name,parse_time(AT),SEED)
        try:
            cases.append(dict(id=key,snapshot=lab.snapshot))
            labels.append(annotate(name,lab.snapshot,key))
        finally:
            lab.close()
    return cases,labels


def score(name,snapshot,bundle):
    """Legacy single-bundle API. Check the displayed claim against the typed diagnosis too."""
    report=bundle["report"]
    p=claims(report)
    out=dict(id="sample",arm="A" if bundle["usage"]["replay_enabled"] else "D_rules",sha256=digest(snapshot),reads=["alert"]+
             [a["tool"] for a in report["actions"]],usage=bundle["usage"],
             prediction=p,verifier_approved=True)
    result=grade(dict(id="sample",snapshot=snapshot),annotate(name,snapshot,"sample"),out)
    root=report["root_cause"]
    if (bool(root)!=(p["kind"]=="single") or root and set(root["evidence_ids"])!=set(p["cause_ids"])):
        result.update(false_blame=bool(root),exact_diagnosis=False,correct_abstention=False,
                      supported_cause=False)
    return result


def evaluate(export=None, *, suite="development", tool_budget=5, reports=False):
    if suite == "development":
        cases, labels = fixtures()
        order = list(EXPECTED)
    elif suite == "robustness":
        from evaluation.robustness import robustness_fixtures
        cases, labels, order = robustness_fixtures()
    else:
        raise ValueError("Unknown development suite")
    def write(name,records):
        if export:
            export.mkdir(parents=True,exist_ok=True)
            (export/name).write_text("".join(json.dumps(r,allow_nan=False)+"\n" for r in records),
                                     encoding="utf8")
    write("public.jsonl",cases)
    write("gold.jsonl",labels)
    results={}
    for arm in ("A","D_rules"):
        predictions=[run_case(case,arm,tool_budget=tool_budget) for case in cases]
        write(arm+".jsonl",predictions)
        results[arm]=compare(cases,labels,predictions)
    if reports and export:
        from tracepilot.demo import render
        from tracepilot.investigation import investigate
        folder = export / "reports"
        folder.mkdir(parents=True, exist_ok=True)
        for case in cases:
            bundle = investigate(case["snapshot"].__getitem__, tool_budget=tool_budget, record=True)
            bundle["usage"].update(simulation_source=suite, simulation_seed=SEED if suite=="development" else None)
            (folder / (case["id"] + ".html")).write_text(render(bundle), encoding="utf8")
    return dict(scope="Known synthetic development fixtures only",suite=suite,at=AT,
                seed=SEED if suite=="development" else None,tool_budget=tool_budget,
                order=order,unrun=["B","C","D"],arms=results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-dev",action="store_true")
    parser.add_argument("--suite",choices=("development","robustness"),default="development")
    parser.add_argument("--tool-budget",type=int,choices=(3,4,5),default=5)
    parser.add_argument("--reports",action="store_true",help="Render offline A reports with the export")
    args=parser.parse_args()
    if args.reports and not args.export_dev:
        parser.error("--reports requires --export-dev")
    out=Path(__file__).resolve().parents[1]/"output"/args.suite if args.export_dev else None
    print(json.dumps(evaluate(out,suite=args.suite,tool_budget=args.tool_budget,reports=args.reports),indent=2,allow_nan=False))
