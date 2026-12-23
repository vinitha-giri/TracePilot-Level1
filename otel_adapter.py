"""Opt-in OTLP/HTTP (JSON) metrics receiver. Inbound only, in-memory, no outbound I/O.

POST /v1/metrics is ingestion INTO TracePilot; nothing is written to any other system.
Received metrics are never used for diagnosis or confidence.
"""
from __future__ import annotations
import hashlib, hmac, json, math, os
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

MAX_BODY = 1024 * 1024
MAX_POINTS = 2000      # per request
MAX_SERIES = 500       # retained, oldest evicted
MAX_TEXT = 200
LOOPBACK = ("127.0.0.1", "localhost")
SOURCE = "externally supplied OTLP metrics (origin not verified)"

def _list(obj, key):
    value = obj.get(key, []) if isinstance(obj, dict) else None
    if not isinstance(value, list):
        raise ValueError(f"invalid OTLP structure at {key}")
    return value

def _text(value):
    return "".join(c for c in value if c.isprintable())[:MAX_TEXT] if isinstance(value, str) else ""

def _reject_constant(_):
    raise ValueError("non-finite number")

def parse_metrics(body: bytes):
    """Return (points, rejected_count). Only gauge and sum points are accepted.

    Only service.name is kept in clear text; point attributes are hashed into a series id
    so that sensitive attribute values are not stored or served.
    """
    try:
        doc = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
        if not isinstance(doc, dict) or "resourceMetrics" not in doc:
            raise ValueError("resourceMetrics is required")
        points, rejected, seen = [], 0, 0
        for rm in _list(doc, "resourceMetrics"):
            resource = rm.get("resource", {})
            service = "unknown"
            for attr in _list(resource, "attributes"):
                if attr.get("key") == "service.name":
                    service = _text(attr.get("value", {}).get("stringValue")) or "unknown"
            resource_id = json.dumps(resource, sort_keys=True)
            for scope in _list(rm, "scopeMetrics"):
                for metric in _list(scope, "metrics"):
                    name = _text(metric.get("name"))
                    kind = next((k for k in ("gauge", "sum", "histogram", "exponentialHistogram", "summary") if k in metric), None)
                    if not name or kind is None:
                        raise ValueError("metric needs a name and data")
                    for dp in _list(metric[kind], "dataPoints"):
                        seen += 1
                        if seen > MAX_POINTS:
                            raise ValueError("too many data points")
                        if kind not in ("gauge", "sum") or int(dp.get("flags", 0)) & 1:
                            rejected += 1
                            continue
                        raw = dp.get("asDouble", dp.get("asInt"))
                        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
                            rejected += 1
                            continue
                        value = float(raw)
                        if not math.isfinite(value):
                            rejected += 1
                            continue
                        identity = json.dumps([resource_id, scope.get("scope"), name, kind, _list(dp, "attributes")], sort_keys=True)
                        points.append({"series": hashlib.sha256(identity.encode()).hexdigest()[:16],
                                       "service": service, "name": name, "unit": _text(metric.get("unit")),
                                       "type": kind, "value": value, "time_unix_nano": str(int(dp.get("timeUnixNano", 0)))})
        return points, rejected
    except (UnicodeError, AttributeError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise ValueError("invalid OTLP payload") from exc

class MetricStore:
    def __init__(self):
        self._lock, self._series = Lock(), OrderedDict()

    def add(self, points):
        with self._lock:
            for p in points:
                old = self._series.get(p["series"])
                if old and int(p["time_unix_nano"]) < int(old["time_unix_nano"]):
                    continue
                self._series[p["series"]] = dict(p)
                self._series.move_to_end(p["series"])
                while len(self._series) > MAX_SERIES:
                    self._series.popitem(last=False)

    def snapshot(self):
        with self._lock:
            rows = [dict(p) for p in self._series.values()]
        return {"source": SOURCE, "used_for_diagnosis": False, "series_count": len(rows), "series": rows}

STORE = MetricStore()

def make_receiver(host="127.0.0.1", port=4318, token=None, store=STORE):
    token = token if token is not None else os.environ.get("TRACEPILOT_OTLP_TOKEN", "")
    if host not in LOOPBACK and len(token) < 16:
        raise ValueError("non-loopback OTLP binding requires a token of at least 16 characters")

    class Receiver(BaseHTTPRequestHandler):
        timeout = 10
        def log_message(self, *args): pass

        def reply(self, status, obj):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            length = self.headers.get("Content-Length", "")
            if self.headers.get("Transfer-Encoding") or not (length.isascii() and length.isdigit()):
                return self.reply(411, {"message": "a valid Content-Length is required"})
            if len(length) > 8 or int(length) > MAX_BODY:
                return self.reply(413, {"message": "payload too large"})
            body = self.rfile.read(int(length))
            if self.path != "/v1/metrics":
                return self.reply(404, {"message": "not found"})
            # Browser-originated and DNS-rebinding requests are refused.
            hostname = self.headers.get("Host", "").rsplit(":", 1)[0]
            if self.headers.get("Origin") or (host in LOOPBACK and hostname not in LOOPBACK):
                return self.reply(403, {"message": "forbidden"})
            supplied = self.headers.get("Authorization", "").encode("utf-8", "replace")
            if token and not hmac.compare_digest(supplied, f"Bearer {token}".encode()):
                return self.reply(401, {"message": "unauthorized"})
            if self.headers.get_content_type() != "application/json" or self.headers.get("Content-Encoding", "identity") != "identity":
                return self.reply(415, {"message": "only uncompressed application/json is supported"})
            try:
                points, rejected = parse_metrics(body)
            except ValueError:
                return self.reply(400, {"message": "invalid OTLP payload"})
            store.add(points)
            result = {}
            if rejected:
                result["partialSuccess"] = {"rejectedDataPoints": str(rejected), "errorMessage": "unsupported or empty data points"}
            self.reply(200, result)

    return ThreadingHTTPServer((host, port), Receiver)
