"""Bounded, advisory-only planner for frozen Level 1 reports."""
from time import perf_counter, process_time
from types import SimpleNamespace

from tracepilot import providers
from tracepilot.temporal import utc
from .evidence import diagnose, digest, freeze, opaque
from .ranking import rank, restrictions, revision
from .replay import edits, policy_for, proposals
from .strategies import propose
from . import queueing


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


def analyze(report, *, workload=None, **options):
    """Detailed offline planning with optional measured checkout trace. Preserve the v1 handoff."""
    if set(options) - {"incident_id", "investigation_id", "observations", "policies", "withdraw",
                       "previous", "reader", "read_budget", "risk_feedback", "mock_transport"}:
        raise ValueError("Unexpected planner option")
    details = {}
    result = _plan(report, workload=workload, details=details, **options)
    return result, details


def _plan(report, *, incident_id=None, investigation_id=None, observations=None, policies=(),
          withdraw=(), previous=None, reader=None, read_budget=0, validate=True, mock_transport=None,
          risk_feedback=None, workload=None, capacities=(), exact_refs=(), details=None):
    """Supply the original report and cumulative withdrawals on every revision."""
    start, cpu = perf_counter(), process_time()
    if type(read_budget) is not int or not 0 <= read_budget <= 6 or type(validate) is not bool:
        raise ValueError("Invalid planning budget or validation mode")
    report = freeze(report)
    if "report" in report:
        if observations is None:
            observations = report.get("observations")
        report = report["report"]
    observations, policies, workload = freeze([observations, policies, workload])
    queue = {}
    if details is not None:
        details["queue"] = queue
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
    if workload is not None and ("workload" in removed or workload.get("id") in removed):
        workload = None
    usage = dict(evidence_reads=0, model_attempts=0, tokens=0, elapsed_ms=0, cpu_ms=None, peak_bytes=None,
                 external_calls=0)
    diagnosis = {}
    out, events, snapshot = diagnose(report, observations, removed, reader, read_budget, usage, diagnosis)
    if details is not None:
        details["diagnosis"] = diagnosis
    inc = opaque(incident_id or report.get("incident_id") or report.get("incident")
                 or "inc-" + digest(report.get("alert", report))[:12])
    inv = opaque(investigation_id or "inv-" + digest([inc, report.get("alert")])[:12])
    if len(out["evidence_refs"]) != len(set(out["evidence_refs"])):
        raise ValueError("Ambiguous references")
    out.update(schema_version="1.0", executed=False, incident_id=inc, investigation_id=inv,
               recommendation_id="rec-" + digest([inc, inv])[:16], risk_feedback=None,
               snapshot_id=digest([snapshot, policies, sorted(removed)]), usage=usage,
               withdrawn_refs=sorted(opaque(i) for i in removed), invalidated_ids=[])
    if workload is not None:
        out["snapshot_id"] = digest([out["snapshot_id"], workload])
    if len(events) > 32:
        out["abstention"] = "More than 32 episodes. Narrow the investigation window."
        events = []
    if set(out["evidence_refs"]) & {p["id"] for p in policies}:
        raise ValueError("Ambiguous policy reference")
    groups, options = [], set()
    if details is not None:
        details["experiments"] = [dict(matrix=e["replay"]["matrix"], role=e["role"])
                                  for e in events if "replay" in e]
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
    if any(p is not None for _, p in groups):
        out["uncertainty"].append("Simulation confidence covers counts under fixed input and rules. "
                                  "Business semantics depend on independent policy evidence.")
        if out["diagnosis_confidence"] == "low":
            out["uncertainty"].append("The initiating cause is unresolved. Medium action confidence is conditional "
                                      "on the supplied policy, tested identities and healthy history.")
    hint = None
    if mock_transport and groups:
        hint = model_hint(mock_transport, sorted(options), usage)
        if hint:
            out["decisions"].append(f"Checked stub proposal {hint} first. Independent gates retained.")
        else:
            out["decisions"].append("No usable model proposal. Retained deterministic checks.")
    for event, policy in groups:
        items = (proposals(event, policy, validate, hint, exact=tuple(event["evidence_ids"]) in exact_refs)
                 if policy is not None else
                 sorted(propose(event), key=lambda c: c["strategy"] != hint))
        if workload is not None and validate and "pool_exhaustion" in event["causes"]:
            try:
                if workload["id"] in out["evidence_refs"]:
                    raise ValueError("Ambiguous workload reference")
                checked = queueing.checked(event, snapshot, workload)
            except (KeyError, ValueError, TypeError, AttributeError):
                out["missing"].append("A complete, consistent checkout trace for the verified batch is required for replay.")
            else:
                if details is not None:
                    args, baseline, limit = checked
                    releases, arrivals, holds, deadline = args
                    details["capacity"] = dict(current=baseline["capacity"], limit=limit,
                                               first_release_ms=min(releases), deadline_ms=deadline,
                                               requests=len(arrivals), last_arrival_ms=max(arrivals),
                                               min_hold_ms=min(holds), max_hold_ms=max(holds))
                out["evidence_refs"].append(workload["id"])
                out["decisions"].append("Reproduced checkout expirations before evaluating capacity changes.")
                items.extend(queueing.proposals(event, workload, checked, queue, capacities))
        for c in items:
            if c["id"] in queue:
                metrics = queue[c["id"]]
                before, after = metrics["baseline"], metrics["intervention"]
                c["expected_effect"] = (f"Timeouts {before['timeouts']} to {after['timeouts']}, "
                                        f"mean wait {before['mean_wait_ms']} to {after['mean_wait_ms']} ms, "
                                        f"completed holds {before['throughput_per_s']} to {after['throughput_per_s']}/s.")
            if any(utc(e["at"]) > utc(event["at"]) and
                   (e["role"] == "sustaining" or e["component"] == event["component"])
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
    if queue:
        out["decisions"].append("Checkout measurements " + digest(queue))
    rank(out, {}, queue)
    out["decisions"].append(out["abstention"] or "Selected " + out["selected_id"] + " for independent review only.")
    out["revision"] = revision(out)
    if risk_feedback is not None:
        if not risk_feedback or not validate:
            raise ValueError("Empty risk input")
        effects = restrictions(out, risk_feedback)
        out["risk_feedback"] = freeze(risk_feedback)
        rank(out, effects, queue)
        out["decisions"].append(out["abstention"] or "After independent restrictions selected " + out["selected_id"])
        out["revision"] = revision(out)
    usage.update(elapsed_ms=round(1000 * (perf_counter() - start), 4),
                 cpu_ms=round(1000 * (process_time() - cpu), 4))
    return out
