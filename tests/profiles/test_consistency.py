import copy, unittest
from pathlib import Path
import runs
from agentic import investigate
from ops_center import SCENARIOS
from report import render

HTML = (Path(__file__).resolve().parents[2] / "web" / "intake.html").read_text(encoding="utf-8")

class ConsistencyTests(unittest.TestCase):
    def test_trace_never_claims_hypotheses_were_eliminated(self):
        for key in SCENARIOS:
            result = investigate(key, dict(SCENARIOS[key]))
            keys = [h["key"] for h in result["hypotheses"]]
            borne = set()
            for step in (s for s in result["agent_trace"] if s["action"] == "READ_EVIDENCE"):
                self.assertNotIn("live hypotheses", step["reason"])
                self.assertEqual(sorted(step["considered"]), sorted(keys))
                self.assertEqual(set(step["without_prior_evidence"]), set(keys) - borne)
                borne |= set(step["bears_on"])

    def test_two_scores_are_labelled_separately(self):
        view = runs.create("payment", SCENARIOS["payment"])
        result = view["result"]
        self.assertEqual(result["leading_hypothesis"]["evidence_score"], result["hypotheses"][0]["evidence_score"])
        page = render(view["state"], result)
        self.assertIn(f"Investigation confidence: {result['confidence']}/100", page)
        self.assertIn("Leading hypothesis score", page)
        self.assertIn("Investigation confidence</dt>", HTML)
        self.assertIn("Leading hypothesis score</dt>", HTML)

    def test_stored_snapshot_is_not_overwritten_by_live_refresh(self):
        first = runs.create("payment", SCENARIOS["payment"], live=True)
        kept = copy.deepcopy(first)
        second = runs.create("payment", SCENARIOS["payment"], live=True)
        self.assertNotEqual(first["result"]["run_id"], second["result"]["run_id"])
        self.assertEqual(runs.get(kept["result"]["run_id"]), kept)
        self.assertIn("not refreshed", render(kept["state"], kept["result"]))
        self.assertIn("captured ", HTML)

    def test_clock_and_causality_labels(self):
        view = runs.create("deploy", SCENARIOS["deploy"])
        page = render(view["state"], view["result"])
        self.assertIn("illustrative clock", view["result"]["time_basis"])
        self.assertIn("does not establish", view["result"]["causality_note"])
        self.assertIn("does not establish", page)
        self.assertNotIn("illustrative clock", runs.create("deploy", SCENARIOS["deploy"], "lookalike")["result"]["time_basis"])

    def test_removed_panels_are_back(self):
        for element in ("timeline", "eventstream", "trace"):
            self.assertIn(f'id="{element}"', HTML)

if __name__ == "__main__":
    unittest.main()
