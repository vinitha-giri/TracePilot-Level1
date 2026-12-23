import json, threading, unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen
import holdout_benchmark
from agentic import Evidence, VerifierAgent, HypothesisAgent, RULES, investigate
from ops_center import Handler, SCENARIOS
from report import render

def verdict(items):
    ranked = HypothesisAgent().generate(RULES["payment"]["hypotheses"], items)
    return VerifierAgent().verify(ranked, items)

def item(i, kind, supports=("pool",), contradicts=()):
    return Evidence(str(i), kind, "o", "i", supports, contradicts, 1.0)

class SufficiencyTests(unittest.TestCase):
    def test_one_source_type_is_inconclusive(self):
        self.assertEqual(verdict([item(1, "metric"), item(2, "metric")])["status"], "ABSTAIN")
        self.assertEqual(verdict([item(1, "metric"), item(2, "trace")])["status"], "ABSTAIN")
        self.assertEqual(verdict([item(1, "metric"), item(2, "trace"), item(3, "change")])["status"], "VERIFIED")

    def test_contradiction_blocks_verification(self):
        out = verdict([item(1, "metric"), item(2, "trace"), item(3, "change"), item(4, "health", (), ("pool",))])
        self.assertIn("material contradicting evidence", out["failed_requirements"])

    def test_all_evidence_read_and_withdrawal(self):
        for name, state in SCENARIOS.items():
            full = investigate(name, dict(state))
            self.assertLessEqual({e.id for e in RULES[name]["evidence"]}, {e["id"] for e in full["evidence"]})
            self.assertEqual(full["status"], "VERIFIED")
        out = investigate("payment", dict(SCENARIOS["payment"]), None, ("E-104", "E-105"))
        self.assertEqual((out["status"], out["diagnosis"]), ("ABSTAIN", None))
        with self.assertRaises(ValueError):
            investigate("payment", dict(SCENARIOS["payment"]), None, ("nope",))

    def test_report_escapes_and_benchmark_has_unknowns(self):
        state = dict(SCENARIOS["payment"], title="<script>x</script>")
        self.assertNotIn("<script>", render(state, investigate("payment", state)))
        self.assertIn("specificity", holdout_benchmark.run(per_cell=5)["metrics"])

class ReportApiTests(unittest.TestCase):
    def test_formats_and_invalid_input(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}/api/report?scenario="
        for name in SCENARIOS:
            with urlopen(base + name) as r:
                self.assertIn(b"SYNTHETIC", r.read())
            with urlopen(base + name + "&format=json") as r:
                self.assertEqual(len(json.load(r)["investigation"]["agents"]), 5)
        for bad in ("x", "payment&format=pdf", "payment&withdraw=%3Cscript%3E"):
            with self.assertRaises(HTTPError) as cm:
                urlopen(base + bad)
            self.assertEqual(cm.exception.code, 400)

if __name__ == "__main__":
    unittest.main()
