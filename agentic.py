"""TracePilot's deterministic, adaptive multi-agent Level-1 investigation pipeline.

All agents consume immutable observations. This module has no network client,
filesystem writes, remediation capability, or target-system mutation path.
Confidence is an evidence-weighted heuristic, NOT a calibrated probability.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict, replace
from typing import Any
import time
from reasoning_planner import EvidencePlanner
from datetime import datetime, timezone
import signature

@dataclass(frozen=True)
class Evidence:
    id: str
    kind: str
    observation: str
    interpretation: str
    supports: tuple[str, ...] = ()
    contradicts: tuple[str, ...] = ()
    weight: float = 1.0
    signal: str = ""
    source: str = ""
    observed_at: str = ""

# Scripted records that restate a measured signal. Each signal is counted once.
RECORD_SIGNALS = {"E-101":"pool_utilization","E-103":"db_query_p95","E-105":"pool_acquire_trace_share",
                  "E-202":"producer_heartbeat_age","E-203":"loader_failures","E-205":"consumer_cpu",
                  "E-301":"tax_dependency_errors","E-303":"tax_error_trace_share"}

def _once(items):
    """Heaviest item per underlying signal."""
    best={}
    for e in items:
        key=e.signal or e.id
        if key not in best or e.weight>best[key].weight: best[key]=e
    return list(best.values())

@dataclass(frozen=True)
class Hypothesis:
    key: str
    title: str
    explanation: str

# Evidence-to-hypothesis mappings are explicit, reviewable rules. No diagnosis
# is inferred from a scenario label alone; the verifier scores individual items.
RULES: dict[str, dict[str, Any]] = {
 "payment": {
  "hypotheses": [
   Hypothesis("pool", "Database connection pool exhaustion", "Requests wait for a free database connection while SQL execution remains healthy."),
   Hypothesis("query", "Slow database queries", "Long-running SQL consumes database capacity and delays payment requests."),
   Hypothesis("fraud", "Fraud provider degradation", "A downstream risk dependency delays payment authorization."),
  ],
  "evidence": [
   Evidence("E-101","metric","Pool active connections reached 100/100 for six consecutive samples.","The connection pool is saturated.",("pool",),(),1.4),
   Evidence("E-102","metric","Pool wait p95 rose to 2.41 s from an 18 ms baseline.","Connection acquisition is delayed.",("pool",),(),1.5),
   Evidence("E-103","metric","Database query p95 stayed near baseline: 41 ms versus 38 ms.","Slow SQL is unlikely.",(),("query",),1.2),
   Evidence("E-104","change","payment-api v2.8.4 preceded the first pool-wait increase by 16 seconds.","A deployment is a plausible trigger, not proof of the exact code defect.",("pool",),(),0.7),
   Evidence("E-105","trace","71% of payment latency is inside database connection acquisition.","Distributed traces independently localize the delay.",("pool",),("query","fraud"),1.5),
  ]},
 "freshness": {
  "hypotheses": [
   Hypothesis("producer", "Upstream CDC producer stalled", "The source watermark and producer heartbeat stopped advancing, leaving downstream consumers idle."),
   Hypothesis("consumer", "Stream consumer overload", "A backed-up consumer cannot process incoming CDC events."),
   Hypothesis("warehouse", "Warehouse loader failure", "The downstream load process failed to refresh the inventory snapshot."),
  ],
  "evidence": [
   Evidence("E-201","metric","Source watermark has not advanced since 09:42 UTC.","The staleness originates upstream.",("producer",),(),1.5),
   Evidence("E-202","heartbeat","No producer heartbeat for 47 minutes; expected every 30 seconds.","Strong evidence of producer stoppage.",("producer",),(),1.6),
   Evidence("E-203","job","Warehouse loader succeeded at 10:28 UTC with zero input rows.","The loader ran; it had no new source records.",("producer",),("warehouse",),1.3),
   Evidence("E-204","lineage","inventory-cdc is the only upstream writer for the affected topic.","Localizes the fault to the producer path.",("producer",),(),1.2),
   Evidence("E-205","metric","Consumer CPU is 8% and backlog is not growing.","Consumer overload is unlikely.",(),("consumer",),1.1),
  ]},
 "deploy": {
  "hypotheses": [
   Hypothesis("config", "Configuration regression after deployment", "Proposed explanation: a changed tax endpoint is unreachable, so checkout requests fail."),
   Hypothesis("database", "Orders database outage", "Database degradation causes checkout failures."),
   Hypothesis("payment", "Payment provider outage", "Payment authorization dependency causes checkout failures."),
  ],
  "evidence": [
   Evidence("E-301","metric","Tax dependency failures rose to 1,842/min after rollout.","The tax dependency is directly associated with the errors.",("config",),(),1.5),
   Evidence("E-302","change","Config revision 7 changed tax_endpoint to tax-v2.internal before errors rose.","The endpoint change is temporally upstream of the failure.",("config",),(),1.3),
   Evidence("E-303","trace","Failed request spans terminate at tax-v2.internal with connection refused.","Request traces corroborate the unreachable endpoint.",("config",),(),1.6),
   Evidence("E-304","metric","Orders DB and payment dependency latency remain at baseline.","Shared database and payment outages are unlikely.",(),("database","payment"),1.2),
   Evidence("E-305","health","tax-v2.internal is unreachable from the checkout namespace.","Confirms endpoint reachability failure.",("config",),(),1.4),
  ]},
}

class ObserverAgent:
    """Detects abnormality from observed value and threshold supplied by source."""
    def observe(self, scenario: str, state: dict[str, Any]) -> dict[str, Any]:
        required = ("signal", "value", "threshold", "severity", "service")
        missing = [k for k in required if k not in state]
        if missing: raise ValueError("Observation missing fields: " + ", ".join(missing))
        return {"agent":"Observer", "status":"ANOMALY_DETECTED", "scenario":scenario,
                "signal":state["signal"], "observed":state["value"],
                "threshold":state["threshold"], "severity":state["severity"],
                "affected_service":state["service"],
                "source":state.get("source", "unknown"),
                "read_only":True}

class InvestigatorAgent:
    """Chooses evidence categories based on unresolved hypothesis distinctions."""
    PRIORITY = ("metric", "heartbeat", "job", "lineage", "change", "trace", "health")
    def investigate(self, evidence: list[Evidence], hypotheses: list[Hypothesis], preferred_order: list[str] | None = None) -> tuple[list[Evidence], list[dict[str, Any]]]:
        remaining = list(evidence); selected: list[Evidence] = []; trace=[]
        preference = {key:i for i,key in enumerate(preferred_order or [])}
        unresolved = {h.key for h in hypotheses}
        while remaining:
            # Select the evidence with greatest discrimination per collection cost.
            def utility(e: Evidence) -> tuple[float, int, str]:
                discriminates = len(set(e.supports) | set(e.contradicts))
                priority = self.PRIORITY.index(e.kind) if e.kind in self.PRIORITY else len(self.PRIORITY)
                utility_score = len(set(e.supports + e.contradicts) & unresolved) * e.weight + discriminates * .05
                if preferred_order:
                    return (preference.get(e.id, len(preference) + priority), -utility_score, -priority, e.id)
                return (utility_score, -priority, e.id)
            item=max(remaining,key=utility); remaining.remove(item); selected.append(item)
            # Nothing is eliminated while reading: every hypothesis stays under consideration until ranking.
            waiting=[h.key for h in hypotheses if h.key in unresolved]
            bears=[h.key for h in hypotheses if h.key in set(item.supports)|set(item.contradicts)]
            trace.append({"step":len(trace)+1,"agent":"Investigator","action":"READ_EVIDENCE",
                          "source_type":item.kind,"evidence_id":item.id,
                          "considered":[h.key for h in hypotheses],"without_prior_evidence":waiting,"bears_on":bears,
                          "reason":f"Read {item.kind} evidence bearing on {', '.join(bears) or 'no hypothesis'}. "
                                   f"All {len(hypotheses)} hypotheses remain under consideration; "
                                   + (f"no earlier record bore on {', '.join(waiting)}." if waiting else "each already had earlier evidence.")})
            unresolved -= set(item.supports) | set(item.contradicts)
        return selected, trace

class HypothesisAgent:
    def generate(self, hypotheses: list[Hypothesis], evidence: list[Evidence]) -> list[dict[str, Any]]:
        results=[]
        for h in hypotheses:
            independent=_once(e for e in evidence if h.key in e.supports)
            support=sum(e.weight for e in independent)
            contradiction=sum(e.weight for e in _once(e for e in evidence if h.key in e.contradicts))
            total=support+contradiction
            score=(support/(total+1.0)) if total else 0.0
            results.append({"key":h.key,"title":h.title,"explanation":h.explanation,
                            "support_weight":round(support,2),"contradiction_weight":round(contradiction,2),
                            "evidence_score":round(score,3),"independent_signals":len(independent),
                            "supporting_evidence":[e.id for e in evidence if h.key in e.supports],
                            "contradicting_evidence":[e.id for e in evidence if h.key in e.contradicts]})
        return sorted(results,key=lambda x:(x["evidence_score"],x["support_weight"]),reverse=True)

class VerifierAgent:
    """Conservative evidence gate; prioritises avoiding unsupported blame."""
    MIN_SCORE = 0.65
    MIN_INDEPENDENT_SIGNALS = 3
    MIN_MARGIN = 0.15
    def verify(self, ranked: list[dict[str, Any]], evidence: list[Evidence]) -> dict[str, Any]:
        if not ranked: return {"status":"ABSTAIN","reason":"No hypotheses were generated.","confidence":0}
        first=ranked[0]; second=ranked[1] if len(ranked)>1 else None
        corroboration=first.get("independent_signals",len(first["supporting_evidence"]))
        gap=first["evidence_score"]-(second["evidence_score"] if second else 0)
        # Transparent heuristic: score + independent evidence count + margin.
        raw=first["evidence_score"]*.65 + min(corroboration/3,1)*.25 + max(0,min(gap,1))*.10
        confidence=round(max(0,min(0.99,raw))*100)
        kinds={e.kind for e in evidence if e.id in first["supporting_evidence"]}
        conflicted=first["contradiction_weight"]>0.25*first["support_weight"]
        passed=first["evidence_score"]>=self.MIN_SCORE and corroboration>=self.MIN_INDEPENDENT_SIGNALS and gap>=self.MIN_MARGIN and len(kinds)>=2 and not conflicted
        failed=[label for label,bad in ((f"evidence score below {self.MIN_SCORE:.2f}",first["evidence_score"]<self.MIN_SCORE),
                (f"fewer than {self.MIN_INDEPENDENT_SIGNALS} independent supporting signals",corroboration<self.MIN_INDEPENDENT_SIGNALS),(f"margin over the next hypothesis below {self.MIN_MARGIN:.2f}",gap<self.MIN_MARGIN),
                ("support comes from fewer than two evidence types",len(kinds)<2),("material contradicting evidence",conflicted)) if bad]
        return {"status":"VERIFIED" if passed else "ABSTAIN",
                "confidence":confidence if passed else min(confidence,59),
                "confidence_type":"evidence-weighted heuristic; not statistically calibrated",
                "winning_hypothesis":first["key"] if passed else None,
                "reason":("At least two supporting observations and a meaningful evidence-score margin." if passed
                          else "Inconclusive: "+"; ".join(failed)+"."),
                "failed_requirements":failed,
                "checks":{"supporting_observations":corroboration,"score_margin":round(gap,3),
                          "minimum_score":self.MIN_SCORE,"minimum_independent_signals":self.MIN_INDEPENDENT_SIGNALS,"minimum_margin":self.MIN_MARGIN}}

class AgenticInvestigator:
    def __init__(self):
        self.observer=ObserverAgent(); self.investigator=InvestigatorAgent()
        self.hypothesis_agent=HypothesisAgent(); self.verifier=VerifierAgent()
    def run(self, scenario: str, state: dict[str, Any], extra_evidence: list[Evidence] | None = None,
            withdrawn: tuple[str, ...] = (), observations: list[dict] | None = None, case: str = "fault") -> dict[str, Any]:
        """The single authoritative investigation. The metric signature decides the outcome;
        hand-written scenario evidence applies only to the canonical fault and can only downgrade it."""
        if scenario not in RULES: raise ValueError("Unknown scenario")
        rule=RULES[scenario]
        marks=[]
        def mark(): marks.append((time.perf_counter(),datetime.now(timezone.utc).isoformat()))
        mark()
        observation=self.observer.observe(scenario,state)
        now=time.time()
        obs=signature.synthetic(scenario,case,now) if observations is None else observations
        canonical=case=="fault" and all(o["source"].startswith("synthetic") for o in obs)
        if not canonical:
            observation.update(status="SCENARIO_SELECTED",observed="see observations",source=", ".join(sorted({o["source"].split(":")[0] for o in obs})) or "none")
        mark()
        live=list(extra_evidence or [])
        ledger=[replace(e,signal=RECORD_SIGNALS.get(e.id,""),source="scripted scenario record (synthetic)") for e in rule["evidence"]] if canonical else []
        keys=[h.key for h in rule["hypotheses"]]
        def obs_id(o): return f"OBS-{o['name']}"+(f"-{n}" if (n:=sum(x["name"]==o["name"] for x in obs[:next(i for i,x in enumerate(obs) if x is o)])+1)>1 else "")
        def stamp(o):
            try: return datetime.fromtimestamp(o["time"],timezone.utc).isoformat(timespec="seconds")
            except (ValueError,OverflowError,OSError): return "invalid timestamp"
        def obs_evidence(o):
            supports=[]; contradicts=[]
            excluded=signature.problem(o,now)
            if excluded:
                return Evidence(obs_id(o),"excluded",f"{o['name']}={o['value']}{o['unit']} from {o['source']}",f"Not used: {excluded}.",(),(),0.0,o["name"],o["source"],stamp(o))
            for key,(title,rules) in zip(keys,signature.CAUSES[scenario].items()):
                conditions=rules+[signature.CONFIRM[scenario][title]]
                for name,op,limit in conditions:
                    if name==o["name"]: (supports if (o["value"]>limit if op==">" else o["value"]<limit) else contradicts).append(key)
            family=signature.CONFIRMERS[scenario].get(o["name"],(None,"metrics"))[1]
            kind={"request traces":"trace","source database":"database","message broker":"broker","warehouse staging":"staging"}.get(family,"metric")
            return Evidence(obs_id(o),kind,f"{o['name']}={o['value']}{o['unit']} from {o['source']}",f"Observation from {family}.",tuple(supports),tuple(contradicts),1.0,o["name"],o["source"],stamp(o))
        streamed={e.id.split("-",2)[-1] for e in live}
        measured=[obs_evidence(o) for o in obs if o["name"] not in streamed]
        if set(withdrawn)-{e.id for e in ledger+live+measured}: raise ValueError("Unknown evidence id")
        # A scripted record and its reading are one piece of evidence: withdrawing either removes both.
        signals={e.signal for e in ledger if e.id in withdrawn and e.signal}|{i[4:] for i in withdrawn if i.startswith("OBS-")}
        withdrawn=tuple(set(withdrawn)|{e.id for e in ledger if e.signal in signals}|{e.id for e in measured if e.signal in signals})
        ledger=[e for e in ledger if e.id not in withdrawn]
        candidates = ledger + [e for e in live + measured if e.id not in withdrawn]
        planner = EvidencePlanner()
        plan = planner.plan(candidates, rule["hypotheses"])
        selected,trace=self.investigator.investigate(candidates,rule["hypotheses"],
            plan["ordered_ids"] if plan["mode"] == "llm_assisted" else None)
        if trace:
            trace[0]["reason"] += " Planner mode: " + plan["mode"] + ". " + plan["rationale"]
        mark()
        ranked=self.hypothesis_agent.generate(rule["hypotheses"],selected)
        mark()
        assessment=signature.assess(scenario,[o for o in obs if obs_id(o) not in withdrawn],now)
        mark()
        checked=self.verifier.verify(ranked,selected)
        statuses={key:h["status"] for key,h in zip(keys,assessment["hypotheses"])}
        titles={key:h["cause"] for key,h in zip(keys,assessment["hypotheses"])}
        found=[k for k in keys if titles[k] in assessment["causes"]]
        outcome,reason=assessment["outcome"],assessment["reason"]
        if canonical and outcome=="VERIFIED":
            no_change="config" in found and not any(e.id=="E-302" for e in ledger)
            if checked["status"]!="VERIFIED" or checked["winning_hypothesis"] not in found or no_change:
                outcome="INCONCLUSIVE"
                reason="The metric signature matches, but the remaining scenario evidence is insufficient. "+checked["reason"]
                statuses={k:("PROBABLE" if v=="VERIFIED" else v) for k,v in statuses.items()}
        mark()
        passed=outcome=="VERIFIED"
        for h in ranked: h["status"]=statuses[h["key"]]
        ranked.sort(key=lambda h:h["status"]!="VERIFIED")
        causes=[h.title if canonical else titles[h.key] for h in rule["hypotheses"] if h.key in found]
        confidence=(checked["confidence"] if passed else min(checked["confidence"],59)) if canonical else None
        verdict=dict(checked,status="VERIFIED" if passed else "ABSTAIN",reason=reason,confidence=confidence,
                     winning_hypothesis=found[0] if passed else None)
        explanation=next(h.explanation for h in rule["hypotheses"] if h.key==found[0]) if passed and canonical and len(found)==1 else reason
        assessment.update(outcome=outcome,causes=causes if outcome in ("VERIFIED","PROBABLE") else [],reason=reason)
        for i,h in enumerate(assessment["hypotheses"]):
            if h["status"]!=statuses[keys[i]]: h["explanation"]="Downgraded: "+reason
            h["status"]=statuses[keys[i]]
        trace.append({"step":len(trace)+1,"agent":"Hypothesis","action":"RANK_HYPOTHESES",
                      "reason":f"Compared {len(ranked)} explanations against {len(selected)} evidence records."})
        trace.append({"step":len(trace)+1,"agent":"Verifier","action":outcome,"reason":reason})
        ids=[e.id for e in selected]
        against=sorted({i for h in ranked for i in h["contradicting_evidence"]})
        def stage(agent,observations,refs,summary,decision=None):
            return {"agent":agent,"status":"COMPLETED","observations":observations,"evidence_refs":refs,
                    "contradicting_refs":against if agent in ("Correlation","Verification") else [],
                    "reasoning_summary":summary,"decision":decision,"next_step":assessment["next_step"]}
        stages=[stage("Signal Detection",f"Symptom {assessment['symptom']['condition']}: {assessment['symptom']['state']}",[],"Symptom condition evaluated on observations."),
                stage("Evidence Collection",f"{len(ids)} records read, {len(withdrawn)} withdrawn",ids,"All available records are read."),
                stage("Correlation",", ".join(f"{titles[k]}: {statuses[k]}" for k in keys),ids,"Each hypothesis checked for support and contradiction."),
                stage("Root Cause Analysis"," + ".join(causes) or "No supported candidate",ids,"Candidates are causes whose conditions are observed."),
                stage("Verification",outcome,ids,reason,outcome)]
        refuted=[f"{h['cause']} (condition failed)" for h in assessment["hypotheses"] if h["status"]=="REFUTED"]
        inputs=[f"{len(obs)} observations",f"{len(obs)} observations, {len(live)} stream and {len(ledger)} scenario records",
                f"{len(selected)} evidence records",f"{len(obs)} observations, {len(keys)} hypotheses","assessment and ranked hypotheses"]
        dropped=[[],assessment["data_issues"]+[f"withdrawn {i}" for i in withdrawn],[],refuted,refuted]
        for i,item in enumerate(stages):
            item.update(started_at=marks[i][1],duration_ms=round((marks[i+1][0]-marks[i][0])*1000,3),received=inputs[i],rejected=dropped[i])
        return {"incident":state.get("incident"),"observation":observation,"status":verdict["status"],"outcome":outcome,
                "causes":assessment["causes"],"diagnosis":{"cause":" + ".join(causes),"where":state.get("service"),"why":explanation,
                            "supporting_evidence":[e.id for e in selected if any(k in e.supports for k in found)],
                            "confidence":confidence,"confidence_type":checked["confidence_type"]} if passed else None,
                "confidence":confidence,"confidence_type":checked["confidence_type"],"planner":plan,"verification":verdict,"hypotheses":ranked,
                "evidence":[asdict(e) for e in selected],"assessment":assessment,"agents":stages,"agent_trace":trace,
                "next_step":assessment["next_step"],"withdrawn_evidence":sorted(withdrawn),
                "leading_hypothesis":{"title":ranked[0]["title"],"evidence_score":ranked[0]["evidence_score"]} if ranked and ranked[0]["supporting_evidence"] else None,
                "causality_note":"Deployment and configuration records show timing and correlation. A verdict means the listed conditions hold; it does not establish that a change caused the incident.",
                "time_basis":"Observation, change-event and agent times are this run's clock (UTC)."
                             + (" Times and intervals written inside scripted records belong to the scenario's illustrative clock and do not match it." if ledger else ""),
                "uncertainty":"Rule outcome on the listed causes. Any score is a heuristic, not a probability.",
                "safety":{"mode":"READ_ONLY","target_writes":0,"write_capable_tools":0,"external_connections":0,
                          "note":"No target-system mutation path."}}


def investigate(scenario: str, state: dict[str, Any], extra_evidence: list[Evidence] | None = None,
                withdrawn: tuple[str, ...] = (), observations: list[dict] | None = None, case: str = "fault") -> dict[str, Any]:
    """Convenience entry point used by the HTTP adapter and tests."""
    return AgenticInvestigator().run(scenario,state,extra_evidence,withdrawn,observations,case)
