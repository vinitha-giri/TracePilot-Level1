"""Loopback-only, read-only investigation console. Start with python -B service.py."""
import argparse
import base64
import binascii
import hmac
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import secrets
import threading
from time import perf_counter
from types import SimpleNamespace

import dashboard
from level2.integration import historical, sources
from level2.integration.desk import ReviewDesk, StaleReview
from level2.integration.export import render_html as review_html
from tracepilot import demo, reports, telemetry_api
from otel_adapter import make_receiver
import runs
import signature
from telemetry_catalog import SCENARIOS
from tracepilot import probe
from tracepilot.investigation import investigate
from tracepilot.lab import VARIANTS
from tracepilot.monitoring import Monitor
from tracepilot.platform_sim import FAULTS
from tracepilot.planner import Planner
from tracepilot.providers import settings, strict_json
from tracepilot.snapshots import MAX_UPLOAD, parse_snapshot, require, samples

HERE = Path(__file__).resolve().parent
MAX_BODY = MAX_UPLOAD * 2 + 1024


def parse_request(raw):
    body = strict_json(raw.decode("utf8"))
    require(isinstance(body, dict))
    budget = body["budget"]
    require(type(budget) is int and budget in (3, 4, 5))
    if set(body) == {"external", "budget"}:
        return budget, None, parse_snapshot(body["external"]), False
    require(set(body) == {"category", "budget", "gemini"})
    require(body["category"] in ("blind", *VARIANTS) and type(body["gemini"]) is bool)
    return budget, body["category"], None, body["gemini"]


@contextmanager
def reader(category, snapshot):
    if snapshot is not None:
        yield snapshot.__getitem__
    else:
        # Only this operator chooses a scenario. The child receives no provider environment.
        args = SimpleNamespace(case=category, seed=secrets.randbits(32), at=None,
                               attach=None, vary=True)
        with demo.source(args) as port:
            def read(source):
                return probe.read(source, port)
            read.simulation_seed = args.seed
            yield read


def execute(options, planner, send):
    budget, category, snapshot, _ = options
    run_id = secrets.token_hex(8)
    start = perf_counter()
    events = []

    def record(stage, detail, **fields):
        event = dict(run_id=run_id, sequence=len(events)+1, stage=stage, detail=detail,
                     at=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                     elapsed_ms=round((perf_counter()-start)*1000, 3), **fields)
        events.append(event)
        send(dict(event=event))

    with reader(category, snapshot) as read:
        bundle = investigate(read, planner, record=True, tool_budget=budget, on_event=record)
    usage = bundle["usage"]
    # Keep structured decisions and accounting. Neither prompts nor provider payloads are exports.
    usage.pop("system_prompt", None)
    for attempt in usage["calls"]:
        attempt.pop("input", None)
    if snapshot is None:
        usage["simulation_source"] = "Randomized synthetic lab"
        usage["simulation_seed"] = read.simulation_seed
    else:
        usage["data_origin"] = "External JSON snapshot"
    bundle.update(run_id=run_id, events=events)
    bundle["unified"] = reports.shipment(bundle, usage.get("data_origin") or usage["simulation_source"])
    return bundle


def console(enabled, recorded=None, gallery_keys=None):
    # Only the service shell gets a same-origin connection. Exported HTML remains offline.
    recorded = recorded or dashboard.build()
    page = demo.render(recorded).replace("connect-src 'none'", "connect-src 'self'", 1)
    controls = (HERE / "web" / "console.html").read_text(encoding="utf8")
    controls = controls.replace("__MODEL_ENABLED__", json.dumps(enabled))
    live = (HERE / "web" / "monitor.html").read_text(encoding="utf8")
    live = live.replace("__FAULTS__", json.dumps(FAULTS))
    intake = (HERE / "web" / "intake.html").read_text(encoding="utf8")
    review = (HERE / "web" / "review.html").read_text(encoding="utf8")
    review = review.replace("__GALLERY_KEYS__", json.dumps(gallery_keys or []))
    measured = json.loads(historical.PUBLIC.read_bytes())
    review = review.replace("__HISTORICAL__", json.dumps(measured).replace("<", "\\u003c"))
    return page.replace("</body>", controls+live+intake+review+"\n</body>").encode()


