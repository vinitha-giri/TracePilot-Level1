import json, threading, time, unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen
from ops_center import Handler, SCENARIOS
from otel_adapter import STORE

class DashboardTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def get(self, path):
        with urlopen(self.base + path) as r:
            return json.load(r)

    def check(self, query):
        view = self.get("/api/dashboard?" + query)
        result = view["result"]
        report = self.get(f"/api/report?run={result['run_id']}&format=json")
        self.assertEqual(report["investigation"], result)
        with urlopen(f"{self.base}/api/report?run={result['run_id']}") as r:
            page = r.read().decode()
        self.assertIn(result["run_id"], page)
        self.assertIn(result["outcome"], page)
        return view

    def test_live_and_cases_match_reports(self):
        for name in SCENARIOS:
            outcomes = [self.check(f"scenario={name}&live=1")["result"]["outcome"] for _ in range(6)]
            self.assertEqual(outcomes[-1], "VERIFIED")
            for case in ("fault", "unknown", "normal", "conflict", "missing"):
                view = self.check(f"scenario={name}&case={case}")
                self.assertEqual(view["services"][0][0], view["state"]["service"])
                self.assertEqual([a["status"] for a in view["result"]["agents"]], ["COMPLETED"] * 5)
                self.assertTrue(all(a["duration_ms"] >= 0 and a["started_at"] for a in view["result"]["agents"]))

    def test_otlp_samples_reach_report_and_stored_run_is_stable(self):
        self.addCleanup(STORE._series.clear)
        STORE.add([{"series": n, "service": "payment-api", "name": n, "unit": u, "value": v, "time_unix_nano": str(time.time_ns())}
                   for n, u, v in (("api_latency_p95", "ms", 4000), ("pool_utilization", "%", 99), ("db_query_p95", "ms", 40), ("pool_acquire_trace_share", "%", 70))])
        first = self.check("scenario=payment&source=otlp")["result"]
        self.assertEqual(first["outcome"], "VERIFIED")
        STORE._series.clear()
        again = self.get(f"/api/report?run={first['run_id']}&format=json")["investigation"]
        self.assertEqual(again, first)

    def test_bad_requests(self):
        for path, code in (("/api/report?run=nope", 404), ("/api/dashboard?scenario=x", 400), ("/api/dashboard?case=x", 400)):
            with self.assertRaises(HTTPError) as cm:
                urlopen(self.base + path)
            self.assertEqual(cm.exception.code, code)

if __name__ == "__main__":
    unittest.main()
