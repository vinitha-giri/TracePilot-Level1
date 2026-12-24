import json, threading, time, unittest
from http.server import ThreadingHTTPServer
from urllib.request import urlopen, Request
import signature as s
from ops_center import Handler
from otel_adapter import STORE, make_receiver

def run(scenario, case):
    return s.assess(scenario, s.synthetic(scenario, case, 1000.0), 1000.0)

class SignatureTests(unittest.TestCase):
    def test_outcomes_per_scenario(self):
        for scenario in s.SERVICES:
            with self.subTest(scenario=scenario):
                self.assertEqual(run(scenario, "fault")["outcome"], "VERIFIED")
                self.assertEqual(run(scenario, "unknown")["outcome"], "UNKNOWN")
                self.assertNotEqual(run(scenario, "missing")["outcome"], "VERIFIED")

    def test_multiple_causes(self):
        self.assertEqual(len(run("deploy", "multiple")["causes"]), 2)

    def test_stale_future_unit_and_conflict_never_verify(self):
        for change in ({"time": 0.0}, {"time": 5000.0}, {"unit": "x"}):
            rows = [dict(o, **change) for o in s.synthetic("payment", "fault", 1000.0)]
            self.assertEqual(s.assess("payment", rows, 1000.0)["outcome"], "INCONCLUSIVE")
        rows = s.synthetic("payment", "fault", 1000.0)
        rows.append(dict(next(o for o in rows if o["name"] == "pool_utilization"), value=10))
        self.assertEqual(s.assess("payment", rows, 1000.0)["outcome"], "PROBABLE")

    def test_otlp_to_verdict_end_to_end(self):
        servers = [make_receiver(port=0, token=""), ThreadingHTTPServer(("127.0.0.1", 0), Handler)]
        for server in servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        self.addCleanup(STORE._series.clear)
        now = str(time.time_ns())
        metrics = [{"name": n, "unit": u, "gauge": {"dataPoints": [{"asDouble": v, "timeUnixNano": now}]}}
                   for n, u, v in (("api_latency_p95", "ms", 4000), ("pool_utilization", "%", 99), ("db_query_p95", "ms", 40), ("pool_acquire_trace_share", "%", 70))]
        body = {"resourceMetrics": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "payment-api"}}]},
                                     "scopeMetrics": [{"metrics": metrics}]}]}
        urlopen(Request(f"http://127.0.0.1:{servers[0].server_port}/v1/metrics", json.dumps(body).encode(),
                        {"Content-Type": "application/json"})).close()
        url = f"http://127.0.0.1:{servers[1].server_port}/api/assess?source=otlp"
        with urlopen(url) as r:
            result = json.load(r)
        self.assertEqual((result["outcome"], result["data"]), ("VERIFIED", ["otlp"]))
        with urlopen(url + "&format=html") as r:
            self.assertIn(b"otlp", r.read())

if __name__ == "__main__":
    unittest.main()
