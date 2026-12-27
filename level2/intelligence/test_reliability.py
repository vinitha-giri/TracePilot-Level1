"""Reliability regressions from review of the nine original scenarios."""
from unittest import TestCase

from . import plan
from .fixtures import joint, batch, sample
from .test_planner import pick, lookup, feedback


class Reliability(TestCase):
    def test_unknown_extra_categories_never_advance(self):
        report, policies = joint()
        result = plan(report, policies=policies)
        extension = lookup(result, "extend_filter")
        self.assertEqual(extension["disposition"], "investigate")
        self.assertNotEqual(extension["validation"]["confidence"], "high")
        self.assertIsNone(extension["rank"])

    def test_unseen_unapproved_category_blocks_even_perfect_counts(self):
        report, policies = batch("AB", "", {"A": 7}, {"A": 7}, "A")
        result = plan(report, policies=policies)
        self.assertNotEqual(lookup(result, "restore_filter")["disposition"], "eligible")
        self.assertEqual(pick(result), "extend_filter")

    def test_joint_confidences_are_explained(self):
        report, policies = joint()
        out = plan(report, policies=policies)
        self.assertEqual(out["diagnosis_confidence"], "low")
        self.assertEqual(out["recommendation_confidence"], "medium")
        self.assertIn("conditional", " ".join(out["uncertainty"]).lower())
        self.assertIn("business", " ".join(lookup(out, "combined")["limitations"]).lower())

    def test_withdraw_mapping(self):
        report, policies = joint()
        prior = plan(report, policies=policies)
        out = plan(report, previous=prior, policies=policies, withdraw=["region-policy"])
        self.assertIsNone(pick(out))
        self.assertIn(prior["selected_id"], out["invalidated_ids"])
        self.assertFalse(any(c["strategy"] in ("normalize", "combined") for c in out["candidates"]))

    def test_later_joint_period_supersedes_first_single_failure(self):
        from hashlib import sha256
        import json
        r = sample(2)
        old, first, last = [e["record"] for e in r["evidence"] if e["source"] == "runs"]
        rule = [e["record"] for e in r["evidence"] if e["source"] == "changes"][-1]
        rule["allowed"] = ["AU", "MYS"]
        last["dimensions"]["region"] = {"MY": 163, "AUS": 63}
        last["applied_filter"] = sha256(json.dumps(rule["allowed"]).encode()).hexdigest()[:12]
        policy = dict(id="prior-policy", run_id=first["id"], component=old["component"],
                      field="region", permitted=["MY", "AU"])
        out = plan(r, policies=[policy])
        self.assertTrue(any("Contributing" in step for step in out["decisions"]))
        self.assertEqual(lookup(out, "restore_filter")["disposition"], "diagnostic")
        self.assertIsNone(pick(out))

    def test_old_candidate_cannot_return_after_risk_feedback(self):
        out = plan(sample(2))
        self.assertIsNone(pick(out))
        self.assertEqual(lookup(out, "restore_filter")["disposition"], "diagnostic")
        first = lookup(out, "restore_filter")
        restriction = feedback(dict(out, selected_id=first["id"]), "downgrade")
        self.assertIsNone(pick(plan(sample(2), risk_feedback=restriction)))
