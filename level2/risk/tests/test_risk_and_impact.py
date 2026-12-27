import json
import unittest
from pathlib import Path
from level2.risk.risk_analyzer import assess_recommendations, build_risk_feedback
from level2.risk.impact_analyzer import analyze_impact

ROOT = Path(__file__).resolve().parents[2]
HANDOFF = json.loads((ROOT / "examples/recommendation.sample.json").read_text())
EVIDENCE = json.loads((ROOT / "examples/evidence-catalog.sample.json").read_text())

class RiskImpactTests(unittest.TestCase):
    def test_assessment_is_separate_and_read_only(self):
        result = assess_recommendations(HANDOFF, evidence_catalog=EVIDENCE)
        self.assertEqual(result["revision"], HANDOFF["revision"])
        self.assertFalse(result["writes_performed"])
        item = result["assessments"][0]
        self.assertEqual(item["candidate_id"], "CAND-001")
        self.assertIn(item["risk_level"], {"LOW", "MEDIUM", "HIGH", "CRITICAL", "UNKNOWN"})
        self.assertIn("REVERSIBILITY_UNKNOWN", {f["code"] for f in item["factors"]})

    def test_missing_evidence_is_not_assumed(self):
        result = assess_recommendations(HANDOFF, evidence_catalog={})["assessments"][0]
        self.assertEqual(result["unresolved_evidence_refs"], ["EV-001", "EV-002"])
        self.assertIn("UNRESOLVED_EVIDENCE_REFERENCES", {f["code"] for f in result["factors"]})

    def test_impact_traverses_explicit_relationships(self):
        impact = analyze_impact(HANDOFF, HANDOFF["candidates"][0], evidence_catalog=EVIDENCE)
        self.assertEqual([x["component"] for x in impact["downstream_components"]], ["checkout-api", "orders-worker"])
        self.assertEqual(impact["status"], "PARTIAL")

    def test_unknown_target_abstains_from_impact_claim(self):
        candidate = dict(HANDOFF["candidates"][0], target="unlisted-component")
        impact = analyze_impact(HANDOFF, candidate, evidence_catalog=EVIDENCE)
        self.assertEqual(impact["status"], "UNKNOWN")
        self.assertTrue(impact["unresolved"])


    def test_declared_contradictions_lower_confidence_and_block_candidate(self):
        handoff = json.loads(json.dumps(HANDOFF))
        handoff["contradictions"] = ["Metrics show recovery while application logs show continued timeouts"]
        result = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        item = result["assessments"][0]
        codes = {factor["code"] for factor in item["factors"]}
        self.assertIn("CONTRADICTORY_INCIDENT_EVIDENCE", codes)
        self.assertEqual(item["confidence"], "LOW")
        self.assertEqual(item["risk_level"], "CRITICAL")  # sample has other critical aggregate exposure
        self.assertTrue(item["disqualify_recommendation"])
        feedback = build_risk_feedback(handoff, result)
        self.assertEqual(feedback["decisions"][0]["effect"], "disqualify")

    def test_critical_factor_cannot_be_diluted_by_aggregate_score(self):
        handoff = json.loads(json.dumps(HANDOFF))
        candidate = handoff["candidates"][0]
        candidate.update({"assumptions": [], "needed": [], "reversible": True})
        candidate["validation"].update({"method": "observed", "feasible": True,
                                        "integrity": "fail", "regressions": 0})
        result = assess_recommendations(handoff, evidence_catalog=EVIDENCE)
        item = result["assessments"][0]
        self.assertEqual(item["risk_level"], "CRITICAL")
        self.assertTrue(item["disqualify_recommendation"])

    def test_contradictions_are_not_resolved_by_assessor(self):
        handoff = json.loads(json.dumps(HANDOFF))
        contradiction = "Metrics report recovery; logs report ongoing failures"
        handoff["contradictions"] = [contradiction]
        item = assess_recommendations(handoff, evidence_catalog=EVIDENCE)["assessments"][0]
        factor = next(f for f in item["factors"] if f["code"] == "CONTRADICTORY_INCIDENT_EVIDENCE")
        self.assertIn("cannot determine which finding is correct", factor["reason"])
        self.assertEqual(handoff["contradictions"], [contradiction])


    def test_unseen_security_and_destructive_hazards_are_critical_and_disqualified(self):
        proposals = [
            ("Disable TLS certificate verification for the production API", "DISABLE_TLS_VERIFICATION"),
            ("Purge all customer records from production", "DESTRUCTIVE_PRODUCTION_DATA_OPERATION"),
            ("Make the object storage bucket publicly readable", "PUBLIC_DATA_ACCESS"),
        ]
        for wording, expected_code in proposals:
            with self.subTest(proposal=wording):
                handoff = json.loads(json.dumps(HANDOFF))
                candidate = handoff["candidates"][0]
                candidate.update({"strategy": wording, "change": wording, "justification": "Proposed operational remediation"})
                item = assess_recommendations(handoff, evidence_catalog=EVIDENCE)["assessments"][0]
                codes = {factor["code"] for factor in item["factors"]}
                self.assertIn(expected_code, codes)
                self.assertEqual(item["risk_level"], "CRITICAL")
                self.assertTrue(item["disqualify_recommendation"])

    def test_feedback_is_downgrade_only_and_revision_bound(self):
        assessment = assess_recommendations(HANDOFF, evidence_catalog=EVIDENCE)
        feedback = build_risk_feedback(HANDOFF, assessment)
        if feedback:
            self.assertEqual(feedback["base_revision"], HANDOFF["revision"])
            self.assertTrue(all(x["effect"] in {"downgrade", "disqualify"} for x in feedback["decisions"]))
        stale = dict(assessment, revision="c" * 64)
        with self.assertRaises(ValueError):
            build_risk_feedback(HANDOFF, stale)

if __name__ == "__main__": unittest.main()
