"""Bounded, advisory-only planner for frozen Level 1 reports."""
from time import perf_counter, process_time
from types import SimpleNamespace

from tracepilot import providers
from .evidence import diagnose, digest, freeze, opaque
from .ranking import rank, restrictions, revision
from .replay import edits, policy_for, proposals
from .strategies import propose


def model_hint(transport, options, usage):
    # Stub-only provider path. No raw evidence, endpoint, live client or arbitrary instructions.
    if not transport or not options:
        return None
    client = SimpleNamespace(mode="stub", model="gemini-mock", transport=transport, calls=[], limit=1)

    def validate(reply, call):
        if isinstance(reply, dict) and set(reply) == {"consider"} and reply["consider"] in options:
            return reply["consider"]

    try:
        hint = providers.invoke(client, {"strategies": options},
                                'Propose one strategy to check first as {"consider":"strategy"}.',
                                validate, None)
    except Exception:
        hint = None
    usage.update(model_attempts=len(client.calls), tokens=client.calls[0]["total_tokens"] if client.calls else None)
    return hint


def plan(report, *, incident_id=None, investigation_id=None, observations=None, policies=(),
         withdraw=(), previous=None, reader=None, read_budget=0, mock_transport=None, risk_feedback=None):
    """Plan an advisory handoff with intervention checks always enabled."""
    return _plan(report, incident_id=incident_id, investigation_id=investigation_id,
                 observations=observations, policies=policies, withdraw=withdraw, previous=previous,
                 reader=reader, read_budget=read_budget, mock_transport=mock_transport, risk_feedback=risk_feedback)


def _plan(report, *, incident_id=None, investigation_id=None, observations=None, policies=(),
          withdraw=(), previous=None, reader=None, read_budget=0, validate=True, mock_transport=None,
          risk_feedback=None):
    """Supply the original report and cumulative withdrawals on every revision."""
    start, cpu = perf_counter(), process_time()
    if type(read_budget) is not int or not 0 <= read_budget <= 6 or type(validate) is not bool:
        raise ValueError("Invalid planning budget or validation mode")
    report = freeze(report)
    if "report" in report:
        if observations is None:
            observations = report.get("observations")
        report = report["report"]
    observations, policies = freeze([observations, policies])
    if (not isinstance(withdraw, (tuple, list, set, frozenset)) or len(withdraw) > 4096
            or not all(isinstance(ref, str) and ref for ref in withdraw)):
        raise ValueError("Expected a bounded collection of withdrawal references")
    removed = set(withdraw)
    if previous and not set(previous["withdrawn_refs"]) <= {opaque(i) for i in removed}:
        raise ValueError("Revisions require cumulative evidence withdrawals")
    if "alert" in removed:
        raise ValueError("Investigation requires its original signal")
    policies = [p for p in policies if p["id"] not in removed and "policies" not in removed]
    if len({p["id"] for p in policies}) != len(policies):
        raise ValueError("Duplicate policy citation")
    usage = dict(evidence_reads=0, model_attempts=0, tokens=0, elapsed_ms=0, cpu_ms=None, peak_bytes=None,
                 external_calls=0)
    out, events, snapshot = diagnose(report, observations, removed, reader, read_budget, usage)
    inc = opaque(incident_id or report.get("incident_id") or report.get("incident")
                 or "inc-" + digest(report.get("alert", report))[:12])
    inv = opaque(investigation_id or "inv-" + digest([inc, report.get("alert")])[:12])
    if len(out["evidence_refs"]) != len(set(out["evidence_refs"])):
        raise ValueError("Ambiguous references")
    out.update(schema_version="1.0", executed=False, incident_id=inc, investigation_id=inv,
               recommendation_id="rec-" + digest([inc, inv])[:16], risk_feedback=None,
               snapshot_id=digest([snapshot, policies, sorted(removed)]), usage=usage,
               withdrawn_refs=sorted(opaque(i) for i in removed), invalidated_ids=[])
    if len(events) > 32:
        out["abstention"] = "More than 32 episodes. Narrow the investigation window."
        events = []
    if set(out["evidence_refs"]) & {p["id"] for p in policies}:
        raise ValueError("Ambiguous policy reference")
    groups, options = [], set()
    for event in events:
        for mechanism in event["causes"]:
            bucket = "verified_causes" if out["diagnosis_confidence"] == "medium" else "contributors"
            out[bucket].append(dict(component=event["component"], mechanism=mechanism,
                                    evidence_refs=event["evidence_ids"]))
        if "replay" in event:
            try:
                policy = policy_for(event, policies)
            except (TypeError, KeyError, ValueError, AttributeError):
                out["contradictions"].append("Invalid or conflicting batch policy evidence.")
                policy = {}
            if policy:
                out["evidence_refs"].append(policy["id"])
            matrix = event["replay"]["matrix"]
            out["decisions"].append(f"Verified previous/current input by previous/current filter {matrix}.")
            options.update(edit[0] for edit in edits(event, policy))
            groups.append((event, policy))
        else:
            groups.append((event, None))
            options.update(c["strategy"] for c in propose(event) if c["disposition"] == "eligible")
    hint = None
    if mock_transport and groups:
        hint = model_hint(mock_transport, sorted(options), usage)
        if hint:
            out["decisions"].append(f"Checked stub proposal {hint} first. Independent gates retained.")
        else:
            out["decisions"].append("No usable model proposal. Retained deterministic checks.")
    for event, policy in groups:
        items = (proposals(event, policy, validate, hint) if policy is not None else
                 sorted(propose(event), key=lambda c: c["strategy"] != hint))
        for c in items:
            if any(e["role"] == "sustaining" and e["at"] > event["at"]
                   for e in events if "role" in e):
                c.update(disposition="diagnostic", confidence="none",
                         rationale="Earlier period only. Does not address the sustaining failure.")
            out["candidates"].append(c)
    if len(events) > 1:
        out["uncertainty"].append("Each candidate covers one episode. Other mechanisms may remain.")
    if not out["candidates"] and not out["abstention"]:
        out["missing"].append("No supported intervention for the verified mechanism.")
    if any(c["validation"]["integrity"] == "unknown" for c in out["candidates"]):
        out["uncertainty"].append("Integrity or intervention effect remains unverified for some alternatives.")
    if not validate:
        out["uncertainty"].append("Development ablation only. Intervention integrity checks disabled. Exclude from review.")
    if previous is not None:
        if previous["recommendation_id"] != out["recommendation_id"] or revision(previous) != previous["revision"]:
            raise ValueError("Previous recommendation does not match this investigation")
        current = {c["id"] for c in out["candidates"] if c["disposition"] == "eligible"}
        out["invalidated_ids"] = sorted(c["id"] for c in previous["candidates"]
                                        if c["disposition"] == "eligible" and c["id"] not in current)
    rank(out, {})
    out["decisions"].append(out["abstention"] or "Selected " + out["selected_id"] + " for independent review only.")
    out["revision"] = revision(out)
    if risk_feedback is not None:
        if not risk_feedback or not validate:
            raise ValueError("Empty risk input")
        effects = restrictions(out, risk_feedback)
        out["risk_feedback"] = freeze(risk_feedback)
        rank(out, effects)
        out["decisions"].append(out["abstention"] or "After independent restrictions selected " + out["selected_id"])
        out["revision"] = revision(out)
    usage.update(elapsed_ms=round(1000 * (perf_counter() - start), 4),
                 cpu_ms=round(1000 * (process_time() - cpu), 4))
    return out
