import unittest
import runs
from agentic import investigate
from ops_center import SCENARIOS

class ReleaseTests(unittest.TestCase):
    def test_each_signal_counts_once(self):
        result = investigate("payment", dict(SCENARIOS["payment"]))
        pool = next(h for h in result["hypotheses"] if h["key"] == "pool")
        self.assertLess(pool["independent_signals"], len(pool["supporting_evidence"]))
        self.assertEqual(result["outcome"], "VERIFIED")

    def test_record_and_reading_withdraw_together(self):
        for item in ("E-105", "OBS-pool_acquire_trace_share"):
            result = investigate("payment", dict(SCENARIOS["payment"]), withdrawn=(item,))
            self.assertEqual(result["outcome"], "PROBABLE")
            self.assertEqual(result["withdrawn_evidence"], ["E-105", "OBS-pool_acquire_trace_share"])

    def test_provenance(self):
        items = investigate("payment", dict(SCENARIOS["payment"]))["evidence"]
        self.assertTrue(all(e["source"] for e in items))
        self.assertIn("trace", {e["kind"] for e in items if e["id"].startswith("OBS-")})

    def test_withdrawing_confirmation_changes_verdict(self):
        for key, item in (("payment", "OBS-pool_acquire_trace_share"), ("freshness", "OBS-source_unpublished_changes"),
                          ("deploy", "OBS-tax_error_trace_share")):
            view = runs.create(key, SCENARIOS[key], withdrawn=(item,))
            self.assertEqual(view["result"]["outcome"], "PROBABLE", key)

if __name__ == "__main__":
    unittest.main()
