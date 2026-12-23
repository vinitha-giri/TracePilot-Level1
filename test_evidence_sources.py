import json, os, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
import time
import prometheus, runs
from agentic import investigate
from evaluate_cases import evaluate
from ops_center import SCENARIOS
from report import render

VALUES = {"payment_api_latency_p95_ms": 4000, "payment_pool_utilization_percent": 99, "payment_db_query_p95_ms": 40,
          "payment_pool_acquire_trace_share": 71, "payment_db_query_trace_share": 4, "payment_fraud_trace_share": 3}

class Fake(BaseHTTPRequestHandler):
    mode, age = "ok", 0
    def log_message(self, *args): pass
    def do_GET(self):
        query = parse_qs(urlsplit(self.path).query)["query"][0]
        name = query.removeprefix("timestamp(").removesuffix(")")
        value = time.time() - Fake.age if query != name else VALUES[name]
        body = json.dumps({"status": "success", "data": {"resultType": "vector", "result": [{"metric": {}, "value": [0, str(value)]}]}}).encode()
        if Fake.mode == "bad": body = b"not json"
        if Fake.mode == "huge": body = b" " * (prometheus.MAX_BYTES + 1)
        self.send_response(302 if Fake.mode == "redirect" else 200)
        self.send_header("Location", "http://127.0.0.1:1/")
        self.end_headers()
        self.wfile.write(body)

class PrometheusTests(unittest.TestCase):
    def setUp(self):
        Fake.mode, Fake.age = "ok", 0
        server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.env = {"TRACEPILOT_PROMETHEUS_URL": f"http://127.0.0.1:{server.server_port}",
                    "TRACEPILOT_PROMETHEUS_QUERIES": "prometheus_queries.example.json"}

    def run_once(self):
        with patch.dict(os.environ, self.env):
            return runs.create("payment", SCENARIOS["payment"], source="prometheus")

    def test_same_engine_and_report(self):
        view = self.run_once()
        result = view["result"]
        self.assertEqual(result["outcome"], "VERIFIED")
        self.assertEqual(result["assessment"]["data"], ["prometheus"])
        self.assertIn("prometheus", render(view["state"], result))

    def test_failures_never_verify(self):
        for mode, age in (("bad", 0), ("huge", 0), ("redirect", 0), ("ok", 900)):
            Fake.mode, Fake.age = mode, age
            result = self.run_once()["result"]
            self.assertEqual(result["outcome"], "INCONCLUSIVE", mode)
            self.assertTrue(result["assessment"]["data_issues"])
            self.assertFalse(any(e["supports"] for e in result["evidence"]))

    def test_unconfigured_and_unsafe_urls_make_no_request(self):
        self.assertEqual(prometheus.fetch("payment", {})[1], ["prometheus: not configured"])
        for url in ("http://example.com", "file:///etc", "https://u:p@example.com"):
            env = dict(self.env, TRACEPILOT_PROMETHEUS_URL=url)
            with patch("prometheus._query") as query:
                self.assertEqual(prometheus.fetch("payment", env)[1], ["prometheus: invalid configuration"])
                query.assert_not_called()

class CaseFormatTests(unittest.TestCase):
    def case(self, **extra):
        readings = [{"metric": m, "value": v, "unit": u} for m, v, u in
                    (("api_latency_p95", 4000, "ms"), ("pool_utilization", 99, "%"), ("db_query_p95", 40, "ms"))]
        return dict({"scenario": "payment", "truth": [], "readings": readings}, **extra)

    def test_contradiction_bad_values_and_invalid_cases(self):
        conflict = self.case(expected_verdict=["PROBABLE", "INCONCLUSIVE"], category="contradictory")
        conflict["readings"].append({"metric": "pool_utilization", "value": 20, "unit": "%", "source": "second"})
        broken = self.case(expected_verdict="INCONCLUSIVE", category="missing")
        broken["readings"][0]["value"] = "oops"
        out = evaluate([conflict, broken, {"scenario": "nope"}, 5])
        self.assertEqual((out["cases"], len(out["invalid_cases"]), out["accuracy"]), (2, 2, 1.0))

    def test_false_verification_is_penalised(self):
        fooled = self.case(category="lookalike", expected_verdict="UNKNOWN")
        fooled["readings"].append({"metric": "pool_acquire_trace_share", "value": 70, "unit": "%"})
        out = evaluate([fooled])
        self.assertEqual((out["accuracy"], out["false_verification_rate"], out["unknown_rejection_rate"]), (0.0, 1.0, 0.0))
        self.assertEqual(out["confusion_matrix_expected_by_actual"]["UNKNOWN"]["VERIFIED"], 1)

if __name__ == "__main__":
    unittest.main()
