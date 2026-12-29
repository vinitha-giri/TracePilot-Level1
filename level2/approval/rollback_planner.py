"""Conservative rollback planning. Never invents a prior state or executes it."""


def build_rollback_plan(candidate: dict) -> dict:
    reversible = candidate.get("reversible")
    if reversible is False:
        status = "NOT_ESTABLISHED"
        summary = "The planner marks this candidate as not reversible. Do not treat a rollback as available. A separate recovery strategy and explicit owner decision are required."
        prerequisites = ["Document an independently reviewed recovery strategy before any change.",
                         "Identify data-loss or irreversible side effects and their recovery limitations."]
    elif reversible is None:
        status = "UNKNOWN"
        summary = "Reversibility is unknown. A rollback procedure cannot be confirmed from the supplied handoff."
        prerequisites = ["Capture and verify the exact current configuration/state before any change.",
                         "Identify a tested restoration artifact and its owner.",
                         "Confirm whether data or external side effects can be reversed."]
    else:
        status = "CONDITIONAL"
        summary = "The planner labels the proposal reversible, but the handoff does not prove that a tested rollback artifact exists."
        prerequisites = ["Capture the exact pre-change state and version.",
                         "Verify a known-good restoration artifact and required access with the system owner.",
                         "Confirm restoration steps in an isolated or approved test environment where feasible."]
    return {"candidate_id": candidate["id"], "status": status, "summary": summary,
            "prerequisites": prerequisites,
            "suggested_triggers": ["A required validation criterion fails.",
                                   "A new integrity, availability or security regression appears.",
                                   "The observed blast radius exceeds the reviewed scope."],
            "recovery_steps": ["Stop further rollout through the separately authorized operational process.",
                               "Have the system owner restore the verified pre-change state, if a tested restoration path exists.",
                               "Re-check service health, data integrity and downstream dependencies.",
                               "Record the outcome and preserve evidence for follow-up investigation."],
            "limitations": ["No previous state, backup, snapshot, command or exact restoration value was inferred.",
                            "A rollback may not undo irreversible data or external side effects."],
            "not_executed": True, "writes_performed": False}
