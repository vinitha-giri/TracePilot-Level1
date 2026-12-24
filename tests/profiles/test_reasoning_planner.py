import unittest
from unittest.mock import patch
from agentic import RULES, Evidence, HypothesisAgent, VerifierAgent
import reasoning_planner
from reasoning_planner import EvidencePlanner
import holdout_benchmark

class ReasoningPlannerTests(unittest.TestCase):
    def test_offline_planner_is_explicit_and_preserves_allowlisted_evidence(self):
        evidence = RULES['payment']['evidence']
        result = EvidencePlanner('offline').plan(evidence, RULES['payment']['hypotheses'])
        self.assertEqual(result['mode'], 'deterministic_fallback')
        self.assertEqual(set(result['ordered_ids']), {e.id for e in evidence})
        self.assertEqual(result['model_calls'], 0)


    def test_model_plan_is_schema_validated_and_cached(self):
        evidence = RULES['payment']['evidence']
        calls = []
        def fake_invoke(client, context, system, validate, send, retry=False):
            ids = [item['id'] for item in reversed(context['evidence'])]
            accepted = validate({'evidence_order':ids,'rationale':'Prioritise corroborating signals.'}, {})
            client.calls.append({'status':'accepted'})
            calls.append(1)
            return accepted
        with patch('reasoning_planner.settings', return_value='test-model'), \
             patch('reasoning_planner.invoke', side_effect=fake_invoke):
            first = EvidencePlanner('gemini').plan(evidence, RULES['payment']['hypotheses'])
            second = EvidencePlanner('gemini').plan(evidence, RULES['payment']['hypotheses'])
        self.assertEqual(first['mode'], 'llm_assisted')
        self.assertFalse(first['cache_hit'])
        self.assertTrue(second['cache_hit'])
        self.assertEqual(second['model_calls'], 0)
        self.assertEqual(len(calls), 1)

    def test_open_world_benchmark_abstains_on_unmapped_unknown_cases(self):
        result = holdout_benchmark.run(seed=2026, per_cell=10)
        self.assertEqual(result['levels']['unknown_cause']['coverage'], 0.0)
        self.assertEqual(result['levels']['unknown_cause']['wrong_verified'], 0)
        self.assertEqual(result['metrics']['specificity'], 1.0)

    def test_provider_misconfiguration_is_reported_without_exposing_secrets(self):
        with patch.dict('os.environ', {}, clear=True):
            planner = EvidencePlanner('gemini')
            self.assertEqual(planner.mode, 'offline')
            result = planner.plan(RULES['payment']['evidence'], RULES['payment']['hypotheses'])
            self.assertEqual(result['mode'], 'deterministic_fallback')
            self.assertEqual(result['failure'], 'invalid_or_incomplete_provider_configuration')

    def test_unknown_unmapped_evidence_cannot_verify_known_cause(self):
        hypotheses = RULES['payment']['hypotheses']
        evidence = [Evidence(f'U-{i}', 'unknown_signal', 'unmapped', 'unmapped') for i in range(5)]
        ranked = HypothesisAgent().generate(hypotheses, evidence)
        verdict = VerifierAgent().verify(ranked, evidence)
        self.assertEqual(verdict['status'], 'ABSTAIN')
        self.assertIsNone(verdict['winning_hypothesis'])

if __name__ == '__main__':
    unittest.main()
