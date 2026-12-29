"""Turn planner validation evidence into a human-executable verification plan.

This module creates instructions for an engineer; it performs no probes,
queries, tests, or writes against the environment under investigation.
"""
from __future__ import annotations


def build_validation_plan(handoff: dict, candidate: dict, *, confirmed=()) -> dict:
    """Build a conservative validation plan and record explicit precondition confirmation.

    ``confirmed`` must exactly match the candidate's declared preconditions for
    approval. Confirmation is a human assertion, not an automated check.
    """
    validation = candidate.get("validation") or {}
    refs = sorted(set(candidate.get("evidence_refs", [])))
    prerequisites = list(candidate.get("preconditions", []))
    steps = [
        {"step": 1, "check": "Confirm the approved change scope and preconditions",
         "success_criteria": "Every listed precondition is independently verified and the change scope matches the reviewed candidate.",
         "evidence_refs": refs, "execution": "human-operated; not run by TracePilot"},
        {"step": 2, "check": "Review the planner's validation basis",
         "success_criteria": "The reported method, feasibility, integrity, regression counts and limitations are reviewed against the original evidence.",
         "evidence_refs": refs, "execution": "review existing evidence only"},
        {"step": 3, "check": "Observe service and data health after any separately authorized change",
         "success_criteria": "Relevant service health, error rates, latency, throughput and data-quality indicators remain within thresholds documented by the environment owner.",
         "evidence_refs": refs, "execution": "human-operated; thresholds must be supplied by the service owner"},
        {"step": 4, "check": "Compare post-change behaviour with the pre-change baseline",
         "success_criteria": "The diagnosed symptom is resolved without new regressions, integrity failures or unexpected downstream effects.",
         "evidence_refs": refs, "execution": "human-operated; no baseline is assumed by this plan"},
    ]
    blockers = []
    method = validation.get("method", "unsupported")
    if method not in ("simulated", "observed") or validation.get("feasible") is not True:
        blockers.append("The proposed change is unvalidated or unsupported; define a safe validation method before any operational change.")
    if validation.get("integrity") != "pass":
        blockers.append("Data integrity is not recorded as passing in the planner handoff.")
    if (validation.get("regressions") != 0
            or validation.get("duplicates") not in (0, None)
            or validation.get("unintended") not in (0, None)):

        blockers.append("Regression checks are missing or an integrity regression was detected.")
    if method == "simulated" and (not validation.get("healthy_batches") or
                                  validation.get("duplicates") != 0 or validation.get("unintended") != 0):
        blockers.append("Simulation must cover healthy history, duplicates and unintended output.")
    if candidate.get("disposition") != "eligible" or handoff.get("contradictions") or not refs:
        blockers.append("A supported intervention without conflicting evidence is required.")
    if candidate.get("needed"):
        blockers.extend("Resolve before review: " + str(item) for item in candidate["needed"])
    hard_blockers = list(blockers)
    if list(confirmed) != prerequisites:
        blockers.extend("Verify precondition: " + str(item) for item in prerequisites)
    return {"candidate_id": candidate["id"], "method_reported": method,
            "preconditions": prerequisites, "confirmed_preconditions": list(confirmed),
            "hard_blockers": hard_blockers, "planner_validation": dict(validation),
            "steps": steps, "blockers": blockers,
            "required_before_approval": bool(blockers),
            "not_executed": True, "writes_performed": False}
