"""Turn planner validation evidence into a human-executable verification plan.

This module creates instructions for an engineer; it performs no probes,
queries, tests, or writes against the environment under investigation.
"""


def build_validation_plan(handoff: dict, candidate: dict) -> dict:
    validation = candidate.get("validation") or {}
    refs = sorted(set(candidate.get("evidence_refs", [])))
    steps = []
    steps.append({"step": 1, "check": "Confirm the approved change scope and preconditions",
                  "success_criteria": "Every listed precondition is independently verified and the change scope matches the reviewed candidate.",
                  "evidence_refs": refs, "execution": "human-operated; not run by TracePilot"})
    method = validation.get("method", "unsupported")
    steps.append({"step": 2, "check": "Review the planner's validation basis",
                  "success_criteria": f"The {method} result, feasibility, integrity, row counts and limitations are reviewed against the original evidence.",
                  "evidence_refs": refs, "execution": "review existing evidence only"})
    steps.append({"step": 3, "check": "Observe service and data health after any separately authorized change",
                  "success_criteria": "Relevant service health, error rates, latency, throughput and data-quality indicators remain within the environment owner's documented thresholds.",
                  "evidence_refs": refs, "execution": "human-operated; thresholds must be supplied by the service owner"})
    steps.append({"step": 4, "check": "Compare post-change behaviour with the pre-change baseline",
                  "success_criteria": "The diagnosed symptom is resolved without new regressions, integrity failures or unexpected downstream effects.",
                  "evidence_refs": refs, "execution": "human-operated; no baseline is assumed by this plan"})
    blockers = []
    if method in ("unvalidated", "unsupported"):
        blockers.append("The proposed change is unvalidated or unsupported; define a safe validation method before any operational change.")
    if validation.get("integrity") != "pass":
        blockers.append("Data integrity is not recorded as passing in the planner handoff.")
    if candidate.get("needed"):
        blockers.extend("Resolve before review: " + item for item in candidate["needed"])
    if candidate.get("preconditions"):
        blockers.extend("Verify precondition: " + item for item in candidate["preconditions"])
    return {"candidate_id": candidate["id"], "method_reported": method,
            "planner_validation": dict(validation), "steps": steps,
            "blockers": blockers, "required_before_approval": bool(blockers),
            "not_executed": True, "writes_performed": False}
