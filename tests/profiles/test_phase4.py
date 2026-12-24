import ast, http.client, json, threading, unittest
from pathlib import Path
from urllib.request import urlopen
from http.server import ThreadingHTTPServer
import holdout_benchmark, otel_adapter as otel
from agentic import RULES, investigate
from calibration import audit
from ops_center import Handler, SCENARIOS

TOKEN = "test-token-0123456789"

def payload(metric=None, attributes=()):
    metric = metric or {"name": "latency", "unit": "ms", "gauge": {"dataPoints": [
        {"asDouble": 12.5, "timeUnixNano": "2", "attributes": list(attributes)}]}}
    return {"resourceMetrics": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "api"}}]},
                                 "scopeMetrics": [{"metrics": [metric]}]}]}

def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server

class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.store = otel.MetricStore()
        self.server = serve(otel.make_receiver(port=0, token=TOKEN, store=self.store))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def send(self, body=None, method="POST", path="/v1/metrics", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(conn.close)
        base = {"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN}
        base.update({k.replace("_", "-"): v for k, v in headers.items()})
        conn.request(method, path, json.dumps(payload()).encode() if body is None else body, base)
        response = conn.getresponse()
        response.read()
        return response.status

    def test_accepts_valid_metrics(self):
        self.assertEqual(self.send(), 200)
        self.assertEqual(self.store.snapshot()["series"][0]["value"], 12.5)

    def test_rejections_store_nothing(self):
        cases = [(401, {"Authorization": "Bearer wrong"}), (415, {"Content_Type": "application/x-protobuf"}),
                 (415, {"Content_Encoding": "gzip"}), (403, {"Origin": "http://evil.example"}),
                 (403, {"Host": "evil.example"}), (413, {"Content_Length": str(otel.MAX_BODY + 1), "body": b""}),
                 (400, {"body": b"{bad"}), (400, {"body": b"[" * 100000}), (404, {"path": "/v1/logs"})]
        for status, kwargs in cases:
            with self.subTest(status=status, kwargs=list(kwargs)):
                self.assertEqual(self.send(**kwargs), status)
        for method in ("GET", "PUT", "DELETE", "OPTIONS"):
            self.assertEqual(self.send(method=method), 501)
        self.assertEqual(self.store.snapshot()["series_count"], 0)

    def test_public_binding_needs_token(self):
        with self.assertRaises(ValueError):
            otel.make_receiver("0.0.0.0", 0, token="")

class ParsingTests(unittest.TestCase):
    def parse(self, obj):
        return otel.parse_metrics(json.dumps(obj).encode())

    def test_integer_string_and_unsupported_types(self):
        points, rejected = self.parse(payload({"name": "n", "sum": {"dataPoints": [{"asInt": "7"}, {"asDouble": "NaN"}]}}))
        self.assertEqual((points[0]["value"], rejected), (7.0, 1))
        self.assertEqual(self.parse(payload({"name": "h", "histogram": {"dataPoints": [{}]}})), ([], 1))

    def test_malformed_and_oversized(self):
        for bad in ([], {}, {"resourceMetrics": {}}, {"resourceMetrics": [1]},
                    payload({"name": "n", "gauge": {"dataPoints": [{}] * (otel.MAX_POINTS + 1)}})):
            with self.assertRaises(ValueError):
                self.parse(bad)
        with self.assertRaises(ValueError):
            otel.parse_metrics(b'{"resourceMetrics": NaN}')

    def test_attribute_values_not_retained_and_series_bounded(self):
        points, _ = self.parse(payload(attributes=[{"key": "password", "value": {"stringValue": "hunter2"}}]))
        self.assertNotIn("hunter2", json.dumps(points))
        store = otel.MetricStore()
        store.add([{**points[0], "series": str(i)} for i in range(otel.MAX_SERIES + 5)])
        self.assertEqual(store.snapshot()["series_count"], otel.MAX_SERIES)

class ReadOnlyTests(unittest.TestCase):
    def test_new_modules_have_no_outbound_or_process_imports(self):
        banned = {"urllib", "socket", "subprocess", "requests", "ftplib", "smtplib"}
        for name in ("otel_adapter.py", "calibration.py", "holdout_benchmark.py", "reasoning_planner.py"):
            tree = ast.parse((Path(__file__).resolve().parents[2] / name).read_text(encoding="utf8"))
            found = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            found |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
            self.assertFalse(found & banned, name)
            self.assertNotIn("http.client", (Path(__file__).resolve().parents[2] / name).read_text(encoding="utf8"))

    def test_dashboard_endpoints_and_otlp_isolation(self):
        server = serve(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        with urlopen(base + "/") as r:
            self.assertIn(b"TracePilot", r.read())
        paths = ["/api/health", "/api/otlp/metrics", "/api/calibration"]
        paths += [f"/api/{p}?scenario={s}" for s in SCENARIOS
                  for p in ("state", "events", "investigation", "live-investigation", "telemetry/stream")]
        for path in paths:
            with self.subTest(path=path), urlopen(base + path) as r:
                self.assertEqual(r.status, 200)
                json.load(r)
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        self.addCleanup(conn.close)
        conn.request("POST", "/v1/metrics")
        self.assertEqual(conn.getresponse().status, 405)

class CalibrationTests(unittest.TestCase):
    def test_known_values(self):
        result = audit([(0.8, 1), (0.8, 0), (1.0, 1)])
        self.assertAlmostEqual(result["brier_score"], 0.2267)
        self.assertAlmostEqual(result["ece"], 0.2)

    def test_empty_and_invalid(self):
        self.assertIsNone(audit([])["ece"])
        for bad in ((96, 1), (float("nan"), 1), (0.5, 2)):
            with self.assertRaises(ValueError):
                audit([bad])

    def test_audit_leaves_confidence_unchanged(self):
        state = SCENARIOS["payment"]
        before = investigate("payment", dict(state))
        rules = repr(RULES)
        holdout_benchmark.run(per_cell=5)
        after = investigate("payment", dict(state))
        for key in ("outcome", "confidence", "causes", "hypotheses"):
            self.assertEqual(after[key], before[key])
        self.assertEqual(repr(RULES), rules)

class BenchmarkTests(unittest.TestCase):
    def test_reproducible_and_seed_sensitive(self):
        first = holdout_benchmark.run(7, 10)
        self.assertEqual(first, holdout_benchmark.run(7, 10))
        self.assertNotEqual(first["sha256"], holdout_benchmark.run(8, 10)["sha256"])
        self.assertEqual(first["data"], "SYNTHETIC")

if __name__ == "__main__":
    unittest.main()
