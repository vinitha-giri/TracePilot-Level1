import json, unittest
from pathlib import Path
from evaluate_generic import build, evaluate
from generic_investigator import investigate_bundle
from interpret import interpret

HERE = Path(__file__).resolve().parents[2] / "examples"
load = lambda name: json.loads((HERE / name).read_text(encoding="utf-8"))

class InterpretationTests(unittest.TestCase):
    def test_labels(self):
        for text, label in (("If the API returns 503 we would fail over", "hypothetical"),
                            ("The outage was resolved", "historical_or_resolved"),
                            ("Certificate renewal completed before the old one expired", "prevented"),
                            ("Retry policy for HTTP 429 responses reviewed and approved", "mention"),
                            ("Database timeout setting raised to thirty seconds", "mention"),
                            ("The doc example says 'connection refused by host'", "quoted"),
                            ("Database connection timed out", "reports_failure"),
                            ('ERROR: relation "orders" does not exist', "reports_failure"),
                            ("Yesterday's timeout is still happening", "reports_failure"),
                            ("The alert rule was reviewed; login was rejected", "reports_failure")):
            with self.subTest(text=text):
                self.assertEqual(interpret(text)[0], label)

    def test_real_failures_are_not_discarded(self):
        for text in ("Access denied by bucket policy", "Host name could not be resolved", "Firewall rule prevented the database connection",
                     "CREATE TABLE IF NOT EXISTS failed: permission denied", "Errors on the checkout page since the rollout",
                     'Query failed with message "permission denied for table orders"', "Worker would not start: out of memory"):
            with self.subTest(text=text):
                self.assertEqual(interpret(text)[0], "reports_failure")

    def test_calm_unrelated_metric_is_not_recovery(self):
        bundle = build({"id": "t", "logs": [["svc", 2, "Vendor API returned HTTP 429"]], "metrics": [["svc", 8, 1, 1]]})
        bundle["sources"]["metrics"][0]["name"] = "cpu_percent"
        self.assertEqual(investigate_bundle(bundle)["explanation"]["rejected_evidence"], [])

    def test_development_cases(self):
        out = evaluate(load("adversarial_dev.json"))
        self.assertEqual((out["clear_incident_recall"], out["benign_false_positive_rate"]), (1.0, 0.0))
        self.assertEqual(evaluate(load("benign_fresh.json"))["benign_false_positive_rate"], 0.0)

    def test_rejection_is_explained(self):
        result = investigate_bundle(build({"id": "t", "logs": [["svc", 5, "Error budget review meeting moved"]]}))
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(result["explanation"]["rejected_evidence"][0]["reason"], "interpreted_as_mention")
        self.assertIn("Needed: a record stating an observed failure", " ".join(result["missing_evidence"]))

if __name__ == "__main__":
    unittest.main()
