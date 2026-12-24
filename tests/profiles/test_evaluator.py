import contextlib, io, json, os, tempfile, unittest
from pathlib import Path
from evaluate_cases import VERDICTS, dumps, evaluate, main

HERE = Path(__file__).resolve().parents[2]
EXAMPLES = json.loads((HERE / "eval_cases_example.json").read_text(encoding="utf-8"))
BY_ID = {c["id"]: c for c in EXAMPLES}

def case(name, **change):
    return dict(BY_ID[name], **change)

class ValidationTests(unittest.TestCase):
    def rejected(self, item, message):
        out = evaluate([item])
        self.assertEqual((out["cases"], out["accuracy"]), (0, None))
        self.assertIn(message, out["invalid_cases"][0]["error"])

    def test_loophole_is_closed(self):
        item = case("unknown-latency")
        del item["expected_verdict"]
        self.rejected(item, "required")
        for empty in ([], "", None, {}):
            self.assertEqual(evaluate([case("unknown-latency", expected_verdict=empty)])["cases"], 0)

    def test_malformed_values(self):
        for bad in ("unknown", ["UNKNOWN", 1], [["UNKNOWN"]], ["UNKNOWN", "UNKNOWN"], 5, True):
            with self.subTest(bad=bad):
                self.assertEqual(evaluate([case("unknown-latency", expected_verdict=bad)])["cases"], 0)

    def test_category_rules(self):
        for item, message in ((case("unknown-latency", expected_verdict="NO_ANOMALY"), "unknown cases"),
                              (case("lookalike-pool", expected_verdict="VERIFIED"), "truth cause"),
                              (case("normal", expected_verdict="UNKNOWN"), "normal cases"),
                              (case("two-faults", truth=BY_ID["two-faults"]["truth"][:1]), "two truth causes"),
                              (case("known-pool", expected_verdict=["VERIFIED", "PROBABLE"]), "exactly VERIFIED"),
                              (case("unknown-latency", category="Unknown"), "category"),
                              (case("known-pool", truth=BY_ID["known-pool"]["truth"] * 2), "repeats")):
            with self.subTest(message=message):
                self.rejected(item, message)

    def test_duplicate_id_and_non_list(self):
        self.assertIn("duplicate", evaluate([case("normal"), case("normal")])["invalid_cases"][0]["error"])
        with self.assertRaises(ValueError):
            evaluate({"cases": []})

class ScoringTests(unittest.TestCase):
    def test_inconclusive_is_not_unknown_unless_allowed(self):
        weak = case("unknown-latency", metrics={"api_latency_p95": 4000})
        out = evaluate([weak])
        self.assertEqual((out["unknown_rejection_rate"], out["accuracy"], out["cause_accuracy"]), (0.0, 0.0, 1.0))
        self.assertEqual(out["confusion_matrix_expected_by_actual"]["UNKNOWN"]["INCONCLUSIVE"], 1)
        out = evaluate([dict(weak, expected_verdict=["UNKNOWN", "INCONCLUSIVE"])])
        self.assertEqual((out["unknown_rejection_rate"], out["accuracy"]), (1.0, 1.0))
        self.assertEqual(out["confusion_matrix_expected_by_actual"]["INCONCLUSIVE"]["INCONCLUSIVE"], 1)

    def test_partial_multiple_cause_is_not_exact(self):
        item = case("two-faults")
        item["metrics"] = dict(item["metrics"], orders_db_p95=30, orders_db_trace_share=3)
        out = evaluate([item])
        row = out["results"][0]
        self.assertEqual((row["verdict_match"], row["cause_match"], out["multi_fault_exact"]), (True, False, 0.0))
        self.assertEqual((out["precision"], out["recall"], out["f1"]), (1.0, 0.5, 0.6667))

    def test_metrics_against_hand_counted_errors(self):
        fooled = case("lookalike-pool", metrics=BY_ID["known-pool"]["metrics"])
        out = evaluate([fooled, case("known-pool")])
        self.assertEqual({k: out["counts"][k] for k in ("tp", "fp", "fn", "tn")}, {"tp": 1, "fp": 1, "fn": 0, "tn": 4})
        self.assertEqual((out["precision"], out["specificity"], out["false_positive_rate"], out["false_negative_rate"],
                          out["false_verification_rate"], out["unknown_rejection_rate"]), (0.5, 0.8, 0.2, 0.0, 0.5, 0.0))

    def test_not_applicable_is_null_and_matrix_is_complete(self):
        out = evaluate([case("normal")])
        for key in ("precision", "recall", "f1", "false_negative_rate", "false_verification_rate",
                    "unknown_rejection_rate", "multi_fault_exact"):
            self.assertIsNone(out[key], key)
        matrix = out["confusion_matrix_expected_by_actual"]
        self.assertEqual((list(matrix), [list(r) for r in matrix.values()]), (list(VERDICTS), [list(VERDICTS)] * 5))

class CommandTests(unittest.TestCase):
    def run_main(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "cases.json")
            Path(path).write_text(text, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                return main(["evaluate_cases.py", path]), out.getvalue()

    def test_exit_codes_bom_and_json_output(self):
        code, out = self.run_main("\ufeff" + json.dumps(EXAMPLES))
        self.assertEqual((code, json.loads(out)["cases"]), (0, len(EXAMPLES)))
        for bad in ("[]", "{}", "not json", json.dumps(EXAMPLES + [{}])):
            self.assertEqual(self.run_main(bad)[0], 2, bad[:20])

    def test_compact_output_round_trips(self):
        report = evaluate(EXAMPLES)
        self.assertEqual(json.loads(dumps(report)), report)

if __name__ == "__main__":
    unittest.main()
