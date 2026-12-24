"""Offline integration checks for the portable dashboard. Browser QA is in check_reports."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
import shutil
import unittest
from unittest.mock import patch

import dashboard
from tests.check_reports import validate
from tracepilot.demo import render
from tracepilot.investigation import investigate
from evaluation.robustness import filtered


class DashboardTests(unittest.TestCase):
    def test_one_command_without_generated_files_or_packages(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(root / "dashboard.py", folder)
            for name in ("tracepilot", "evaluation", "web"):
                shutil.copytree(root / name, Path(folder) / name, ignore=shutil.ignore_patterns("__pycache__"))
            subprocess.run([sys.executable, "-B", "-S", "dashboard.py"], cwd=folder,
                           check=True, capture_output=True, timeout=20)
            text = (Path(folder)/"output/dashboard.html").read_text(encoding="utf8")
            self.assertNotRegex(text, r'<(?:script|link|img)\b[^>]*\b(?:src|href)=')
            self.assertIn("connect-src 'none'", text)
            data = json.loads(re.search(r'id="data">(.*?)</script>', text, re.S)[1])
            self.assertEqual(len(data["gallery"]), 10)

    def test_export_is_offline_and_contains_no_answer_keys(self):
        with patch("tracepilot.planner.request", side_effect=AssertionError("Network call")):
            cases = list(dashboard.recordings())
        self.assertEqual(len({case["title"] for case in cases}), 11)
        for case in cases:
            self.assertGreater(validate(case), 1)
            self.assertEqual(case["usage"]["provider_attempts"], 0)
            self.assertLessEqual(case["usage"]["tool_calls"], 5)
            self.assertEqual(set(case), {"title","usage","observations","report","withdrawals","experiment"})
            for field in ("gold","cause_proofs","finding_proofs","expected_kind"):
                self.assertNotIn('"'+field+'"', json.dumps(case))
        self.assertEqual(cases[-1]["usage"]["execution"], "scripted")
        self.assertEqual(cases[-1]["usage"]["decisions"][1]["revision"]["change"], "contradicted")

    def test_recording_is_opt_in_and_does_not_change_the_investigation(self):
        data = filtered().data
        expected = investigate(data.__getitem__)
        reads = []
        def read(name):
            reads.append(name)
            return data[name]
        actual = investigate(read, record=True)
        self.assertNotIn("observations", expected)
        self.assertEqual(actual["report"], expected["report"])
        self.assertEqual(actual["experiment"], expected["experiment"])
        self.assertEqual(actual["usage"]["decisions"], expected["usage"]["decisions"])
        self.assertEqual(reads, ["alert", *actual["observations"]])
        self.assertEqual(len(reads), expected["usage"]["read_calls_including_alert"])

    def test_observations_respect_each_withdrawal(self):
        for case in dashboard.recordings():
            for name, sub in case["withdrawals"].items():
                self.assertNotIn(name, sub["observations"])
                self.assertFalse(sub["usage"]["decisions"])
                self.assertEqual(list(sub["observations"]), [a["tool"] for a in sub["report"]["actions"]])
                for src, rows in sub["observations"].items():
                    if name == "Unrelated changes" and src == "changes":
                        self.assertLess(len(rows), len(case["observations"][src]))
                    else:
                        self.assertEqual(rows, case["observations"][src])

    def test_captures_only_allowlisted_sanitized_as_of_observations(self):
        b = filtered()
        b.add("runs", "uncited", 160, "other", outcome="failed", raw_text="private_text",
              note="</script><script>bad()</script>", password="synthetic_test")
        b.failure("future", 901)
        result = investigate(b.data.__getitem__, record=True)
        self.assertIn(b.ids["uncited"], json.dumps(result["observations"]))
        for text in (b.ids["future"], "private_text", "bad()", "synthetic_test"):
            self.assertNotIn(text, render(result))
        result["title"] = "</script><script>bad()</script>"
        self.assertNotIn(result["title"], render(result))

    def test_earlier_and_later_replays_keep_separate_proof(self):
        case = list(dashboard.recordings())[1]
        first, later = case["report"]["episodes"]
        self.assertNotEqual(first["replay"]["matrix"], later["replay"]["matrix"])
        self.assertNotEqual(first["replay"]["evidence_ids"], later["replay"]["evidence_ids"])
        removed = case["withdrawals"]["changes"]
        self.assertIsNone(removed["experiment"])
        self.assertFalse(any("replay" in e for e in removed["report"]["episodes"]))
