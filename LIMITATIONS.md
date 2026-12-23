# Current limitations and production gaps

- Three domain-specific canonical scenarios; additional incident classes require explicit evidence schemas and tests.
- Synthetic demo telemetry and topology; live Prometheus/OTLP adapters require target-environment configuration and validation.
- The optional LLM planner prioritises already-collected evidence only. It cannot autonomously discover new sources or execute tools.
- Deterministic domain rules remain authoritative; model output cannot set the verdict.
- Confidence is a heuristic and is not statistically calibrated.
- Synthetic benchmark results are not independent or production accuracy evidence.
- Unknown-cause tests validate abstention when no known candidate is supported, not all forms of novel real-world failure.
- Production requires TLS, identity and role controls, security review, real source integrations, independent labelled data, adversarial evaluation and operational testing.
