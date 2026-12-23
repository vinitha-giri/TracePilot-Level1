import json, unittest
from approval_package import build, render_markdown
from concepts import concept_signals
from evaluate_generic import build as bundle, evaluate
from generic_investigator import investigate_bundle, _clean

def case(*messages, **extra):
    return bundle(dict({"id": "t", "logs": [["zeta-unit", 5, m] for m in messages]}, **extra))

class ConceptTests(unittest.TestCase):
    def test_entity_and_state_are_both_needed(self):
        self.assertEqual(concept_signals("the property was renamed")["schema_or_data_contract"], 3)
        self.assertNotIn("schema_or_data_contract", concept_signals("the meeting was renamed"))
        self.assertEqual(concept_signals("disk has plenty of space; no memory pressure"), {})

    def test_routine_activity_is_not_a_cause(self):
        for message in ("Removed an unused column from the report as planned", "Old token revoked during routine rotation",
                        "Partner call volume is within quota", "Container killed during scheduled scale-down"):
            with self.subTest(message=message):
                self.assertEqual(investigate_bundle(case(message))["status"], "INCONCLUSIVE")

    def test_package_and_rejected_evidence(self):
        b = case("Partner is throttling our calls")
        b["sources"]["logs"].append({"timestamp": "2026-12-20T00:00:00Z", "component": "zeta-unit", "message": "<img src=x> [click](http://evil)"})
        result = investigate_bundle(b)
        package = build(result)
        self.assertEqual(package["human_approval"]["status"], "PENDING")
        self.assertEqual(package["rejected_evidence"][0]["reason"], "outside_lookback")
        text = render_markdown(package)
        self.assertNotIn("<img", text)
        self.assertNotIn(" [click]", text)
        json.dumps(package)

    def test_scorer_and_new_masks(self):
        out = evaluate([{"id": "a", "expect": None, "observed": 0, "kind": "false_alarm"}])
        self.assertEqual(out["false_positives"], 0)
        for text, secret in (("GSTIN 36ABCDE1234F1Z5", "ABCDE1234F"), ("UPI id: ravi.k@okbank", "ravi.k")):
            self.assertNotIn(secret, _clean(text)[0])

if __name__ == "__main__":
    unittest.main()
