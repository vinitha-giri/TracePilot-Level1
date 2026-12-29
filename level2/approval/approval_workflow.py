"""Hash-bound human decision recording. Decisions never call an executor."""
from __future__ import annotations
import hashlib, json, os
from level2.risk.risk_analyzer import build_risk_feedback, handoff_digest
from level2.approval.validation_planner import build_validation_plan
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ACTIONS = {"approve", "reject", "request_investigation"}


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def review_binding(handoff: dict, assessment_bundle: dict) -> dict:
    for key in ("incident_id", "investigation_id", "recommendation_id", "snapshot_id", "revision"):
        if assessment_bundle.get(key) != handoff.get(key):
            raise ValueError("Risk assessment does not match the latest handoff")
    if assessment_bundle.get("handoff_digest") != handoff_digest(handoff):
        raise ValueError("Risk assessment does not match the recommendation content")
    return {"handoff_digest": assessment_bundle["handoff_digest"],
            "incident_id": handoff["incident_id"], "investigation_id": handoff["investigation_id"],
            "recommendation_id": handoff["recommendation_id"], "snapshot_id": handoff["snapshot_id"],
            "revision": handoff["revision"], "selected_id": handoff["selected_id"],
            "assessment_version": assessment_bundle["assessment_version"],
            "assessment_digest": _digest(assessment_bundle)}


def record_decision(handoff: dict, assessment_bundle: dict, *, action: str, reviewer: str,
                    comments: str = "", ledger_path: str | None = None, confirmed=()) -> dict:
    if action not in ACTIONS:
        raise ValueError("action must be approve, reject, or request_investigation")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("A reviewer identity is required")
    binding = review_binding(handoff, assessment_bundle)
    selected = next((c for c in handoff.get("candidates", []) if c["id"] == handoff.get("selected_id")), None)
    selected_assessment = next((a for a in assessment_bundle.get("assessments", []) if a["candidate_id"] == handoff.get("selected_id")), None)
    if confirmed and (action != "approve" or not selected
                      or list(confirmed) != list(selected.get("preconditions", []))):
        raise ValueError("Confirm only the exact preconditions for this selection")
    if action == "approve":
        if build_risk_feedback(handoff, assessment_bundle) is not None:
            raise ValueError("Risk feedback is pending: send it to the planner, replan, and reassess before approval")
        if not selected or selected.get("disposition") != "eligible" or selected.get("rank") != 1:
            raise ValueError("Only the current eligible rank-1 selected candidate can be approved")
        if not selected_assessment:
            raise ValueError("Selected candidate is missing risk review or has been disqualified")
        # Independently enforce evidence integrity at the final decision
        # boundary. Reconcile the handoff's required refs with the assessment
        # rather than trusting a low confidence label or package readiness.
        required_refs = set(selected.get("evidence_refs", [])) | set(selected.get("risk_refs", []))
        resolved_refs = set(selected_assessment.get("resolved_evidence_refs", []))
        unresolved_refs = set(selected_assessment.get("unresolved_evidence_refs", []))
        unresolved_refs |= required_refs - resolved_refs
        if unresolved_refs:
            raise ValueError("Selected candidate has unresolved evidence references: " + ", ".join(sorted(unresolved_refs)))
        if selected_assessment.get("disqualify_recommendation"):
            raise ValueError("Selected candidate is missing risk review or has been disqualified")
        if selected_assessment.get("risk_level") == "CRITICAL":
            raise ValueError("Critical risk remains unresolved; approval is blocked")
        if (selected_assessment.get("unresolved_evidence_refs")
                or handoff.get("abstention")
                or sum(c.get("rank") == 1 for c in handoff.get("candidates", [])) != 1):
            raise ValueError("A single evidence-backed recommendation is required")
        validation_plan = build_validation_plan(handoff, selected, confirmed=confirmed)
        if validation_plan.get("required_before_approval") or validation_plan.get("blockers"):
            raise ValueError("Validation blockers remain unresolved; complete validation requirements before approval")
    decision = {"decision_id": "decision-" + _digest({"binding": binding, "action": action, "reviewer": reviewer,
                                                         "comments": comments, "at": datetime.now(timezone.utc).isoformat()})[:24],
                "evidence_refs": list(handoff.get("evidence_refs", [])),
                "confirmed_preconditions": list(confirmed),
                "binding": binding, "action": action, "reviewer": reviewer.strip(),
                "comments": comments, "decided_at": datetime.now(timezone.utc).isoformat(),
                "execution_authorized": False, "remediation_executed": False,
                "writes_performed": False}
    if ledger_path:
        path = Path(ledger_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(decision, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        fd = os.open(str(path), os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
    return decision


def verify_decision_current(decision: dict, handoff: dict, assessment_bundle: dict) -> bool:
    """Reject decisions made against any stale handoff or assessment revision."""
    try:
        return (decision.get("current", True) is True
                and decision.get("binding") == review_binding(handoff, assessment_bundle))
    except (KeyError, ValueError, TypeError):
        return False
