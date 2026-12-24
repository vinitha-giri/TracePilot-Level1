"""Unified HTTP, snapshot, privacy, provenance and shared-budget regressions."""
import copy
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
import threading
import time
import unittest
from unittest.mock import patch

import agentic
import dashboard
import otel_adapter
import reasoning_planner
import runs
import service
import signature
from telemetry_catalog import SCENARIOS
from tests.profiles.test_evidence_sources import Fake
from tests.regression import suite
from tests.test_bundle_safety import bundle
from tracepilot import reports
from tracepilot.monitoring import Session, complete, diagnose


class ProfileBoundary(unittest.TestCase):
    def test_both_regression_suites_remain_complete(self):
        self.assertEqual(suite("profiles").countTestCases(), 225)
        self.assertEqual(suite("shipment").countTestCases(), 206)

    def test_same_measurements_are_independent_of_labels_and_display_aliases(self):
        for profile, state in SCENARIOS.items():
            with self.subTest(profile=profile):
                obs = signature.synthetic(profile, "fault", 1000)
                first = agentic.investigate(profile, state, observations=obs, as_of=1000)
                self.assertEqual(first["outcome"], "VERIFIED")
                public = [dict(r, source="new-source", expected="incorrect", fault_id="wrong")
                          for r in reversed(obs)]
                for row in public:
                    row.pop("display_ref", None)
                decoy = dict(state, cause="false claim", confidence=1, scenario="normal")
                changed = agentic.investigate(profile, decoy, case="normal", observations=public, as_of=1000)
                self.assertEqual(changed["causes"], first["causes"])
                self.assertEqual(changed["confidence"], first["confidence"])
                self.assertNotIn("false claim", json.dumps(changed))
                empty = agentic.investigate(profile, state, case="fault", observations=[], as_of=1000)
                self.assertEqual(empty["outcome"], "INCONCLUSIVE")
                self.assertFalse(empty["evidence"])

    def test_equal_timestamp_conflict_never_becomes_last_writer_wins(self):
        when = str(time.time_ns())
        low = dict(name="pool_utilization", value=20, series="test", service="payment-api",
                   unit="%", time_unix_nano=when)
        for values in ([20, 99], [99, 20]):
            store = otel_adapter.MetricStore()
            store.add([dict(low, value=v) for v in values])
            store.add([dict(low, time_unix_nano="2")])
            rows = signature.from_otlp("payment", store.snapshot())
            self.assertEqual(sorted(r["value"] for r in rows), [20, 99])
            current = signature.synthetic("payment", "fault", int(when)/1e9)
            current = [o for o in current if o["name"] != "pool_utilization"]
            result = signature.assess("payment", current + rows)
            self.assertNotEqual(result["outcome"], "VERIFIED")

    def test_inbound_attributes_and_sensitive_names_never_reach_export(self):
        name = "api_key_12345678"
        metric = dict(name=name, unit="ms", gauge=dict(dataPoints=[dict(asDouble=100)]))
        resource = dict(attributes=[dict(key="service.name", value=dict(stringValue="a@example.org"))])
        data = dict(resourceMetrics=[dict(resource=resource, scopeMetrics=[dict(metrics=[metric])])])
        points, rejected = otel_adapter.parse_metrics(json.dumps(data).encode())
        self.assertEqual(rejected, 0)
        self.assertNotIn(name, json.dumps(points))
        self.assertNotIn("example.org", json.dumps(points))
        self.assertEqual(signature.from_otlp("payment", dict(series=points)), [])

    def test_every_mode_resolves_citations_against_its_own_evidence(self):
        catalog = dashboard.build()
        results = [view["unified"] for view in [catalog, *catalog["gallery"]]]
        results.append(service.telemetry_api.analyse(json.dumps(bundle()).encode())["unified"])
        for key, profile in SCENARIOS.items():
            for case in signature.CASES:
                if case != "multiple" or key == "deploy":
                    results.append(reports.profile(runs.create(key, profile, case)))
        for item in results:
            ids = {e["id"] for e in item["evidence"]}
            self.assertLessEqual(set(item["diagnosis"]["evidence_ids"]), ids)
            self.assertTrue(item["safety"]["human_approval_required"])
            self.assertEqual(item["usage"]["provider_attempts"], 0)
            self.assertEqual(item["safety"]["target_writes"], 0)
            self.assertTrue(item["origin"])
            if item["verdict"] != "VERIFIED" and item["verdict"] != "incident":
                self.assertFalse(item["diagnosis"]["verified"])

    def test_without_operator_input_two_incidents_complete_and_recover(self):
        session = Session(seed=17, automatic=True)
        for _ in range(52):
            for case, snapshot in session.step():
                result = diagnose(case["alert"], snapshot, case["id"], case["events"].append)
                complete(case, result)
        self.assertEqual(len(session.history), 2)
        self.assertFalse(session.current)
        self.assertEqual(len(session.public()["nodes"]), 11)
        for case in session.history:
            report = case["bundle"]["unified"]
            self.assertEqual(report["verdict"], "incident")
            self.assertEqual(report["usage"]["provider_attempts"], 0)
            self.assertTrue(case["recovered"])
            self.assertEqual(report["timeline"][-1]["stage"], "diagnosis")

    def test_snapshot_replay_isolated_from_subsequent_prometheus_queries(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Fake) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            env = dict(TRACEPILOT_PROMETHEUS_URL=f"http://127.0.0.1:{server.server_port}",
                       TRACEPILOT_PROMETHEUS_QUERIES="prometheus_queries.example.json")
            try:
                with patch.dict(os.environ, env), patch.object(Fake, "mode", "ok"), patch.object(Fake, "age", 0):
                    first = runs.create("payment", SCENARIOS["payment"], source="prometheus")
            finally:
                server.shutdown()
        self.assertEqual(reports.profile(first)["usage"]["tool_calls"], 12)
        self.assertEqual(first["result"]["outcome"], "VERIFIED")
        saved = copy.deepcopy(first)
        with patch("prometheus.fetch", side_effect=AssertionError("Unexpected query")):
            next_view = runs.create("payment", SCENARIOS["payment"], source="prometheus",
                                    withdrawn=("OBS-pool_acquire_trace_share",),
                                    snapshot_id=first["result"]["run_id"])
        self.assertEqual(first, saved)
        self.assertEqual(next_view["result"]["outcome"], "PROBABLE")
        self.assertEqual(next_view["result"]["as_of"], first["result"]["as_of"])
        self.assertEqual(reports.profile(next_view)["usage"]["tool_calls"], 0)


