"""TracePilot enterprise operations center demo (stdlib only, read-only API)."""
from __future__ import annotations
import argparse, base64, binascii, hmac, json, os, signal, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from agentic import investigate
from telemetry_runtime import next_observation, evidence_for
from otel_adapter import STORE, make_receiver
import holdout_benchmark, threading
from report import render
from generic_investigator import investigate_bundle
import approval_package
from preflight import snapshot as preflight_snapshot
import signature, runs

ROOT = Path(__file__).resolve().parent

SCENARIOS = {
 "payment": {
  "title":"Payment authorization latency spike", "incident":"INC-2026-1222-084", "severity":"P1", "domain":"Payments", "signal":"p95 latency", "value":"4.82 s", "baseline":"320 ms", "threshold":"1.0 s", "delta":"+1,406%", "service":"payment-api", "cause":"Database connection pool exhaustion", "confidence":96,
  "summary":"The payment API is waiting for database connections. The pool is saturated while database query time remains near baseline, pointing to connection acquisition rather than slow SQL.",
  "timeline":[["10:14:02","Deploy completed","payment-api · v2.8.4","info"],["10:14:18","Connection wait begins rising","pool.wait_p95 · 1.9 s","warn"],["10:14:31","Latency SLO breached","payment-api · p95 4.82 s","bad"],["10:14:34","Anomaly detected","3 consecutive windows above threshold","bad"],["10:14:39","Investigation started","Read-only evidence collection","info"],["10:14:43","Root cause verified","Pool saturation + deployment correlation","good"]],
  "metrics":[["API p95 latency","4.82 s","320 ms","bad"],["Pool active connections","100 / 100","42 / 100","bad"],["Pool wait p95","2.41 s","18 ms","bad"],["DB query p95","41 ms","38 ms","good"],["HTTP 5xx rate","8.7%","0.2%","bad"],["CPU utilization","38%","35%","good"]],
  "services":[["web-checkout","healthy", "99.99%"],["payment-api","critical","91.3%"],["orders-db","healthy","99.98%"],["fraud-engine","healthy","99.97%"],["notification-worker","healthy","99.99%"]],
  "graph":[["web-checkout","payment-api","request"],["payment-api","orders-db","connection pool"],["payment-api","fraud-engine","risk check"],["orders-db","notification-worker","CDC"]],
  "evidence":[["E-101","Metric","Pool active connections reached 100/100 for 6 consecutive samples.","Strongly supports pool exhaustion."],["E-102","Metric","Pool wait p95 increased to 2.41 s; baseline was 18 ms.","Direct evidence of connection acquisition delay."],["E-103","Metric","Database query p95 stayed stable at 41 ms (baseline 38 ms).","Weakens slow-query hypothesis."],["E-104","Change","payment-api v2.8.4 deployed 16 seconds before the first pool-wait increase.","Temporal correlation; deployment is a likely trigger, not proof of the exact code change."],["E-105","Trace","Request spans show 71% of payment latency inside DB connection acquisition.","Independent trace corroboration."]],
  "alternatives":[["Slow database queries","Ruled down","Query p95 is stable."],["Fraud provider degradation","Ruled down","Fraud-engine latency is normal."],["Connection pool exhaustion","Strongly supported","Pool saturation and wait time agree."]],
  "recommendation":"Inspect the v2.8.4 connection lifecycle and pool sizing in a controlled review. Do not auto-restart or change pool settings from TracePilot.",
 },
 "freshness": {
  "title":"Inventory data freshness breach", "incident":"INC-2026-1222-091", "severity":"P2", "domain":"Data Platform", "signal":"data freshness lag", "value":"47 min", "baseline":"3 min", "threshold":"10 min", "delta":"+1,467%", "service":"inventory-sync", "cause":"Upstream CDC producer stalled", "confidence":94,
  "summary":"The inventory table is stale because the upstream change-data-capture producer stopped advancing its source watermark. The warehouse load job is healthy but has no new records to consume.",
  "timeline":[["09:42:00","Last source event","inventory-cdc · offset 884201","info"],["09:45:00","Watermark stops advancing","source lag begins","warn"],["10:20:00","Freshness SLO breached","inventory snapshot · 35 min","bad"],["10:29:00","Anomaly detected","freshness 47 min > 10 min","bad"],["10:29:04","Investigation started","Read-only evidence collection","info"],["10:29:11","Root cause verified","Producer heartbeat missing; consumer idle","good"]],
  "metrics":[["Freshness lag","47 min","3 min","bad"],["CDC source watermark","09:42 UTC","10:29 UTC","bad"],["Producer heartbeat","missing","every 30 s","bad"],["Warehouse job success","100%","100%","good"],["Consumer CPU","8%","11%","good"],["Rows ingested / min","0","2,400","bad"]],
  "services":[["order-service","healthy","99.99%"],["inventory-cdc","critical","0 events/min"],["stream-consumer","degraded","idle"],["warehouse-loader","healthy","100% runs"],["inventory-api","degraded","stale reads"]],
  "graph":[["order-service","inventory-cdc","CDC events"],["inventory-cdc","stream-consumer","Kafka topic"],["stream-consumer","warehouse-loader","batch"],["warehouse-loader","inventory-api","snapshot"]],
  "evidence":[["E-201","Metric","Source watermark has not advanced since 09:42 UTC.","Direct source-side staleness evidence."],["E-202","Heartbeat","No producer heartbeat observed for 47 minutes; expected every 30 seconds.","Strong evidence of producer stoppage."],["E-203","Job run","Warehouse loader succeeded at 10:28 UTC with 0 input rows.","Consumer is healthy but has no upstream data."],["E-204","Lineage","inventory-cdc is the only upstream writer for the affected topic.","Localizes the fault to the producer path."],["E-205","Metric","Consumer CPU is 8%, with no backlog growth.","Weakens consumer-capacity hypothesis."]],
  "alternatives":[["Warehouse loader failure","Ruled down","Latest load completed successfully."],["Consumer overload","Ruled down","Low CPU and no growing backlog."],["CDC producer stalled","Strongly supported","Watermark and heartbeat stopped together."]],
  "recommendation":"Have the data-platform owner inspect CDC connector health and source connectivity. TracePilot only observes and does not restart the connector or replay data.",
 },
 "deploy": {
  "title":"Checkout error-rate regression", "incident":"INC-2026-1222-103", "severity":"P1", "domain":"Checkout", "signal":"HTTP 5xx rate", "value":"12.4%", "baseline":"0.18%", "threshold":"1.0%", "delta":"+6,789%", "service":"checkout-api", "cause":"Configuration regression after deployment", "confidence":91,
  "summary":"A newly deployed checkout configuration routes requests to an unavailable tax endpoint. Errors begin immediately after the rollout, while database and payment dependencies remain healthy.",
  "timeline":[["11:06:10","Release started","checkout-api · v5.14.0","info"],["11:06:27","Config revision applied","tax_endpoint = tax-v2.internal","warn"],["11:06:34","5xx rate increases","checkout-api · 4.1%","bad"],["11:06:51","SLO breached","5xx rate 12.4%","bad"],["11:06:55","Investigation started","Read-only evidence collection","info"],["11:07:02","Root cause verified","Tax endpoint connection failures","good"]],
  "metrics":[["HTTP 5xx rate","12.4%","0.18%","bad"],["Tax dependency errors","1,842/min","2/min","bad"],["Tax dependency p95","timeout","84 ms","bad"],["Orders DB p95","32 ms","30 ms","good"],["Payment dependency p95","110 ms","105 ms","good"],["Pod readiness","100%","100%","good"]],
  "services":[["web-checkout","degraded","87.6%"],["checkout-api","critical","87.6%"],["tax-service","critical","unreachable"],["orders-db","healthy","99.99%"],["payment-api","healthy","99.98%"]],
  "graph":[["web-checkout","checkout-api","request"],["checkout-api","tax-service","tax quote"],["checkout-api","orders-db","write"],["checkout-api","payment-api","authorize"]],
  "evidence":[["E-301","Metric","Tax dependency failures rose to 1,842/min after rollout.","Directly ties errors to tax dependency."],["E-302","Change","Config revision 7 changed tax_endpoint to tax-v2.internal at 11:06:27.","Change precedes the first error increase."],["E-303","Trace","Failed spans terminate at tax-v2.internal with connection refused.","Request-level corroboration."],["E-304","Metric","Orders DB and payment dependency latency remain at baseline.","Weakens shared infrastructure failure."],["E-305","Health","tax-v2.internal health probe is unreachable from checkout namespace.","Confirms endpoint reachability issue."]],
  "alternatives":[["Database outage","Ruled down","DB latency and health are normal."],["Payment provider outage","Ruled down","Payment dependency is healthy."],["Tax endpoint config regression","Strongly supported","Config change and failed traces align."]],
  "recommendation":"Ask the release owner to review the tax endpoint configuration and deployment diff. Any rollback or configuration edit must be performed by an authorized operator outside TracePilot.",
 }
}

