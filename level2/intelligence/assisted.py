"""Two-stage, evidence-limited proposal search. Only bundled synthetic cases can use live mode."""
from time import perf_counter, process_time

from . import gemini
from .evidence import digest, freeze
from .planner import _plan
from .ranking import rank, restrictions, revision


def synthetic(name):
    from .fixtures import joint, single, invalid, workload, sql
    if name in ("joint", "single", "unsafe"):
        report, policies = {"joint": joint, "single": single, "unsafe": invalid}[name]()
        return dict(report=report, available=dict(policies=policies))
    if name == "pool":
        report, trace = workload()
        return dict(report=report, available=dict(workload=trace))
    if name == "sql":
        report, observations = sql()
        return dict(report=report, observations=observations)
    raise ValueError("Unknown synthetic input")


def run_synthetic(name, session=None, *, budget=1, smoke=False):
    return _run(synthetic(name), session, budget, smoke)


def local(inputs, *, session=None, budget=1):
    """External reports are evaluated only offline. Custom test doubles are trusted local code."""
    if session is not None and session.mode != "mock":
        raise PermissionError("External reports cannot use a live session")
    return _run(inputs, session, budget, False)


def context(out, details, stage, reads):
    findings = out["verified_causes"] + out["contributors"]
    facts, anchors = [], {}
    for i, f in enumerate(findings):
        key = f"f{i}"
        mechanism = f["mechanism"]
        facts.append(dict(id=key, mechanism=mechanism))
        anchors[key] = f
    if not facts:
        facts.append(dict(id="f0", mechanism="unresolved"))
    data = dict(stage=stage, facts=facts, confidence=out["diagnosis_confidence"],
                experiments=details["experiments"], available=reads, capacity=details.get("capacity"))
    if stage == "revise":
        data["checks"] = [dict(strategy=c["strategy"], disposition=c["disposition"],
                               policy_gap="Policy for additional allowlist categories" in c["needed"],
                               **{k: c["validation"][k] for k in ("method", "predicted_rows", "integrity",
                                                                 "unintended", "duplicates", "regressions")},
                               checkout=details["queue"].get(c["id"], {}).get("intervention"))
                          for c in out["candidates"]]
    return data, anchors


SUPPORT = {
    "restore_filter": ("configuration", "filter_replay", "filter_exclusion"),
    "policy_filter": ("configuration", "filter_replay", "filter_exclusion"),
    "extend_filter": ("configuration", "filter_replay", "filter_exclusion"),
    "normalize": ("input_shift", "filter_replay", "input_drift"),
    "combined": ("configuration", "filter_replay", "joint_loss"),
    "pool_capacity": ("pool_exhaustion", "checkout_queue", "lease_deadline"),
    "pool_exhaustion": ("pool_exhaustion", "inspect_only", "lease_deadline"),
    "projection_mismatch": ("projection_mismatch", "inspect_only", "missing_field"),
}


def check(proposal, anchors, out, details):
    strategy, cite = proposal["strategy"], proposal["cite"]
    if strategy == "investigate":
        if (cite not in anchors and (anchors or cite != "f0")) or proposal["method"] != "inspect_only" or (
                proposal["reason"] != "insufficient_support"):
            return "invalid_investigation", None
        return None, None
    if cite not in anchors:
        return "unresolved_citation", None
    fact = anchors[cite]
    cause, method, reason = SUPPORT[strategy]
    if (cause, method, reason) != (fact["mechanism"], proposal["method"], proposal["reason"]):
        return "unsupported_mechanism_or_method", None
    if strategy == "pool_capacity":
        cap = details.get("capacity")
        if not cap or not cap["current"] < proposal["capacity"] <= cap["limit"]:
            return "missing_or_excess_capacity", None
        return None, proposal["capacity"]
    if strategy == "policy_filter":
        return None, None
    matched = [c for c in out["candidates"] if c["strategy"] == strategy and c["target"] == fact["component"]
               and set(fact["evidence_refs"]) <= set(c["evidence_refs"])]
    if len(matched) != 1 or matched[0]["disposition"] != "eligible":
        return "failed_applicability_or_validation", None
    return None, None


