# API (GET only)

- /api/dashboard?scenario=payment|freshness|deploy&case=fault|unknown|lookalike|normal|missing|conflict|multiple (deploy only), or source=otlp|prometheus, or live=1
- /api/report?run=RUN-ID&format=html|json: stored snapshot
- /api/history, /api/health (no token), /api/ready
- /api/investigation, /api/assess, and /api/report without run compute afresh and have no agent reports
- /api/state, /api/events: fixed demo fixtures
- /api/telemetry/stream, /api/live-investigation, /api/otlp/metrics, /api/calibration
- OTLP receiver (separate port): POST /v1/metrics, JSON only
