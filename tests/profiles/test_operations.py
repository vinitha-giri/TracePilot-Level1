import json, os, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen
import prometheus, runs
from ops_center import Handler, SCENARIOS

class OperationsTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(Handler.hits.clear)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def test_rate_limit_and_audit_omits_query(self):
        with tempfile.TemporaryDirectory() as folder:
            log = os.path.join(folder, "audit.log")
            with patch.dict(os.environ, {"TRACEPILOT_RATE_LIMIT": "2", "TRACEPILOT_AUDIT_LOG": log}):
                for _ in range(2):
                    urlopen(self.base + "/api/ready?secret=abc").close()
                with self.assertRaises(HTTPError) as caught:
                    urlopen(self.base + "/api/ready")
            self.assertEqual(caught.exception.code, 429)
            with open(log) as handle:
                text = handle.read()
        self.assertNotIn("abc", text)
        self.assertEqual(json.loads(text.splitlines()[-1])["status"], 429)

    def test_history_listing_and_retention(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"TRACEPILOT_HISTORY_DIR": folder, "TRACEPILOT_HISTORY_MAX": "2"}):
            for _ in range(3):
                runs.create("payment", SCENARIOS["payment"])
            self.assertEqual(len(os.listdir(folder)), 2)
            with urlopen(self.base + "/api/history") as response:
                self.assertTrue(json.load(response)["runs"])

    def test_unlisted_prometheus_host_is_not_contacted(self):
        env = {"TRACEPILOT_PROMETHEUS_URL": "https://example.com", "TRACEPILOT_PROMETHEUS_QUERIES": "prometheus_queries.example.json"}
        with patch("prometheus._query") as query:
            self.assertIn("ALLOWED_HOSTS", prometheus.fetch("payment", env)[1][0])
            query.assert_not_called()

if __name__ == "__main__":
    unittest.main()