def _run(inputs, session, budget, smoke, *, validate=True):
    start, cpu = perf_counter(), process_time()
    if type(budget) is not int or not 0 <= budget <= 3:
        raise ValueError("Invalid supplemental read budget")
    source = freeze(inputs)
    report = source.pop("report")
    available = source.pop("available", {})
    if set(source) - {"observations", "policies", "workload", "withdraw", "incident_id", "investigation_id"}:
        raise ValueError("Unexpected evidence field")
    if not isinstance(available, dict) or set(available) - set(gemini.READS[1:]):
        raise ValueError("Unknown supplemental source")
    removed = set(source.get("withdraw", []))
    reads, capacities, exact_refs, attempts = [], set(), set(), []
    begin = len(session.calls) if session else 0
    stop = begin + (1 if smoke else 2)
    audit = dict(mode=session.mode if session else "offline", reads=reads, proposals=attempts,
                 discoveries=[], missing=[], fallback=False, blocked=[], model_reads=0)
    details = {}

    def rebuild():
        details.clear()
        return _plan(report, **source, details=details, capacities=capacities, exact_refs=exact_refs, validate=validate)

    out = rebuild()
    for stage in ("propose", "revise"):
        if out["abstention"] and out["abstention"].startswith("False alarm"):
            break
        seen = source.get("observations") or {}
        allowed = [k for k in gemini.READS[1:] if k in available and k not in removed
                   and k not in source and k not in seen and k not in reads] if len(reads) < budget else []
        response = None
        if session:
            prior_count = len(session.calls)
            envelope, anchors = context(out, details, stage, allowed)
            response = session._ask(envelope, stop)
            if response is None:
                audit["fallback"] = True
                audit["blocked"].append("budget_exhausted" if len(session.calls) >= min(stop, session.cap)
                                        and len(session.calls) == prior_count else "no_valid_response")
        chosen = response["read"] if response else "none"
        if chosen not in allowed and chosen != "none":
            audit["blocked"].append("unavailable_read")
            chosen = "none"
        if chosen != "none":
            audit["model_reads"] += 1
        elif allowed and not smoke:
            # Same frozen inventory and hard cap for offline and assisted planning.
            mechanisms = {f["mechanism"] for f in out["verified_causes"] + out["contributors"]}
            preferred = "workload" if "pool_exhaustion" in mechanisms else "policies"
            chosen = preferred if preferred in allowed else allowed[0]
        if chosen != "none":
            reads.append(chosen)
            if chosen in ("policies", "workload"):
                source[chosen] = available[chosen]
            else:
                if "observations" not in source:
                    data = {}
                    for e in report["evidence"]:
                        if e["source"] != "alert":
                            data.setdefault(e["source"], []).append(e["record"])
                    source["observations"] = data
                source["observations"][chosen] = available[chosen]
            out = rebuild()
        if response:
            audit["missing"].append(response["missing"])
            accepted = 0
            for p in response["proposals"]:
                reason, n = check(p, anchors, out, details)
                if not reason and p["strategy"] == "policy_filter":
                    fact = anchors[p["cite"]]
                    proof = tuple(fact["evidence_refs"])
                    existed = proof in exact_refs
                    exact_refs.add(proof)
                    out = rebuild()
                    if not any(c["strategy"] == "policy_filter" and set(proof) <= set(c["evidence_refs"])
                               and c["disposition"] == "eligible" for c in out["candidates"]):
                        reason = "unsupported_or_unsafe_policy_edit"
                    elif not existed:
                        audit["discoveries"].append("policy_filter")
                if n is not None:
                    strategy = f"pool_{n}"
                    existed = any(c["strategy"] == strategy for c in out["candidates"])
                    capacities.add(n)
                    out = rebuild()
                    verified = next((c for c in out["candidates"] if c["strategy"] == strategy), None)
                    if not verified or verified["disposition"] != "eligible":
                        reason = "failed_capacity_validation"
                    elif not existed:
                        audit["discoveries"].append(strategy)
                accepted += reason is None
                attempts.append(dict(stage=stage, **p, rejected=reason,
                                     evidence_refs=anchors.get(p["cite"], {}).get("evidence_refs", [])))
            if not accepted:
                audit["fallback"] = True
        if smoke or (not response and not allowed) or (not response and session):
            break
    calls = session.calls[begin:] if session else []
    usage = out["usage"]
    audit.update(calls=calls, tokens=gemini.totals(calls), tool_calls=len(reads))
    if session and not calls and not audit["blocked"]:
        audit["result"] = "skipped"
    elif session:
        audit["result"] = ("fallback" if not any(not p["rejected"] for p in attempts)
                           else "partial" if audit["fallback"] else "assisted")
        out["decisions"].append(f"{session.mode} planning, {audit['result']}. All interventions independently checked.")
        for p in attempts:
            if p["rejected"]:
                out["decisions"].append(f"Rejected {p['strategy']} during {p['stage']} ({p['rejected']}).")
            else:
                out["decisions"].append(f"{p['stage'].capitalize()} {p['strategy']} for {p['reason']} "
                                        f"using {p['method']}. Challenge {p['challenge']}.")
    if reads:
        out["decisions"].append("Read frozen supplemental evidence " + ", ".join(reads) + ".")
    usage.update(evidence_reads=len(reads), model_attempts=len(calls), tokens=audit["tokens"]["total"],
                 external_calls=len(calls) if session and session.mode == "live" else 0,
                 elapsed_ms=round((perf_counter() - start) * 1000, 4), cpu_ms=round((process_time() - cpu) * 1000, 4))
    if details["queue"]:
        out["decisions"].append("Checkout measurements " + digest(details["queue"]))
    out["revision"] = revision(out)
    return out, dict(**details, planning=audit)


def restrict(out, details, feedback):
    """Apply independent constraints without requerying a stochastic provider."""
    if out["revision"] != revision(out) or out["risk_feedback"] is not None:
        raise ValueError("Expected the unmodified initial handoff")
    if any(c["strategy"].startswith("pool_") and c["validation"]["method"] == "simulated"
           for c in out["candidates"]) or details["queue"]:
        if "Checkout measurements " + digest(details["queue"]) not in out["decisions"]:
            raise ValueError("Mismatched checkout measurements")
    result = freeze(out)
    rank(result, restrictions(result, feedback), details["queue"])
    result["risk_feedback"] = freeze(feedback)
    result["decisions"].append(result["abstention"] or "Revised selection " + result["selected_id"])
    result["revision"] = revision(result)
    return result