class Console(ThreadingHTTPServer):
    def __init__(self, port=8766, attempts=0):
        if attempts not in (0, 1, 2):
            raise ValueError("Invalid request cap")
        if attempts:
            model = settings("gemini")
            key = os.getenv("GEMINI_API_KEY")
            if not key or key in model:
                raise ValueError("Gemini is not safely configured")
        self.remaining = attempts
        self.lock = threading.Lock()
        self.files = samples()
        recorded = dashboard.build()
        self.reviews = ReviewDesk([recorded, *recorded["gallery"]])
        self.files["/"] = console(bool(attempts), recorded, self.reviews.keys)
        super().__init__(("127.0.0.1", port), Handler)
        self.monitor = Monitor()

    def server_close(self):
        if hasattr(self, "monitor"):
            self.monitor.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    # HTTP/1.0 connection close delimits the NDJSON response. No client-controlled paths.
    timeout = 12

    hits = {}
    hits_lock = threading.RLock()

    def log_request(self, code="-", size="-"):
        path = os.getenv("TRACEPILOT_AUDIT_LOG")
        if path:
            # No client-supplied path, query, body, IP, token or exception text in the audit log.
            row = dict(time=datetime.now(timezone.utc).isoformat(), method=self.command, status=int(code))
            try:
                with self.hits_lock, open(path, "a", encoding="utf8") as handle:
                    handle.write(json.dumps(row)+"\n")
            except OSError:
                print("Audit log unavailable.")

    def log_message(self, *args):
        pass

    def headers_for(self, status, mime, size=None):
        self.send_response(status)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-TracePilot-Access", "READ-ONLY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if size is not None:
            self.send_header("Content-Length", str(size))

    def fail(self, status, message):
        body = json.dumps({"error": message}).encode()
        self.headers_for(status, "application/json", len(body))
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        port = self.server.server_port
        if (len(self.headers.get_all("Host", [])) != 1 or
                self.headers["Host"] not in (f"127.0.0.1:{port}", f"localhost:{port}") or
                self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site") or
                self.headers.get_all("Origin") not in (None, ["http://"+self.headers["Host"]])):
            self.fail(403, "Only a local request is permitted.")
            return False
        limit = int(os.getenv("TRACEPILOT_RATE_LIMIT", "0"))
        if limit:
            now = time.monotonic()
            key = self.client_address[0]
            with self.hits_lock:
                hits = [t for t in self.hits.get(key, []) if now-t < 60]
                if len(hits) >= limit:
                    self.fail(429, "Rate limit exceeded.")
                    return False
                self.hits[key] = hits+[now]
        token = os.getenv("TRACEPILOT_API_TOKEN")
        if not token or self.path == "/api/health":
            return True
        scheme, _, value = self.headers.get("Authorization", "").partition(" ")
        if scheme == "Basic":
            try:
                value = base64.b64decode(value, validate=True).decode().partition(":")[2]
            except (binascii.Error, UnicodeError):
                value = ""
        if scheme in ("Basic", "Bearer") and hmac.compare_digest(value.encode(), token.encode()):
            return True
        self.headers_for(401, "application/json", 0)
        self.send_header("WWW-Authenticate", 'Basic realm="TracePilot"')
        self.end_headers()
        return False

    def respond(self, data, mime="application/json"):
        wire = (json.dumps(data, allow_nan=False) if mime == "application/json" else data).encode()
        self.headers_for(200, mime, len(wire))
        self.end_headers()
        self.wfile.write(wire)

    def do_GET(self):
        if not self.allowed():
            return
        if self.path.startswith("/api/"):
            try:
                return telemetry_api.route(self)
            except (ValueError, TypeError, KeyError, OverflowError):
                return self.fail(400, "Invalid telemetry request or observation.")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            except Exception:
                return self.fail(500, "Telemetry investigation unavailable.")
        if self.path == "/index.html":
            self.path = "/"
        # Support callers embedding the original API handler without a monitor.
        if not hasattr(self.server, "files"):
            if self.path == "/":
                return self.respond(console(False).decode(), "text/html")
            return self.fail(404, "Unknown endpoint.")
        if self.path == "/monitor":
            return self.respond(self.server.monitor.state())
        match = re.fullmatch(r"/incidents/([0-9a-f]{16})[.](html|json)", self.path)
        if match:
            bundle = self.server.monitor.report(match[1])
            if not bundle:
                return self.fail(404, "Report unavailable or expired.")
            if match[2] == "html":
                return self.respond(demo.render(bundle), "text/html")
            return self.respond(bundle)
        if self.path not in self.server.files:
            return self.fail(404, "Unknown endpoint.")
        page = self.server.files[self.path]
        self.headers_for(200, "text/html" if self.path == "/" else "application/json", len(page))
        if self.path != "/":
            self.send_header("Content-Disposition", "attachment; filename="+self.path.split("/")[-1])
        self.end_headers()
        self.wfile.write(page)

    def stream(self, message):
        line = json.dumps(message, allow_nan=False, separators=(",", ":"))
        key = os.getenv("GEMINI_API_KEY")
        if key and key in line:
            raise ValueError("Unsafe response")
        self.wfile.write((line+"\n").encode())
        self.wfile.flush()

    def simulation(self, raw):
        control = strict_json(raw.decode("utf8"))
        require(isinstance(control, dict))
        if set(control) == {"fault"}:
            require(control["fault"] in FAULTS)
            self.server.monitor.inject(control["fault"])
        else:
            require(set(control) == {"seed", "speed", "automatic"})
            require(type(control["seed"]) is int and 0 <= control["seed"] <= 999999)
            require(type(control["speed"]) is int and control["speed"] in (5, 10, 25))
            require(type(control["automatic"]) is bool)
            self.server.monitor.restart(**control)
        return self.respond({"ok": True})

    def profile_plan(self, raw):
        fields = strict_json(raw.decode("utf8"))
        require(isinstance(fields, dict) and set(fields) == {"scenario", "case"})
        key, case = fields["scenario"], fields["case"]
        require(key in SCENARIOS and case in signature.CASES)
        require(case != "multiple" or key in signature.CASES[case])
        if not self.server.lock.acquire(blocking=False):
            return self.fail(409, "An investigation is in progress.")
        try:
            if not self.server.remaining:
                return self.fail(403, "Model session disabled or exhausted.")
            # Reserve before transport. A failed response must never grant an extra request.
            self.server.remaining -= 1
            view = runs.create(key, SCENARIOS[key], case, planner_mode="gemini")
            if not view["result"]["planner"]["model_calls"]:
                self.server.remaining += 1
            return self.respond(dict(telemetry_api.with_report(view), remaining=self.server.remaining))
        finally:
            self.server.lock.release()

    def review_source(self, key):
        if re.fullmatch("live/[0-9a-f]{16}", key):
            bundle = self.server.monitor.report(key.split("/")[1])
            if bundle:
                return sources.shipment("Live incident", "Autonomous simulation", bundle)
        if re.fullmatch("profile/RUN-[0-9a-f]{12}", key):
            saved = runs.get(key.split("/")[1])
            if saved:
                result = saved["result"]
                return sources.source("Telemetry investigation", "Metric profile", result,
                                      result["planner"].get("usage") or {})
        return None

    def review(self, raw):
        require(len(raw) <= 2048)
        request = strict_json(raw.decode("utf8"))
        response = self.server.reviews.handle(request, self.review_source)
        if request["op"] == "export":
            response["html"] = review_html(response["package"])
        key = os.getenv("GEMINI_API_KEY")
        if key and key in json.dumps(response):
            raise ValueError("Unsafe response")
        return self.respond(response)

    def do_POST(self):
        generic = self.path == "/api/generic-investigation"
        if self.command != "POST" and not self.headers.get("Content-Length"):
            return self.fail(405, "Method not allowed.")
        if (self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1):
            return self.fail(400, "Expected one JSON request.")
        try:
            length = self.headers["Content-Length"]
            require(length.isascii() and length.isdigit())
            size = int(length)
            if not 0 <= size <= (1_000_000 if generic else MAX_BODY):
                return self.fail(413 if generic else 400, "Invalid request size.")
            # Consume bounded bodies even on rejected requests. Closing with unread
            # data can reset Windows TCP connections before the client reads a 403.
            raw = self.rfile.read(size)
            require(len(raw) == size)
            if not self.allowed():
                return
            if self.command != "POST" or self.path == "/v1/metrics" or (self.path.startswith("/api/") and
                                          self.path != "/api/profile-plan" and not generic):
                return self.fail(405, "Method not allowed.")
            if not generic and (self.path not in ("/investigate", "/simulation", "/api/profile-plan", "/review") or
                                not hasattr(self.server, "monitor") or
                                self.headers.get_all("Origin") != ["http://"+self.headers["Host"]] or
                                self.headers.get_all("X-TracePilot") != ["investigate"]):
                return self.fail(403, "Only the local dashboard can start a run.")
            require(self.headers.get_content_type() == "application/json")
            if generic:
                response = telemetry_api.analyse(raw)
                if (hasattr(self.server, "reviews") and self.headers.get_all("X-TracePilot") == ["investigate"]
                        and self.headers.get_all("Origin") == ["http://"+self.headers["Host"]]):
                    key, data = sources.generic_source(response["investigation"])
                    self.server.reviews.remember(key, data)
                    response["review_source"] = key
                return self.respond(response)
            if self.path == "/review":
                return self.review(raw)
            if self.path == "/api/profile-plan":
                return self.profile_plan(raw)
            if self.path == "/simulation":
                require(size <= 256)
                return self.simulation(raw)
            options = parse_request(raw)
        except StaleReview:
            return self.fail(409, "Review changed or expired. Reopen the current evidence before deciding.")
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError, OSError):
            return self.fail(400, "Invalid JSON or unsupported fields, counts, IDs or times.")
        if not self.server.lock.acquire(blocking=False):
            return self.fail(409, "An investigation is in progress. Try again after it finishes.")
        try:
            if options[3] and not self.server.remaining:
                return self.fail(403, "Gemini is disabled or its session budget is exhausted. Use offline rules.")
            self.headers_for(200, "application/x-ndjson")
            self.end_headers()
            policy = None
            try:
                policy = Planner("gemini", limit=self.server.remaining) if options[3] else Planner()
                bundle = execute(options, policy, self.stream)
                if hasattr(self.server, "reviews"):
                    origin = "External snapshot" if options[2] else "Randomized lab"
                    self.server.reviews.remember("manual/" + bundle["run_id"],
                                                 sources.shipment("Manual investigation", origin, bundle))
                remaining = self.server.remaining - len(policy.calls)
                self.stream(dict(result=bundle, html=demo.render(bundle), remaining=remaining))
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            except Exception:
                # Do not forward raw input, local paths, exceptions or provider error bodies.
                self.stream(dict(error="Investigation failed. Check local lab availability or use offline rules."))
            finally:
                if options[3] and policy:
                    self.server.remaining -= len(policy.calls)
        finally:
            self.server.lock.release()


    do_PUT = do_PATCH = do_DELETE = do_POST


