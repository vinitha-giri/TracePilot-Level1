import json, threading, unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from ops_center import Handler, SCENARIOS

class OpsCenterTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.server=ThreadingHTTPServer(("127.0.0.1",0),Handler); cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start(); cls.base=f"http://127.0.0.1:{cls.server.server_port}"
 @classmethod
 def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
 def test_preflight_is_safe_and_explains_demo_boundaries(self):
  with urlopen(self.base+"/api/preflight") as r: d=json.load(r)
  self.assertEqual(d["mode"],"READ_ONLY"); self.assertEqual(d["target_writes"],0)
  self.assertFalse(d["secrets_exposed"]); self.assertIn("illustrative",d["context_sources"]["lineage"])
  self.assertEqual(d["planner"]["state"],"offline")
 def test_health_is_read_only(self):
  with urlopen(self.base+"/api/health") as r: d=json.load(r)
  self.assertEqual(d["mode"],"READ_ONLY"); self.assertFalse(d["writes_to_target"])
 def test_every_scenario_has_evidence_and_confidence(self):
  for name in SCENARIOS:
   with self.subTest(name=name), urlopen(self.base+"/api/state?scenario="+name) as r: d=json.load(r)
   self.assertGreaterEqual(d["confidence"],0); self.assertLessEqual(d["confidence"],100); self.assertGreaterEqual(len(d["evidence"]),3); self.assertTrue(d["graph"])
 def test_agentic_investigation_endpoint_returns_verified_evidence(self):
  for name in SCENARIOS:
   with self.subTest(name=name), urlopen(self.base+"/api/investigation?scenario="+name) as r: d=json.load(r)
   self.assertEqual(d["status"],"VERIFIED")
   self.assertTrue(d["diagnosis"]["cause"])
   self.assertGreaterEqual(len(d["agent_trace"]),4)
   self.assertEqual(d["safety"]["target_writes"],0)
 def test_live_event_endpoint_is_read_only(self):
  with urlopen(self.base+"/api/events?scenario=payment") as r: d=json.load(r)
  self.assertTrue(d["read_only"]); self.assertGreaterEqual(len(d["events"]),2)
 def test_unknown_scenario_rejected(self):
  with self.assertRaises(HTTPError) as cm: urlopen(self.base+"/api/state?scenario=unknown")
  self.assertEqual(cm.exception.code,400)
 def test_mutating_methods_rejected(self):
  for method in ("POST","PUT","PATCH","DELETE"):
   with self.subTest(method=method):
    req=Request(self.base+"/api/state",method=method)
    with self.assertRaises(HTTPError) as cm: urlopen(req)
    self.assertEqual(cm.exception.code,405)
if __name__=="__main__": unittest.main()
