import unittest
import signature as s
from agentic import investigate
from ops_center import SCENARIOS
from report import render

def case(scenario, name="fault"):
    return s.synthetic(scenario, name, 1000.0)

def assess(rows, scenario="payment"):
    return s.assess(scenario, rows, 1000.0)

def with_(rows, name, **change):
    return [dict(o, **change) if o["name"] == name else o for o in rows]

class ReliabilityTests(unittest.TestCase):
    def test_lookalike_is_rejected_and_explained(self):
        for scenario in s.SERVICES:
            with self.subTest(scenario=scenario):
                result = investigate(scenario, dict(SCENARIOS[scenario]), case="lookalike")
                self.assertEqual(result["outcome"], "UNKNOWN")
                first = result["assessment"]["hypotheses"][0]
                self.assertIn("do not show this mechanism", first["explanation"])
                self.assertIn("do not show this mechanism", render(SCENARIOS[scenario], result))

    def test_metrics_alone_never_verify(self):
        for scenario, defs in s.CONFIRMERS.items():
            rows = [o for o in case(scenario) if o["name"] not in defs]
            self.assertEqual(assess(rows, scenario)["outcome"], "PROBABLE", scenario)

    def test_older_normal_sample_is_history_not_conflict(self):
        rows = case("payment")
        old = dict(next(o for o in rows if o["name"] == "pool_utilization"), value=40, time=800.0)
        self.assertEqual(assess(rows + [old])["outcome"], "VERIFIED")

    def test_bad_readings_are_excluded(self):
        for change, issue in (({"value": 900}, "out of range"), ({"value": -1}, "out of range"),
                              ({"time": float("nan")}, "invalid timestamp"), ({"time": 0.0}, "stale"),
                              ({"time": 2000.0}, "future"), ({"unit": "ratio"}, "unit mismatch")):
            with self.subTest(change=change):
                result = assess(with_(case("payment"), "pool_utilization", **change))
                self.assertEqual(result["outcome"], "PROBABLE")
                self.assertIn(issue, " ".join(result["data_issues"]))

    def test_contradictions_block_verification(self):
        rows = case("payment")
        other = dict(next(o for o in rows if o["name"] == "fraud_latency_p95"), value=900, source="second")
        untraced = [o for o in rows if o["name"] != "fraud_trace_share"]
        self.assertEqual(assess(untraced + [other])["outcome"], "PROBABLE")
        self.assertEqual(assess(with_(rows, "fraud_trace_share", value=80))["outcome"], "INCONCLUSIVE")

    def test_small_explained_share_is_only_probable(self):
        self.assertEqual(assess(with_(case("payment"), "pool_acquire_trace_share", value=30))["outcome"], "PROBABLE")

    def test_two_confirmed_causes(self):
        self.assertEqual(len(assess(case("deploy", "multiple"), "deploy")["causes"]), 2)

    def test_no_hypothesis_stays_verified_without_an_anomaly(self):
        result = assess(with_(case("payment"), "api_latency_p95", value=300))
        self.assertEqual(result["outcome"], "NO_ANOMALY")
        self.assertNotIn("VERIFIED", [h["status"] for h in result["hypotheses"]])

    def test_live_stream_still_verifies(self):
        import runs
        for scenario in s.SERVICES:
            for _ in range(6):
                view = runs.create(scenario, SCENARIOS[scenario], live=True)
            self.assertEqual(view["result"]["outcome"], "VERIFIED", scenario)

if __name__ == "__main__":
    unittest.main()