def main(default_port=8766):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--host", choices=("127.0.0.1", "localhost"), default="127.0.0.1")
    parser.add_argument("--otlp-port", type=int, help="Enable a separate OTLP/HTTP JSON receiver")
    parser.add_argument("--otlp-host", default="127.0.0.1")
    parser.add_argument("--authorize-gemini-attempts", type=int, choices=(1, 2), default=0,
                        help="Session-wide maximum for explicitly selected synthetic runs")
    args = parser.parse_args()
    token = os.getenv("TRACEPILOT_API_TOKEN")
    if token and len(token) < 16:
        parser.error("TRACEPILOT_API_TOKEN requires at least 16 characters")
    os.environ.setdefault("TRACEPILOT_RATE_LIMIT", "600")
    try:
        if not 0 <= int(os.environ["TRACEPILOT_RATE_LIMIT"]) <= 100000:
            parser.error("Invalid rate limit")
        with Console(args.port, args.authorize_gemini_attempts) as server:
            receiver = None
            if args.otlp_port is not None:
                receiver = make_receiver(args.otlp_host, args.otlp_port)
                server.otlp_port = receiver.server_port
                threading.Thread(target=receiver.serve_forever, daemon=True).start()
                print(f"OTLP JSON receiver: http://{args.otlp_host}:{receiver.server_port}/v1/metrics")
            try:
                print(f"TracePilot · http://127.0.0.1:{server.server_port}/ · Ctrl+C to stop", flush=True)
                print(f"Gemini session cap: {server.remaining}. External data always uses offline rules.", flush=True)
                server.serve_forever()
            finally:
                if receiver:
                    receiver.shutdown()
                    receiver.server_close()
    except KeyboardInterrupt:
        pass
    except (ValueError, OverflowError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
