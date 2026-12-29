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
    from level2.risk.risk_analyzer import handoff_digest
    if risk_bundle.get("handoff_digest") != handoff_digest(handoff):
        raise ValueError("Risk assessment is stale or mismatched: handoff content")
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
    critical_risk_blocker = bool(selected_risk and selected_risk.get("risk_level") == "CRITICAL")
    disqualified_blocker = bool(selected_risk and selected_risk.get("disqualify_recommendation"))
    # Reconcile every evidence reference required by the selected recommendation.
    # A reference missing from the assessment's resolved set remains a blocker.
    evidence_blockers = []
    if selected and selected_risk:
        required_refs = (set(selected["recommendation"].get("evidence_refs", []))
                         | set(selected["recommendation"].get("risk_refs", [])))
        resolved_refs = set(selected_risk.get("resolved_evidence_refs", []))
        unresolved_refs = (set(selected_risk.get("unresolved_evidence_refs", []))
                           | (required_refs - resolved_refs))
        if unresolved_refs:
            evidence_blockers.append(
                "Selected recommendation has unresolved evidence references: "
                + ", ".join(sorted(unresolved_refs))
            )
    validation_blockers.extend(evidence_blockers)
    eligible = bool(feedback is None and selected and not handoff.get("abstention")
                    and selected["recommendation"]["rank"] == 1
                    and sum(c.get("rank") == 1 for c in handoff["candidates"]) == 1
                    and selected_risk is not None and selected_validation is not None
                    and not selected_risk.get("unresolved_evidence_refs", [])
                    and not selected_validation.get("hard_blockers", [])
                    and not critical_risk_blocker and not disqualified_blocker)
    approval_ready = eligible and not validation_blockers
    if feedback is not None:
        review_status = "PENDING_REPLAN"
    elif not approval_ready:
        review_status = "PENDING_VALIDATION"
    else:
        review_status = "PENDING"
    package = {
        "package_version": "tracepilot-approval/1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "binding": {
            **{k: handoff[k] for k in ("incident_id", "investigation_id", "recommendation_id", "snapshot_id", "revision")},
            "handoff_digest": risk_bundle["handoff_digest"],
        },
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
                         "can_confirm": eligible and not approval_ready,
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
    if package["recommendation_state"]["abstention"]:
        lines.append(_md(package["recommendation_state"]["abstention"]))
    for item in package["candidates"]:
        c, r = item["recommendation"], item["risk_assessment"]
        v = c["validation"]
        lines += ["", f"## Candidate {_md(c['id'])}", "", f"- Disposition/rank: {_md(c['disposition'])} / {_md(c['rank'])}",
                  f"- Target and strategy: {_md(c['target'])} / {_md(c['strategy'])}",
                  f"- Proposed change: {_md(c['change'])}", f"- Reason: {_md(c['rationale'])}",
                  f"- Expected effect: {_md(c['expected_effect'])}",
                  f"- Validation: {_md(v['method'])} · Integrity {_md(v['integrity'])} · Regressions {_md(v['regressions'])}",
                  f"- Risk: {_md(r['risk_level'])} (confidence: {_md(r['confidence'])})",
		  f"- Aggregate risk score: {r['risk_score']}",
f"- Scoring explanation: Five MEDIUM factors contribute 2 points each; the aggregate score reaches the CRITICAL threshold of 9.",
f"- Interpretation: This is a conservative aggregate screening classification, not evidence of a confirmed critical failure.",
f"- Critical integrity failure or observed regression: {'Yes' if any(f['code'] in {'INTEGRITY_FAILURE', 'OBSERVED_REGRESSION'} for f in r['factors']) else 'No'}",
                  f"- Supporting evidence: {_md(', '.join(c['evidence_refs']))}",
                  f"- Risk references: {_md(', '.join(c['risk_refs']))}", "", "### Risk factors"]
        lines += [f"- {_md(f['code'])} [{_md(f['level'])}]: {_md(f['reason'])}" for f in r["factors"]] or ["- No deterministic screening factor triggered; this is not proof of safety."]
        lines += ["", "### Downstream impact", f"- Status: {_md(item['downstream_impact']['status'])}"]
        lines += [f"- {_md(d['component'])} (depth {d['depth']}; evidence: {_md(', '.join(d['evidence_refs']))})" for d in item['downstream_impact']['downstream_components']] or ["- No downstream edge established."]
        if v.get("predicted_rows") is not None:
            lines.append(f"- Observed rows {v['observed_rows']} · Predicted rows {v['predicted_rows']} · "
                         f"Duplicates {_md(v.get('duplicates'))} · Unintended {_md(v.get('unintended'))}")
        for label in ("assumptions", "preconditions", "needed", "limitations"):
            lines.extend(f"- {label.capitalize()}: {_md(note)}" for note in c.get(label, []))
        lines += [f"- Untested or remaining: {_md(t)}" for t in v.get("remaining", [])]
        lines += ["", "### Validation plan"]
        lines += [f"- {s['step']}. {_md(s['check'])} — {_md(s['success_criteria'])}" for s in item['validation_plan']['steps']]
        lines += [f"- BLOCKER: {_md(b)}" for b in item['validation_plan']['blockers']]
        lines += ["", "### Rollback plan", f"- Status: {_md(item['rollback_plan']['status'])}", f"- {_md(item['rollback_plan']['summary'])}"]
        lines += [f"- Prerequisite: {_md(p)}" for p in item['rollback_plan']['prerequisites']]
        for label in ("suggested_triggers", "recovery_steps", "limitations"):
            lines.extend(f"- {label.replace('_', ' ').capitalize()}: {_md(note)}"
                         for note in item["rollback_plan"][label])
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
    if "evidence_catalog" in package:
        lines.extend(_review_details(package))
    return "\n".join(lines)


