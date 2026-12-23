# TracePilot Usage Declaration — complete before submission

Do not guess these values. Record actual values from the final demo run.

- Application version / Git commit:
- Python version and operating system:
- Models used (provider, exact model/version, endpoint type):
- Model use enabled? (yes/no; default is deterministic/offline):
- Prompt/template versions and configuration:
- Random seeds:
- Total input/output tokens (or `not applicable` if no model used):
- Tool/API calls by source (Prometheus, OTLP, other):
- External services contacted during demo:
- Synthetic fixtures used:
- Read-only controls demonstrated:
- Known limitations and missing integrations:

For the default offline generic-bundle demo, no external model is required and the generic
investigation endpoint performs local bundle analysis only. State this accurately.

## AI assistance in development (verify before submitting)
- Claude (claude-sonnet-5-6, Anthropic) was used to write code, tests, evaluation cases and documentation.
- Run-time models: none in the investigation engines.
- Prompts, token usage, seeds and any other tools: DEVELOPER MUST FILL IN. Token counts were not recorded here.
