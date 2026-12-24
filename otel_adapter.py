"""Opt-in OTLP/HTTP (JSON) metrics receiver. Inbound only, in-memory, no outbound I/O.

POST /v1/metrics is ingestion INTO TracePilot; nothing is written to any other system.
Only explicitly requested profile assessments consume matching metrics.
"""
from __future__ import annotations
import hashlib, hmac, json, math, os, re
from generic_investigator import _clean
from providers import strict_json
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
    if not isinstance(value, str) or not value:
        return ""
    # A malformed name must never turn into a mapped signal by truncation or
    # by dropping invisible characters. Sensitive labels are never retained.
    if (len(value) > MAX_TEXT or not re.fullmatch(r"[a-zA-Z0-9_.%/{}()\-]+", value)
            or re.search(r"(?i)(?:sk-|gh[pousr]_|github_pat_|bearer|password|api[_-]?key|token|secret|[0-9]{10})", value)
            or _clean(value)[2]):
        return "[redacted]"
    return value


def _identity(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def _timestamp(value):
    if not isinstance(value, (int, str)) or not re.fullmatch(r"[0-9]{1,20}", str(value)):
        raise ValueError("invalid timestamp")
    stamp = int(value)
    if not 0 <= stamp < 2**64:
        raise ValueError("invalid timestamp")
    return str(stamp)

def parse_metrics(body: bytes):
    """Return (points, rejected_count). Only gauge and sum points are accepted.

    Allowlisted label characters are preserved. Point attributes are hashed into a series id
    so that sensitive attribute values are not stored or served.
    """
    try:
        if len(body) > MAX_BODY:
            raise ValueError("oversized OTLP payload")
        doc = strict_json(body.decode("utf-8"))
        if not isinstance(doc, dict) or "resourceMetrics" not in doc:
            raise ValueError("resourceMetrics is required")
        points, rejected, seen = [], 0, 0
        for rm in _list(doc, "resourceMetrics"):
            resource = rm.get("resource", {})
            service = None
            for attr in _list(resource, "attributes"):
                if attr.get("key") == "service.name":
                    if service is not None:
                        raise ValueError("ambiguous resource")
                    service = _text(attr.get("value", {}).get("stringValue")) or "unknown"
            resource_id = _identity(resource)
            for scope in _list(rm, "scopeMetrics"):
                scope_id = _identity(scope.get("scope"))
                for metric in _list(scope, "metrics"):
                    name = _text(metric.get("name"))
                    kinds = [k for k in ("gauge", "sum", "histogram", "exponentialHistogram", "summary") if k in metric]
                    if not name or len(kinds) != 1:
                        raise ValueError("metric needs a name and data")
                    kind, unit = kinds[0], _text(metric.get("unit"))
                    for dp in _list(metric[kind], "dataPoints"):
                        seen += 1
                        if seen > MAX_POINTS:
                            raise ValueError("too many data points")
                        if kind not in ("gauge", "sum") or int(dp.get("flags", 0)) & 1:
                            rejected += 1
                            continue
                        raw = dp.get("asDouble", dp.get("asInt"))
                        if ("asDouble" in dp and "asInt" in dp) or isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
                            rejected += 1
                            continue
                        value = float(raw)
                        if not math.isfinite(value):
                            rejected += 1
                            continue
                        identity = _identity([resource_id, scope_id, name, unit, kind, _list(dp, "attributes")])
                        points.append({"series": identity[:16], "service": service or "unknown",
                                       "name": name, "unit": unit, "type": kind, "value": value,
                                       "time_unix_nano": _timestamp(dp.get("timeUnixNano", 0))})
        return points, rejected
    except (UnicodeError, AttributeError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise ValueError("invalid OTLP payload") from exc

class MetricStore:
    def __init__(self):
        self._lock, self._series = Lock(), OrderedDict()

    def add(self, points):
        with self._lock:
            for p in points:
                key = p["series"]
                pair = key + ":other"
                old = self._series.get(key)
                stamp = int(p["time_unix_nano"])
                if old and stamp < int(old["time_unix_nano"]):
                    continue
                # Preserve the extrema at an equal timestamp. This retains
                # disagreements across a threshold without arbitrary last-wins.
                points_at_time = [p]
                other = self._series.pop(pair, None)
                if old and stamp == int(old["time_unix_nano"]):
                    points_at_time.extend([old, other] if other else [old])
                low, high = min(points_at_time, key=lambda q: q["value"]), max(points_at_time, key=lambda q: q["value"])
                self._series[key] = dict(low)
                self._series.move_to_end(key)
                if low["value"] != high["value"]:
                    self._series[pair] = dict(high)
                while len(self._series) > MAX_SERIES:
                    oldest, _ = self._series.popitem(last=False)
                    self._series.pop(oldest + ":other", None)

    def snapshot(self):
        with self._lock:
            rows = [dict(p) for p in self._series.values()]
        return {"source": SOURCE, "used_for_diagnosis": False,
                "scope": "Snapshot only. Explicit OTLP assessments evaluate mapped metrics separately.",
                "series_count": len({p["series"] for p in rows}), "series": rows}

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

        def unsupported(self):
            length = self.headers.get("Content-Length", "")
            if (not self.headers.get_all("Transfer-Encoding") and len(self.headers.get_all("Content-Length", [])) == 1
                    and length.isascii() and length.isdigit() and len(length) <= 8 and int(length) <= MAX_BODY):
                self.rfile.read(int(length))
            self.close_connection = True
            self.reply(501, {"message": "unsupported method"})

        do_GET = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = unsupported

        def do_POST(self):
            length = self.headers.get("Content-Length", "")
            if (self.headers.get_all("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1
                    or not (length.isascii() and length.isdigit())):
                return self.reply(411, {"message": "a valid Content-Length is required"})
            if len(length) > 8 or int(length) > MAX_BODY:
                return self.reply(413, {"message": "payload too large"})
            # Consume a bounded request before refusing it. An early close with
            # unread bytes can discard the HTTP error on Windows.
            body = self.rfile.read(int(length))
            if len(body) != int(length):
                return self.reply(400, {"message": "partial request"})
            self.close_connection = True
            if self.path != "/v1/metrics":
                return self.reply(404, {"message": "not found"})
            # Browser-originated and DNS-rebinding requests are refused.
            hostname = self.headers.get("Host", "").rsplit(":", 1)[0]
            if (self.headers.get_all("Origin") or len(self.headers.get_all("Host", [])) != 1
                    or (host in LOOPBACK and hostname not in LOOPBACK)):
                return self.reply(403, {"message": "forbidden"})
            supplied = self.headers.get("Authorization", "").encode("utf-8", "replace")
            if token and (len(self.headers.get_all("Authorization", [])) != 1
                          or not hmac.compare_digest(supplied, f"Bearer {token}".encode())):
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
