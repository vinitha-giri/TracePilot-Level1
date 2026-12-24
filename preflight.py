"""Safe, read-only readiness summary for the judge demo and operators."""
from __future__ import annotations
import os
from providers import settings
from reasoning_planner import _secrets


def snapshot() -> dict:
    requested = os.getenv("TRACEPILOT_REASONING_MODE", "offline").strip().lower() or "offline"
    planner = {"requested_mode": requested, "state": "offline", "model": None,
               "message": "Deterministic evidence ordering is active; no model request will be made."}
    if requested not in ("offline", "gemini", "openai", "local"):
        planner.update(requested_mode="unsupported", state="misconfigured", message="Unsupported planner mode; using offline policy.")
    elif requested != "offline":
        try:
            model = settings(requested)
            if any(secret in model for secret in _secrets()):
                raise ValueError("Unsafe model name")
            key_name = {"gemini": "GEMINI_API_KEY", "openai": "TRACEPILOT_API_KEY"}.get(requested)
            if key_name and not os.getenv(key_name):
                planner.update(state="credentials_missing", message=f"{requested} is selected, but its credential is not set; policy fallback will be used.")
            else:
                planner.update(state="configured_not_tested", model=model,
                               message="Provider settings are present. Only explicitly authorized synthetic runs can request a model.")
        except (ValueError, OSError):
            planner.update(state="misconfigured", message="Provider settings are incomplete or invalid; policy fallback will be used.")

    prom = bool(os.getenv("TRACEPILOT_PROMETHEUS_URL") and os.getenv("TRACEPILOT_PROMETHEUS_QUERIES"))
    changes = bool(os.getenv("TRACEPILOT_CHANGE_EVENTS"))
    return {
        "mode": "READ_ONLY",
        "planner_authorization": "Explicit, per synthetic investigation. External evidence is always offline.",
        "planner": planner,
        "telemetry": {
            "demo_stream": "synthetic_local",
            "otlp_receiver": "enable explicitly with --otlp-port",
            "prometheus": "configured_not_tested" if prom else "not_configured",
        },
        "context_sources": {
            "change_events": "configured_file" if changes else "not_configured",
            "lineage": "no live lineage connector; displayed scenario topology is illustrative, not measured",
        },
        "verdict_policy": "deterministic rules plus conservative evidence verifier",
        "confidence": "evidence-weighted heuristic, not a calibrated probability",
        "target_writes": 0,
        "secrets_exposed": False,
    }
