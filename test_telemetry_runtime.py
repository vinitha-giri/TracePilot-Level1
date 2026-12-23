import unittest
from telemetry_runtime import SyntheticTelemetryStream, MultiSignalAnomalyDetector, SCHEMAS, evidence_for
from agentic import investigate

class TelemetryRuntimeTests(unittest.TestCase):
    def test_each_scenario_has_baseline_then_anomaly(self):
        for scenario in SCHEMAS:
            stream=SyntheticTelemetryStream()
            first=stream.next(scenario)
            self.assertFalse(MultiSignalAnomalyDetector().detect(first)["detected"])
            result=None
            for _ in range(4): result=stream.next(scenario)
            detection=MultiSignalAnomalyDetector().detect(result)
            self.assertTrue(detection["detected"], scenario)
            self.assertGreaterEqual(detection["count"], 1)

    def test_detects_latency_and_error_rate_independently(self):
        stream=SyntheticTelemetryStream()
        payload=None
        for _ in range(5): payload=stream.next("deploy")
        names={a["signal"] for a in MultiSignalAnomalyDetector().detect(payload)["anomalies"]}
        self.assertIn("http_5xx_rate", names)
        self.assertIn("tax_dependency_errors", names)
        self.assertNotIn("orders_db_p95", names)

    def test_stream_evidence_enters_agent_pipeline(self):
        stream=SyntheticTelemetryStream(); payload=None
        for _ in range(5): payload=stream.next("payment")
        extra=evidence_for("payment",payload)
        result=investigate("payment", {"signal":"p95 latency","value":"4.8s","threshold":"1s","severity":"P1","service":"payment-api"}, extra)
        ids={e["id"] for e in result["evidence"]}
        self.assertTrue(any(x.startswith("LIVE-") for x in ids))
        self.assertEqual(result["safety"]["mode"],"READ_ONLY")

    def test_unknown_scenario_rejected(self):
        with self.assertRaises(ValueError): SyntheticTelemetryStream().next("unknown")

    def test_read_only_metadata(self):
        payload=SyntheticTelemetryStream().next("payment")
        self.assertEqual(payload["mode"], "SYNTHETIC_READ_ONLY")
        self.assertTrue(MultiSignalAnomalyDetector().detect(payload)["read_only"])

if __name__=="__main__": unittest.main()
