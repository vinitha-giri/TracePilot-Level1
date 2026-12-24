"""Synthetic protocol tests. Explicit fake transports, never a real key or provider."""
import json
import os
import unittest
from unittest.mock import patch
from tracepilot import smoke
from tracepilot.investigation import investigate
from tracepilot.planner import Planner
from tracepilot.providers import ResponseStatus, endpoint, request
from tests.test_investigator import snapshot, check
from tests.test_revision import envelope


def compose(body, leaders=("configuration","input_shift"), tool="runs"):
    ctx=json.loads(body["messages"][1]["content"])
    obs=ctx["observations"]
    items=[]
    for name in leaders:
        choices=ctx["predictions"][name]
        source=tool if tool in choices else next(iter(choices))
        factors=name.split("+")
        against=list(dict.fromkeys(i for f in factors for i in obs["against"].get(f,[])))
        items.append(dict(factors=factors,next_tool=source,expected_observation=choices[source],
                          cited_ids=obs["cited_ids"],counterevidence=against))
    return envelope({"hypotheses":items})


class ProviderTests(unittest.TestCase):
    def test_plan_changes_outcome_under_budget(self):
        def run(order):
            def scripted(body):
                ctx=json.loads(body["messages"][1]["content"])
                if not ctx["previous"]:
                    return compose(body,order,"contracts" if order[0]=="contract" else "runs")
                if "runs" in ctx["remaining"]:
                    return compose(body)
                return compose(body,tool="changes")
            p=Planner("stub",transport=scripted)
            return investigate(snapshot().__getitem__,p,tool_budget=4)
        useful=run(["configuration","contract"])
        distracted=run(["contract","configuration"])
        self.assertEqual(useful["report"]["domain"],"Configuration")
        self.assertIsNone(distracted["report"]["root_cause"])
        self.assertEqual(distracted["usage"]["proposal_review"]["outcome"],"unsupported")
        self.assertEqual(useful["usage"]["provider_attempts"],0)
        self.assertEqual(useful["usage"]["execution"],"scripted")

    def test_combined_proposal_and_independent_rejection(self):
        def combined(body):
            ctx=json.loads(body["messages"][1]["content"])
            return compose(body,("configuration+input_shift","configuration"),
                           "changes" if ctx["previous"] else "runs")
        b=check(snapshot("joint"),Planner("stub",transport=combined))
        self.assertEqual(b["usage"]["proposal_review"]["outcome"],"consistent")
        wrong=check(snapshot("joint"),Planner("stub",transport=lambda body:
                    compose(body)))
        self.assertEqual(wrong["usage"]["proposal_review"]["outcome"],"rejected")
        self.assertIsNone(wrong["report"]["root_cause"])

    @patch.dict(os.environ,{"TRACEPILOT_MODEL":"unit-model","TRACEPILOT_INPUT_USD_PER_MILLION":"2",
                            "TRACEPILOT_OUTPUT_USD_PER_MILLION":"6"})
    def test_model_wire_and_usage(self):
        def fake(mode,body):
            self.assertEqual(mode,"gemini")
            self.assertNotIn("options",json.loads(body["messages"][1]["content"]))
            self.assertNotIn("E-",body["messages"][1]["content"])
            reply=compose(body)
            reply.update(usage={"prompt_tokens":13,"completion_tokens":9},model="unit-version")
            return reply
        with patch("tracepilot.planner.request",side_effect=fake):
            b=check(snapshot(),Planner("gemini"))
        u=b["usage"]
        self.assertEqual(u["total_tokens"],44)
        self.assertAlmostEqual(u["estimated_usd"],0.00016)
        self.assertEqual(u["calls"][1]["returned_model"],"unit-version")
        self.assertEqual(u["accepted_choices"],2)

    @patch.dict(os.environ,{"TRACEPILOT_MODEL":"unit-model"})
    def test_transient_retry_and_smoke_cap(self):
        with patch("tracepilot.providers.sleep"), patch("tracepilot.planner.request",side_effect=ResponseStatus(503)) as post:
            u=check(snapshot(),Planner("gemini",retry=True))["usage"]
            self.assertEqual(post.call_count,2)
            self.assertTrue(u["fallback"])
            self.assertEqual(u["execution"],"fallback")
            self.assertIsNone(u["estimated_usd"])
            with patch("sys.argv",["smoke.py","--provider","gemini","--authorize-live-request"]), patch("builtins.print"):
                with self.assertRaises(SystemExit):
                    smoke.main()
            self.assertEqual(post.call_count,3)

    def test_bad_json_and_untrusted_content(self):
        for raw in ('{"hypotheses":[],"hypotheses":[]}', '{"hypotheses":NaN}', '{}',
                    '{"tool":"runs","check":"flow"}','{"hypotheses":[],"sql":"delete"}'):
            def bad(body):
                return dict(model="sk-untrusted",choices=[dict(message=dict(content=raw))])
            b=check(snapshot(),Planner("stub",transport=bad))
            self.assertEqual(b["usage"]["accepted_choices"],0)
            self.assertNotIn("sk-untrusted",json.dumps(b))
            self.assertEqual(b["report"]["domain"],"Configuration")

    def test_reject_extra_fields(self):
        def fake(body):
            reply=compose(body)
            msg=reply["choices"][0]["message"]
            obj=json.loads(msg["content"])
            obj["hypotheses"][0]["reasoning"]="untrusted"
            msg["content"]=json.dumps(obj)
            return reply
        u=check(snapshot(),Planner("stub",transport=fake))["usage"]
        self.assertEqual(u["accepted_choices"],0)
        self.assertNotIn("untrusted",json.dumps(u))

    def test_authorized_endpoint_shape(self):
        for url in ("http://example.org","https://user@host/v1","https://host/a?b=c",
                    "https://host/../v1","file:///tmp"):
            with patch.dict(os.environ,{"TRACEPILOT_BASE_URL":url}),self.assertRaises(ValueError):
                endpoint("openai")
        with patch.dict(os.environ,{"TRACEPILOT_BASE_URL":"https://example.invalid/v1",
                                    "TRACEPILOT_API_KEY":"dummy","GEMINI_API_KEY":"dummy"}):
            with patch("tracepilot.providers.http.client.HTTPSConnection") as conn:
                res=conn.return_value.getresponse.return_value
                res.status=200
                res.read.return_value=b"{}"
                for mode,path in [("openai","/v1/chat/completions"),("gemini","/v1beta/openai/chat/completions")]:
                    request(mode,{})
                    self.assertEqual(conn.return_value.request.call_args.args[:2],("POST",path))
                    self.assertTrue(conn.return_value.close.called)

    @patch.dict(os.environ,{"TRACEPILOT_MODEL":"unit-model","GEMINI_API_KEY":""})
    def test_missing_key_does_not_count_as_a_request(self):
        with patch("tracepilot.providers.http.client.HTTPSConnection") as connection:
            result=check(snapshot(),Planner("gemini"))
        connection.assert_not_called()
        u=result["usage"]
        self.assertEqual(u["provider_attempts"],0)
        self.assertTrue(u["fallback"])
        self.assertEqual(u["failed_attempts"],["missing_key"])

    def test_timeout_not_retried_even_when_enabled(self):
        def timeout(body):
            raise TimeoutError()
        u=check(snapshot(),Planner("stub",transport=timeout,retry=True))["usage"]
        self.assertEqual(u["model_calls"],1)
        self.assertIsNone(u["total_tokens"])

    def test_token_inconsistency_is_unknown(self):
        def bad(body):
            reply=compose(body)
            reply["usage"]=dict(prompt_tokens=42,completion_tokens=10,total_tokens=12)
            return reply
        u=check(snapshot(),Planner("stub",transport=bad))["usage"]
        self.assertIsNone(u["total_tokens"])
        self.assertTrue(u["calls"][0]["usage_inconsistent"])
