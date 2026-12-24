"""Evaluator-side only. Grade frozen predictions against independently authored proof sets."""
import argparse
from collections import Counter
import json
from statistics import median
from math import ceil, isfinite
from evaluation.benchmark import ARMS, REQUEST_CAP, records, digest, public, validate_budget, available_records
from tracepilot.engine import TOOLS
from evaluation.single_prompt import valid_shape


def ratio(n,d):
    return dict(n=n,d=d,value=n/d if d else None)


def prf(tp,predicted,actual):
    return dict(precision=ratio(tp,predicted),recall=ratio(tp,actual),
                f1=ratio(2*tp,predicted+actual))


def index(d):
    sources = {"alert": "alert"}
    sources.update((r["id"], source) for source, r in available_records(d))
    return sources


def validate_gold(g,sources):
    if set(g)!={"id","verdict","kind","causes","finding_proofs","cause_proofs"}:
        raise ValueError("Unexpected gold fields")
    for k in ("finding_proofs","cause_proofs"):
        groups=g[k]
        if not isinstance(groups,list) or any(not isinstance(a,list) or not a or
                len(set(a))!=len(a) or not set(a)<=sources.keys() for a in groups):
            raise ValueError("Invalid gold proof")
    if not g["finding_proofs"] or not all("alert" in a for a in g["finding_proofs"]):
        raise ValueError("Each finding must reference the alert")
    if not valid_shape(dict(verdict=g["verdict"],kind=g["kind"],causes=g["causes"],
                            finding_ids=g["finding_proofs"][0],cause_ids=(g["cause_proofs"] or [[]])[0])):
        raise ValueError("Inconsistent expected classification")


def proof(refs,groups,available):
    cited=set(refs)
    allowed=set().union(*groups)
    complete=(cited <= allowed & available and any(set(a)<=cited for a in groups))
    return complete,len(cited & available),len(cited & allowed & available)


def grade(case,gold,out):
    d=public(case)
    sources=index(d)
    validate_gold(gold,sources)
    if case["id"]!=gold["id"] or out["id"]!=case["id"] or out["sha256"]!=digest(d):
        raise ValueError("Prediction does not match snapshot")
    u=out["usage"]
    reads=out["reads"]
    validate_budget(out["arm"], u["tool_budget"])
    if (not reads or reads[0]!="alert" or len(set(reads))!=len(reads) or
        not set(reads[1:])<=set(TOOLS) or u["tool_calls"]!=len(reads)-1 or
        u["signal_reads"]!=1 or out["arm"] not in ARMS or
        u["replay_enabled"] is not (out["arm"] in ("A","C")) or
        (out["arm"] in ("A", "D_rules")) != (u["mode"] == "offline") or
        u["provider_attempts"] != (0 if u["mode"] in ("offline","stub") else u["model_calls"]) or
        type(u["tool_calls"]) is not int or u["tool_calls"] > u["tool_budget"] or
        (out["arm"] == "B" and u["tool_calls"] != 5) or
        type(u["model_calls"]) is not int or type(u["provider_attempts"]) is not int or
        not 0 <= u["provider_attempts"] <= u["model_calls"] <= REQUEST_CAP[out["arm"]] or
        not isfinite(u["duration_ms"]) or u["duration_ms"] < 0):
        raise ValueError("Invalid budget record")
    available={i for i,s in sources.items() if s in reads}
    p=out["prediction"]
    if p is not None and not valid_shape(p):
        raise ValueError("Malformed prediction")
    # No answer is a failed attempt, never a correct abstention.
    if p is None:
        p=dict(verdict=None,kind=None,causes=[],finding_ids=[],cause_ids=[])
    expected=set(gold["causes"])
    proposed=set(p["causes"])
    direct,fv,fr=proof(p["finding_ids"],gold["finding_proofs"],available)
    support,cv,cr=proof(p["cause_ids"],gold["cause_proofs"],available)
    correct=p["verdict"]==gold["verdict"] and direct
    backed=bool(correct and support and proposed==expected)
    gold_multi=len(expected)>1
    multi=gold_multi or len(proposed)>1
    unresolved=gold["kind"] in ("insufficient","ambiguous")
    return dict(id=case["id"],actual=gold["verdict"],predicted=p["verdict"],
                expected_kind=gold["kind"],predicted_kind=p["kind"],
                supported_verdict=correct, exact_diagnosis=bool(correct and p["kind"]==gold["kind"]
                    and (backed if expected else not proposed)),
                supported_cause=backed if gold["kind"]=="single" else None,
                correct_abstention=(correct and not proposed) if unresolved else None,
                false_blame=bool(proposed and not backed),
                multi_tp=len(proposed & expected) if gold_multi and correct and support else 0,
                multi_pred=len(proposed) if multi else 0,multi_actual=len(expected) if gold_multi else 0,
                citations=len(p["finding_ids"])+len(p["cause_ids"]),valid=fv+cv,
                relevant=(fr if p["verdict"]==gold["verdict"] else 0)+(cr if proposed==expected else 0),
                verifier_approved=out["verifier_approved"], latency_ms=u["duration_ms"],
                tool_budget=u["tool_budget"],tool_calls=u["tool_calls"],signal_reads=u["signal_reads"],
                model_calls=u["model_calls"],provider_attempts=u["provider_attempts"],
                total_tokens=u["total_tokens"],estimated_usd=u["estimated_usd"],
                fallback=u["fallback"],execution=u["execution"],no_answer=out["prediction"] is None)


