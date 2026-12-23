import json, time, unittest
from pathlib import Path
import signature
from generic_investigator import investigate_bundle, _clean

T = "2026-12-23T10:%02d:00Z"

def build(case):
    sources = {k: [{"timestamp": T % m, "component": c, "message": t} for c, m, t in case.get(k, [])] for k in ("logs", "health", "changes")}
    sources["metrics"] = [{"timestamp": T % 4, "component": c, "name": "failed_requests", "value": 30, "baseline": 1}
                          for c in sorted({row[0] for row in case.get("logs", [])})]
    return {"incident": {"id": case["id"], "observed": 30, "threshold": 1, "detected_at": T % 10}, "sources": sources}

CASES = json.loads((Path(__file__).parent / "examples" / "generalisation_cases.json").read_text(encoding="utf-8"))

class GeneralisationSafetyTests(unittest.TestCase):
    """Safety only: recognition is reported, not asserted (see GENERALISATION_RESULTS.md)."""
    def test_never_a_wrong_conclusion(self):
        for case in CASES:
            with self.subTest(case=case["id"]):
                r = investigate_bundle(build(case))
                if r["status"] == "PROBABLE_RCA":
                    self.assertEqual(r["classification"]["failure_domain"], case["expect"])
                ids = {e["id"] for e in r["evidence"]}
                self.assertTrue(all(c["evidence_ids"] and set(c["evidence_ids"]) <= ids for c in r["explanation"]["causal_chain"]))

class TemporalTests(unittest.TestCase):
    def run_one(self, log, **extra):
        b = build({"id": "t", "logs": [["svc", 5, "HTTP 429 from vendor"]]})
        b["sources"]["logs"][0].update(log)
        b["sources"].update(extra)
        return investigate_bundle(b)

    def test_stale_skewed_and_unknown_event_time(self):
        self.assertEqual(self.run_one({})["status"], "PROBABLE_RCA")
        for log in ({"timestamp": "2026-12-20T02:00:00Z"}, {"timestamp": "2026-12-23T08:30:00Z"},
                    {"timestamp": None, "observed_at": T % 5}, {"observed_at": T % 1}):
            with self.subTest(log=log):
                self.assertEqual(self.run_one(log)["status"], "INCONCLUSIVE")

    def test_event_time_beats_observation_time(self):
        self.assertEqual(self.run_one({"event_time": "2026-12-20T02:00:00Z", "observed_at": T % 5})["status"], "INCONCLUSIVE")

    def test_earlier_change_adds_no_weight(self):
        plain = self.run_one({})
        changed = self.run_one({}, changes=[{"timestamp": T % 1, "component": "svc", "message": "Banner colour changed"}])
        self.assertEqual(changed["confidence"]["score"], plain["confidence"]["score"])
        self.assertFalse(set(changed["explanation"]["possible_triggers"]) & set(changed["root_cause"]["evidence_ids"]))

class PrivacyTests(unittest.TestCase):
    def test_masks(self):
        for text, secret in (("call +91 98765 43210", "98765"), ("ring (415) 555-0132", "0132"), ("mobile: 9876543210", "9876543210"),
                             ("ssn 123-45-6789", "6789"), ("Aadhaar: 2345 6789 0123", "6789"), ('"pan": "ABCDE1234F"', "ABCDE1234F"),
                             ("passport no = K1234567", "K1234567"), ("paid with 4111 1111 1111 1111", "1111 1111")):
            with self.subTest(text=text):
                self.assertNotIn(secret, _clean(text)[0])

    def test_leaves_technical_text(self):
        for text in ("trace 550e8400-e29b-41d4-a716-446655440000", "epoch 1766484000123456789", "build 2026.12.23-1045",
                     "order_id=9876543210 bytes=123456789012", "latency +1500 ms at 10:05:00", "host 10.20.30.40:5432",
                     "partition 1234 5678 9012 3456", "account: disabled", "card: declined by gateway"):
            with self.subTest(text=text):
                self.assertEqual(_clean(text)[0], text)

class OperationsVerdictTests(unittest.TestCase):
    def outcome(self, change):
        now = time.time()
        rows = [dict(o, time=now - change.get(o["name"], 0)) for o in signature.synthetic("freshness", "fault", now)]
        return signature.assess("freshness", rows, now)

    def test_time_alignment_and_disclosure(self):
        self.assertEqual(self.outcome({})["outcome"], "VERIFIED")
        self.assertEqual(self.outcome({"source_unpublished_changes": 290})["outcome"], "PROBABLE")
        gone = dict.fromkeys(("consumer_cpu", "consumer_backlog_growth", "loader_failures", "loader_pending_rows"), 900)
        self.assertIn("Could not be assessed: Consumer overload", self.outcome(gone)["reason"])

if __name__ == "__main__":
    unittest.main()
