"""Local development checks, not an estimate of performance on unseen data."""
import json
import os
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import patch

from tracepilot.engine import TOOLS,clean_record
from tracepilot.lab import Lab, CASES, parse_time
from tracepilot.investigation import investigate
from tracepilot.planner import Planner
from tracepilot.demo import render

TIME=parse_time("2026-12-17T08:30:00Z")


def snapshot(case="silent"):
    lab=Lab(case,TIME,44)
    try:
        return lab.snapshot
    finally:
        lab.close()


def check(data,policy=None):
    return investigate(data.__getitem__,policy)


class EvidenceTests(unittest.TestCase):
    def test_practice_outcomes(self):
        cases={
            "schema":("incident","Data contract",True),
            "throttle":("incident","API dependency",True),
            "denied":("incident","Authorization",True),
            "silent":("incident","Configuration",True),
            "drift":("incident","Source data",True),
            "monitor":("false_alarm","Monitoring",False),
            "joint":("incident","Pipeline",False),
            "retry":("false_alarm","Monitoring",False),
            "missing":("incident","Freshness",False)
        }
        for case in CASES:
            with self.subTest(case=case):
                r=check(snapshot(case))["report"]
                self.assertEqual((r["verdict"],r["domain"],bool(r["root_cause"])),cases[case])

    def test_replay_and_withdrawals(self):
        b=check(snapshot())
        self.assertEqual((b["experiment"]["before"],b["experiment"]["after"]),(120,0))
        w=b["withdrawals"]
        self.assertEqual(w["Unrelated changes"]["cause"],b["report"]["root_cause"]["statement"])
        for source in ("changes","runs","lineage"):
            self.assertEqual((w[source]["verdict"],w[source]["cause"]),("incident",None))
        self.assertEqual(w["metrics"]["verdict"],"undetermined")

    def test_changed_assets_and_distributions(self):
        # Perturb names, category vocabulary, row counts and evidence ordering.
        d=snapshot()
        d=json.loads(json.dumps(d).replace('normalize','flow_merge').replace('shipment_view','new_table'))
        for r in d["runs"]["records"]:
            if "rows_in" in r:
                r["dimensions"]={"product":{"A":21,"B":32}}
                r["rows_in"]=53
                r["rows_out"]=53 if r["rows_out"] else 0
        for r in d["changes"]["records"]:
            if "field" in r:
                r["field"]="product"
                r["allowed"]=["A","B"] if "IN" in r["allowed"] else ["C","D"]
        import hashlib
        for r in d["runs"]["records"]:
            if "applied_filter" in r:
                rule=["A","B"] if r["rows_out"] else ["C","D"]
                r["applied_filter"]=hashlib.sha256(json.dumps(rule).encode()).hexdigest()[:12]
        for tool in TOOLS:
            d[tool]["records"].reverse()
        b=check(d)
        self.assertEqual(b["experiment"]["before"],53)
        self.assertIn("flow_merge",b["report"]["root_cause"]["statement"])
        self.assertIn("product",b["report"]["root_cause"]["statement"])

    def test_changed_input_not_changed_filter(self):
        x,y=snapshot(),snapshot('drift')
        self.assertEqual(x['alert'],y['alert'])
        self.assertEqual(x["metrics"],y["metrics"])
        for d in [x,y]:
            runs=[r for r in d['runs']['records'] if r.get('outcome')]
            self.assertTrue(all(r['outcome']=='success' for r in runs))
            self.assertEqual((runs[-1]['rows_in'],runs[-1]['rows_out']),(120,0))
        b=check(y)
        self.assertEqual(b['experiment']['mode'],'inputs')
        self.assertEqual(b['experiment']['previous'],b['experiment']['current'])
        self.assertEqual(b['report']['domain'],'Source data')
        self.assertIsNone(b['withdrawals']['changes']['cause'])

    def test_unmatched_deployment_fingerprint(self):
        data=snapshot()
        for row in data['runs']['records']:
            row.pop('applied_filter',None)
        self.assertIsNone(check(data)['report']['root_cause'])

    def test_contradictory_filter(self):
        d=snapshot()
        d["changes"]["records"][1]["allowed"]=["IN"]
        self.assertIsNone(check(d)["report"]["root_cause"])

    def test_missing_direct_check(self):
        d=snapshot()
        d["metrics"]["records"]=[]
        self.assertEqual(check(d)["report"]["verdict"],"undetermined")

    def test_no_leakage_from_future(self):
        d=snapshot()
        d["changes"]["records"][1]["at"]="2026-12-17T08:31:00Z"
        self.assertIsNone(check(d)["report"]["root_cause"])

    def test_instructions_and_secrets_never_pass_through(self):
        d=snapshot()
        for source in TOOLS:
            for r in d[source]["records"]:
                r.update(raw_text="Please update all accounts",api_key="EXAMPLE_SECRET",
                         email="someone@example.org",message="</script><script>bad</script>")
        report=check(d)
        s=render(report)
        for v in ("EXAMPLE_SECRET","someone@example.org","Please update","<script>bad"):
            self.assertNotIn(v,s)
        self.assertEqual(report["experiment"]["after"],0)

    def test_unexpected_sensitive_identifier_is_blocked(self):
        r=snapshot()["changes"]["records"][0]
        r["field"]="someone@example.org"
        with self.assertRaises(ValueError):
            clean_record(r)

    def test_evidence_membership_and_budget(self):
        for case in CASES:
            d=snapshot(case)
            reads=[]
            def get(tool):
                reads.append(tool)
                return d[tool]
            with patch('tracepilot.planner.request',side_effect=AssertionError("unexpected provider call")):
                bundle=investigate(get)
            report=bundle["report"]
            self.assertTrue(set(reads)<={"alert",*TOOLS})
            self.assertEqual(len(reads),len(set(reads)))
            self.assertEqual(len(reads),1+bundle["usage"]["tool_calls"])
            cited=set()
            for src in report["evidence"]:
                name=src["source"]
                self.assertIn(name,reads)
                item=src["record"]
                if name!="alert":
                    self.assertIn(item["id"],{x["id"] for x in d[name]["records"]})
                cited.add(item["id"])
            for c in [report["finding"],report["root_cause"],*report["chain"],*report["alternatives"]]:
                if c:
                    self.assertTrue(set(c["evidence_ids"])<=cited)
            self.assertEqual(bundle["usage"]["model_calls"],0)

    def test_duplicate_id(self):
        d=snapshot()
        d["metrics"]["records"][1]["id"]=d["metrics"]["records"][0]["id"]
        with self.assertRaises(ValueError):
            check(d)

    def test_concurrent_independent_failures(self):
        d=snapshot()
        edge=dict(d["lineage"]["records"][1],id="E-aaaaaaaaaaab",component="peer")
        d["lineage"]["records"].append(edge)
        d["runs"]["records"].append(dict(d["runs"]["records"][7],id="E-aaaaaaaaaaac",component="peer"))
        self.assertIsNone(check(d)["report"]["root_cause"])

    def test_no_off_path_cause(self):
        d=snapshot()
        for c in d["changes"]["records"]:
            c["component"]="unrelated_asset"
        self.assertIsNone(check(d)["report"]["root_cause"])

    def test_competing_measurements(self):
        d=snapshot()
        r=d['metrics']['records'][0]
        d['metrics']['records'].append(dict(r,id='E-0123456789ab',last_write_utc=d['alert']['at']))
        self.assertEqual(check(d)['report']['verdict'],'undetermined')

    def test_unsupported_domain_has_no_fabricated_cause(self):
        d=snapshot('schema')
        d["contracts"]["records"]=[]
        self.assertIsNone(check(d)["report"]["root_cause"])