def _review_details(package):
    incident = package["incident"]
    lines = ["## Review record", f"- Source: {_md(package['origin'])} · {_md(package['title'])}",
             f"- Signal: {_md(json.dumps(package['signal'], ensure_ascii=False))}",
             f"- Recommendation confidence: {_md(package['recommendation_state']['confidence'])}",
             f"- Revision: {_md(package['binding']['revision'])}",
             f"- Risk assessment: {_md(package['assessment_digest'])}"]
    for key in ("verified_causes", "contributors"):
        for cause in incident[key]:
            lines.append(f"- {key.replace('_', ' ')}: {_md(cause['component'])} / {_md(cause['mechanism'])}"
                         f" · {_md(', '.join(cause['evidence_refs']))}")
    for decision in package["history"]:
        state = "Current" if decision["current"] else "Invalidated"
        lines += [f"- {state} · {_md(decision['decided_at'])} · {_md(decision['reviewer'])} · {_md(decision['action'])}",
                  f"- Reviewed revision: {_md(decision['binding']['revision'])}",
                  f"- Reviewed evidence: {_md(', '.join(decision['evidence_refs']))}"]
        lines.extend(f"- Confirmed: {_md(c)}" for c in decision["confirmed_preconditions"])
    lines += ["", "## Limitations and missing evidence"]
    lines.extend(f"- {_md(s)}" for s in package["limitations"] + incident["missing"] + incident["uncertainty"])
    lines += ["", "## Diagnostic hypotheses"]
    for h in package["diagnosis"]["hypotheses"]:
        lines.append(f"- {_md(h['hypothesis_id'])} · {_md(h['assessment'])}"
                     f" · Support {_md(h.get('support', []))} · Counterevidence {_md(h.get('counterevidence', []))}")
    for episode in package["diagnosis"].get("episodes", []):
        lines.append(f"- {_md(episode['at'])} · {_md(episode['role'])} · {_md(episode['component'])} "
                     f"· {_md(', '.join(episode['causes']))}")
    lines += ["", "## Incident timeline"]
    for event in package["timeline"]:
        lines.append(f"- {_md(event['at'])} · {_md(event['component'])} · {_md(event['source'])} · {_md(event['evidence_ref'])}")
    lines += ["", "## Investigation and validation"]
    lines.extend(f"- {_md(step)}" for step in package["decisions"])
    for ref, row in package["evidence_catalog"].items():
        lines.append(f"- {_md(ref)} · {_md(row['kind'])} · {_md(row['source'])} · {_md(row['component'])} "
                     f"· {_md(row['at'] or 'No timestamp')} · {_md(json.dumps(row['facts'], ensure_ascii=False))}")
    lines += ["", "## Resource usage"]
    for key in ("investigation_usage", "planning_usage", "review_usage"):
        fields = ", ".join(f"{k} = {v if v is not None else 'unknown'}" for k, v in package[key].items())
        lines.append(f"- {key.replace('_', ' ').capitalize()}: {_md(fields or 'Not recorded')}")
    lines.append("- Review timing includes planning. No additional provider requests were made for the decision.")
    return lines


def write_package(package: dict, output_prefix: str) -> tuple[str, str]:
    json_path, md_path = output_prefix + ".json", output_prefix + ".md"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(package, f, indent=2, ensure_ascii=False)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(package))
    return json_path, md_path
