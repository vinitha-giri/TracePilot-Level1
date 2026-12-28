"""Offline end-to-end checks across planning, restrictions, review and export."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from level2.approval.approval_package import render_markdown
from level2.approval.approval_workflow import record_decision, verify_decision_current
from level2.integration.desk import ReviewDesk, StaleReview
from level2.integration.export import render_html
from level2.integration.review_pipeline import review_frozen, run_review_pipeline
from level2.integration.sources import EXAMPLES, citations, example
from level2.intelligence import analyze
from level2.intelligence.assisted import run_synthetic
from level2.intelligence.experiments import scripted
from level2.intelligence.gemini import Session, token_coverage, totals
from tracepilot.providers import ResponseStatus


class DeskTests(unittest.TestCase):
    def setUp(self):
        self.desk = ReviewDesk()

    def open(self, case="joint"):
        return self.desk.handle(dict(op="open", key="example/" + case, hidden=""))

    def update(self, snap, op, **fields):
        return self.desk.handle(dict(op=op, key=snap["key"], version=snap["version"], **fields))

    def decide(self, snap, action="approve", confirmed=None):
        if confirmed is None:
            candidate = snap["package"]["selected_candidate"]
            confirmed = (
                candidate["recommendation"]["preconditions"] if candidate and action == "approve" else []
            )
        return self.update(snap, "decide", action=action, reviewer="operator-1", confirmed=confirmed)

    def test_complete_coverage_and_immutable_exports(self):
        for key in EXAMPLES:
            with self.subTest(key=key):
                snap = self.open(key)
                p = snap["package"]
                self.assertEqual(set(p["incident"]["evidence_refs"]), set(p["evidence_catalog"]))
                self.assertTrue(p["timeline"])
                self.assertEqual(p["timeline"], sorted(p["timeline"], key=lambda e: e["at"]))
                self.assertTrue(p["limitations"])
                self.assertEqual(p["planning_usage"]["external_calls"], 0)
                self.assertEqual(p["review_usage"]["mode"], "offline")
                self.assertFalse(p["safety"]["remediation_executed"])
                for entry in p["candidates"]:
                    self.assertTrue(entry["validation_plan"]["steps"])
                    self.assertTrue(entry["rollback_plan"]["recovery_steps"])
                    self.assertFalse(entry["risk_assessment"]["unresolved_evidence_refs"])
                    self.assertTrue(
                        set(entry["recommendation"]["evidence_refs"]) <= p["evidence_catalog"].keys()
                    )
                p["human_review"]["status"] = "forged"
                self.assertNotEqual(self.open(key)["package"]["human_review"]["status"], "forged")

    def test_configuration_needs_explicit_confirmation(self):
        snap = self.open("single")
        p = snap["package"]
        self.assertTrue(p["human_review"]["can_confirm"])
        self.assertFalse(p["human_review"]["approval_ready"])
        self.assertEqual(p["selected_candidate"]["recommendation"]["validation"]["predicted_rows"], 10)
        for bad in ([], ["whatever"], True):
            with self.assertRaises(ValueError):
                self.decide(snap, confirmed=bad)
        self.assertEqual(self.decide(snap)["package"]["human_review"]["status"], "APPROVED")

    def test_joint_risk_downgrade_and_impact(self):
        p = self.open()["package"]
        c = p["selected_candidate"]
        self.assertEqual(c["recommendation"]["strategy"], "combined")
        self.assertEqual(c["recommendation"]["validation"]["predicted_rows"], 120)
        self.assertEqual(c["recommendation"]["confidence"], "low")
        self.assertEqual(c["risk_assessment"]["risk_level"], "HIGH")
        self.assertEqual(c["downstream_impact"]["downstream_components"][0]["component"], "shipment_view")
        self.assertNotEqual(p["restrictions_applied"]["base_revision"], p["binding"]["revision"])
        self.assertEqual(
            {h["hypothesis_id"] for h in p["diagnosis"]["hypotheses"] if h["assessment"] == "supported"},
            {"configuration", "input_shift"},
        )

    def test_unsafe_full_recovery_never_approvable(self):
        snap = self.open("unsafe")
        candidate = next(
            c["recommendation"]
            for c in snap["package"]["candidates"]
            if c["recommendation"]["validation"]["predicted_rows"] == 10
        )
        self.assertEqual(candidate["validation"]["unintended"], 4)
        self.assertEqual(candidate["disposition"], "rejected")
        self.assertIsNone(snap["package"]["selected_candidate"])
        with self.assertRaises(ValueError):
            self.decide(snap)

    def test_pool_restrictions_preserve_queue_measurements(self):
        snap = self.open("pool")
        p = snap["package"]
        queue = p["measurements"]["queue"]
        self.assertEqual({v["intervention"]["timeouts"] for v in queue.values()}, {0, 93})
        self.assertTrue(all(v["observed_timeouts"] == 108 for v in queue.values()))
        self.assertIsNone(p["selected_candidate"])
        self.assertIn("disqualify", {d["effect"] for d in p["restrictions_applied"]["decisions"]})
        with self.assertRaises(ValueError):
            self.decide(snap)

    def test_changing_causes_retain_temporal_roles(self):
        p = self.open("changing")["package"]
        self.assertEqual([e["role"] for e in p["diagnosis"]["episodes"]], ["initiating", "sustaining"])
        self.assertNotEqual(p["diagnosis"]["episodes"][0]["causes"], p["diagnosis"]["episodes"][1]["causes"])
        self.assertFalse(p["human_review"]["can_confirm"])

    def test_false_alarm_unknown_and_unvalidated_sql(self):
        for key in ("false", "unknown", "sql"):
            snap = self.open(key)
            self.assertIsNone(snap["package"]["selected_candidate"])
            self.assertTrue(snap["package"]["recommendation_state"]["abstention"])
            with self.assertRaises(ValueError):
                self.decide(snap)
        self.assertIn("False alarm", self.open("false")["package"]["recommendation_state"]["abstention"])
        self.assertIn("compiler-trace", self.open("sql")["package"]["evidence_catalog"])

    def test_withdraw_and_restore_never_revive_an_approval(self):
        approved = self.decide(self.open())
        updated = self.update(approved, "withdraw", ref="region-policy")
        p = updated["package"]
        self.assertIsNone(p["selected_candidate"])
        self.assertNotIn("region-policy", p["evidence_catalog"])
        self.assertFalse(p["history"][0]["current"])
        self.assertIn("invalidated_at", p["history"][0])
        self.assertTrue(p["invalidated_ids"])
        restored = self.update(updated, "restore")
        self.assertIsNone(restored["package"]["human_review"]["decision_at"])
        self.assertNotEqual(restored["version"], approved["version"])
        current = self.desk.reviews[restored["key"]].result
        self.assertFalse(
            verify_decision_current(
                restored["package"]["history"][0], current["handoff"], current["assessment"]
            )
        )
        with self.assertRaises(StaleReview):
            self.update(approved, "export")
        with self.assertRaises(StaleReview):
            self.decide(approved)
        self.assertEqual(len(self.decide(restored)["package"]["history"]), 2)

    def test_reject_and_request_close_the_revision(self):
        for key, action in (("joint", "reject"), ("single", "request_investigation")):
            snap = self.open(key)
            after = self.decide(snap, action)
            self.assertEqual(after["package"]["history"][0]["action"], action)
            for stale in (snap, after):
                with self.assertRaises(StaleReview):
                    self.decide(stale)

    def test_restore_does_not_bypass_a_rejection(self):
        rejected = self.decide(self.open(), "reject")
        removed = self.update(rejected, "withdraw", ref="region-policy")
        restored = self.update(removed, "restore")
        self.assertFalse(restored["package"]["human_review"]["can_confirm"])
        with self.assertRaises(ValueError):
            self.decide(restored)

    def test_atomic_compare_and_record(self):
        snap = self.open()

        def submit(action):
            try:
                self.decide(snap, action)
                return True
            except StaleReview:
                return False

        with ThreadPoolExecutor(4) as executor:
            self.assertEqual(sum(executor.map(submit, ["approve", "reject"] * 4)), 1)
        self.assertEqual(len(self.open()["package"]["history"]), 1)

    def test_bound_exports_and_escaped_markup(self):
        after = self.decide(self.open())
        p = self.update(after, "export")["package"]
        entry = p["history"][0]
        self.assertTrue(entry["decided_at"])
        self.assertEqual(entry["binding"]["assessment_digest"], p["assessment_digest"])
        self.assertEqual(entry["binding"]["revision"], p["binding"]["revision"])
        self.assertTrue(entry["confirmed_preconditions"])
        self.assertEqual(entry["evidence_refs"], p["incident"]["evidence_refs"])
        self.assertFalse(entry["execution_authorized"])
        self.assertFalse(entry["remediation_executed"])
        self.assertFalse(p["selected_candidate"]["validation_plan"]["required_before_approval"])
        self.assertEqual(json.loads(json.dumps(p)), p)
        p["title"] = "<script>alert(1)</script>"
        for output in (render_html(p), render_markdown(p)):
            for term in (
                "operator-1",
                "APPROVED",
                "Risk factors",
                "Rollback plan",
                "Incident timeline",
                "Diagnostic hypotheses",
                "Predicted rows 120",
                "region-policy",
            ):
                self.assertIn(term, output)
            self.assertNotIn("<script>", output)

    def test_stale_risk_or_changed_advice_cannot_reuse_decision(self):
        after = self.decide(self.open())
        result = self.desk.reviews[after["key"]].result
        h, risk = result["handoff"], result["assessment"]
        d = after["package"]["history"][0]
        self.assertTrue(verify_decision_current(d, h, risk))
        changed = deepcopy(h)
        changed["candidates"][0]["change"] = "Different advice"
        self.assertFalse(verify_decision_current(d, changed, risk))
        risk["assessments"][0]["risk_score"] += 1
        self.assertFalse(verify_decision_current(d, h, risk))
        with self.assertRaises(StaleReview):
            self.update(after, "export")
        self.assertFalse(self.open()["package"]["history"][0]["current"])

    def test_changed_regressions_block_even_with_confirmation(self):
        from level2.approval.validation_planner import build_validation_plan

        item = self.open("single")["package"]["selected_candidate"]["recommendation"]
        item["validation"]["regressions"] = 1
        plan = build_validation_plan({}, item, confirmed=item["preconditions"])
        self.assertTrue(plan["required_before_approval"])
        self.assertTrue(plan["hard_blockers"])

    def test_unresolved_citations_block_review(self):
        data = example("single")
        result = run_review_pipeline(data["report"], planner_options=data["options"])
        self.assertFalse(result["package"]["human_review"]["can_confirm"])
        with self.assertRaises(ValueError):
            record_decision(
                result["handoff"],
                result["assessment"],
                action="approve",
                reviewer="test",
                confirmed=["Confirm intended policy and batch identity."],
            )
        for key in ("needed", "risk_feedback", "selected_id"):
            with self.assertRaises(ValueError):
                self.desk.handle(dict(op="open", key="example/single", hidden="", **{key: []}))

    def test_expired_review_version_cannot_be_replayed(self):
        self.desk = ReviewDesk(limit=1)
        old = self.open()
        self.open("single")
        self.assertNotEqual(self.open()["version"], old["version"])
        with self.assertRaises(StaleReview):
            self.decide(old)


class FrozenTests(unittest.TestCase):
    def test_mock_assistance_is_not_called_during_risk_feedback(self):
        session = Session(2, transport=scripted)
        out, details = run_synthetic("pool", session)
        before = deepcopy(session.calls)
        self.assertEqual(len(before), 2)
        result = review_frozen(out, details, evidence_catalog=citations(example("pool")))
        self.assertEqual(before, session.calls)
        self.assertTrue(result["risk_feedback"])
        self.assertEqual(result["handoff"]["usage"]["model_attempts"], 2)
        self.assertEqual(result["handoff"]["usage"]["external_calls"], 0)
        self.assertIsNone(out["risk_feedback"])

    def test_changed_measurements_fail_closed(self):
        data = example("pool")
        out, details = analyze(data["report"], **data["options"])
        details["queue"].clear()
        with self.assertRaises(ValueError):
            review_frozen(out, details, evidence_catalog=citations(data))

    def test_mock_provider_failure_keeps_independent_screening(self):
        def fail(body):
            raise ResponseStatus(503)

        session = Session(2, transport=fail)
        out, details = run_synthetic("unsafe", session)
        result = review_frozen(out, details, evidence_catalog=citations(example("unsafe")))
        self.assertTrue(details["planning"]["fallback"])
        self.assertTrue(session.calls)
        self.assertTrue(all(c["status"] == "http_503" for c in session.calls))
        self.assertFalse(result["package"]["human_review"]["can_confirm"])
        self.assertIsNone(result["handoff"]["selected_id"])

    def test_unknown_tokens_are_distinct_from_zero(self):
        calls = [
            dict(input=11, output=3, total=14, thinking=None),
            dict(input=None, output=None, total=None, thinking=None),
        ]
        self.assertIsNone(totals(calls)["total"])
        self.assertEqual(token_coverage(calls)["total"], dict(known=14, reported=1, unknown=1))
        self.assertIsNone(token_coverage(calls)["thinking"]["known"])
        self.assertEqual(token_coverage([])["total"]["known"], 0)
