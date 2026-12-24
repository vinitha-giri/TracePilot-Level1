"""Audit regressions. Only the adapters see the development scenario."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests.test_investigator import snapshot, check


class AuditRegressions(unittest.TestCase):
    def test_change_of_mechanism_without_recovery(self):
        data, drift = snapshot(), snapshot("drift")
        runs = data["runs"]["records"]
        # One empty batch under the new rule, then old rule with changed inputs.
        rules = data["changes"]["records"]
        rules.append(dict(rules[0], id="E-100000000001", at=runs[8]["at"]))
        runs[8:] = drift["runs"]["records"][8:]
        report = check(data)["report"]
        self.assertIsNone(report["root_cause"])
        self.assertEqual(set(report["diagnosis"]["causes"]), {"input_shift", "configuration"})
        self.assertEqual([(e["role"], e["causes"]) for e in report["episodes"]],
                         [("initiating", ["configuration"]), ("sustaining", ["input_shift"])])
        self.assertIn(rules[-1]["id"], report["diagnosis"]["evidence_ids"])

    def test_late_edge_does_not_promote_an_earlier_unrelated_failure(self):
        data = snapshot()
        expected = check(data)["report"]["diagnosis"]
        edge = data["lineage"]["records"][1]
        data["lineage"]["records"].append(dict(edge, component="neighbor",
            at=data["runs"]["records"][12]["at"], id="E-100000000002"))
        data["runs"]["records"].append(dict(component="neighbor", outcome="failed",
            at=data["changes"]["records"][1]["at"], id="E-100000000003"))
        self.assertEqual(check(data)["report"]["diagnosis"], expected)

    def test_republished_contract_preserves_transition(self):
        data = snapshot("schema")
        changes = data["contracts"]["records"]
        new = changes[-1]
        changes.append(dict(new, id="E-100000000004", fields=new["fields"][::-1],
                            at=new["at"].replace("45Z", "50Z")))
        report = check(data)["report"]
        self.assertEqual(report["diagnosis"]["causes"], ["contract"])
        self.assertIn(new["id"], report["diagnosis"]["evidence_ids"])

    def test_partial_loss_compared_with_observed_yield(self):
        data = snapshot()
        for run in data["runs"]["records"]:
            if run.get("rows_out") == 0:
                run["rows_out"] = 1
        report = check(data)["report"]
        self.assertTrue(any("partial" in x["statement"].lower() for x in report["chain"]))
        self.assertIsNone(report["root_cause"])  # the deployed filter predicts zero
        self.assertEqual(report["throughput"][0]["expected"], 120)

    def test_scripted_demo_is_a_valid_first_command(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(__file__).resolve().parents[1]
            for name in ("tracepilot", "web"):
                shutil.copytree(root / name, Path(directory) / name, ignore=shutil.ignore_patterns("__pycache__"))
            run = subprocess.run([sys.executable, "-B", "-m", "tracepilot.stub_demo"], cwd=directory,
                                 text=True, capture_output=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertTrue((Path(directory) / "output/scripted/index.html").is_file())

    def test_withdrawal_rebuilds_entire_retry_view(self):
        result = check(snapshot("retry"))
        self.assertTrue(result["report"]["chain"])
        withdrawn = result["withdrawals"]["runs"]
        self.assertIn("report", withdrawn)
        self.assertEqual(withdrawn["report"]["verdict"], "false_alarm")
        self.assertFalse(withdrawn["report"]["chain"])
        self.assertFalse(withdrawn["report"]["episodes"])
        self.assertFalse(withdrawn["usage"]["decisions"])
        self.assertNotIn("runs", [row["source"] for row in withdrawn["report"]["evidence"]])
