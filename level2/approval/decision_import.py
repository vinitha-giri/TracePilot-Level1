"""Verify a dashboard decision draft against current source data, then record it.

The dashboard JSON is untrusted input. This module never executes remediation;
it delegates final approval checks and audit recording to approval_workflow.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from level2.risk.risk_analyzer import assess_recommendations
from level2.approval.approval_workflow import record_decision, review_binding

_REQUIRED_DRAFT_FIELDS = {
    "package_version", "binding", "selected_id", "evidence_refs",
    "confirmed_preconditions", "assessment_version", "assessment_digest",
    "action", "reviewer", "comments", "decided_at", "decision_status",
    "execution_authorized", "remediation_executed", "writes_performed",
}


def _validate_draft(draft: dict[str, Any], handoff: dict[str, Any], assessment: dict[str, Any]) -> tuple[str, str, str, list[str]]:
    if not isinstance(draft, dict):
        raise ValueError("Decision draft must be a JSON object")
    if set(draft) != _REQUIRED_DRAFT_FIELDS:
        missing = sorted(_REQUIRED_DRAFT_FIELDS - set(draft))
        extra = sorted(set(draft) - _REQUIRED_DRAFT_FIELDS)
        raise ValueError(f"Decision draft fields do not match the dashboard format (missing={missing}, extra={extra})")
    if draft["package_version"] != "tracepilot-approval/1.0":
        raise ValueError("Unsupported approval package version")
    if draft["decision_status"] != "DRAFT_NOT_VERIFIED":
        raise ValueError("Only an unverified dashboard decision draft can be imported")
    for flag in ("execution_authorized", "remediation_executed", "writes_performed"):
        if draft[flag] is not False:
            raise ValueError(f"Unsafe decision draft: {flag} must be false")

    expected_binding = review_binding(handoff, assessment)
    if draft["binding"] != expected_binding:
        raise ValueError("Decision draft binding is stale or has been modified")
    if draft["selected_id"] != handoff.get("selected_id"):
        raise ValueError("Decision draft selected candidate does not match the current handoff")
    if draft["assessment_version"] != assessment.get("assessment_version"):
        raise ValueError("Decision draft assessment version is stale")
    if draft["assessment_digest"] != expected_binding["assessment_digest"]:
        raise ValueError("Decision draft assessment digest is stale or modified")
    if draft["evidence_refs"] != handoff.get("evidence_refs", []):
        raise ValueError("Decision draft evidence references do not match the current handoff")

    action = draft["action"]
    if not isinstance(action, str) or action not in {"approve", "reject", "request_investigation"}:
        raise ValueError("Decision draft action is invalid")
    reviewer = draft["reviewer"]
    comments = draft["comments"]
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("A reviewer identity is required")
    if not isinstance(comments, str):
        raise ValueError("Decision comments must be text")
    confirmed = draft["confirmed_preconditions"]
    if not isinstance(confirmed, list) or any(not isinstance(item, str) for item in confirmed):
        raise ValueError("Confirmed preconditions must be a list of text values")
    if action != "approve" and confirmed:
        raise ValueError("Only an approval draft may contain confirmed preconditions")
    if action == "approve":
        selected = next((c for c in handoff.get("candidates", []) if c.get("id") == handoff.get("selected_id")), None)
        if selected is None or confirmed != selected.get("preconditions", []):
            raise ValueError("Approval draft must contain the exact current precondition confirmations")

    decided_at = draft["decided_at"]
    if not isinstance(decided_at, str):
        raise ValueError("Decision draft timestamp must be ISO-8601 text")
    try:
        parsed = datetime.fromisoformat(decided_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Decision draft timestamp must be valid ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ValueError("Decision draft timestamp must include a timezone")
    return action, reviewer.strip(), comments, confirmed


def import_decision_draft(
    draft: dict[str, Any], handoff: dict[str, Any], assessment: dict[str, Any],
    *, ledger_path: str | Path | None = None,
) -> dict[str, Any]:
    """Validate an exported browser draft and record a trusted human decision."""
    action, reviewer, comments, confirmed = _validate_draft(draft, handoff, assessment)
    # record_decision is the authoritative policy gate. In particular, it
    # independently blocks critical risk, unresolved evidence and validation gaps.
    decision = record_decision(
        handoff, assessment, action=action, reviewer=reviewer,
        comments=comments, confirmed=confirmed,
    )
    decision["source_draft_decided_at"] = draft["decided_at"]
    decision["source_draft_status"] = draft["decision_status"]
    if ledger_path is not None:
        path = Path(ledger_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(decision, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        import os
        fd = os.open(str(path), os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
    return decision


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify and record a TracePilot dashboard decision draft (no remediation execution)")
    parser.add_argument("draft", help="Downloaded *-human-decision.json dashboard draft")
    parser.add_argument("--handoff", required=True, help="Original recommendation 1.0 handoff JSON")
    parser.add_argument("--evidence", help="Same evidence catalog JSON used to build the review package")
    parser.add_argument("--ledger", default="output/level2-approval/decisions.jsonl", help="Append-only local decision ledger")
    args = parser.parse_args()

    handoff = json.loads(Path(args.handoff).read_text(encoding="utf-8"))
    evidence = json.loads(Path(args.evidence).read_text(encoding="utf-8")) if args.evidence else {}
    assessment = assess_recommendations(handoff, evidence_catalog=evidence)
    draft = json.loads(Path(args.draft).read_text(encoding="utf-8"))
    decision = import_decision_draft(draft, handoff, assessment, ledger_path=args.ledger)
    print("Verified and recorded human decision:", decision["decision_id"])
    print("Action:", decision["action"])
    print("Audit ledger:", args.ledger)
    print("Safety: execution_authorized=false; remediation_executed=false; writes_performed=false")


if __name__ == "__main__":
    main()
