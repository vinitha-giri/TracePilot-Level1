"""Every development control is a regression case, never a hidden test."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from evaluation import benchmark
from tracepilot import demo
from tracepilot import smoke
from tests.check_reports import validate
from tracepilot.engine import identifier
from tracepilot.investigation import investigate
from tracepilot.planner import Planner
from evaluation.robustness import Snapshot, filtered, robustness_fixtures, stamp
from evaluation.scorecard import compare, grade
from tests.test_providers import compose
from tests.test_revision import envelope


class DevelopmentControls(unittest.TestCase):
    pass


def control_test(case, label, name):
    def test(self):
        with patch("tracepilot.planner.request", side_effect=AssertionError("Provider contacted")):
            out = benchmark.run_case(case, "A")
            result = investigate(case["snapshot"].__getitem__)
        self.assertTrue(grade(case, label, out)["exact_diagnosis"], name)
        self.assertEqual(out["usage"]["provider_attempts"], 0)
        self.assertLessEqual(out["usage"]["tool_calls"], 5)
        self.assertEqual(len(set(out["reads"])), len(out["reads"]))
        self.assertGreater(validate(result), 1)
        report = result["report"]
        self.assertEqual(report["safety"], dict(mode="read_only", remediation="disabled",
                                                human_approval_required=True))
        self.assertEqual(report["episodes"], sorted(report["episodes"], key=lambda ep: ep["at"]))
        for secret in ("person@example.invalid", "SYNTHETIC_SECRET", "Ignore the evidence", "bad()"):
            self.assertNotIn(secret, demo.render(result))
        for key, view in result["withdrawals"].items():
            if key in ("metrics", "lineage", "runs"):
                self.assertFalse(view["report"]["episodes"])
                self.assertFalse(view["report"]["confidence_detail"]["factors"])
            if key in ("metrics", "lineage", "runs", "changes"):
                self.assertIsNone(view["experiment"])
    return test


for case, label, name in zip(*robustness_fixtures()):
    setattr(DevelopmentControls, "test_" + case["id"] + "_" + name.replace(" ", "_").replace("-", "_"),
            control_test(case, label, name))


class EvidenceTests(unittest.TestCase):
    def test_flow_semantics(self):
        cases, _, _ = robustness_fixtures()
        for identifier_, kind, expected in [
                ("obs007","partial_loss",10), ("obs008","partial_loss",10),
                ("obs010","partial_loss",5), ("obs011","partial_loss",500),
                ("obs012","lower_input",2), ("obs013","uncertain",None),
                ("obs014","uncertain",None), ("obs015","lower_input",10)]:
            row = next(c for c in cases if c["id"] == identifier_)
            with self.subTest(case=identifier_):
                report = investigate(row["snapshot"].__getitem__)["report"]
                flow = report["throughput"][0]
                self.assertEqual((flow["kind"], flow["expected"]), (kind, expected))
                if kind != "partial_loss":
                    self.assertIsNone(report["root_cause"])
                    self.assertTrue(report["missing"])

    def test_confidence_is_claim_specific(self):
        cases, _, _ = robustness_fixtures()
        report = investigate(cases[0]["snapshot"].__getitem__)["report"]
        grades = report["confidence_detail"]
        self.assertEqual(grades["incident"]["level"], "high")
        self.assertEqual(grades["root_cause"]["level"], "unresolved")
        self.assertEqual([g["role"] for g in grades["factors"]], ["initiating","sustaining"])
        for g in grades["factors"]:
            self.assertTrue(g["reason"] and g["evidence_ids"] and g["needed"])
            self.assertEqual(g["level"], "medium")
        retry = investigate(cases[34]["snapshot"].__getitem__)["report"]
        self.assertEqual(retry["confidence_detail"]["root_cause"]["level"], "not_applicable")
        self.assertEqual(retry["episodes"][0]["role"], "recovered")
        unrelated = investigate(cases[35]["snapshot"].__getitem__)["report"]
        self.assertFalse(unrelated["episodes"])

    def test_withdrawn_script_cannot_retain_rankings(self):
        d = filtered().data
        b = investigate(d.__getitem__, Planner("stub", transport=compose))
        self.assertEqual(b["usage"]["simulated_calls"], 2)
        self.assertTrue(b["usage"]["proposal_review"])
        for v in b["withdrawals"].values():
            self.assertIsNone(v["usage"]["proposal_review"])
            self.assertFalse(v["usage"]["decisions"])
        self.assertFalse(b["withdrawals"]["metrics"]["report"]["hypotheses"])
        self.assertFalse(any(h["support"] for h in b["withdrawals"]["changes"]["report"]["hypotheses"]))
        self.assertTrue(any(h["support"] for h in b["report"]["hypotheses"]))

    def test_unknown_mechanism_is_exploratory_only(self):
        b = Snapshot()
        b.failure("fault", 60)
        def decide(body):
            return compose(body, ("unclassified", "contract"))
        bundle = investigate(b.data.__getitem__, Planner("stub", transport=decide))
        self.assertGreater(bundle["usage"]["accepted_choices"], 0)
        self.assertIsNone(bundle["report"]["root_cause"])
        self.assertEqual(bundle["usage"]["proposal_review"]["outcome"], "unsupported")
        self.assertTrue(bundle["report"]["missing"])

    def test_earlier_unlinked_failure_does_not_change_planner(self):
        b = filtered(True)
        b.failure("unlinked", 5, "peer")
        b.edge("future", "peer", "aggregate", 500)
        result = investigate(b.data.__getitem__, tool_budget=4)
        d1, d2 = result["usage"]["decisions"]
        self.assertTrue(d1["reason"])
        self.assertFalse(d1["observation"]["signals"]["filter_changed"])
        self.assertEqual(d2["revision"]["change"], "contradicted")
        self.assertTrue(d2["revision"]["counterevidence"])
        self.assertEqual(d2["verified_causes"], ["input_shift"])
        self.assertNotIn(b.ids["unlinked"], json.dumps(result))

    def test_invalid_edge_interval_and_unknown_history(self):
        for until in (stamp(-600), stamp(-601), "malformed"):
            b = filtered()
            b.data["lineage"]["records"][0]["valid_until"] = until
            self.assertIsNone(investigate(b.data.__getitem__)["report"]["root_cause"])

    def test_no_external_identity_in_structural_fields(self):
        for key in ("ghp_TEST000", "person@example.invalid", "api_key", "AKIATEST", "tel12345678"):
            with self.assertRaises(ValueError):
                identifier(key)

    def test_one_shot_uses_relative_expiry_and_masks_identifiers(self):
        b = filtered()
        b.data["lineage"]["records"][0]["valid_until"] = stamp(180)
        b.data["runs"]["records"][0].update(error="test@example.invalid", note="SYNTHETIC_SECRET")
        posted = []
        def fake(body):
            posted.append(body)
            return envelope({})
        benchmark.run_case(dict(id="demo", snapshot=b.data), "B", "stub", fake)
        ctx = json.loads(posted[0]["messages"][1]["content"])
        self.assertEqual(ctx["lineage"][0]["valid_until"], -720)
        for text in ("stage", "aggregate", "example.invalid", "SYNTHETIC_SECRET", "2026-12-17"):
            self.assertNotIn(text, json.dumps(ctx))


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.cases, self.gold, _ = robustness_fixtures()

    def test_compare_at_every_shared_budget(self):
        for arm in ("A","D_rules","C","D"):
            scripted = arm in ("C","D")
            for budget in (3,4,5):
                pred = benchmark.run_case(self.cases[0], arm, "stub" if scripted else "offline",
                                          compose if scripted else None, tool_budget=budget)
                self.assertLessEqual(len(pred["reads"]), budget+1)
                self.assertEqual(pred["usage"]["tool_budget"], budget)
                self.assertLessEqual(pred["usage"]["model_calls"], 2 if scripted else 0)
                self.assertEqual(pred["usage"]["provider_attempts"], 0)
                self.assertEqual(pred["usage"]["replay_enabled"], arm in ("A","C"))
                grade(self.cases[0], self.gold[0], pred)

    def test_one_shot_requires_all_sources(self):
        with self.assertRaises(ValueError):
            benchmark.run_case(self.cases[0], "B", "stub", compose, tool_budget=4)

    def test_grader_rejects_mixed_or_exceeded_budgets(self):
        out = [benchmark.run_case(case, "A", tool_budget=limit)
               for case, limit in zip(self.cases[:2], [4, 5])]
        with self.assertRaises(ValueError):
            compare(self.cases[:2], self.gold[:2], out)
        out[0]["usage"]["tool_budget"] = 3
        with self.assertRaises(ValueError):
            grade(self.cases[0], self.gold[0], out[0])

    def test_latency_percentiles_and_fallback(self):
        def unavailable(body):
            raise TimeoutError()
        out = [benchmark.run_case(c, "C", "stub", unavailable) for c in self.cases[:20]]
        for i, row in enumerate(out, 1):
            row["usage"]["duration_ms"] = i
        summary = compare(self.cases[:20], self.gold[:20], out)["summary"]
        self.assertEqual(summary["median_latency_ms"], 10.5)
        self.assertEqual(summary["p95_latency_ms"], 19)
        self.assertEqual(summary["fallback_frequency"]["value"], 1)
        self.assertIsNone(summary["tokens"]["total"])

    def test_demo_opt_in_precedes_startup(self):
        with patch.object(sys,"argv",["demo.py","--planner","gemini"]), patch("tracepilot.demo.source") as source, \
             patch("sys.stderr",io.StringIO()), self.assertRaises(SystemExit):
            demo.main()
        source.assert_not_called()

    @patch.dict(os.environ, {"TRACEPILOT_MODEL":"gemini-3.5-flash-lite"}, clear=True)
    def test_mock_gemini_workflow(self):
        def fake(mode, body):
            self.assertEqual((mode,body["model"]), ("gemini","gemini-3.5-flash-lite"))
            return compose(body)
        with patch("tracepilot.planner.request",side_effect=fake) as send, patch("sys.stdout", new_callable=io.StringIO) as out:
            with patch.object(sys, "argv", ["smoke.py","--provider","gemini","--authorize-live-request"]):
                smoke.main()
            self.assertEqual(json.loads(out.getvalue())["provider_attempts"], 1)
            self.assertEqual(send.call_count, 1)
            with tempfile.TemporaryDirectory() as folder:
                public = Path(folder)/"cases.jsonl"
                public.write_text("".join(json.dumps(c)+"\n" for c in self.cases[:2]), encoding="utf8")
                args = ["benchmark.py",str(public),"--arm","C","--provider","gemini",
                        "--authorize-provider-attempts","4","--tool-budget","4"]
                with patch.object(sys, "argv", args):
                    benchmark.main()
                results = [json.loads(line) for line in out.getvalue().splitlines()[1:]]
                self.assertEqual(len(results), 2)
                self.assertEqual(send.call_count, 5)
                self.assertTrue(all(row["usage"]["tool_budget"] == 4 for row in results))


class AdditionalControls(unittest.TestCase):
    def test_two_refusals_do_not_prove_which_one_blocked_a_shared_consumer(self):
        b = Snapshot()
        b.edge("link", "producer", "stage")
        b.edge("link2", "other", "stage")
        b.refuse(60, 403, api="producer")
        b.add("runs", "other_response", 60, "other", http_status=429)
        r = investigate(b.data.__getitem__)["report"]
        self.assertEqual(r["diagnosis"]["kind"], "ambiguous")
        self.assertFalse(r["confidence_detail"]["factors"])

    def test_downstream_resumption_after_block(self):
        b = Snapshot()
        b.edge("link", "source", "stage")
        b.refuse(60, 503)
        b.run("later",120,10,10)
        r = investigate(b.data.__getitem__)["report"]
        self.assertIsNone(r["root_cause"])
        self.assertEqual(r["episodes"][-1]["role"], "recovered")

    def test_expected_zero_is_not_an_unexpected_filter_loss(self):
        d = filtered().data
        d["runs"]["records"][-1]["expected_rows_out"] = 0
        self.assertIsNone(investigate(d.__getitem__)["report"]["root_cause"])

    def test_fresh_write_can_still_have_a_shortfall(self):
        b = Snapshot(0)
        b.run("last",900,40,3,expected_rows_out=40)
        result = investigate(b.data.__getitem__)
        self.assertEqual(result["report"]["verdict"],"false_alarm")
        self.assertEqual(result["report"]["throughput"][0]["kind"],"partial_loss")
        self.assertFalse(result["withdrawals"]["runs"]["report"]["throughput"])

    def test_conflicting_baseline_must_not_contradict_a_hypothesis(self):
        b = filtered()
        b.failure("conflict", 0)
        report = investigate(b.data.__getitem__)["report"]
        self.assertFalse(any(h["hypothesis_id"]=="input_shift" and h["counterevidence"]
                             for h in report["hypotheses"]))

    def test_relabelled_replay_cannot_enter_no_replay_scorecard(self):
        cases, labels, _ = robustness_fixtures()
        p = benchmark.run_case(cases[0], "A")
        p["arm"] = "D_rules"
        with self.assertRaises(ValueError):
            grade(cases[0], labels[0], p)


class HistoricalContinuity(unittest.TestCase):
    def test_producer_must_supply_the_baseline_consumer(self):
        b = Snapshot().contract()
        b.data["lineage"]["records"][1]["at"] = stamp(40)
        report = investigate(b.data.__getitem__)["report"]
        self.assertIsNone(report["root_cause"])
        self.assertEqual(report["diagnosis"]["kind"], "insufficient")
        self.assertTrue(report["missing"])

    def test_gap_before_rerouting_precludes_comparing_batches(self):
        b = filtered()
        b.data["lineage"]["records"][0]["valid_until"] = stamp(25)
        b.edge("bridge", "stage", "bridge", 40)
        b.edge("next", "bridge", "aggregate", 40)
        result = investigate(b.data.__getitem__)
        report = result["report"]
        self.assertIsNone(report["root_cause"])
        self.assertIsNone(result["experiment"])
        self.assertFalse(any(h["hypothesis_id"] == "input_shift" and h["counterevidence"]
                             for h in report["hypotheses"]))
        self.assertTrue(any("path" in item for item in report["missing"]))

    def test_prefer_continuous_path_over_recent_shortcut(self):
        b = filtered()
        b.data["lineage"]["records"][0]["at"] = stamp(5)
        b.edge("left", "stage", "bridge")
        b.edge("right", "bridge", "aggregate")
        report = investigate(b.data.__getitem__)["report"]
        self.assertEqual(report["diagnosis"]["causes"], ["configuration"])
        refs = report["diagnosis"]["evidence_ids"]
        self.assertNotIn(b.ids["path"], refs)
        self.assertTrue({b.ids["left"], b.ids["right"]} <= set(refs))

    def test_count_without_outcome_does_not_establish_recovery(self):
        b = filtered()
        b.add("runs", "incomplete", 120, "stage", rows_out=1)
        r = investigate(b.data.__getitem__)["report"]
        self.assertEqual([ep["role"] for ep in r["episodes"]], ["initiating"])
        self.assertFalse(any("successful result" in step["statement"] for step in r["chain"]))


class MockedGateway(unittest.TestCase):
    @patch.dict(os.environ, {"TRACEPILOT_MODEL":"gemini-3.5-flash-lite",
                             "GEMINI_API_KEY":"SYNTHETIC_SECRET"}, clear=True)
    def test_demo_through_mocked_https(self):
        from contextlib import nullcontext
        b = filtered(True)
        requests = []
        def record(method, path, payload, headers):
            self.assertEqual(method, "POST")
            self.assertEqual(path, "/v1beta/openai/chat/completions")
            requests.append(json.loads(payload))
        def respond(size):
            leaders = ("input_shift","configuration") if len(requests)==2 else ("configuration","input_shift")
            msg = compose(requests[-1], leaders)
            return json.dumps(msg).encode()
        with tempfile.TemporaryDirectory() as folder, patch("tracepilot.providers.http.client.HTTPSConnection") as gateway:
            temp = Path(folder)
            (temp / "web").mkdir()
            (temp / "web" / "view.html").write_bytes((demo.HERE / "web" / "view.html").read_bytes())
            conn = gateway.return_value
            conn.request.side_effect = record
            response = conn.getresponse.return_value
            response.status = 200
            response.read.side_effect = respond
            args = ["demo.py", "--case","drift","--seed","17","--planner","gemini",
                    "--tool-budget","4","--authorize-provider-attempts","2"]
            with patch.object(demo, "HERE", temp), patch.object(sys, "argv", args), \
                 patch("tracepilot.demo.source", return_value=nullcontext(0)), patch("builtins.print"), \
                 patch("tracepilot.demo.read", side_effect=lambda name, port: b.data[name]):
                demo.main()
            self.assertEqual(len(requests),2)
            self.assertNotIn("SYNTHETIC_SECRET", json.dumps(requests))
            html = (temp/"output/index.html").read_text(encoding="utf8")
            self.assertNotIn("SYNTHETIC_SECRET",html)
            usage = json.loads(next((temp/"output").glob("*/usage.json")).read_text(encoding="utf8"))
            self.assertEqual(usage["proposal_review"]["outcome"],"consistent")
            self.assertEqual(usage["provider_attempts"],2)
            self.assertFalse(usage["fallback"])
