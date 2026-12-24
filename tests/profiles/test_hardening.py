import json, os, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import runs
from evaluate_cases import evaluate
from ops_center import Handler, SCENARIOS

TOKEN = "unit-test-token-123456"

class HardeningTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def status(self, path, **headers):
        try:
            with urlopen(Request(self.base + path, headers=headers)) as r:
                return r.status
        except HTTPError as error:
            return error.code

    def test_token_and_host(self):
        with patch.dict(os.environ, {"TRACEPILOT_API_TOKEN": TOKEN}):
            self.assertEqual(self.status("/api/dashboard"), 401)
            self.assertEqual(self.status("/api/dashboard", Authorization="Bearer wrong"), 401)
            self.assertEqual(self.status("/api/dashboard", Authorization="Bearer " + TOKEN), 200)
            self.assertEqual(self.status("/api/health"), 200)
        self.assertEqual(self.status("/", Host="evil.example"), 403)

    def test_history_survives_restart(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"TRACEPILOT_HISTORY_DIR": folder}):
            view = runs.create("payment", SCENARIOS["payment"])
            runs._runs.clear()
            self.assertEqual(runs.get(view["result"]["run_id"]), json.loads(json.dumps(view)))
            self.assertIsNone(runs.get("../secrets"))

    def test_empty_expected_verdict_is_invalid(self):
        out = evaluate([{"scenario": "payment", "category": "missing", "truth": [], "expected_verdict": [], "metrics": {}}])
        self.assertEqual((out["cases"], len(out["invalid_cases"])), (0, 1))

if __name__ == "__main__":
    unittest.main()
