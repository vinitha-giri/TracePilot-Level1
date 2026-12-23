import unittest
from agentic import AgenticInvestigator, ObserverAgent, InvestigatorAgent, HypothesisAgent, VerifierAgent, RULES
from ops_center import SCENARIOS

class AgenticTests(unittest.TestCase):
    def setUp(self): self.agent=AgenticInvestigator()
    def test_all_scenarios_are_verified_with_expected_root_cause(self):
        expected={"payment":"Database connection pool exhaustion","freshness":"Upstream CDC producer stalled","deploy":"Configuration regression after deployment"}
        for key,cause in expected.items():
            with self.subTest(key=key):
                result=self.agent.run(key,SCENARIOS[key])
                self.assertEqual(result["status"],"VERIFIED")
                self.assertEqual(result["diagnosis"]["cause"],cause)
                self.assertGreaterEqual(len(result["evidence"]),3)
    def test_investigation_is_read_only(self):
        for key in SCENARIOS:
            result=self.agent.run(key,SCENARIOS[key])
            self.assertEqual(result["safety"]["target_writes"],0)
            self.assertEqual(result["safety"]["write_capable_tools"],0)
            self.assertEqual(result["safety"]["external_connections"],0)
    def test_observer_rejects_incomplete_signal(self):
        with self.assertRaises(ValueError): ObserverAgent().observe("payment",{"signal":"latency"})
    def test_verifier_abstains_without_corroborating_evidence(self):
        hypotheses=RULES["payment"]["hypotheses"]
        ranked=HypothesisAgent().generate(hypotheses, [])
        verdict=VerifierAgent().verify(ranked, [])
        self.assertEqual(verdict["status"],"ABSTAIN")
        self.assertIsNone(verdict["winning_hypothesis"])

    def test_verifier_requires_three_independent_supporting_signals(self):
        hypotheses=RULES["payment"]["hypotheses"]
        only_one=[RULES["payment"]["evidence"][0]]
        ranked=HypothesisAgent().generate(hypotheses, only_one)
        verdict=VerifierAgent().verify(ranked, only_one)
        self.assertEqual(verdict["status"],"ABSTAIN")
        two=[RULES["payment"]["evidence"][0], RULES["payment"]["evidence"][4]]
        self.assertEqual(VerifierAgent().verify(HypothesisAgent().generate(hypotheses,two),two)["status"],"ABSTAIN")

    def test_unknown_scenario_rejected(self):
        with self.assertRaises(ValueError): self.agent.run("unknown",{})
    def test_investigator_selects_only_known_evidence(self):
        evidence,trace=InvestigatorAgent().investigate(RULES["payment"]["evidence"],RULES["payment"]["hypotheses"])
        self.assertTrue(evidence); self.assertEqual(len(evidence),len(trace))
        self.assertTrue(set(e.id for e in evidence).issubset(set(e.id for e in RULES["payment"]["evidence"])))

if __name__=="__main__": unittest.main()