def summarize(rows):
    n=len(rows)
    if not n:
        raise ValueError("No samples")
    def total(k):
        return sum(r[k] for r in rows)
    def rate(k):
        values=[r[k] for r in rows if r[k] is not None]
        return ratio(sum(values),len(values))
    def accounted(k):
        known=[r[k] for r in rows if r[k] is not None]
        return dict(total=sum(known) if len(known)==n else None,known_subtotal=sum(known),
                    known_cases=len(known),unknown_cases=n-len(known))
    # An undetermined gold verdict is excluded from binary detection only.
    binary=[r for r in rows if r["actual"]!="undetermined"]
    times=[r["latency_ms"] for r in rows]
    return dict(samples=n,tool_budget=rows[0]["tool_budget"],by_kind=dict(Counter(r["expected_kind"] for r in rows)),
                by_execution=dict(Counter(r["execution"] for r in rows)),detection_samples=len(binary),
                detection=prf(sum(r["actual"]==r["predicted"]=="incident" for r in binary),
                              sum(r["predicted"]=="incident" for r in binary),
                              sum(r["actual"]=="incident" for r in binary)),
                supported_verdict=rate("supported_verdict"),exact_diagnosis=rate("exact_diagnosis"),
                root_cause_accuracy=rate("supported_cause"),
                multi_cause=prf(total("multi_tp"),total("multi_pred"),total("multi_actual")),
                multi_cases=sum(r["multi_actual"]>0 for r in rows),
                citation_validity=ratio(total("valid"),total("citations")),
                citation_relevance=ratio(total("relevant"),total("citations")),
                false_blame=rate("false_blame"),correct_abstention=rate("correct_abstention"),
                false_alarm_correct=ratio(sum(r["actual"]=="false_alarm" and r["exact_diagnosis"] for r in rows),
                                          sum(r["actual"]=="false_alarm" for r in rows)),
                median_latency_ms=median(times),mean_latency_ms=sum(times)/n,
                p95_latency_ms=sorted(times)[ceil(.95*n)-1],fallback_frequency=rate("fallback"),
                tool_calls=total("tool_calls"),signal_reads=total("signal_reads"),
                model_calls=total("model_calls"),provider_attempts=total("provider_attempts"),
                fallback_cases=total("fallback"),no_answer=total("no_answer"),
                approved=rate("verifier_approved"),tokens=accounted("total_tokens"),
                estimated_usd=accounted("estimated_usd"))


def compare(cases,gold,predictions):
    def keyed(records):
        result={}
        for r in records:
            if r["id"] in result:
                raise ValueError("Duplicate case")
            result[r["id"]]=r
        return result
    samples,labels,answers=map(keyed,(cases,gold,predictions))
    if not samples.keys()==labels.keys()==answers.keys():
        raise ValueError("Case sets differ")
    if len({(a["arm"],a["usage"]["mode"],a["usage"]["requested_model"],a["usage"]["tool_budget"]) for a in answers.values()})!=1:
        raise ValueError("Expected one arm, provider, model and read budget per evaluation")
    rows=[grade(samples[k],labels[k],answers[k]) for k in samples]
    return dict(arm=rows and next(iter(answers.values()))["arm"],summary=summarize(rows),results=rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_cases")
    parser.add_argument("gold")
    parser.add_argument("predictions")
    args=parser.parse_args()
    print(json.dumps(compare(records(args.public_cases),records(args.gold),
                             records(args.predictions)),indent=2,allow_nan=False))
