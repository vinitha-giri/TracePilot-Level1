import json, threading, unittest
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
import signature
from agentic import investigate
from evaluate_cases import evaluate
from ops_center import SCENARIOS, Handler
from report import render

class UnifiedTests(unittest.TestCase):
    def test_one_result_across_case_matrix(self):
        expected = {"fault": "VERIFIED", "unknown": "UNKNOWN", "normal": "NO_ANOMALY", "conflict": "PROBABLE"}
        for name, state in SCENARIOS.items():
            for case, outcome in expected.items():
                with self.subTest(name=name, case=case):
                    r = investigate(name, dict(state), case=case)
                    self.assertEqual((r["outcome"], r["assessment"]["outcome"]), (outcome, outcome))
                    self.assertEqual(r["status"] == "VERIFIED", outcome == "VERIFIED")
                    self.assertEqual(r["diagnosis"] is None, outcome != "VERIFIED")
                    self.assertIn(outcome, render(state, r))

    def test_every_endpoint_agrees_over_http(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def get(path):
            with urlopen(f"http://127.0.0.1:{server.server_port}{path}") as r:
                return json.load(r)
        for name in SCENARIOS:
            for case in ("fault", "unknown", "normal", "conflict", "missing"):
                with self.subTest(name=name, case=case):
                    q = f"?scenario={name}&case={case}"
                    a = get("/api/investigation" + q)["outcome"]
                    self.assertEqual(a, get("/api/assess" + q)["outcome"])
                    self.assertEqual(a, get("/api/report" + q + "&format=json")["investigation"]["outcome"])
                    if case == "unknown":
                        self.assertEqual(a, "UNKNOWN")

    def test_withdrawal_recalculates(self):
        state = SCENARIOS["payment"]
        for ids, case in ((("E-104", "E-105"), "fault"), (("OBS-db_query_p95", "OBS-db_query_trace_share"), "unknown")):
            r = investigate("payment", dict(state), None, ids, case=case)
            self.assertNotEqual(r["outcome"], "VERIFIED" if case == "fault" else "UNKNOWN")
        r = investigate("deploy", dict(SCENARIOS["deploy"]), None, ("E-302",))
        self.assertEqual(r["outcome"], "INCONCLUSIVE")

    def test_evaluator_exposes_lookalike(self):
        with open("eval_cases_example.json") as f:
            result = evaluate(json.load(f))
        self.assertEqual(result["unknown_rejection_rate"], 1.0)

if __name__ == "__main__":
    unittest.main()
