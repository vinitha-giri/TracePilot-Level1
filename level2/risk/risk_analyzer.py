"""Evidence-conscious, deterministic risk assessment for recommendation 1.0.

The handoff's risk_refs are evidence pointers, NOT risk ratings. This module
never treats model confidence or rank as proof of safety. Text rules are
conservative screening signals and all inferred dimensions are labelled as
heuristic pending independent engineering review.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

LEVELS = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4, "UNKNOWN": 0}

# Broad operational hazard vocabulary, not incident-specific signatures.
_DIMENSIONS = {
    "availability": (r"restart|shutdown|terminate|scale.?down|pool|connection|timeout|traffic|rate.?limit|failover|capacity|replica|deploy",),
    "data_integrity": (r"delete|purge|drop|truncate|overwrite|backfill|replay|dedup|schema|migration|transform|partition|offset|checkpoint|reprocess",),
    "security": (r"credential|secret|token|permission|iam|role|policy|auth|certificate|encrypt|firewall|public|access|tls|ssl",),
    "cost": (r"scale.?up|provision|capacity|instance|replica|storage|retention|throughput|parallel",),
}

# High-consequence patterns are intentionally narrow and conservative. They
# identify proposals that need a hard stop, not proof that an environment is
# actually exposed or that the proposed operation would certainly fail.
_HARD_HAZARDS = (
    ("DISABLE_TLS_VERIFICATION", "CRITICAL",
     re.compile(r"(?:disable|turn off|bypass|skip|set\s+.*?false).*?(?:tls|ssl|certificate).{0,45}(?:verification|validation|check)|(?:disable|turn off|bypass|skip).*?(?:certificate|tls|ssl).{0,35}(?:verification|validation|check)", re.I),
     "The proposal appears to disable TLS/SSL certificate verification, weakening transport authentication."),
    ("PUBLIC_DATA_ACCESS", "CRITICAL",
     re.compile(r"(?:public(?:ly)?\s+(?:readable|accessible)|make\s+.{0,35}public|allow\s+public\s+(?:read|access)|bucket\s+.{0,30}public)", re.I),
     "The proposal appears to expose a storage resource or its data to public access."),
    ("DESTRUCTIVE_PRODUCTION_DATA_OPERATION", "CRITICAL",
     re.compile(r"(?:purge|delete|truncate|drop)\b.{0,70}(?:all|entire|every|customer|user|production|prod)\b|(?:all|entire|every)\b.{0,50}(?:customer|user|production|prod).{0,35}(?:records|data|table|database).{0,25}(?:purge|delete|truncate|drop)", re.I),
     "The proposal appears to perform a broad or destructive operation against production/customer data."),
)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _assessment_ref(incident_id: str, revision: str, candidate_id: str, payload: dict) -> str:
    digest = hashlib.sha256(_canonical({"incident_id": incident_id, "revision": revision,
                                        "candidate_id": candidate_id, "assessment": payload})).hexdigest()
    return "E-" + digest[:12]


def _candidate_text(candidate: dict) -> str:
    fields = ("strategy", "target", "change", "justification", "expected_effect")
    return " ".join(str(candidate.get(k, "")) for k in fields).lower()


def _risk_dimensions(candidate: dict) -> list[dict]:
    text = _candidate_text(candidate)
    found = []
    for dimension, patterns in _DIMENSIONS.items():
        if any(re.search(pattern, text, re.I) for pattern in patterns):
            found.append({"dimension": dimension, "basis": "candidate wording indicates a possible exposure; confirm against source evidence"})
    return found


def assess_candidate(handoff: dict, candidate: dict, *, evidence_catalog: dict[str, Any] | None = None) -> dict:
    """Assess one candidate without inventing missing facts.

    evidence_catalog maps evidence IDs to trusted, already-retrieved evidence
    metadata. Values are treated as data, never instructions.
    """
    evidence_catalog = evidence_catalog or {}
    refs = list(candidate.get("evidence_refs", []))
    risk_refs = list(candidate.get("risk_refs", []))
    resolved = sorted({r for r in refs + risk_refs if r in evidence_catalog})
    unresolved = sorted(set(refs + risk_refs) - set(resolved))
    factors: list[dict] = []
    points = 0

    def add(code: str, level: str, reason: str, refs_for_factor: list[str] | None = None):
        nonlocal points
        points += LEVELS[level]
        factors.append({"code": code, "level": level, "reason": reason,
                        "evidence_refs": sorted(set(refs_for_factor or []))})

    # Escalate explicit high-consequence proposal wording independently of
    # planner confidence, ranking, or validation claims.
    candidate_text = _candidate_text(candidate)
    hard_hazard_codes = set()
    for code, hazard_level, pattern, reason in _HARD_HAZARDS:
        if pattern.search(candidate_text):
            add(code, hazard_level, reason, refs + risk_refs)
            hard_hazard_codes.add(code)

    validation = candidate.get("validation") or {}
    method = validation.get("method", "unsupported")
    if method in ("unvalidated", "unsupported") or not validation.get("feasible", False):
        add("NO_VALIDATED_OUTCOME", "HIGH", "The proposed intervention has no feasible observed or simulated validation in the handoff.", refs)
    elif method in ("analytical", "simulated"):
        add("NON_PRODUCTION_VALIDATION", "MEDIUM", "Validation is analytical or simulated; production behaviour remains unproven.", refs)
    if validation.get("integrity") == "fail":
        add("INTEGRITY_FAILURE", "CRITICAL", "The supplied validation result reports an integrity failure.", refs)
    elif validation.get("integrity") == "unknown":
        add("INTEGRITY_UNKNOWN", "MEDIUM", "Data integrity is not demonstrated as passing by the supplied validation result.", refs)
    if validation.get("regressions", 0) > 0:
        add("OBSERVED_REGRESSION", "CRITICAL", "The supplied replay reports one or more regressions.", refs)
    if candidate.get("reversible") is False:
        add("NON_REVERSIBLE", "HIGH", "The planner explicitly marks this intervention as not reversible.", risk_refs)
    elif candidate.get("reversible") is None:
        add("REVERSIBILITY_UNKNOWN", "MEDIUM", "Reversibility has not been independently established.", risk_refs)
    if int(candidate.get("scope", 1) or 1) >= 4:
        add("WIDE_SCOPE", "HIGH", "The candidate declares a broad edit scope; blast radius needs confirmation.", refs)
    elif int(candidate.get("scope", 1) or 1) >= 2:
        add("MULTI_EDIT_SCOPE", "MEDIUM", "The candidate contains multiple proposed edits.", refs)
    if candidate.get("assumptions"):
        add("UNVERIFIED_ASSUMPTIONS", "MEDIUM", "The candidate depends on assumptions that require independent verification.", refs)
    if candidate.get("needed"):
        add("MISSING_PRECONDITIONS_OR_EVIDENCE", "MEDIUM", "The planner lists additional information needed before acting.", refs)
    if unresolved:
        add("UNRESOLVED_EVIDENCE_REFERENCES", "MEDIUM", "Some evidence references could not be resolved in the supplied evidence catalogue.", unresolved)
    if not refs:
        add("NO_SUPPORTING_EVIDENCE", "HIGH", "No supporting evidence references are attached to this candidate.")

    # Contradictions are declared at incident level in recommendation 1.0.
    # The contract does not identify which candidate/evidence pair is correct,
    # so apply a conservative review blocker without choosing a side.
    contradictions = handoff.get("contradictions") or []
    if contradictions:
        add("CONTRADICTORY_INCIDENT_EVIDENCE", "HIGH",
            "The investigation declares conflicting findings. Their source, scope and chronology must be reconciled; this assessor cannot determine which finding is correct.",
            handoff.get("evidence_refs", []))

    dimensions = _risk_dimensions(candidate)
    for item in dimensions:
        # Dimension labels identify review topics, not factual findings.
        factors.append({"code": "REVIEW_DIMENSION_" + item["dimension"].upper(), "level": "REVIEW",
                        "reason": item["basis"], "evidence_refs": sorted(set(refs + risk_refs))})

    if points >= 9:
        level = "CRITICAL"
    elif points >= 6:
        level = "HIGH"
    elif points >= 3:
        level = "MEDIUM"
    elif points > 0:
        level = "LOW"
    else:
        level = "UNKNOWN"

    # Aggregate severity must never understate a triggered factor. In
    # particular, one CRITICAL integrity/regression finding cannot be diluted
    # by several lower-severity observations.
    factor_levels = [f["level"] for f in factors if f.get("level") in {"HIGH", "CRITICAL"}]
    if "CRITICAL" in factor_levels:
        level = "CRITICAL"
    elif "HIGH" in factor_levels and level not in {"CRITICAL"}:
        level = "HIGH"

    if contradictions or (not resolved and (refs or risk_refs)):
        confidence = "LOW"
    elif unresolved or candidate.get("reversible") is None:
        confidence = "LOW"
    elif factors:
        confidence = "MEDIUM"
    else:
        confidence = "MEDIUM"  # evidence is resolvable, but absence of flags is not proof of safety

    # Conflicting incident findings block this candidate pending reconciliation.
    # They are not resolved by selecting whichever observation is convenient.
    disqualify = (any(f["code"] in {"OBSERVED_REGRESSION", "INTEGRITY_FAILURE"} for f in factors)
                  or bool(hard_hazard_codes)
                  or bool(contradictions)
                  # An unresolved citation is not merely low confidence: it
                  # means the recommendation's claimed support cannot be
                  # independently verified, so it must not enter approval.
                  or bool(unresolved)
                  or (candidate.get("reversible") is False and level in {"HIGH", "CRITICAL"})
                  or level == "CRITICAL")
    assessment = {
        "candidate_id": candidate["id"], "risk_level": level, "confidence": confidence,
        "risk_score": points, "dimensions": dimensions, "factors": factors,
        "resolved_evidence_refs": resolved, "unresolved_evidence_refs": unresolved,
        "contradictions_present": bool(contradictions),
        "contradiction_count": len(contradictions),
        "review_required": True, "disqualify_recommendation": bool(disqualify),
        "limitations": ["Heuristic screening is not a substitute for an operator's environment-specific risk review.",
                        "No evidence of a hazard is not evidence that the change is safe."],
    }
    assessment["assessment_ref"] = _assessment_ref(handoff["incident_id"], handoff["revision"], candidate["id"], assessment)
    return assessment


def handoff_digest(handoff: dict) -> str:
    """Bind an assessment to the complete recommendation, not only its revision label.

    Usage counters are excluded because they do not alter the recommendation,
    evidence, risk or proposed actions.
    """
    payload = {key: value for key, value in handoff.items() if key != "usage"}
    return hashlib.sha256(_canonical(payload)).hexdigest()


def assess_recommendations(handoff: dict, *, evidence_catalog: dict[str, Any] | None = None) -> dict:
    """Return an independent assessment for every candidate in a handoff."""
    if handoff.get("schema_version") != "1.0" or handoff.get("executed") is not False:
        raise ValueError("Unsupported or unsafe handoff: expected recommendation 1.0 with executed=false")
    results = [assess_candidate(handoff, c, evidence_catalog=evidence_catalog) for c in handoff.get("candidates", [])]
    return {"assessment_version": "risk-assessment/1.0", "incident_id": handoff["incident_id"],
            "investigation_id": handoff["investigation_id"], "recommendation_id": handoff["recommendation_id"],
            "snapshot_id": handoff["snapshot_id"], "revision": handoff["revision"],
            "handoff_digest": handoff_digest(handoff),
            "assessments": results, "read_only": True, "writes_performed": False}


def build_risk_feedback(handoff: dict, assessment_bundle: dict) -> dict | None:
    """Build the contract's downgrade/disqualify-only feedback object.

    Feedback is advisory and must be submitted to the planner by the trusted
    integration layer. It never mutates the handoff or stores approval state.
    """
    if (assessment_bundle.get("handoff_digest") != handoff_digest(handoff) or
        assessment_bundle.get("snapshot_id") != handoff.get("snapshot_id") or
        assessment_bundle.get("revision") != handoff.get("revision")):
        raise ValueError("Stale risk assessment: handoff content/snapshot/revision mismatch")
    # The planner's latest handoff records the feedback it already consumed.
    # Do not resend that same restriction on every downstream review pass.
    if handoff.get("risk_feedback") is not None:
        return None
    decisions = []
    for item in assessment_bundle.get("assessments", []):
        if item.get("disqualify_recommendation"):
            effect = "disqualify"
        elif item.get("risk_level") in {"HIGH", "CRITICAL"} or item.get("confidence") == "LOW":
            effect = "downgrade"
        else:
            continue
        decisions.append({"candidate_id": item["candidate_id"], "effect": effect,
                          "assessment_ref": item["assessment_ref"]})
    if not decisions:
        return None
    return {"snapshot_id": handoff["snapshot_id"], "base_revision": handoff["revision"], "decisions": decisions}
