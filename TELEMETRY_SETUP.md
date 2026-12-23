# Telemetry sources
**Synthetic:** built in. **OTLP:** `py ops_center.py --otlp-port 4318`, then `py send_sample_otlp.py` (synthetic sample).

**Prometheus (optional, tested only against a stand-in HTTP server, not a real Prometheus):**
1. Copy `prometheus_queries.example.json`, edit queries. Declare each metric's unit; Prometheus does not supply it. `timestamp_query` must return the sample time and have the same labels.
2. PowerShell: `$env:TRACEPILOT_PROMETHEUS_URL="http://127.0.0.1:9090"` and `$env:TRACEPILOT_PROMETHEUS_QUERIES="my_queries.json"`.
3. Start TracePilot, click **Prometheus**.

GET requests only, to the configured URL; 5 s timeout per request, 1 MiB and 20 series limit, no redirects, no proxy, HTTPS required off loopback. Queries run when the dashboard asks (every 5 s while selected); the interval is not configurable.
