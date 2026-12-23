"""Local, in-process timings. Not a production load test."""
import json, os, platform, tempfile, time
from concurrent.futures import ThreadPoolExecutor
import otel_adapter, runs
from ops_center import SCENARIOS

def timed(job):
    start = time.perf_counter(); job(); return round((time.perf_counter() - start) * 1000, 1)

def one(_):
    runs.create("payment", SCENARIOS["payment"])

point = {"asDouble": 1, "timeUnixNano": "1"}
body = json.dumps({"resourceMetrics": [{"scopeMetrics": [{"metrics": [{"name": "m", "gauge": {"dataPoints": [point] * otel_adapter.MAX_POINTS}}]}]}]}).encode()
with ThreadPoolExecutor(20) as pool:
    concurrent_ms = timed(lambda: list(pool.map(one, range(200))))
with tempfile.TemporaryDirectory() as folder:
    os.environ["TRACEPILOT_HISTORY_DIR"] = folder
    stored_ms = timed(lambda: [one(i) for i in range(300)])
    list_ms = timed(runs.recent)
print(json.dumps({"machine": platform.platform(), "python": platform.python_version(), "cpus": os.cpu_count(),
                  "200_investigations_20_threads_ms": concurrent_ms, "parse_max_otlp_payload_ms": timed(lambda: otel_adapter.parse_metrics(body)),
                  "300_persisted_runs_ms": stored_ms, "list_history_of_300_ms": list_ms}, indent=1))
