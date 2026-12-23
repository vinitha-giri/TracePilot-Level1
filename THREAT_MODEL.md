# Threat model

| Threat | Control | Gap |
|---|---|---|
| Unauthorised reads | Optional token | No roles or per-user identity |
| Eavesdropping | Loopback default | No TLS |
| DNS rebinding | Host check on 127.0.0.1 | Not applied to other bind addresses |
| SSRF | Operator-set Prometheus URL, host list, no redirects | Resolved IP not checked |
| Flooding | Rate limit, request timeout | Thread count unbounded |
| Forged telemetry | OTLP token | Source authenticity not proven |
| Audit tampering | Append to file | No integrity protection or rotation |
