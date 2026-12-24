"""Optional read-only Prometheus source: GET /api/v1/query only. Off unless both variables are set.

TRACEPILOT_PROMETHEUS_URL      base URL (https, or http on loopback only)
TRACEPILOT_PROMETHEUS_QUERIES  JSON file: {scenario: {metric: {"query", "timestamp_query", "unit"}}}
TRACEPILOT_PROMETHEUS_TOKEN    optional bearer token
"""
import json, math, os, re, time
from providers import strict_json
from signature import profile_metrics, UNITS
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

TIMEOUT, MAX_BYTES, MAX_SERIES = 5, 1024 * 1024, 20

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args): return None

def _query(base, expression, token, timeout=TIMEOUT):
    headers = {"Authorization": "Bearer " + token} if token else {}
    request = Request(f"{base}/api/v1/query?{urlencode({'query': expression})}", headers=headers, method="GET")
    with build_opener(ProxyHandler({}), _NoRedirect).open(request, timeout=timeout) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("response too large")
    doc = strict_json(body)
    if doc["status"] != "success" or doc["data"]["resultType"] != "vector" or len(doc["data"]["result"]) > MAX_SERIES:
        raise ValueError("unexpected response")
    rows = {}
    for point in doc["data"]["result"]:
        labels = json.dumps({k: v for k, v in point["metric"].items() if k != "__name__"}, sort_keys=True)
        pair = point["value"]
        if (labels in rows or not isinstance(pair, list) or len(pair) != 2
                or isinstance(pair[1], bool) or not math.isfinite(float(pair[1]))):
            raise ValueError("Invalid or ambiguous sample")
        rows[labels] = float(pair[1])
    return rows

def fetch(scenario, env=None, *, on_request=None):
    """Return (observations, issues). Failures become issues; there is no fallback data."""
    env = os.environ if env is None else env
    base, path = env.get("TRACEPILOT_PROMETHEUS_URL", "").rstrip("/"), env.get("TRACEPILOT_PROMETHEUS_QUERIES", "")
    if not base or not path:
        return [], ["prometheus: not configured"]
    try:
        if not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[1-9][0-9]{0,4})?(?:/[a-zA-Z0-9_-]+)*", base):
            raise ValueError
        url = urlsplit(base)
        if not url.hostname or (url.port is not None and not 1 <= url.port <= 65535):
            raise ValueError
        local = url.hostname in ("127.0.0.1", "localhost")
        if url.username or url.query or url.scheme not in ("http", "https") or (url.scheme == "http" and not local):
            raise ValueError
        allowed = [h.strip() for h in env.get("TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS", "").split(",")]
        if not local and url.hostname not in allowed:
            return [], ["prometheus: host not in TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS"]
        with open(path, "rb") as handle:
            raw = handle.read(65_537)
        if len(raw) > 65_536:
            raise ValueError
        queries = strict_json(raw.decode("utf-8-sig")).get(scenario, {})
        if not isinstance(queries, dict) or set(queries) - profile_metrics(scenario):
            raise ValueError
        items = [(name, q["query"], q["timestamp_query"], q["unit"]) for name, q in queries.items()]
        for name, expression, stamp, unit in items:
            if unit != UNITS[name] or not all(isinstance(q, str) and 1 <= len(q) <= 2048 for q in (expression, stamp)):
                raise ValueError
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return [], ["prometheus: invalid configuration"]
    rows, issues = [], [] if items else [f"prometheus: no queries for {scenario}"]
    deadline = time.monotonic() + 15

    def query(expression):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        if on_request:
            on_request()
        return _query(base, expression, env.get("TRACEPILOT_PROMETHEUS_TOKEN"), min(TIMEOUT, remaining))

    for name, expression, time_expression, unit in items:
        try:
            values = query(expression)
            times = query(time_expression)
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
