"""Run a self-contained practice investigation, or attach to an existing local lab."""
from pathlib import Path
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
from investigation import investigate
from planner import Planner
from probe import read

HERE=Path(__file__).resolve().parent


@contextmanager
def source(args):
    if args.attach is not None:
        yield args.attach
        return
    # The experiment selector stays in this operator process. The engine's only
    # connector is an allowlisted HTTP reader. Do not pass credentials to the lab.
    cmd=[sys.executable,"-B",str(HERE/"lab.py"),"--port","0","--case",args.case,"--seed",str(args.seed)]
    if args.at:
        cmd+=["--at",args.at]
    env={k:os.environ[k] for k in
         {"SYSTEMROOT","PATH","LANG","WINDIR","PYTHONUTF8","LC_ALL","LD_LIBRARY_PATH","TEMP","TMP","TMPDIR"} if k in os.environ}
    proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,text=True,env=env)
    try:
        line=proc.stdout.readline()
        port=re.search(r"127[.]0[.]0[.]1:(\d+)",line)
        if not port:
            raise RuntimeError("The local lab could not start. Check Python and SQLite.")
        yield int(port.group(1))
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        proc.stdout.close()


def render(bundle):
    # Embed plain JSON safely in a self-contained file. No remote dependencies.
    data=json.dumps(bundle,ensure_ascii=True).replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026")
    return (HERE/"view.html").read_text(encoding="utf-8").replace("__REPORT_JSON__",data)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group()
    group.add_argument("--attach",type=int,help="Read an already running compatible loopback lab")
    group.add_argument("--case",choices=["silent","drift","schema","monitor","throttle","denied","missing","joint","retry","blind"],default="silent")
    p.add_argument("--at",help="Fixed UTC alert time, for example 2026-12-17T12:00:00Z")
    p.add_argument("--seed",type=int,default=None)
    p.add_argument("--planner",choices=["offline","gemini","openai","local"],default="offline")
    p.add_argument("--retry-transient",action="store_true",help="Retry one HTTP 429/503 inside the two-attempt cap")
    p.add_argument("--tool-budget",type=int,choices=[3,4,5],default=5)
    p.add_argument("--no-replay",action="store_true")
    args=p.parse_args()
    if args.seed is None:
        args.seed=int.from_bytes(os.urandom(4),"big")
    policy=Planner(args.planner,retry=args.retry_transient)
    with source(args) as port:
        result=investigate(lambda key:read(key,port),policy,alert_source=lambda:read("alert",port),
                           tool_budget=args.tool_budget,replay_enabled=not args.no_replay)
    u=result["usage"]
    u["simulation_seed"]=args.seed if args.attach is None else None
    u["simulation_source"]="local child process" if args.attach is None else "existing loopback lab"
    uid=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    out=HERE/"output"/uid
    out.mkdir(parents=True,exist_ok=False)
    for name,payload in result.items():
        (out/(name+".json")).write_text(json.dumps(payload,indent=2,ensure_ascii=True)+"\n",encoding="utf-8")
    document=render(result)
    (out/"index.html").write_text(document,encoding="utf-8")
    latest=out.parent/"index.html"
    if not latest.exists() or "TracePilot generated report" in latest.read_text(encoding="utf-8")[:150]:
        latest.write_text(document,encoding="utf-8")
    r=result["report"]
    print("Verdict:",r["verdict"],"|",r["confidence"])
    print((r["root_cause"] or r["finding"])["statement"])
    if result["experiment"]:
        e=result["experiment"]
        print("Replay matrix (previous/current inputs x previous/current filters):",e["matrix"])
        print("Same-filter replay:" if e["mode"]=="inputs" else "Same-batch replay:", e["before"],"passed before,",e["after"],"passed after")
        a=e["attribution"]
        print("Conditional replay loss (rows):",a["loss_shapley"],"| Interaction:",a["interaction_loss"])
    print("Diagnosis:",r["diagnosis"]["kind"],"| Execution:",u["execution"])
    print("Reads:",u["tool_calls"],"| Model requests:",u["model_calls"],"| Accepted choices:",u["accepted_choices"])
    if u["failed_attempts"]:
        print("Warning: a planner call failed validation or was unavailable. See usage.json for details.")
    print("Report:",out/"index.html")


if __name__=="__main__":
    try:
        main()
    except (ValueError,RuntimeError,OSError) as err:
        raise SystemExit("Could not run demo. "+str(err))
