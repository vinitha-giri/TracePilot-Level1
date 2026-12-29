"""Create evidence-linked human review packages from recommendation 1.0."""
from __future__ import annotations
import json
import hashlib
from datetime import datetime, timezone
from typing import Any
from level2.risk.impact_analyzer import analyze_impact
from level2.risk.risk_analyzer import build_risk_feedback
from .validation_planner import build_validation_plan
from .rollback_planner import build_rollback_plan


def build_package(handoff: dict, risk_bundle: dict, *, evidence_catalog: dict[str, Any] | None = None) -> dict:
    if handoff.get("schema_version") != "1.0" or handoff.get("executed") is not False:
        raise ValueError("Expected an unexecuted recommendation 1.0 handoff")
    for key in ("incident_id", "investigation_id", "recommendation_id", "snapshot_id", "revision"):
        if risk_bundle.get(key) != handoff.get(key):
            raise ValueError(f"Risk assessment is stale or mismatched: {key}")
    assessments = {a["candidate_id"]: a for a in risk_bundle.get("assessments", [])}
    candidates = []
    for candidate in handoff.get("candidates", []):
        risk = assessments.get(candidate["id"])
        if risk is None:
            raise ValueError(f"Missing independent risk assessment for candidate {candidate['id']}")
        candidates.append({"recommendation": candidate, "risk_assessment": risk,
                           "downstream_impact": analyze_impact(handoff, candidate, evidence_catalog=evidence_catalog),
                           "validation_plan": build_validation_plan(handoff, candidate),
                           "rollback_plan": build_rollback_plan(candidate)})
    selected = next((c for c in candidates if c["recommendation"]["id"] == handoff.get("selected_id")), None)
    assessment_digest = hashlib.sha256(json.dumps(risk_bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")).hexdigest()
    feedback = build_risk_feedback(handoff, risk_bundle)
    selected_validation = build_validation_plan(handoff, selected["recommendation"]) if selected else None
    selected_risk = selected["risk_assessment"] if selected else None
    validation_blockers = list(selected_validation["blockers"]) if selected_validation else ["No candidate is selected; the system abstains."]
    # Reconcile every citation required by the selected handoff against the
    # independently resolved references in the risk assessment. Do not rely
    # only on a confidence score or a planner-provided rejection annotation.
    evidence_blockers = []
    if selected:
        selected_candidate = selected["recommendation"]
        required_refs = set(selected_candidate.get("evidence_refs", [])) | set(selected_candidate.get("risk_refs", []))
        resolved_refs = set(selected_risk.get("resolved_evidence_refs", [])) if selected_risk else set()
        unresolved_refs = (set(selected_risk.get("unresolved_evidence_refs", [])) if selected_risk else set())
        unresolved_refs |= required_refs - resolved_refs
        if unresolved_refs:
            evidence_blockers.append(
                "Selected recommendation has unresolved evidence references: " + ", ".join(sorted(unresolved_refs))
            )
    validation_blockers.extend(evidence_blockers)
    critical_risk_blocker = bool(selected_risk and selected_risk.get("risk_level") == "CRITICAL")
    disqualified_blocker = bool(selected_risk and selected_risk.get("disqualify_recommendation"))
    approval_ready = bool(feedback is None and selected is not None and not validation_blockers
                          and not critical_risk_blocker and not disqualified_blocker)
    if feedback is not None:
        review_status = "PENDING_REPLAN"
    elif not approval_ready:
        review_status = "PENDING_VALIDATION"
    else:
        review_status = "PENDING"
    package = {
        "package_version": "tracepilot-approval/1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "binding": {k: handoff[k] for k in ("incident_id", "investigation_id", "recommendation_id", "snapshot_id", "revision")},
        "incident": {"summary": handoff["summary"], "domain": handoff["domain"], "severity": handoff["severity"],
                     "diagnosis_confidence": handoff["diagnosis_confidence"],
                     "verified_causes": handoff["verified_causes"], "contributors": handoff["contributors"],
                     "contradictions": handoff["contradictions"], "uncertainty": handoff["uncertainty"],
                     "missing": handoff["missing"], "evidence_refs": handoff["evidence_refs"]},
        "recommendation_state": {"selected_id": handoff["selected_id"], "abstention": handoff["abstention"],
                                  "confidence": handoff["recommendation_confidence"]},
        "selected_candidate": selected,
        "candidates": candidates,
        "assessment_version": risk_bundle.get("assessment_version", "risk-assessment/1.0"),
        "assessment_digest": assessment_digest,
        "risk_feedback_for_planner": feedback,
        "human_review": {"required": True, "status": review_status,
                         "approval_ready": approval_ready, "blockers": validation_blockers,
                         "critical_risk_blocker": critical_risk_blocker,
                         "disqualified_candidate": disqualified_blocker,
                         "reviewer": None, "decision_at": None,
                         "comments": None, "execution_authorized": False},
        "safety": {"read_only": True, "writes_performed": False, "remediation_executed": False,
                   "approval_does_not_execute": True},
    }
    return package


def _safe(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2)


def _md(value: Any) -> str:
    """Render untrusted values as inert single-line Markdown text."""
    text = str(value).replace("\\", "\\\\").replace("`", "\\`")
    for char in ("<", ">", "[", "]", "|", "#"):
        text = text.replace(char, "\\" + char)
    return " ".join(text.split())


def render_markdown(package: dict) -> str:
    lines = [f"# TracePilot approval package — {_md(package['binding']['incident_id'])}", "",
             "> ADVISORY ONLY. Human approval is required. Approval records a decision; it does not execute remediation.", "",
             "## Incident", "", f"- Summary: {_md(package['incident']['summary'])}",
             f"- Domain: {_md(package['incident']['domain'])}", f"- Severity: {_md(package['incident']['severity'])}",
             f"- Diagnosis confidence: {_md(package['incident']['diagnosis_confidence'])}",
             f"- Evidence references: {_md(', '.join(package['incident']['evidence_refs']) or 'None')}", "",
             "## Contradictory findings", ""]
    contradictions = package['incident'].get('contradictions') or []
    if contradictions:
        lines += ["Conflicting findings are unresolved. The risk assessor does not choose which finding is correct; affected recommendations remain blocked pending reconciliation.", ""]
        lines += [f"- {_md(item)}" for item in contradictions]
    else:
        lines += ["- No contradictions were declared in the handoff."]
    lines += ["", "## Recommendation", ""]
    selected = package.get("selected_candidate")
    if selected:
        c = selected["recommendation"]
        lines += [f"- Selected candidate: `{_md(c['id'])}`", f"- Strategy: {_md(c['strategy'])}",
                  f"- Target: {_md(c['target'])}", f"- Proposed change: {_md(c['change'])}",
                  f"- Rationale: {_md(c['rationale'])}"]
    else:
        lines += ["No candidate is selected. The system abstains; do not advance to approval."]
    for item in package["candidates"]:
        c, r = item["recommendation"], item["risk_assessment"]
        lines += ["", f"## Candidate {_md(c['id'])}", "", f"- Disposition/rank: {_md(c['disposition'])} / {_md(c['rank'])}",
                  f"- Risk: {_md(r['risk_level'])} (confidence: {_md(r['confidence'])})",
                  f"- Supporting evidence: {_md(', '.join(c['evidence_refs']))}",
                  f"- Risk references: {_md(', '.join(c['risk_refs']))}", "", "### Risk factors"]
        lines += [f"- {_md(f['code'])} [{_md(f['level'])}]: {_md(f['reason'])}" for f in r["factors"]] or ["- No deterministic screening factor triggered; this is not proof of safety."]
        lines += ["", "### Downstream impact", f"- Status: {_md(item['downstream_impact']['status'])}"]
        lines += [f"- {_md(d['component'])} (depth {d['depth']}; evidence: {_md(', '.join(d['evidence_refs']))})" for d in item['downstream_impact']['downstream_components']] or ["- No downstream edge established."]
        lines += ["", "### Validation plan"]
        lines += [f"- {s['step']}. {_md(s['check'])} — {_md(s['success_criteria'])}" for s in item['validation_plan']['steps']]
        lines += [f"- BLOCKER: {_md(b)}" for b in item['validation_plan']['blockers']]
        lines += ["", "### Rollback plan", f"- Status: {_md(item['rollback_plan']['status'])}", f"- {_md(item['rollback_plan']['summary'])}"]
        lines += [f"- Prerequisite: {_md(p)}" for p in item['rollback_plan']['prerequisites']]
    review = package["human_review"]
    lines += ["", "## Human review", "", "- Required: Yes", f"- Status: {_md(review['status'])}",
              f"- Approval ready: {_md(review['approval_ready'])}"]
    lines += [f"- BLOCKER: {_md(b)}" for b in review.get("blockers", [])]
    if review.get("critical_risk_blocker"):
        lines += ["- BLOCKER: Critical risk remains unresolved."]
    if review.get("disqualified_candidate"):
        lines += ["- BLOCKER: Selected candidate is disqualified by risk review."]
    lines += ["- Approve / Reject / Request further investigation: human decision only.",
              "", "## Safety boundary", "", "- No code, configuration, database or infrastructure changes were performed.",
              "- No remediation is executed after approval.", "- All uncertain or unresolved evidence must be reviewed by the responsible engineer.", ""]
    return "\n".join(lines)


def write_package(package: dict, output_prefix: str) -> tuple[str, str]:
    json_path, md_path = output_prefix + ".json", output_prefix + ".md"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(package, f, indent=2, ensure_ascii=False)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(package))
    return json_path, md_path
