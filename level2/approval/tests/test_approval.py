import json
import copy
import tempfile
import unittest
from pathlib import Path
from level2.risk.risk_analyzer import assess_recommendations
from level2.approval.approval_package import build_package, render_markdown
from level2.approval.approval_workflow import record_decision, verify_decision_current
from level2.approval.dashboard import render_dashboard
from level2.approval.approval_workflow import review_binding
from level2.approval.decision_import import import_decision_draft

ROOT = Path(__file__).resolve().parents[2]
HANDOFF = json.loads((ROOT / "examples/recommendation.sample.json").read_text())
EVIDENCE = json.loads((ROOT / "examples/evidence-catalog.sample.json").read_text())

class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.risk = assess_recommendations(HANDOFF, evidence_catalog=EVIDENCE)
        self.package = build_package(HANDOFF, self.risk)

    def test_package_contains_all_required_review_sections(self):
        self.assertEqual(self.package["human_review"]["status"], "PENDING_REPLAN")
        self.assertFalse(self.package["safety"]["remediation_executed"])
        self.assertIn("validation_plan", self.package["candidates"][0])
        self.assertIn("rollback_plan", self.package["candidates"][0])
        self.assertIn("Risk factors", render_markdown(self.package))
        self.assertEqual(self.package["human_review"]["status"], "PENDING_REPLAN")


    def test_package_does_not_mark_ready_when_validation_blockers_remain(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        package = build_package(handoff, risk, evidence_catalog=EVIDENCE)
        self.assertFalse(package["human_review"]["approval_ready"])
        self.assertEqual(package["human_review"]["status"], "PENDING_VALIDATION")
        self.assertTrue(package["human_review"]["blockers"])
        self.assertIn("PENDING_VALIDATION", render_markdown(package))

    def test_approve_records_only_a_human_decision(self):
        safe_handoff = copy.deepcopy(HANDOFF)
        safe_candidate = safe_handoff["candidates"][0]
        safe_candidate.update({"assumptions": [], "needed": [], "preconditions": [], "reversible": True})
        safe_candidate["validation"].update({"method": "observed", "integrity": "pass", "regressions": 0})
        safe_risk = assess_recommendations(safe_handoff, evidence_catalog=EVIDENCE)
        with tempfile.TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "audit.jsonl")
            decision = record_decision(safe_handoff, safe_risk, action="approve", reviewer="engineer-1", comments="Reviewed", ledger_path=ledger)
            self.assertFalse(decision["execution_authorized"])
            self.assertFalse(decision["remediation_executed"])
            self.assertTrue(verify_decision_current(decision, safe_handoff, safe_risk))
            self.assertEqual(len(Path(ledger).read_text().splitlines()), 1)

    def test_approve_is_blocked_until_risk_feedback_is_consumed(self):
        with self.assertRaisesRegex(ValueError, "Risk feedback is pending"):
            record_decision(HANDOFF, self.risk, action="approve", reviewer="reviewer")


    def test_approve_is_blocked_when_validation_plan_has_blockers_even_after_feedback(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "reversible": True})
        candidate["validation"].update({"method": "observed", "feasible": True,
                                        "integrity": "unknown", "regressions": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        with self.assertRaisesRegex(ValueError, "Validation blockers remain unresolved"):
            record_decision(handoff, risk, action="approve", reviewer="reviewer")

    def test_approve_is_blocked_for_critical_risk_even_after_feedback(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "reversible": True})
        candidate["strategy"] = "Disable TLS certificate verification"
        candidate["change"] = "Disable TLS certificate verification in production"
        candidate["validation"].update({"method": "observed", "feasible": True,
                                        "integrity": "pass", "regressions": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        with self.assertRaisesRegex(ValueError, "disqualified"):
            record_decision(handoff, risk, action="approve", reviewer="reviewer")

    def test_reject_and_request_investigation_are_available(self):
        for action in ("reject", "request_investigation"):
            d = record_decision(HANDOFF, self.risk, action=action, reviewer="reviewer")
            self.assertEqual(d["action"], action)
            self.assertFalse(d["writes_performed"])

    def test_stale_review_is_invalidated(self):
        d = record_decision(HANDOFF, self.risk, action="reject", reviewer="reviewer")
        changed = dict(HANDOFF, revision="c" * 64)
        self.assertFalse(verify_decision_current(d, changed, self.risk))

    def test_dashboard_is_self_contained_and_has_three_actions(self):
        html = render_dashboard(self.package)
        self.assertIn("Approve recommendation", html)
        self.assertIn("Reject recommendation", html)
        self.assertIn("Request further investigation", html)
        self.assertIn("approval does not execute remediation", html.lower())

    def test_untrusted_candidate_text_is_inert_in_dashboard_and_markdown(self):
        hostile = copy.deepcopy(HANDOFF)
        hostile["candidates"][0]["strategy"] = "</script><script>alert(1)</script>\n# injected heading"
        hostile["candidates"][0]["rationale"] = "[click](javascript:alert(1))"
        risk = assess_recommendations(hostile, evidence_catalog=EVIDENCE)
        package = build_package(hostile, risk)
        html = render_dashboard(package)
        markdown = render_markdown(package)
        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertNotIn("\n# injected heading", markdown)
        self.assertIn("\\# injected heading", markdown)


    def test_contradictions_are_visible_in_markdown_and_dashboard(self):
        hostile = copy.deepcopy(HANDOFF)
        hostile["contradictions"] = ["Metrics report recovery but logs report ongoing failures"]
        risk = assess_recommendations(hostile, evidence_catalog=EVIDENCE)
        package = build_package(hostile, risk, evidence_catalog=EVIDENCE)
        markdown = render_markdown(package)
        html = render_dashboard(package)
        self.assertIn("Contradictory findings", markdown)
        self.assertIn("Metrics report recovery but logs report ongoing failures", markdown)
        self.assertIn("Incident contradictions", html)
        self.assertIn("P.incident.contradictions", html)

    def test_untrusted_contradiction_text_is_inert_in_dashboard(self):
        hostile = copy.deepcopy(HANDOFF)
        hostile["contradictions"] = ["</script><script>alert(1)</script>"]
        risk = assess_recommendations(hostile, evidence_catalog=EVIDENCE)
        package = build_package(hostile, risk, evidence_catalog=EVIDENCE)
        html = render_dashboard(package)
        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertIn("\\u003c/script\\u003e", html)

    def test_disqualified_candidate_cannot_be_approved_after_feedback_marker(self):
        contradictory = copy.deepcopy(HANDOFF)
        contradictory["contradictions"] = ["Metrics and logs conflict about recovery state"]
        contradictory["risk_feedback"] = {"consumed": True}
        risk = assess_recommendations(contradictory, evidence_catalog=EVIDENCE)
        with self.assertRaisesRegex(ValueError, "disqualified"):
            record_decision(contradictory, risk, action="approve", reviewer="reviewer")

    def test_unresolved_citation_blocks_risk_package_and_approval(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "preconditions": [], "reversible": True})
        candidate["evidence_refs"] = ["EV-001", "FAKE-EV-999"]
        candidate["validation"].update({"method": "observed", "feasible": True,
                                         "integrity": "pass", "regressions": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        assessment = risk["assessments"][0]
        self.assertEqual(assessment["unresolved_evidence_refs"], ["FAKE-EV-999"])
        self.assertTrue(assessment["disqualify_recommendation"])

        package = build_package(handoff, risk, evidence_catalog=EVIDENCE)
        self.assertFalse(package["human_review"]["approval_ready"])
        self.assertTrue(any("FAKE-EV-999" in b for b in package["human_review"]["blockers"]))
        self.assertIn("FAKE-EV-999", render_markdown(package))

        with self.assertRaisesRegex(ValueError, "unresolved evidence references"):
            record_decision(handoff, risk, action="approve", reviewer="reviewer")

    def test_partially_resolved_citations_also_block_approval(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "preconditions": [], "reversible": True})
        candidate["risk_refs"] = ["EV-002", "FAKE-RISK-404"]
        candidate["validation"].update({"method": "observed", "feasible": True,
                                         "integrity": "pass", "regressions": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        package = build_package(handoff, risk, evidence_catalog=EVIDENCE)
        self.assertFalse(package["human_review"]["approval_ready"])
        with self.assertRaisesRegex(ValueError, "unresolved evidence references"):
            record_decision(handoff, risk, action="approve", reviewer="reviewer")


    def test_assessment_digest_detects_handoff_content_changes_with_same_revision(self):
        from level2.risk.risk_analyzer import build_risk_feedback
        changed = copy.deepcopy(HANDOFF)
        changed["summary"] = changed["summary"] + " altered after assessment"
        with self.assertRaisesRegex(ValueError, "handoff content"):
            build_risk_feedback(changed, self.risk)

    def test_decision_binding_includes_selected_candidate_and_assessment_digest(self):
        from level2.approval.approval_workflow import review_binding
        binding = review_binding(HANDOFF, self.risk)
        self.assertEqual(binding["selected_id"], HANDOFF["selected_id"])
        self.assertEqual(binding["assessment_digest"], self.package["assessment_digest"])
        self.assertEqual(binding["assessment_version"], self.risk["assessment_version"])

    def test_preconditions_require_exact_human_confirmation(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "preconditions": ["Confirm the maintenance window."],
                          "reversible": True})
        candidate["validation"].update({"method": "observed", "feasible": True,
                                        "integrity": "pass", "regressions": 0,
                                        "duplicates": 0, "unintended": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        with self.assertRaisesRegex(ValueError, "Validation blockers"):
            record_decision(handoff, risk, action="approve", reviewer="reviewer")
        with self.assertRaisesRegex(ValueError, "exact preconditions"):
            record_decision(handoff, risk, action="approve", reviewer="reviewer",
                            confirmed=["Confirm a different maintenance window."])
        decision = record_decision(handoff, risk, action="approve", reviewer="reviewer",
                                   confirmed=["Confirm the maintenance window."])
        self.assertEqual(decision["confirmed_preconditions"], ["Confirm the maintenance window."])
        self.assertTrue(verify_decision_current(decision, handoff, risk))

    def test_dashboard_allows_precondition_confirmation_when_only_human_checks_remain(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "preconditions": ["Confirm the maintenance window."],
                          "reversible": True})
        candidate["validation"].update({"method": "observed", "feasible": True,
                                        "integrity": "pass", "regressions": 0,
                                        "duplicates": 0, "unintended": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        package = build_package(handoff, risk, evidence_catalog=EVIDENCE)
        self.assertTrue(package["human_review"]["can_confirm"])
        self.assertFalse(package["human_review"]["approval_ready"])
        html = render_dashboard(package)
        self.assertIn("Confirm every listed precondition", html)
        self.assertIn("P.human_review.can_confirm", html)

    def test_explicitly_invalidated_decision_is_never_current(self):
        decision = record_decision(HANDOFF, self.risk, action="reject", reviewer="reviewer")
        decision["current"] = False
        self.assertFalse(verify_decision_current(decision, HANDOFF, self.risk))

    def test_dashboard_exports_backend_verifiable_decision_draft_binding(self):
        html = render_dashboard(self.package)
        self.assertIn("selected_id:P.recommendation_state.selected_id", html)
        self.assertIn("assessment_digest:P.assessment_digest", html)
        self.assertIn("DRAFT_NOT_VERIFIED", html)
        self.assertIn("not been verified or recorded by the Python approval workflow", html)

    def test_package_rejects_stale_risk_assessment(self):
        stale = dict(self.risk, revision="c" * 64)
        with self.assertRaises(ValueError):
            build_package(HANDOFF, stale)


    def _dashboard_draft(self, handoff=None, risk=None, action="reject", reviewer="reviewer"):
        handoff = copy.deepcopy(handoff if handoff is not None else HANDOFF)
        risk = risk if risk is not None else assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        package = build_package(handoff, risk, evidence_catalog=EVIDENCE)
        binding = review_binding(handoff, risk)
        from datetime import datetime, timezone
        return {
            "package_version": "tracepilot-approval/1.0",
            "binding": binding,
            "selected_id": handoff["selected_id"],
            "evidence_refs": handoff.get("evidence_refs", []),
            "confirmed_preconditions": (next((c.get("preconditions", []) for c in handoff.get("candidates", []) if c.get("id") == handoff.get("selected_id")), []) if action == "approve" else []),
            "assessment_version": risk["assessment_version"],
            "assessment_digest": package["assessment_digest"],
            "action": action,
            "reviewer": reviewer,
            "comments": "Reviewed locally",
            "decided_at": datetime.now(timezone.utc).isoformat(),
            "decision_status": "DRAFT_NOT_VERIFIED",
            "execution_authorized": False,
            "remediation_executed": False,
            "writes_performed": False,
        }

    def test_dashboard_draft_import_records_reject_and_investigation(self):
        for action in ("reject", "request_investigation"):
            draft = self._dashboard_draft(action=action)
            with tempfile.TemporaryDirectory() as tmp:
                ledger = Path(tmp) / "decisions.jsonl"
                decision = import_decision_draft(draft, HANDOFF, self.risk, ledger_path=ledger)
                self.assertEqual(decision["action"], action)
                self.assertEqual(decision["source_draft_status"], "DRAFT_NOT_VERIFIED")
                self.assertFalse(decision["execution_authorized"])
                self.assertFalse(decision["remediation_executed"])
                self.assertFalse(decision["writes_performed"])
                self.assertEqual(len(ledger.read_text(encoding="utf-8").splitlines()), 1)

    def test_dashboard_draft_import_rejects_modified_binding(self):
        draft = self._dashboard_draft()
        draft["binding"]["revision"] = "tampered"
        with self.assertRaisesRegex(ValueError, "binding is stale or has been modified"):
            import_decision_draft(draft, HANDOFF, self.risk)

    def test_dashboard_draft_import_rejects_stale_handoff(self):
        draft = self._dashboard_draft()
        changed = copy.deepcopy(HANDOFF)
        changed["summary"] += " changed"
        changed_risk = assess_recommendations(changed, evidence_catalog=EVIDENCE)
        with self.assertRaisesRegex(ValueError, "binding is stale or has been modified"):
            import_decision_draft(draft, changed, changed_risk)

    def test_dashboard_draft_import_rejects_missing_reviewer_and_unsafe_flags(self):
        draft = self._dashboard_draft(reviewer=" ")
        with self.assertRaisesRegex(ValueError, "reviewer identity"):
            import_decision_draft(draft, HANDOFF, self.risk)
        draft = self._dashboard_draft()
        draft["writes_performed"] = True
        with self.assertRaisesRegex(ValueError, "writes_performed must be false"):
            import_decision_draft(draft, HANDOFF, self.risk)

    def test_dashboard_draft_import_rejects_invalid_action_and_extra_fields(self):
        draft = self._dashboard_draft()
        draft["action"] = "execute"
        with self.assertRaisesRegex(ValueError, "action is invalid"):
            import_decision_draft(draft, HANDOFF, self.risk)
        draft = self._dashboard_draft()
        draft["untrusted_extra"] = "unexpected"
        with self.assertRaisesRegex(ValueError, "fields do not match"):
            import_decision_draft(draft, HANDOFF, self.risk)

    def test_dashboard_approval_draft_import_records_only_after_all_gates_pass(self):
        handoff = copy.deepcopy(HANDOFF)
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "preconditions": [], "reversible": True})
        candidate["validation"].update({"method": "observed", "integrity": "pass", "regressions": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        draft = self._dashboard_draft(handoff, risk, action="approve")
        decision = import_decision_draft(draft, handoff, risk)
        self.assertEqual(decision["action"], "approve")
        self.assertFalse(decision["execution_authorized"])
        self.assertFalse(decision["remediation_executed"])
        self.assertFalse(decision["writes_performed"])
        self.assertTrue(verify_decision_current(decision, handoff, risk))

    def test_dashboard_approval_draft_still_obeys_critical_risk_gate(self):
        draft = self._dashboard_draft(action="approve")
        with self.assertRaises(ValueError):
            import_decision_draft(draft, HANDOFF, self.risk)

    def test_dashboard_draft_import_requires_exact_confirmed_preconditions(self):
        handoff = copy.deepcopy(HANDOFF)
        handoff["risk_feedback"] = {"consumed": True}
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "preconditions": ["Confirm the maintenance window."], "reversible": True})
        candidate["validation"].update({"method": "observed", "integrity": "pass", "regressions": 0, "duplicates": 0, "unintended": 0})
        risk = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        draft = self._dashboard_draft(handoff, risk, action="approve")
        draft["confirmed_preconditions"] = ["Confirm another window."]
        with self.assertRaisesRegex(ValueError, "exact current precondition confirmations"):
            import_decision_draft(draft, handoff, risk)

if __name__ == "__main__": unittest.main()
