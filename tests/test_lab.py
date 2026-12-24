"""Tests of the practice infrastructure only. No AI accuracy is measured."""
from http.client import HTTPConnection
from http.server import HTTPServer
import json
from threading import Thread
import unittest

from tracepilot.lab import CASES, SOURCES, Lab, Telemetry, parse_time
from tracepilot.probe import read

WHEN = parse_time("2026-12-17T12:00:00Z")


class LabTests(unittest.TestCase):
    def make(self, name="schema", seed=0):
        lab = Lab(name, WHEN, seed)
        self.addCleanup(lab.close)
        return lab

    def test_identical_alert(self):
        alerts = [self.make(c).snapshot["alert"] for c in CASES]
        self.assertTrue(all(a == alerts[0] for a in alerts))
        self.assertEqual(alerts[0]["observed"], 15)

    def test_mapping_breaks_on_new_key(self):
        lab = self.make()
        self.assertEqual(lab.watermark(), "2026-12-17T11:45:00Z")
        self.assertEqual(lab.snapshot["contracts"]["records"][-1]["fields"], ["tracking_id", "region"])
        self.assertIn("shipment_id", lab.history[-1]["error"])
        self.assertEqual(lab.history[-2]["http_status"], 200)

    def test_upstream_limit(self):
        lab = self.make("throttle")
        self.assertEqual(lab.history[-2]["http_status"], 429)
        self.assertEqual(lab.history[-1]["outcome"], "blocked")
        self.assertEqual(lab.watermark(), "2026-12-17T11:45:00Z")

    def test_monitor_false_alarm(self):
        lab = self.make("monitor")
        self.assertEqual(lab.watermark(), "2026-12-17T12:00:00Z")
        self.assertNotEqual(lab.watermark(), lab.cache)
        self.assertTrue(all(r.get("outcome", "success") == "success" for r in lab.history))

    def test_missing_cannot_reveal_which_fault(self):
        labs = [self.make("missing", seed) for seed in range(10)]
        self.assertEqual({lab.fault for lab in labs}, {"schema", "throttle"})
        self.assertTrue(all(lab.snapshot == labs[0].snapshot for lab in labs))
        for name in ("changes", "contracts", "runs"):
            part = labs[0].snapshot[name]
            self.assertEqual(part["unavailable_after"], "2026-12-17T11:45:00Z")
            self.assertTrue(all(r["at"] <= part["unavailable_after"] for r in part["records"]))

    def test_no_lookahead(self):
        for case in CASES:
            lab = self.make(case)
            snap = json.dumps(lab.snapshot, sort_keys=True)
            before = lab.live()
            lab.advance()
            self.assertNotEqual(before["clock_utc"], lab.live()["clock_utc"])
            self.assertEqual(snap, json.dumps(lab.snapshot, sort_keys=True))
            ids = [r["id"] for s in SOURCES for r in lab.snapshot[s]["records"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(all(r["at"] <= lab.snapshot["alert"]["at"] for s in SOURCES
                                for r in lab.snapshot[s]["records"]))

    def test_client_allowlist(self):
        for key in ("live", "http://example.org", "alert?case", "../file", "/runs", "changes/"):
            with self.assertRaises(ValueError):
                read(key)

    def test_repeatable_blind_choice(self):
        self.assertEqual(self.make("blind", 71).snapshot, self.make("blind", 71).snapshot)

    def test_http_contract(self):
        lab = self.make()
        with HTTPServer(("127.0.0.1", 0), Telemetry) as srv:
            srv.lab = lab
            port = srv.server_port
            thread = Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                for key in ("alert", *SOURCES):
                    self.assertEqual(read(key, port), lab.snapshot[key])
                for method, path, status in [
                    ("GET", "/live", 200), ("GET", "/lab.py", 404),
                    ("GET", "/alert?query=1", 404), ("POST", "/alert", 405),
                    ("PATCH", "/runs", 405), ("PUT", "/changes", 405), ("DELETE", "/metrics", 405)
                ]:
                    conn = HTTPConnection("127.0.0.1", port, timeout=3)
                    try:
                        conn.request(method, path)
                        resp = conn.getresponse()
                        self.assertEqual(resp.status, status)
                        resp.read()
                    finally:
                        conn.close()
            finally:
                srv.shutdown()
                thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
