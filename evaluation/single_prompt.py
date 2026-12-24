"""One-shot baseline. The provider receives normalized observations, never evaluator data."""
import hashlib
import json
from time import perf_counter
from tracepilot.engine import TOOLS, clean_alert, retrieve, verify, DuplicateID, utc
from tracepilot.providers import invoke, manifest, settings, request

KINDS = {"single","multiple","interacting","ambiguous","insufficient","false_alarm"}
CAUSES = {"input_shift","configuration","contract","authorization","dependency"}
VERDICTS = {"incident","false_alarm","undetermined"}
PROMPT = """Given only this anonymized snapshot diagnose freshness. Compare direct last write to
the alert threshold. Times are seconds relative to the alert. Consider time, upstream paths, recovery, fields, rule changes and input
distributions. Edges apply from at to valid_until (exclusive) when supplied.
Compare output against expected_rows_out or stable historical yield. Rows with equal applied_filter and rule_digest use the same allowlist fingerprint.
Return one JSON object with exactly verdict (incident, false_alarm or undetermined), kind
(single, multiple for distinct supported contributors, interacting, ambiguous, insufficient or false_alarm),
causes (distinct strings from configuration, input_shift, contract, authorization, dependency),
finding_ids and cause_ids (distinct record ID arrays). Cite alert and direct metric for the
verdict when available. Cite the relevant path, runs and applicable versions for a cause.
Use empty causes and cause_ids if unproven. No prose or extra keys."""


def redacted(alert,data):
    symbols={}
    refs={}
    def sym(value):
        return symbols.setdefault(value,"S"+str(len(symbols)+1))
    def ref(value):
        return refs.setdefault(value,"R"+str(len(refs)+1))
    end=utc(alert["at"])
    context={"alert":dict(alert,id="alert",at=0,target=sym(alert["target"]))}
    for key,rows in data.items():
        context[key]=[]
        for r in rows:
            x=dict(r,id=ref(r["id"]))
            for k in ("at","last_write_utc","latest_observed_write_utc","valid_until"):
                if k in r:
                    x[k]=round(utc(r[k])-end,6)
            for k in ("component","downstream","field","applied_filter"):
                if k in r:
                    x[k]=sym(r[k])
            if "retry_of" in r:
                x["retry_of"]=ref(r["retry_of"])
            for k in ("received_fields","fields","required","allowed"):
                if k in r:
                    x[k]=[sym(v) for v in r[k]]
            if "allowed" in r:
                x["rule_digest"]=sym(hashlib.sha256(json.dumps(r["allowed"]).encode()).hexdigest()[:12])
            if "dimensions" in r:
                x["dimensions"]={sym(k):{sym(c):n for c,n in hist.items()} for k,hist in r["dimensions"].items()}
            context[key].append(x)
    present={r["id"] for rows in data.values() for r in rows}
    return context,{"alert":"alert",**{v:k for k,v in refs.items() if k in present}}


def valid_shape(p):
    if not isinstance(p,dict) or set(p)!={"verdict","kind","causes","finding_ids","cause_ids"}:
        return False
    if not isinstance(p["verdict"],str) or p["verdict"] not in VERDICTS:
        return False
    if not isinstance(p["kind"],str) or p["kind"] not in KINDS:
        return False
    for k in ("causes","finding_ids","cause_ids"):
        a=p[k]
        if type(a)!=list or not all(isinstance(x,str) for x in a) or len(set(a))!=len(a):
            return False
    if not set(p["causes"])<=CAUSES or not p["finding_ids"]:
        return False
    n=len(p["causes"])
    if bool(n)!=bool(p["cause_ids"]):
        return False
    if p["verdict"]=="false_alarm":
        return not n and p["kind"]=="false_alarm"
    if p["verdict"]=="undetermined":
        return not n and p["kind"]=="insufficient"
    return ((n==1 and p["kind"]=="single") or (n>=2 and p["kind"]=="multiple")
            or (n>=1 and p["kind"]=="interacting")
            or (n==0 and p["kind"] in ("ambiguous","insufficient")))


def claims(report):
    d=report["diagnosis"]
    return dict(verdict=report["verdict"],kind=d["kind"],causes=d["causes"],
                finding_ids=report["finding"]["evidence_ids"],cause_ids=d["evidence_ids"] if d["causes"] else [])


class SinglePrompt:
    def __init__(self,mode,transport=None):
        if mode=="offline" or (mode=="stub")!=(transport is not None):
            raise ValueError("One-shot needs an explicit provider or script")
        self.mode=mode
        self.transport=transport
        self.model=settings(mode)
        self.limit=1
        self.calls=[]
        self.skip=None

    def run(self,read):
        start=perf_counter()
        alert=clean_alert(read("alert"))
        data={}
        seen=set()
        for source in TOOLS:
            try:
                data[source]=retrieve(read,source,alert,seen)
            except DuplicateID:
                raise
            except (OSError,ValueError,TypeError,AttributeError,KeyError,OverflowError):
                data[source]=[]
        context,reverse=redacted(alert,data)
        def accept(p,call):
            if valid_shape(p) and set(p["finding_ids"]+p["cause_ids"])<=reverse.keys():
                call["kind"]="one_shot"
                return dict(p,**{k:[reverse[i] for i in p[k]] for k in ("finding_ids","cause_ids")})
        proposal=invoke(self,context,PROMPT,accept,request)
        # Evaluate the proposal as submitted. A separate release check cannot improve its score.
        expected=claims(verify(alert,data)[0])
        approved=bool(proposal and all(set(proposal[k])==set(v) if isinstance(v,list)
                                      else proposal[k]==v for k,v in expected.items()))
        u=manifest(self)
        u.update(tool_calls=len(data),signal_reads=1,tool_budget=len(TOOLS),
                 duration_ms=round(1000*(perf_counter()-start),3),prompt_revision="single-2",
                 replay_enabled=False,fallback=False)
        if not proposal:
            u["execution"]="scripted_rejection" if self.mode=="stub" else "failed"
        return proposal,approved,u