class Handler(BaseHTTPRequestHandler):
    server_version = "TracePilotReadOnly/1.0"
    timeout = 15
    def log_message(self, fmt, *args): pass
    def end_headers(self):
        self.send_header("X-Frame-Options","DENY"); self.send_header("Referrer-Policy","no-referrer")
        super().end_headers()
    hits, hits_lock = {}, threading.Lock()
    def log_request(self, code="-", size="-"):
        path=os.environ.get("TRACEPILOT_AUDIT_LOG")
        if not path: return
        line=json.dumps({"time":datetime.now(timezone.utc).isoformat(),"client":self.client_address[0],"method":self.command,
                         "path":urlparse(self.path).path[:100],"status":int(code)})
        try:
            with self.hits_lock, open(path,"a",encoding="utf-8") as handle: handle.write(line+"\n")
        except OSError: print("audit log write failed")
    def limited(self):
        limit=int(os.environ.get("TRACEPILOT_RATE_LIMIT","0"))
        if not limit: return False
        with self.hits_lock:
            now=time.monotonic(); key=self.client_address[0]
            recent_hits=[t for t in self.hits.get(key,[]) if now-t<60]
            over=len(recent_hits)>=limit
            self.hits[key]=recent_hits if over else recent_hits+[now]
        return over
    def refused(self):
        if self.limited(): self.send_json({"error":"rate limit exceeded"},429); return True
        """DNS-rebinding guard on loopback, then optional token (Bearer, or Basic password for browsers)."""
        if self.server.server_address[0]=="127.0.0.1" and self.headers.get("Host","").rsplit(":",1)[0] not in ("127.0.0.1","localhost"):
            self.send_json({"error":"forbidden host"},403); return True
        token=os.environ.get("TRACEPILOT_API_TOKEN","")
        if not token or urlparse(self.path).path=="/api/health": return False
        scheme,_,value=self.headers.get("Authorization","").partition(" ")
        if scheme=="Basic":
            try: value=base64.b64decode(value,validate=True).decode().partition(":")[2]
            except (binascii.Error,UnicodeError): value=""
        if scheme in ("Basic","Bearer") and hmac.compare_digest(value.encode(),token.encode()): return False
        self.send_response(401); self.send_header("WWW-Authenticate",'Basic realm="TracePilot"'); self.send_header("Content-Length","0"); self.end_headers(); return True
    def send_json(self, obj, status=200):
        body=json.dumps(obj, separators=(",",":" )).encode()
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.send_header("Cache-Control","no-store"); self.send_header("X-TracePilot-Access","READ-ONLY"); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.refused(): return
        try: self.route()
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as exc:
            print(f"request failed: {type(exc).__name__}")
            self.send_json({"error":"internal error"},500)
    def route(self):
        p=urlparse(self.path)
        if p.path in ("/", "/index.html"):
            body=(ROOT/"ops_center.html").read_bytes(); self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body); return
        if p.path=="/api/state":
            q=parse_qs(p.query); key=q.get("scenario",["payment"])[0]
            if key not in SCENARIOS: return self.send_json({"error":"unknown scenario","available":list(SCENARIOS)},400)
            data=dict(SCENARIOS[key]); data["scenario"]=key; data["server_time"]=datetime.now(timezone.utc).isoformat(); data["sequence"]=int(time.time())
            data["access_mode"]="READ_ONLY"; data["source"]="TracePilot synthetic telemetry environment"
            # Small deterministic movement makes each poll a fresh synthetic observation,
            # while keeping the diagnosis stable and reproducible.
            tick=data["sequence"] % 9
            data["telemetry_tick"]=tick
            if key=="payment":
                data["metrics"][0][1]=f"{4.68+tick*0.045:.2f} s"
                data["metrics"][1][1]=f"{98+tick%3} / 100"
                data["metrics"][2][1]=f"{2.18+tick*0.035:.2f} s"
            elif key=="freshness":
                data["metrics"][0][1]=f"{47+tick//3} min"
                data["metrics"][2][1]=f"{46+tick} min ago"
            else:
                data["metrics"][0][1]=f"{12.1+tick*0.04:.1f}%"
                data["metrics"][1][1]=f"{1800+tick*17:,}/min"
            return self.send_json(data)
        if p.path=="/api/dashboard" or (p.path=="/api/report" and "run=" in p.query):
            q=parse_qs(p.query); arg=lambda k,d: q.get(k,[d])[0]
            if p.path=="/api/report":
                view=runs.get(arg("run",""))
                if not view: return self.send_json({"error":"unknown or expired run"},404)
                result,state=view["result"],view["state"]
                if arg("format","html")=="json": return self.send_json({"data":result["assessment"]["data"],"title":state["title"],"service":state["service"],"investigation":result})
                body=render(state,result).encode()
                self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'"); self.send_header("X-Content-Type-Options","nosniff"); self.end_headers(); self.wfile.write(body); return
            key=arg("scenario","payment")
            if key not in SCENARIOS: return self.send_json({"error":"unknown scenario"},400)
            try: return self.send_json(runs.create(key,SCENARIOS[key],arg("case","fault"),arg("source","synthetic"),arg("live","")=="1",tuple(x for x in arg("withdraw","").split(",") if x)))
            except ValueError as exc: return self.send_json({"error":str(exc)},400)
        if p.path in ("/api/assess","/api/report","/api/investigation"):
            q=parse_qs(p.query); arg=lambda k,d: q.get(k,[d])[0]
            key=arg("scenario","payment"); source=arg("source","synthetic"); case=arg("case","fault")
            fmt=arg("format","html" if p.path=="/api/report" else "json")
            if key not in SCENARIOS: return self.send_json({"error":"unknown scenario","available":list(SCENARIOS)},400)
            state=dict(SCENARIOS[key]); state["source"]="TracePilot synthetic telemetry environment"
            try:
                if source not in ("synthetic","otlp") or fmt not in ("json","html") or case not in signature.CASES: raise ValueError("unknown source, format or case")
                obs=signature.from_otlp(key,STORE.snapshot()) if source=="otlp" else None
                if source=="otlp": case="external"
                result=investigate(key,state,None,tuple(x for x in arg("withdraw","").split(",") if x),obs,case)
            except ValueError as exc: return self.send_json({"error":str(exc)},400)
            if fmt=="html":
                body=render(state,result).encode()
                self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'"); self.send_header("X-Content-Type-Options","nosniff"); self.end_headers(); self.wfile.write(body); return
            if p.path=="/api/assess": return self.send_json(result["assessment"])
            if p.path=="/api/report": return self.send_json({"data":result["assessment"]["data"],"title":state["title"],"service":state["service"],"investigation":result})
            return self.send_json(result)
        if p.path=="/api/events":
            q=parse_qs(p.query); key=q.get("scenario",["payment"])[0]
            if key not in SCENARIOS: return self.send_json({"error":"unknown scenario","available":list(SCENARIOS)},400)
            state=SCENARIOS[key]; tick=int(time.time())
            events=[{"id":f"EV-{tick}-{i+1}","timestamp":datetime.now(timezone.utc).isoformat(),
                     "service":state["service"],"signal":state["signal"],"severity":state["severity"],
                     "message":msg,"mode":"SYNTHETIC_READ_ONLY"}
                    for i,msg in enumerate([f"Observed {state['signal']} at {state['value']} (threshold {state['threshold']})",
                                            f"Baseline comparison: {state['baseline']}; deviation {state['delta']}",
                                            f"Affected service path: {state['service']}; investigation snapshot refreshed"])]
            return self.send_json({"events":events,"source":"synthetic telemetry simulator","read_only":True})
        if p.path=="/api/telemetry/stream":
            q=parse_qs(p.query); key=q.get("scenario",["payment"])[0]
            if key not in SCENARIOS: return self.send_json({"error":"unknown scenario","available":list(SCENARIOS)},400)
            return self.send_json(next_observation(key))
        if p.path=="/api/live-investigation":
            q=parse_qs(p.query); key=q.get("scenario",["payment"])[0]
            if key not in SCENARIOS: return self.send_json({"error":"unknown scenario","available":list(SCENARIOS)},400)
            telemetry=next_observation(key)
            if not telemetry["detection"]["detected"]:
                return self.send_json({"telemetry":telemetry,"investigation":None,
                    "status":"MONITORING","message":"No threshold breach observed; root-cause investigation has not been triggered."})
            state=dict(SCENARIOS[key]); state["source"]="TracePilot synthetic streaming telemetry"
            now=time.time()
            obs=[{"name":m["name"],"value":m["value"],"unit":m["unit"],"time":now,"source":"synthetic-stream"} for m in telemetry["metrics"]]
            obs+=signature.stream_confirmers(key,True,now)
            result=investigate(key,state,evidence_for(key,telemetry),(),obs)
            result["safety"]["external_connections"]=0
            result["safety"]["note"]="Live synthetic stream evidence plus static lab evidence; no target-system mutation path."
            return self.send_json({"telemetry":telemetry,"investigation":result,"status":"INVESTIGATED"})
        if p.path=="/api/generic-example":
            example=ROOT/"examples"/"generic_sql_incident.json"
            if not example.is_file(): return self.send_json({"error":"example bundle unavailable"},404)
            return self.send_json(json.loads(example.read_text(encoding="utf-8")))
        if p.path=="/api/ready": return self.send_json({"ready":(ROOT/"ops_center.html").is_file()})
        if p.path=="/api/history": return self.send_json({"runs":runs.recent()})
        if p.path=="/api/health": return self.send_json({"status":"operational","mode":"READ_ONLY","scenarios":list(SCENARIOS),"writes_to_target":False,"agentic_pipeline":True,"streaming_telemetry":True,"detector":"multi-signal threshold + stream-integrity checks"})
        if p.path=="/api/preflight": return self.send_json(preflight_snapshot())
        if p.path=="/api/otlp/metrics": return self.send_json(STORE.snapshot())
        if p.path=="/api/calibration": return self.send_json(holdout_benchmark.run())
        return self.send_json({"error":"not found"},404)
    def do_POST(self):
        if self.refused(): return
        path=urlparse(self.path).path
        # This endpoint accepts an incident bundle for analysis only. It never
        # forwards data to target systems and never persists or mutates state.
        if path != "/api/generic-investigation":
            return self.send_json({"error":"method not allowed","message":"Only the generic analysis endpoint accepts POST; target-system mutations are not supported."},405)
        try:
            raw_length=self.headers.get("Content-Length", "")
            if not raw_length.isdigit(): return self.send_json({"error":"Content-Length required"},411)
            length=int(raw_length)
            if length <= 0 or length > 1_000_000: return self.send_json({"error":"Request body must be between 1 byte and 1 MB"},413)
            raw=self.rfile.read(length)
            if len(raw)!=length: return self.send_json({"error":"Incomplete request body"},400)
            bundle=json.loads(raw.decode("utf-8"))
            result=investigate_bundle(bundle)
            return self.send_json({"status":"ANALYSED","investigation":result,
                "approval_package_markdown":approval_package.render_markdown(approval_package.build(result)),
                "execution":{"target_connections":0,"target_writes":0,"persisted":False,
                             "mode":"LOCAL_READ_ONLY_BUNDLE_ANALYSIS"}})
        except (UnicodeDecodeError,json.JSONDecodeError,ValueError,RecursionError) as exc:
            return self.send_json({"error":"invalid incident bundle","detail":str(exc)[:300]},400)
    do_PUT=do_POST; do_PATCH=do_POST; do_DELETE=do_POST

