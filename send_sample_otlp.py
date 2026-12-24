"""Send HAND-MADE (synthetic) payment metrics to the local TracePilot OTLP receiver only."""
import json, os, time
from http.client import HTTPConnection
now = str(time.time_ns())
rows = (("api_latency_p95", "ms", 4000), ("pool_utilization", "%", 99), ("db_query_p95", "ms", 40))
metrics = [{"name": n, "unit": u, "gauge": {"dataPoints": [{"asDouble": v, "timeUnixNano": now}]}} for n, u, v in rows]
body = {"resourceMetrics": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "payment-api"}}]},
                             "scopeMetrics": [{"metrics": metrics}]}]}
headers = {"Content-Type": "application/json"}
if os.environ.get("TRACEPILOT_OTLP_TOKEN"):
    headers["Authorization"] = "Bearer " + os.environ["TRACEPILOT_OTLP_TOKEN"]
# Do not follow redirects or send the receiver token through a proxy.
client = HTTPConnection("127.0.0.1", 4318, timeout=5)
try:
    client.request("POST", "/v1/metrics", json.dumps(body).encode(), headers)
    reply = client.getresponse()
    if reply.status != 200:
        raise SystemExit(f"Local receiver rejected the sample (HTTP {reply.status}).")
finally:
    client.close()
print("Sent synthetic sample metrics over OTLP to the local receiver.")
