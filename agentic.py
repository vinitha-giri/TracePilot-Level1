"""TracePilot's deterministic, adaptive multi-agent Level-1 investigation pipeline.

All agents consume immutable observations. This module has no network client,
filesystem writes, remediation capability, or target-system mutation path.
Confidence is an evidence-weighted heuristic, NOT a calibrated probability.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict, replace
from typing import Any
import re
import time
from collections import Counter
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

# Profile names select the measurement vocabulary. Only observed conditions
# distinguish hypotheses. Keys are paired with the rule titles in signature.py.
KEYS = {"payment": ("pool", "query", "fraud"),
        "freshness": ("producer", "consumer", "warehouse"),
        "deploy": ("config", "database", "payment")}
CONTEXT = {
    "pool_wait_p95": ("metric", "pool", 1000),
    "release_lead": ("change", None, 0),
    "watermark_age": ("heartbeat", "producer", 90),
    "source_writers": ("lineage", None, 0),
    "route_change_lead": ("change", "config", 0),
    "changed_route_probe_failures": ("health", "config", 0),
}
DETAILS = {
    "pool": ("Database connection pool exhaustion",
             "Connection acquisition is slow while SQL execution remains healthy."),
    "producer": ("Upstream CDC producer stalled",
                 "The watermark and heartbeat are delayed while incoming records are scarce."),
    "config": ("Configuration regression after deployment",
               "The route change precedes the failures. Probes and spans implicate the changed route. "
               "Confirm the connection with the service owner before acting."),
}


def _hypotheses(profile, context):
    items = []
    for key, (title, rules) in zip(KEYS[profile], signature.CAUSES[profile].items()):
        conditions = [*rules, signature.CONFIRM[profile][title]]
        why = "Requires " + ", ".join(f"{name} {op} {limit}" for name, op, limit in conditions) + "."
        items.append(Hypothesis(key, *(DETAILS[key] if key in context else (title, why))))
    return items


def _reading(profile, row, record_id, now):
    name, value = row["name"], row["value"]
    try:
        stamp = datetime.fromtimestamp(row["time"], timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        stamp = "invalid timestamp"
    observation = f"{name}={value}{row['unit']} from {row['source']}"
    excluded = signature.problem(row, now)
    if excluded:
        return Evidence(record_id, "excluded", observation, f"Not used: {excluded}.", (), (), 0.0,
                        name, row["source"], stamp)
    supports, contradicts = [], []
    family = signature.CONFIRMERS[profile].get(name, (None, "metrics"))[1]
    kind = {"request traces": "trace", "source database": "database",
            "message broker": "broker", "warehouse staging": "staging"}.get(family, "metric")
    explanation = f"Observation from {family}."
    for key, (title, rules) in zip(KEYS[profile], signature.CAUSES[profile].items()):
        for metric, op, limit in [*rules, signature.CONFIRM[profile][title]]:
            if name == metric:
                met = value > limit if op == ">" else value < limit
                (supports if met else contradicts).append(key)
    if name in CONTEXT:
        kind, key, limit = CONTEXT[name]
        explanation = "Additional context. Timing alone cannot establish causality."
        if key in KEYS[profile]:
            (supports if value > limit else contradicts).append(key)
    return Evidence(record_id, kind, observation, explanation, tuple(supports), tuple(contradicts),
                    1.0, name, row["source"], stamp)


def _index(profile, observations, extra, now):
    """Each underlying observation has one identity and optional display aliases.

    Discard supplied support, weight and contradiction labels. Even the live
    stream's aliases inherit their bearing from the corresponding measurement.
    """
    live = {e.signal: e.id for e in extra if re.fullmatch(r"LIVE-[0-9]+-[a-z0-9_]+", e.id)}
    counts = Counter()
    indexed = []
    for row in observations:
        name = row["name"]
        counts[name] += 1
        suffix = "" if counts[name] == 1 else f"-{counts[name]}"
        item = _reading(profile, row, f"OBS-{name}{suffix}", now)
        records = [item]
        ref = row.get("display_ref")
        if isinstance(ref, str) and re.fullmatch(r"E-[0-9]{3}", ref):
            records.append(replace(item, id=ref + suffix))
        if name in live:
            records.append(replace(item, id=live[name] + suffix))
        indexed.append((row, records))
    return indexed


def _example(profile):
    """Compatibility data for the original benchmark and tests, never used to diagnose."""
    rows = signature.synthetic(profile, "fault", 1000.0)
    records = [e for _, items in _index(profile, rows, [], 1000.0) for e in items if e.id.startswith("E-")]
    return {"hypotheses": _hypotheses(profile, DETAILS), "evidence": sorted(records, key=lambda e: e.id)}


RULES = {profile: _example(profile) for profile in KEYS}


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
            def utility(e: Evidence) -> tuple:
                discriminates = len(set(e.supports) | set(e.contradicts))
                priority = self.PRIORITY.index(e.kind) if e.kind in self.PRIORITY else len(self.PRIORITY)
                utility_score = len(set(e.supports + e.contradicts) & unresolved) * e.weight + discriminates * .05
                if preferred_order:
                    return (-preference.get(e.id, len(preference)), utility_score, -priority, e.id)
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
                "reason":("At least three independent signals across two evidence types and a sufficient score margin." if passed
                          else "Inconclusive: "+"; ".join(failed)+"."),
                "failed_requirements":failed,
                "checks":{"supporting_observations":corroboration,"score_margin":round(gap,3),
                          "minimum_score":self.MIN_SCORE,"minimum_independent_signals":self.MIN_INDEPENDENT_SIGNALS,"minimum_margin":self.MIN_MARGIN}}

class AgenticInvestigator:
    def __init__(self):
        self.observer=ObserverAgent(); self.investigator=InvestigatorAgent()
        self.hypothesis_agent=HypothesisAgent(); self.verifier=VerifierAgent()
    def run(self, scenario: str, state: dict[str, Any], extra_evidence: list[Evidence] | None = None,
            withdrawn: tuple[str, ...] = (), observations: list[dict] | None = None, case: str = "fault",
            *, planner_mode: str = "offline", as_of: float | None = None) -> dict[str, Any]:
        """A provided snapshot is authoritative, including a completely empty one."""
        if scenario not in KEYS:
            raise ValueError("Unknown scenario")
        if planner_mode != "offline" and (observations is not None or extra_evidence):
            raise ValueError("Model planning requires a fresh synthetic case")
        marks = []
        def mark():
            marks.append((time.perf_counter(), datetime.now(timezone.utc).isoformat()))
        mark()
        observation = self.observer.observe(scenario, state)
        now = time.time() if as_of is None else as_of
        obs = signature.synthetic(scenario, case, now) if observations is None else observations
        # No case labels, expected answers, or private injection IDs cross this boundary.
        indexed = _index(scenario, obs, extra_evidence or (), now)
        all_ids = [e.id for _, records in indexed for e in records]
        if len(all_ids) != len(set(all_ids)) or set(withdrawn) - set(all_ids):
            raise ValueError("Unknown or ambiguous evidence id")
        active, candidates, removed = [], [], set()
        for row, records in indexed:
            ids = {e.id for e in records}
            if ids.intersection(withdrawn):
                removed.update(ids)
                continue
            candidates.extend(records)
            active.append(row)
        withdrawn = sorted(removed)
        keys = KEYS[scenario]
        context = {CONTEXT[row["name"]][1] for row in obs if row["name"] in CONTEXT} & set(keys)
        hypotheses = _hypotheses(scenario, context)
        mark()
        plan = EvidencePlanner(planner_mode).plan(candidates, hypotheses)
        selected, trace = self.investigator.investigate(
            candidates, hypotheses, plan["ordered_ids"] if plan["mode"] == "llm_assisted" else None)
        plan["ordered_ids"] = [e.id for e in selected]
        if trace:
            trace[0]["reason"] += " Planner mode: " + plan["mode"] + ". " + plan["rationale"]
        mark()
        ranked = self.hypothesis_agent.generate(hypotheses, selected)
        mark()
        assessment = signature.assess(scenario, active, now)
        signal, op, threshold = signature.SYMPTOM[scenario]
        symptom = assessment["symptom"]["state"]
        values = [o["value"] for o in active if o["name"] == signal and not signature.problem(o, now)]
        observed = values[0] if len(set(values)) == 1 else "see observations" if values else "unavailable"
        severity = ("critical" if min(values) >= 3 * threshold else "warning") if symptom == "met" else (
            "none" if symptom == "failed" else "unknown")
        observation.update(signal=signal, observed=observed, threshold=f"{op} {threshold}", severity=severity,
                           status={"met": "ANOMALY_DETECTED", "failed": "NO_ANOMALY"}.get(symptom, "UNDETERMINED"),
                           source=", ".join(assessment["data"]))
        mark()
        checked = self.verifier.verify(ranked, selected)
        statuses = {k: h["status"] for k, h in zip(keys, assessment["hypotheses"])}
        titles = {h.key: h.title for h in hypotheses}
        found = [k for k, h in zip(keys, assessment["hypotheses"]) if h["cause"] in assessment["causes"]]
        outcome, reason = assessment["outcome"], assessment["reason"]
        # A more specific explanation requires corroborating evidence for every
        # extra claim. Missing context can only downgrade a matching signature.
        detailed = bool(context.intersection(found))
        if detailed and outcome == "VERIFIED":
            required = {name for name, (_, key, _) in CONTEXT.items() if key in context and key in found}
            missing = sorted(required - {e.signal for e in selected if set(e.supports).intersection(found)})
            if checked["status"] != "VERIFIED" or checked["winning_hypothesis"] not in found or missing:
                outcome = "INCONCLUSIVE"
                reason = "The metric signature matches, but the additional claim lacks corroboration. "
                if missing:
                    assessment["missing_evidence"].extend(missing)
                    assessment["next_step"] = "Check the additional measurements: " + ", ".join(missing)
                    reason += assessment["next_step"]
                else:
                    reason += checked["reason"]
                statuses = {k: ("PROBABLE" if v == "VERIFIED" else v) for k, v in statuses.items()}
        mark()
        passed = outcome == "VERIFIED"
        for h in ranked:
            h["status"] = statuses[h["key"]]
        ranked.sort(key=lambda h: h["status"] != "VERIFIED")
        causes = [titles[k] for k in found] if outcome in ("VERIFIED", "PROBABLE") else []
        confidence = (checked["confidence"] if passed else min(checked["confidence"], 59)) if detailed else None
        verdict = dict(checked if detailed else {}, status="VERIFIED" if passed else "ABSTAIN", reason=reason,
                       confidence=confidence, winning_hypothesis=found[0] if passed else None,
                       policy="signature_and_corroboration" if detailed else "metric_signature")
        explanation = next(h.explanation for h in hypotheses if h.key == found[0]) if passed and detailed else reason
        assessment.update(outcome=outcome, causes=causes, reason=reason)
        for key, h in zip(keys, assessment["hypotheses"]):
            if h["status"] != statuses[key]:
                h["explanation"] = "Downgraded: " + reason
            h.update(status=statuses[key], cause=titles[key])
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
        inputs=[f"{len(obs)} observations",f"{len(active)} retained observations, {len(selected)} records including aliases",
                f"{len(selected)} evidence records",f"{len(obs)} observations, {len(keys)} hypotheses","assessment and ranked hypotheses"]
        dropped=[[],assessment["data_issues"]+[f"withdrawn {i}" for i in withdrawn],[],refuted,refuted]
        for i,item in enumerate(stages):
            item.update(started_at=marks[i][1],duration_ms=round((marks[i+1][0]-marks[i][0])*1000,3),received=inputs[i],rejected=dropped[i])
        readings = [dict({k: row[k] for k in ("name", "value", "unit", "time", "source")},
                         id=records[0].id, withdrawn=records[0].id in removed, excluded=signature.problem(row, now),
                         age_seconds=None if signature.problem(row, now) == "invalid timestamp" else max(0, round(now - row["time"])))
                    for row, records in indexed]
        return {"observations":readings,"incident":state.get("incident"),"observation":observation,"status":verdict["status"],"outcome":outcome,
                "causes":assessment["causes"],"diagnosis":{"cause":" + ".join(causes),"where":state.get("service"),"why":explanation,
                            "supporting_evidence":[e.id for e in selected if any(k in e.supports for k in found)],
                            "confidence":confidence,"confidence_type":checked["confidence_type"]} if passed else None,
                "confidence":confidence,"confidence_type":checked["confidence_type"],"planner":plan,"verification":verdict,"hypotheses":ranked,
                "evidence":[asdict(e) for e in selected],"assessment":assessment,"agents":stages,"agent_trace":trace,
                "next_step":assessment["next_step"],"withdrawn_evidence":sorted(withdrawn),
                "leading_hypothesis":{"title":ranked[0]["title"],"evidence_score":ranked[0]["evidence_score"]} if ranked and ranked[0]["supporting_evidence"] and outcome in ("PROBABLE","VERIFIED") else None,
                "causality_note":"Deployment and configuration records show timing and correlation. A verdict means the listed conditions hold; it does not establish that a change caused the incident.",
                "time_basis":"Observation, change-event and agent times are this run's clock (UTC)."
                             + (" Demo change intervals use the lab's illustrative clock." if context else ""),
                "uncertainty":"Rule outcome on the listed causes. Any score is a heuristic, not a probability.",
                "safety":{"mode":"READ_ONLY","target_writes":0,"write_capable_tools":0,"external_connections":plan["model_calls"],
                          "note":"No target-system mutation path."}}


def investigate(scenario: str, state: dict[str, Any], extra_evidence: list[Evidence] | None = None,
                withdrawn: tuple[str, ...] = (), observations: list[dict] | None = None, case: str = "fault",
                *, planner_mode: str = "offline", as_of: float | None = None) -> dict[str, Any]:
    """Convenience entry point used by the HTTP adapter and tests."""
    return AgenticInvestigator().run(scenario,state,extra_evidence,withdrawn,observations,case,planner_mode=planner_mode,as_of=as_of)
