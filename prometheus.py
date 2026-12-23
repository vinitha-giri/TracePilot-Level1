"""Optional read-only Prometheus source: GET /api/v1/query only. Off unless both variables are set.

TRACEPILOT_PROMETHEUS_URL      base URL (https, or http on loopback only)
TRACEPILOT_PROMETHEUS_QUERIES  JSON file: {scenario: {metric: {"query", "timestamp_query", "unit"}}}
TRACEPILOT_PROMETHEUS_TOKEN    optional bearer token
"""
import json, os
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

TIMEOUT, MAX_BYTES, MAX_SERIES = 5, 1024 * 1024, 20

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args): return None

def _query(base, expression, token):
    headers = {"Authorization": "Bearer " + token} if token else {}
    request = Request(f"{base}/api/v1/query?{urlencode({'query': expression})}", headers=headers, method="GET")
    with build_opener(ProxyHandler({}), _NoRedirect).open(request, timeout=TIMEOUT) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("response too large")
    doc = json.loads(body)
    if doc["status"] != "success" or doc["data"]["resultType"] != "vector" or len(doc["data"]["result"]) > MAX_SERIES:
        raise ValueError("unexpected response")
    return {json.dumps({k: v for k, v in r["metric"].items() if k != "__name__"}, sort_keys=True): float(r["value"][1])
            for r in doc["data"]["result"]}

def fetch(scenario, env=None):
    """Return (observations, issues). Failures become issues; there is no fallback data."""
    env = os.environ if env is None else env
    base, path = env.get("TRACEPILOT_PROMETHEUS_URL", "").rstrip("/"), env.get("TRACEPILOT_PROMETHEUS_QUERIES", "")
    if not base or not path:
        return [], ["prometheus: not configured"]
    try:
        url = urlsplit(base)
        local = url.hostname in ("127.0.0.1", "localhost")
        if url.username or url.query or url.scheme not in ("http", "https") or (url.scheme == "http" and not local):
            raise ValueError
        allowed = [h.strip() for h in env.get("TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS", "").split(",")]
        if not local and url.hostname not in allowed:
            return [], ["prometheus: host not in TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS"]
        with open(path, encoding="utf-8") as handle:
            queries = json.load(handle).get(scenario, {})
        items = [(name, q["query"], q["timestamp_query"], q["unit"]) for name, q in queries.items()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], ["prometheus: invalid configuration"]
    rows, issues = [], [] if items else [f"prometheus: no queries for {scenario}"]
    for name, expression, time_expression, unit in items:
        try:
            values = _query(base, expression, env.get("TRACEPILOT_PROMETHEUS_TOKEN"))
            times = _query(base, time_expression, env.get("TRACEPILOT_PROMETHEUS_TOKEN"))
        except Exception as exc:  # report the type only: messages may contain URLs
            issues.append(f"prometheus {name}: request failed ({type(exc).__name__})")
            continue
        if not values:
            issues.append(f"prometheus {name}: no data")
        for index, (labels, value) in enumerate(values.items()):
            if labels not in times:
                issues.append(f"prometheus {name}: sample time unknown")
                continue
            rows.append({"name": name, "value": value, "unit": unit, "time": times[labels], "source": f"prometheus:{index}"})
    return rows, issues
