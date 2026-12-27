import unittest

from level2.intelligence.fixtures import sample
from level2.intelligence.ranking import restrictions
from level2.integration.review_pipeline import run_review_pipeline
from level2.approval.approval_workflow import record_decision


class IntegratedReviewPipelineTests(unittest.TestCase):
    def test_critical_risk_feedback_is_consumed_before_human_review(self):
        result = run_review_pipeline(
            sample(3),
            planner_options={"incident_id": "integration-db", "investigation_id": "integration-db-1"},
        )
        feedback = result["risk_feedback"]
        self.assertIsNotNone(feedback)
        self.assertTrue(all(x["assessment_ref"].startswith("E-") for x in feedback["decisions"]))
        self.assertEqual(set(restrictions(result["initial_handoff"], feedback).values()), {"disqualify"})
        self.assertEqual(result["handoff"]["risk_feedback"], feedback)
        self.assertIsNone(result["handoff"]["selected_id"])
        self.assertTrue(all(c["disposition"] != "eligible" for c in result["handoff"]["candidates"]))
        self.assertTrue(result["read_only"])
        self.assertFalse(result["writes_performed"])
        self.assertFalse(result["remediation_executed"])

    def test_human_approval_cannot_bypass_pending_feedback(self):
        result = run_review_pipeline(
            sample(3),
            planner_options={"incident_id": "integration-db", "investigation_id": "integration-db-1"},
        )
        with self.assertRaises(ValueError):
            record_decision(result["initial_handoff"], result["initial_assessment"],
                            action="approve", reviewer="test-reviewer")

    def test_reject_and_investigation_remain_human_decisions(self):
        result = run_review_pipeline(
            sample(3),
            planner_options={"incident_id": "integration-db", "investigation_id": "integration-db-1"},
        )
        for action in ("reject", "request_investigation"):
            decision = record_decision(result["handoff"], result["assessment"],
                                       action=action, reviewer="test-reviewer")
            self.assertFalse(decision["execution_authorized"])
            self.assertFalse(decision["remediation_executed"])
            self.assertFalse(decision["writes_performed"])


if __name__ == "__main__":
    unittest.main()
