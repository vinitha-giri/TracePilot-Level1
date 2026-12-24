import json, os, tempfile, unittest
from unittest.mock import patch
import agents, runs
from ops_center import SCENARIOS
from report import render

def run(case="fault", key="deploy"):
    return runs.create(key, SCENARIOS[key], case)

def named(result, name):
    return next(r for r in result["agent_reports"] if r["agent"] == name)

class AgentTests(unittest.TestCase):
    def test_seven_reports_reach_the_report(self):
        view = run()
        self.assertEqual(len(view["result"]["agent_reports"]), 7)
        self.assertIn("Deployment and Configuration", render(view["state"], view["result"]))

    def test_later_release_is_rejected_as_trigger(self):
        report = named(run()["result"], "Deployment and Configuration")
        self.assertIn("synthetic later release", " ".join(report["rejected"]))
        self.assertNotIn("synthetic later release", " ".join(report["findings"]))

    def test_agent_failure_blocks_verification(self):
        with patch("agents.load_events", side_effect=OSError("secret/path")):
            result = run()["result"]
        self.assertEqual((result["outcome"], result["assessment"]["outcome"], result["causes"]), ("INCONCLUSIVE", "INCONCLUSIVE", []))
        self.assertNotIn("secret/path", json.dumps(result))

    def test_change_file_and_bad_timestamp(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "events.json")
            with open(path, "w") as handle:
                json.dump([{"service": "checkout-api", "type": "deployment", "description": "r1", "time": "yesterday"}], handle)
            with patch.dict(os.environ, {"TRACEPILOT_CHANGE_EVENTS": path}):
                events = agents.load_events("checkout-api", False, 1000)
        self.assertEqual(events[0]["source"], "change-file")
        self.assertIsNone(agents.load_events("checkout-api", False, 1000))


    def test_verification_separates_missing_from_conflicting_conditions(self):
        assessment = {"hypotheses": [
            {"cause": "Tax dependency failure", "status": "PROBABLE", "explanation": "conflicting reading",
             "conditions": [
                 {"condition": "tax_dependency_errors > 100", "state": "conflicting"},
                 {"condition": "tax_error_trace_share > 25", "state": "met"}]},
            {"cause": "Orders DB degradation", "status": "OPEN", "explanation": "no reading",
             "conditions": [{"condition": "orders_db_p95 > 250", "state": "missing"}]}
        ], "data_issues": []}
        # Exercise the same classification used by the Verification agent.
        missing, conflicting = agents._condition_statuses(assessment["hypotheses"])
        self.assertEqual(missing, ["orders_db_p95 > 250"])
        self.assertEqual(conflicting, ["tax_dependency_errors > 100"])
        self.assertNotIn("tax_dependency_errors > 100", missing)
        self.assertNotIn("orders_db_p95 > 250", conflicting)

    def test_unavailable_source_is_stated(self):
        result = run(key="payment")["result"]
        self.assertEqual(named(result, "Data Lineage")["status"], "UNAVAILABLE")
        self.assertFalse(result["investigation_complete"])

if __name__ == "__main__":
    unittest.main()