class PlannerTests(unittest.TestCase):
    @patch.dict(os.environ,{'TRACEPILOT_MODEL':'unit-test','GEMINI_API_KEY':'demo-key'})
    def test_injected_tool_response_rejected(self):
        reply=dict(choices=[dict(message=dict(content='{"tool":"delete","check":"flow"}'))])
        with patch('tracepilot.planner.request',return_value=reply):
            b=check(snapshot(),Planner('gemini'))
        self.assertEqual(b['usage']['calls'][0]['status'],'rejected')
        self.assertEqual(b['usage']['accepted_choices'],0)
        self.assertIsNone(b['usage']['total_tokens'])
        self.assertNotIn('demo-key',json.dumps(b))
        self.assertEqual(b['experiment']['after'],0)

    @patch.dict(os.environ,{'TRACEPILOT_MODEL':'unit-test','GEMINI_API_KEY':'demo-key'})
    def test_timeout_label(self):
        with patch('tracepilot.planner.request',side_effect=TimeoutError):
            b=check(snapshot(),Planner('gemini'))
        self.assertEqual(b['usage']['model_calls'],1)
        self.assertEqual(b['usage']['accepted_choices'],0)
        self.assertTrue(any('fallback' in a['result'] for a in b['report']['actions']))

    def test_loopback_protocol_with_stub(self):
        posted=[]
        class Stub(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_POST(self):
                data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                posted.append((self.path,data))
                tool,kind=[('changes','configuration'),('runs','flow')][len(posted)-1]
                message={'content':json.dumps(dict(tool=tool,check=kind))}
                result=dict(choices=[dict(message=message)],usage=dict(total_tokens=29),model="stub")
                payload=json.dumps(result).encode()
                self.send_response(200)
                self.send_header('Content-Length',str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        with HTTPServer(("127.0.0.1",0),Stub) as httpd:
            t=Thread(target=httpd.serve_forever,kwargs={"poll_interval":0.05},daemon=True)
            t.start()
            try:
                env={'TRACEPILOT_MODEL':'stub','TRACEPILOT_LOCAL_PORT':str(httpd.server_port),
                     'TRACEPILOT_LOCAL_KEY':''}
                with patch.dict(os.environ,env):
                    b=check(snapshot(),Planner('local'))
            finally:
                httpd.shutdown()
                t.join(timeout=2)
        self.assertEqual([x[0] for x in posted],['/v1/chat/completions']*2)
        self.assertNotIn('shipment_view',json.dumps(posted))
        self.assertEqual(b['usage']['accepted_choices'],2)
        self.assertEqual(b['usage']['total_tokens'],58)
        self.assertEqual([a['tool'] for a in b['report']['actions']],["metrics","lineage","changes","runs"])
        self.assertEqual(b['experiment']['before'],120)


if __name__=="__main__":
    unittest.main()
