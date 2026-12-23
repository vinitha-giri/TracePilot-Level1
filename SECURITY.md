# Security and read-only boundary

TracePilot is a local hackathon prototype. The default server binds to loopback. Non-loopback binding requires an API token or an explicit unsafe override. TLS is not provided by the built-in server.

## Investigated-system access

- Prometheus requests are read-only query requests to an operator-configured endpoint with host allowlisting, bounded timeouts and redirect restrictions.
- OTLP/HTTP is an inbound telemetry receiver. It writes received metrics to TracePilot's own bounded in-memory store and never sends a write request back to the collector.
- No target-system restart, rollback, deployment, configuration-write, database-write or remediation tool is implemented.
- Local evidence withdrawal changes only a new TracePilot investigation snapshot; it does not modify upstream telemetry.

## Optional LLM planner

- Offline mode is the default.
- When explicitly enabled, the planner receives only evidence IDs, evidence kinds, hypothesis references and signal names. Raw telemetry values, free-form observations and credentials are not included in the planner context.
- The only accepted model response is a complete ordering of the existing evidence IDs plus a short rationale.
- Extra fields, unknown IDs, duplicate IDs or incomplete orders are rejected.
- The model cannot invoke tools, query target systems, modify observations or set the final verdict. Deterministic verification remains authoritative.
- Provider access is an outbound connection to the explicitly configured model endpoint; it is not an investigated-system connection.

## Existing controls

Optional API token, loopback Host check, request rate limit, optional audit log without query strings, Prometheus host allowlist, request timeout and response-size limits, OTLP token for non-local receiver binding, and rejection of dashboard mutation methods.

Generate a token: `py -c "import secrets;print(secrets.token_urlsafe(32))"`. Set it in the environment and restart to rotate.

## Remaining security work

TLS termination, identity/role integration, deployment-specific secret management, a formal threat-model review and penetration testing are required before production use. This file is a project-level security description, not a certification.
