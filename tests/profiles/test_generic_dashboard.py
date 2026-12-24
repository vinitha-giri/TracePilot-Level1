"""Integration tests for generic investigator dashboard wiring."""
import json, threading, unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from ops_center import Handler
from pathlib import Path

class GenericDashboardIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(timeout=2)
    def test_example_endpoint(self):
        with urlopen(self.base+'/api/generic-example') as r:
            data=json.loads(r.read()); self.assertIn('incident',data); self.assertIn('sources',data)
    def test_generic_analysis_endpoint(self):
        bundle=json.loads((Path(__file__).resolve().parents[2]/'examples'/'generic_sql_incident.json').read_text(encoding="utf8"))
        req=Request(self.base+'/api/generic-investigation',data=json.dumps(bundle).encode(),headers={'Content-Type':'application/json'},method='POST')
        with urlopen(req) as r: result=json.loads(r.read())
        self.assertEqual(result['status'],'ANALYSED')
        self.assertEqual(result['execution']['target_writes'],0)
        self.assertIn(result['investigation']['status'],('PROBABLE_RCA','INCONCLUSIVE'))
    def test_invalid_bundle_rejected(self):
        req=Request(self.base+'/api/generic-investigation',data=b'{bad json',headers={'Content-Type':'application/json'},method='POST')
        with self.assertRaises(HTTPError) as ctx: urlopen(req)
        self.assertEqual(ctx.exception.code,400)
    def test_other_post_routes_rejected(self):
        req=Request(self.base+'/api/anything',data=b'{}',method='POST')
        with self.assertRaises(HTTPError) as ctx: urlopen(req)
        self.assertEqual(ctx.exception.code,405)

if __name__=='__main__': unittest.main()