class UnifiedHTTP(unittest.TestCase):
    def launch(self, cap=0):
        self.server = service.Console(0, attempts=cap)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def call(self, path, data=None, status=200, method=None, **headers):
        host, port = self.server.server_address
        client = HTTPConnection(host, port, timeout=8)
        body = data if isinstance(data, bytes) else json.dumps(data) if data is not None else None
        default = {"Origin": f"http://{host}:{port}", "Content-Type": "application/json",
                   "X-TracePilot": "investigate"}
        try:
            client.request(method or ("GET" if body is None else "POST"), path, body, {**default, **headers})
            response = client.getresponse()
            wire = response.read()
            self.assertEqual(response.status, status, wire[:120])
            return json.loads(wire.splitlines()[-1])
        finally:
            client.close()

    def test_windows_rejected_http_bodies_and_read_only_routes(self):
        self.launch()
        for _ in range(8):
            self.call("/simulation", {"fault": "cpu"}, 403, Origin="null")
            self.call("/investigate", {"category": "unknown"}, 403, Host="other.invalid")
            self.call("/api/generic-investigation", bundle(), 405, method="PATCH")
        self.call("/api/generic-investigation", b'{"incident":{},"incident":{}}', 400)
        self.call("/api/generic-investigation", b'{"incident":NaN}', 400)
        self.call("/api/dashboard?source=otlp&live=1", status=400)
        self.call("/api/profile-plan", {"scenario": "payment", "case": "fault"}, 403)
        self.assertFalse(self.call("/api/health")["writes_to_target"])

    @patch.dict(os.environ, dict(GEMINI_API_KEY="test-profile-only", TRACEPILOT_MODEL="test-ranker"))
    def test_model_budget_is_shared_and_never_authorizes_external_inputs(self):
        self.launch(2)
        answer_order = []
        def respond(mode, body):
            self.assertEqual(mode, "gemini")
            text = body["messages"][1]["content"]
            self.assertNotIn("test-profile-only", text)
            evidence = json.loads(text)["evidence"]
            self.assertTrue(all(set(e) == {"id", "kind", "signal", "supports", "contradicts"} for e in evidence))
            answer_order.extend(e["id"] for e in reversed(evidence))
            output = dict(evidence_order=answer_order, rationale="Untrusted advice. test-profile-only")
            return dict(choices=[dict(message=dict(content=json.dumps(output)))], usage=dict(total_tokens=33))
        args = {"scenario":"payment", "case":"fault"}
        with patch.dict(reasoning_planner._CACHE, {}, clear=True), patch("reasoning_planner.request", side_effect=respond) as rank, \
                patch("tracepilot.planner.request", side_effect=TimeoutError("redact")) as choose:
            self.call("/api/profile-plan", dict(args, source="otlp"), 400)
            self.call("/api/profile-plan", args, 403, Origin="null")
            self.call("/api/dashboard?source=otlp")
            with patch.dict(os.environ, {"TRACEPILOT_PROMETHEUS_URL":""}):
                self.call("/api/dashboard?source=prometheus")
            unknown = self.server.files["/samples/unknown.json"].decode()
            self.call("/investigate", dict(external=unknown, budget=5))
            self.call("/api/generic-investigation", bundle())
            rank.assert_not_called()
            choose.assert_not_called()
            offline = self.call("/api/dashboard")
            planned = self.call("/api/profile-plan", args)
            self.assertNotIn("test-profile-only", json.dumps(planned))
            self.assertEqual(planned["result"]["planner"]["ordered_ids"], answer_order)
            self.assertEqual(planned["result"]["causes"], offline["result"]["causes"])
            self.assertEqual(planned["unified"]["usage"]["total_tokens"], 33)
            self.assertEqual(planned["remaining"], 1)
            self.assertEqual(self.call("/api/profile-plan", args)["remaining"], 1)
            failed = self.call("/investigate", dict(category="joint", budget=5, gemini=True))
            self.assertEqual(failed["result"]["unified"]["usage"]["execution"], "fallback")
            self.assertEqual(failed["remaining"], 0)
            self.assertEqual(self.call("/api/preflight")["session_remaining"], 0)
            self.call("/api/profile-plan", args, 403)
            self.assertEqual((rank.call_count, choose.call_count), (1, 1))
