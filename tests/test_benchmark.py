"""Regression tests for the separation of prediction, release and grading."""
import copy
import json
import sys
import unittest
from unittest.mock import patch

from tracepilot import investigation
from evaluation.benchmark import main, run_case, public
from evaluation.evaluate import fixtures
from evaluation.scorecard import compare, grade, summarize
from tests.test_revision import envelope
from tests.test_providers import compose


class Evaluation(unittest.TestCase):
    def setUp(self):
        self.cases,self.gold=fixtures()
        self.case=self.cases[0]
        self.label=self.gold[0]

    def test_development_and_ablation(self):
        for arm,expected in [("A",5),("D_rules",3)]:
            outputs=[run_case(case,arm) for case in self.cases]
            metrics=compare(self.cases,self.gold,outputs)["summary"]
            self.assertEqual(metrics["root_cause_accuracy"]["n"],expected)
            self.assertEqual(metrics["detection"]["recall"]["d"],7)
            self.assertEqual(metrics["correct_abstention"]["d"],1)
            self.assertEqual(metrics["multi_cause"]["recall"]["d"],2)
            self.assertEqual(metrics["false_alarm_correct"]["d"],2)
            self.assertEqual(metrics["provider_attempts"],0)
            if arm=="D_rules":
                self.assertIsNone(metrics["multi_cause"]["precision"]["value"])

    def test_single_prompt_grades_wrong_answer_without_repair(self):
        posted=[]
        def guess(body):
            posted.append(body)
            data=json.loads(body["messages"][1]["content"])
            metric=next(r["id"] for r in data["metrics"] if "last_write_utc" in r)
            return envelope(dict(verdict="false_alarm",kind="false_alarm",causes=[],
                                 finding_ids=["alert",metric],cause_ids=[]))
        out=run_case(self.case,"B","stub",guess)
        self.assertEqual(out["prediction"]["verdict"],"false_alarm")
        self.assertFalse(out["verifier_approved"])
        self.assertEqual((len(posted),len(out["reads"])),(1,6))
        self.assertEqual(out["usage"]["attempts"][0]["returned_model"],"scripted-test")
        self.assertFalse(grade(self.case,self.label,out)["supported_verdict"])
        for v in ("shipment_view","normalize","region","SGP","dev01","E-","cause_proofs"):
            self.assertNotIn(v,json.dumps(posted))

    def test_missed_model_result_is_not_abstention(self):
        def outage(body):
            raise TimeoutError()
        case,gold=self.cases[5],self.gold[5]
        out=run_case(case,"B","stub",outage)
        self.assertIsNone(out["prediction"])
        self.assertEqual(out["usage"]["model_calls"],1)
        row=grade(case,gold,out)
        self.assertFalse(row["correct_abstention"])
        self.assertIsNone(summarize([row])["tokens"]["total"])

    def test_valid_but_irrelevant_and_unknown_citations(self):
        out=run_case(self.case,"A")
        ids=out["prediction"]["cause_ids"]
        ids.append(self.case["snapshot"]["metrics"]["records"][1]["id"])
        row=grade(self.case,self.label,out)
        self.assertEqual(row["valid"],row["citations"])
        self.assertLess(row["relevant"],row["valid"])
        self.assertFalse(row["supported_cause"])
        self.assertTrue(row["false_blame"])
        ids[-1]="E-ffffffffffff"
        row=grade(self.case,self.label,out)
        self.assertLess(row["valid"],row["citations"])
        ids.pop()
        ids.pop()
        row=grade(self.case,self.label,out)
        self.assertFalse(row["supported_cause"])

    def test_mismatches_fail_closed(self):
        out=run_case(self.case,"A")
        with self.assertRaises(ValueError):
            compare(self.cases,self.gold,[out])
        with self.assertRaises(ValueError):
            compare([self.case],[self.label],[out,out])
        changed=copy.deepcopy(self.case)
        changed["snapshot"]["alert"]["threshold"]=42
        with self.assertRaises(ValueError):
            grade(changed,self.label,out)
        with self.assertRaises(ValueError):
            public(dict(self.case,gold=self.label))
        changed["snapshot"]["runs"]["records"][0]["label"]="leak"
        with self.assertRaises(ValueError):
            public(changed)

    def test_alternative_proof_and_mixed_order(self):
        d=self.case["snapshot"]
        d["metrics"]["records"].reverse()
        for r in d["runs"]["records"]:
            if "rows_in" in r:
                r.update(rows_in=53,rows_out=53 if r["rows_out"] else 0,dimensions={"region":{"IN":53}})
        out=run_case(self.case,"A")
        self.assertTrue(grade(self.case,self.label,out)["supported_cause"])
        self.assertEqual(out["usage"]["tool_calls"],4)

    def test_no_labels_pass_into_solver(self):
        with patch("evaluation.benchmark.investigate",wraps=investigation.investigate) as solve:
            run_case(self.case,"A")
        reader=solve.call_args.args[0]
        for key in ("id","label","gold","case","expected","live"):
            with self.assertRaises(ValueError):
                reader(key)

    def test_live_evaluation_requires_explicit_budget(self):
        with patch.object(sys,"argv",["benchmark.py","sample","--arm","C","--provider","gemini"]), \
             patch("evaluation.benchmark.records",return_value=[self.case]),patch("evaluation.benchmark.run_case") as solve, \
             patch("sys.stderr"):
            with self.assertRaises(SystemExit):
                main()
            solve.assert_not_called()

    def test_same_scripted_controller_with_and_without_replay(self):
        on=run_case(self.case,"C","stub",compose)
        off=run_case(self.case,"D","stub",compose)
        self.assertEqual(on["usage"]["mode"],"stub")
        self.assertEqual(on["usage"]["model_calls"],2)
        self.assertEqual(off["usage"]["model_calls"],2)
        self.assertEqual(on["reads"],["alert","metrics","lineage","runs","changes"])
        self.assertEqual(off["reads"],on["reads"]+["contracts"])
        self.assertTrue(on["prediction"]["causes"])
        self.assertFalse(off["prediction"]["causes"])
        self.assertFalse(off["usage"]["replay_enabled"])

    def test_spurious_second_cause_cannot_boost_recall(self):
        out=run_case(self.case,"A")
        out["prediction"].update(kind="multiple",causes=["configuration","input_shift"])
        row=grade(self.case,self.label,out)
        self.assertTrue(row["false_blame"])
        self.assertEqual((row["multi_tp"],row["multi_pred"],row["multi_actual"]),(0,2,0))

    def test_unknown_truth_is_excluded_from_binary_detection(self):
        case=copy.deepcopy(self.case)
        del case["snapshot"]["metrics"]
        gold=dict(self.label,verdict="undetermined",kind="insufficient",
                  causes=[],cause_proofs=[],finding_proofs=[["alert"]])
        out=run_case(case,"A")
        metrics=summarize([grade(case,gold,out)])
        self.assertIsNone(metrics["detection"]["recall"]["value"])
        self.assertEqual(metrics["correct_abstention"]["n"],1)

    def test_one_shot_refuses_to_truncate(self):
        case=copy.deepcopy(self.case)
        runs=case["snapshot"]["runs"]["records"]
        runs.extend(dict(runs[0],id=f"E-{i:012x}") for i in range(750))
        def forbidden(body):
            raise AssertionError("Over-budget payload reached the transport")
        out=run_case(case,"B","stub",forbidden)
        self.assertIsNone(out["prediction"])
        self.assertEqual(out["usage"]["failed_attempts"],["input_budget"])
