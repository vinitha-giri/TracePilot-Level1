# Security self-review

Self-review by the implementer, not an independent audit or penetration test.
Tested: token, Host check on the dashboard page, rate limit, audit log omits query strings, unlisted Prometheus host not contacted, OTLP rejection cases.
Not tested: security headers, TLS, load-based denial of service. No third-party runtime packages were added. See THREAT_MODEL.md for gaps.
