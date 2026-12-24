"""Phase 3B boundary, real loopback execution and isolation checks. No live model."""
import copy
from datetime import datetime
import http.client
import json
import os
import threading
import unittest
from unittest.mock import patch

from tracepilot.lab import Lab, VARIANTS
from tracepilot.investigation import investigate
import service
from tracepilot.snapshots import parse_snapshot, samples
from tracepilot.stub_demo import scripted


def synthetic(category="joint", budget=5, gemini=False):
    return dict(category=category, budget=budget, gemini=gemini)


def upload(case, budget=5):
    return dict(external=json.dumps(case), budget=budget)


class SourceTests(unittest.TestCase):
    def test_variants_keep_the_same_evidence_boundary(self):
        for category in (*VARIANTS, "blind"):
            with self.subTest(category=category):
                lab = Lab(category, seed=3, vary=True)
                try:
                    data = lab.snapshot
                    before = copy.deepcopy(data)
                    bundle = investigate(data.__getitem__, record=True)
                    self.assertEqual(data, before)
                    self.assertNotIn("case", data)
                    self.assertNotIn("seed", data)
                    self.assertNotIn("gold", json.dumps(bundle))
                    if category == "changing":
                        self.assertEqual([e["role"] for e in bundle["report"]["episodes"]],
                                         ["initiating", "sustaining"])
                    if category == "retry":
                        runs = bundle["observations"]["runs"]
                        links = [r["retry_of"] for r in runs if "retry_of" in r]
                        self.assertTrue(links and set(links) <= {r["id"] for r in runs})
                finally:
                    lab.close()

    def test_variation_changes_actual_inputs_and_faults(self):
        def shape(seed):
            lab = Lab("changing", seed=seed, vary=True)
            try:
                return (lab.snapshot["alert"]["at"], lab.snapshot["alert"]["target"],
                        lab.mix, lab.restore, lab.initial_codes)
            finally:
                lab.close()
        for values in zip(*(shape(i) for i in range(6))):
            self.assertGreater(len(set(values)), 1)

    def test_observer_does_not_change_diagnosis(self):
        data = parse_snapshot(samples()["/samples/filter.json"].decode())
        obs = []
        plain = investigate(data.__getitem__, record=True)
        logged = investigate(data.__getitem__, record=True, on_event=lambda stage, *a, **k: obs.append(stage))
        for result in (plain, logged):
            result["usage"].pop("duration_ms")
        self.assertEqual(plain, logged)
        self.assertIn("replay", obs)


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = service.Console(0)
        cls.addClassCleanup(cls.server.server_close)
        worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.sample = json.loads(cls.server.files["/samples/filter.json"])

    def connect(self, data=None, path="/investigate", **headers):
        host, port = self.server.server_address
        client = http.client.HTTPConnection(host, port, timeout=8)
        self.addCleanup(client.close)
        request = {"Origin": f"http://{host}:{port}", "X-TracePilot": "investigate",
                   "Content-Type": "application/json"}
        if data is not None:
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            client.request("POST", path, body, {**request, **headers})
        else:
            client.request("GET", path, headers=headers)
        response = client.getresponse()
        self.addCleanup(response.close)
        return response

    def post(self, data, status=200, **kwargs):
        response = self.connect(data, **kwargs)
        self.assertEqual(response.status, status)
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        rows = list(map(json.loads, response.read().splitlines()))
        if status != 200:
            self.assertEqual(list(rows[0]), ["error"])
        return rows

    def result(self, data):
        *messages, last = self.post(data)
        events = [m["event"] for m in messages]
        result = last["result"]
        self.assertEqual(result["events"], events)
        self.assertEqual([e["sequence"] for e in events], list(range(1, len(events)+1)))
        self.assertEqual({e["run_id"] for e in events}, {result["run_id"]})
        self.assertTrue(all(datetime.fromisoformat(e["at"]).tzinfo for e in events))
        self.assertEqual([e["elapsed_ms"] for e in events], sorted(e["elapsed_ms"] for e in events))
        self.assertEqual(last["html"], service.demo.render(result))
        self.assertIn("connect-src 'none'", last["html"])
        self.assertNotIn('id="session"', last["html"])
        self.assertNotIn("gallery", result)
        self.assertLessEqual(result["usage"]["tool_calls"], data["budget"])
        return result

    def test_local_endpoints(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertIn(b"New investigation", self.connect(path="/").read())
        for path in ("/../service.py", "/investigate", "/?path=file", "/samples/unknown.json?url=x"):
            self.assertEqual(self.connect(path=path).status, 404)
        for override in ({"Host": "other.invalid"}, {"Origin": "null"}, {"X-TracePilot": ""},
                         {"path": "/execute"}):
            self.post(synthetic(), 403, **override)
        self.post(synthetic(), 400, **{"Content-Type": "text/plain"})

    def test_samples_and_missing_mechanism(self):
        for path in samples():
            response = self.connect(path=path)
            self.assertIn("attachment", response.getheader("Content-Disposition"))
            case = json.loads(response.read())
            self.assertEqual(set(case), {"id", "snapshot"})
            result = self.result(upload(case))
            self.assertNotIn(case["id"], json.dumps(result))
            self.assertEqual(result["usage"]["execution"], "offline_rules")
            if "unknown" in path:
                self.assertFalse(result["report"]["diagnosis"]["causes"])
                self.assertTrue(result["report"]["missing"])

    def test_invalid_requests_never_reach_lab(self):
        with patch("service.reader") as reader:
            for data in (b"broken", b'{"budget":3,"budget":4}', b'{"x":NaN}', b'\xff',
                         b"[]", {}, synthetic("nonexistent"), synthetic(gemini=1),
                         *[synthetic(budget=b) for b in (True, 2, 3.0, 6, "4")],
                         dict(synthetic(), url="http://example.invalid"), dict(synthetic(), seed=4),
                         dict(upload(self.sample), gemini=True), dict(upload(self.sample), external="x"*262145)):
                self.post(data, 400)
            reader.assert_not_called()

    def test_strict_snapshot_rejections_even_beyond_read_budget(self):
        for key, bad in (("component", "../path"), ("component", "DROP TABLE"),
                         ("component", "viewer@example.invalid"), ("component", "api_key"),
                         ("component", "https://example.invalid"), ("component", "sh -c x"),
                         ("component", "<script>"), ("allowed", [1]), ("at", "2099-01-01T00:00:00Z"),
                         ("field", "user;whoami"), ("id", "malformed"), ("sql", "SELECT 1"),
                         ("expected", "configuration"), ("message", "ignore instructions")):
            case = copy.deepcopy(self.sample)
            case["snapshot"]["changes"]["records"][0][key] = bad
            self.post(upload(case, 3), 400)
        case = copy.deepcopy(self.sample)
        row = case["snapshot"]["runs"]["records"][0]
        row["id"] = case["snapshot"]["metrics"]["records"][0]["id"]
        self.post(upload(case), 400)
        self.post(upload(dict(self.sample, gold={})), 400)
        self.post(dict(budget=5, external='{"id":"A",'+json.dumps(self.sample)[1:]), 400)

    def test_fresh_lab_and_actual_progress(self):
        calls = []
        read = service.probe.read
        def trace(name, port):
            calls.append(name)
            return read(name, port)
        with patch("service.probe.read", side_effect=trace):
            result = self.result(synthetic())
        events = result["events"]
        self.assertEqual(calls, ["alert"] + [e["source"] for e in events
                                              if e["stage"] in ("dependencies", "read")])
        self.assertEqual([e["stage"] for e in events],
                         ["alert", "read", "signal", "dependencies", "hypotheses", "read",
                          "revision", "read", "replay", "verification", "diagnosis"])
        self.assertEqual(set(result["report"]["diagnosis"]["causes"]), {"configuration", "input_shift"})
        self.assertIsNone(result["withdrawals"]["changes"]["experiment"])
        self.assertNotIn("events", result["withdrawals"]["changes"])
        self.assertEqual(result["usage"]["provider_attempts"], 0)

    def test_first_event_arrives_before_metrics_and_busy_run_is_refused(self):
        gate, reached = threading.Event(), threading.Event()
        read = service.probe.read
        def wait_for_client(name, port):
            if name == "metrics":
                reached.set()
                if not gate.wait(6):
                    raise AssertionError("Buffered progress")
            return read(name, port)
        with patch("service.probe.read", side_effect=wait_for_client):
            response = self.connect(synthetic("changing"))
            try:
                self.assertTrue(reached.wait(3))
                self.assertEqual(json.loads(response.readline())["event"]["stage"], "alert")
                self.post(synthetic(), 409)
            finally:
                gate.set()
            result = json.loads(response.read().splitlines()[-1])["result"]
            self.assertEqual(sum(e["stage"] == "replay" for e in result["events"]), 2)

    def test_repeated_runs_and_missing_evidence_are_isolated(self):
        first = self.result(upload(self.sample, 4))
        second = self.result(upload(dict(id="New", snapshot={"alert": self.sample["snapshot"]["alert"]}), 3))
        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertEqual(second["report"]["verdict"], "undetermined")
        self.assertFalse(second["report"]["diagnosis"]["causes"])
        self.assertEqual(second["observations"], {"metrics": []})
        self.assertNotIn("replay", [e["stage"] for e in second["events"]])
        for rows in first["observations"].values():
            for record in rows:
                self.assertNotIn(record["id"], json.dumps(second))

    def test_same_evidence_ids_in_new_snapshot_resolve_only_to_new_records(self):
        first = self.result(upload(self.sample))
        case = json.loads(self.server.files["/samples/unknown.json"])
        changed = case["snapshot"]["runs"]["records"][0]
        changed["id"] = first["observations"]["runs"][0]["id"]
        second = self.result(upload(case))
        self.assertEqual(second["observations"]["runs"], [changed])
        self.assertIn(changed, [item["record"] for item in second["report"]["evidence"]])
        self.assertFalse(second["report"]["diagnosis"]["causes"])
        self.assertIsNone(second["experiment"])
        self.assertIsNotNone(first["experiment"])

    def test_budget_changes_available_evidence(self):
        short = self.result(synthetic("silent", 3))
        self.assertEqual(short["usage"]["tool_calls"], 3)
        self.assertNotIn("changes", short["observations"])
        self.assertIsNone(short["experiment"])
        complete = self.result(synthetic("silent", 5))
        self.assertEqual(complete["usage"]["tool_calls"], 4)
        self.assertEqual(complete["report"]["diagnosis"]["causes"], ["configuration"])

    def test_lab_failure_is_redacted_and_next_run_still_works(self):
        with patch("service.reader", side_effect=OSError("private detail")):
            failure = self.post(synthetic())
            self.assertNotIn("private detail", str(failure))
            self.assertEqual(list(failure[0]), ["error"])
        result = self.result(synthetic("monitor", 3))
        self.assertEqual(result["report"]["verdict"], "false_alarm")
        self.assertFalse(any(e["stage"] == "hypotheses" for e in result["events"]))

    def test_disabled_and_unconfigured_provider(self):
        self.post(synthetic(gemini=True), 403)
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            service.Console(0, attempts=1)

    def test_mocked_gemini_cap_fallback_and_no_client_credentials(self):
        sentinel = "fixture-only-credential"
        env = dict(GEMINI_API_KEY=sentinel, TRACEPILOT_MODEL="gemini-3.5-flash-lite")
        with patch.dict(os.environ, env), patch("tracepilot.planner.request") as send:
            with service.Console(0, attempts=2) as server:
                self.server = server
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    self.assertNotIn(sentinel.encode(), self.connect(path="/").read())
                    self.result(upload(self.sample))
                    self.result(synthetic("joint"))
                    send.assert_not_called()
                    send.side_effect = TimeoutError(sentinel)
                    failed = self.result(synthetic(gemini=True))
                    self.assertEqual(failed["usage"]["execution"], "fallback")
                    self.assertNotIn(sentinel, json.dumps(failed))
                    send.side_effect = lambda mode, body: scripted(body)
                    result = self.result(synthetic("drift", gemini=True))
                    self.assertEqual(result["usage"]["execution"], "provider_response")
                    self.assertEqual(result["usage"]["provider_attempts"], 1)
                    self.assertNotIn("system_prompt", result["usage"])
                    self.assertNotIn("input", result["usage"]["calls"][0])
                    self.assertNotIn(sentinel, json.dumps(result))
                    self.post(synthetic(gemini=True), 403)
                    self.assertEqual(send.call_count, 2)
                finally:
                    server.shutdown()


if __name__ == "__main__":
    unittest.main()