def main():
    ap=argparse.ArgumentParser(description="Launch the TracePilot read-only operations center")
    ap.add_argument("--host",default="127.0.0.1"); ap.add_argument("--port",type=int,default=8787); 
    ap.add_argument("--otlp-port",type=int,help="enable the OTLP/HTTP metrics receiver (off by default)")
    ap.add_argument("--otlp-host",default="127.0.0.1")
    ap.add_argument("--allow-unauthenticated-network",action="store_true",help="permit a non-loopback --host; the dashboard has no login")
    args=ap.parse_args()
    token=os.environ.get("TRACEPILOT_API_TOKEN","")
    if token and len(token)<16: ap.error("TRACEPILOT_API_TOKEN must be at least 16 characters")
    if args.host not in ("127.0.0.1","localhost") and not token and not args.allow_unauthenticated_network:
        ap.error("the dashboard has no authentication; non-loopback --host needs --allow-unauthenticated-network")
    os.environ.setdefault("TRACEPILOT_RATE_LIMIT","600")
    def stop(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    httpd=ThreadingHTTPServer((args.host,args.port),Handler)
    if args.otlp_port is not None:
        receiver=make_receiver(args.otlp_host,args.otlp_port)
        threading.Thread(target=receiver.serve_forever,daemon=True).start()
        print(f"OTLP/HTTP JSON receiver: http://{args.otlp_host}:{receiver.server_port}/v1/metrics")
    print(f"TracePilot Operations Center: http://{args.host}:{args.port}")
    print("Mode: READ-ONLY · Synthetic telemetry lab · No external systems are contacted")
    try: httpd.serve_forever()
    except KeyboardInterrupt: print("\nTracePilot stopped.")
    finally: httpd.server_close()
if __name__=="__main__": main()
