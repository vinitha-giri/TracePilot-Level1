# Configuration

| Variable | Effect | Default |
|---|---|---|
| TRACEPILOT_API_TOKEN | Require token (16+ chars); any user name in browser | off |
| TRACEPILOT_RATE_LIMIT | Requests per minute per client | 600 from command line |
| TRACEPILOT_AUDIT_LOG | JSON-lines access log file | off |
| TRACEPILOT_HISTORY_DIR | Persist runs | memory only |
| TRACEPILOT_HISTORY_MAX | Stored runs kept | 1000 |
| TRACEPILOT_CHANGE_EVENTS | JSON list of change events | none |
| TRACEPILOT_PROMETHEUS_URL / _QUERIES / _TOKEN | Prometheus source | off |
| TRACEPILOT_PROMETHEUS_ALLOWED_HOSTS | Comma-separated remote hosts | loopback only |
| TRACEPILOT_OTLP_TOKEN | OTLP receiver token (receiver: --otlp-port) | none |
| TRACEPILOT_REASONING_MODE | Optional bounded evidence-prioritisation planner: `offline`, `gemini`, `openai`, or `local` | `offline` |
| TRACEPILOT_MODEL | Explicit model ID for the optional planner | unset |
| GEMINI_API_KEY | Credential for Gemini-compatible provider mode | unset |
| TRACEPILOT_BASE_URL / TRACEPILOT_API_KEY | Operator-configured HTTPS OpenAI-compatible endpoint | unset |
| TRACEPILOT_LOCAL_PORT / TRACEPILOT_LOCAL_KEY | Explicit authorised loopback gateway | unset |
| TRACEPILOT_TIMEOUT_SECONDS | Optional provider request timeout (1–30 seconds) | 15 |
