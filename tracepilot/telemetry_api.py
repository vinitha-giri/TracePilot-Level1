"""Read-only HTTP routes for telemetry profiles and local evidence bundles."""
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from urllib.parse import parse_qs, urlsplit

import approval_package
from agentic import investigate
from generic_investigator import investigate_bundle
import holdout_benchmark
from otel_adapter import STORE
from preflight import snapshot
from report import render
import runs
import signature
from telemetry_catalog import SCENARIOS
from telemetry_runtime import next_observation
from tracepilot import reports
from tracepilot.providers import strict_json

ROOT = Path(__file__).resolve().parents[1]


def analyse(raw):
    """One local computation. No run storage, provider or telemetry client."""
    data = strict_json(raw.decode("utf-8"))
    result = investigate_bundle(data)
    return dict(status="ANALYSED", investigation=result, unified=reports.generic(result),
                approval_package_markdown=approval_package.render_markdown(approval_package.build(result)),
                execution=dict(target_connections=0, target_writes=0, persisted=False,
                               mode="LOCAL_READ_ONLY_BUNDLE_ANALYSIS"))


def legacy_sample(profile, events):
    # These compatibility endpoints return an illustrative fixture, never an input to a verifier.
    view = runs.create(profile, SCENARIOS[profile])
    result = view["result"]
    data = dict(SCENARIOS[profile], **view["state"])
    data.update(cause=(result["diagnosis"] or {}).get("cause"), confidence=result["confidence"],
                evidence=[[r["id"], r["kind"], r["observation"], r["interpretation"]] for r in result["evidence"]],
                metrics=[[o["name"], o["value"], o["baseline"], o["unit"]] for o in result["observations"]],
                services=view["services"], summary=result["verification"]["reason"],
                timeline=[[a["started_at"], a["agent"], a["observations"], a["status"]] for a in result["agents"]],
                alternatives=[[h["title"], h["status"], h["explanation"]] for h in result["hypotheses"]],
                recommendation=result["next_step"])
    now = datetime.now(timezone.utc).isoformat()
    tick = int(time.time())
    if events:
        messages = [f"Observed {data['signal']} at {data['value']} (threshold {data['threshold']})",
                    f"Baseline comparison: {data['baseline']}", "Illustrative dependency snapshot"]
        return dict(read_only=True, source="synthetic fixture", events=[
            dict(id=f"EV-{tick}-{i}", timestamp=now, service=data["service"], signal=data["signal"],
                 severity=data["severity"], message=msg, mode="SYNTHETIC_READ_ONLY")
            for i, msg in enumerate(messages, 1)])
    data.update(scenario=profile, server_time=now, sequence=tick, telemetry_tick=tick % 9,
                access_mode="READ_ONLY", source="Synthetic fixture only. Use /api/dashboard for diagnosis.")
    return data


def stream(profile):
    sample = next_observation(profile)
    if not sample["detection"]["detected"]:
        return dict(telemetry=sample, investigation=None, status="MONITORING",
                    message="No threshold breach observed.")
    name, op, limit = signature.SYMPTOM[profile]
    now = time.time()
    observations = [dict(name=m["name"], value=m["value"], unit=m["unit"], time=now,
                         source="synthetic-stream") for m in sample["metrics"]]
    observations.extend(sample["confirmers"])
    service = signature.SERVICES[profile]
    state = dict(incident=f"stream-{sample['point']['sequence']}", service=service, signal=name,
                 threshold=f"{op} {limit}", severity="not assessed", source="synthetic-stream",
                 value=next((o["value"] for o in observations if o["name"] == name), None))
    result = investigate(profile, state, observations=observations, case="live")
    return dict(telemetry=sample, investigation=result, status="INVESTIGATED")


def with_report(view):
    # Do not mutate the persisted run or let a UI refresh re-read its sources.
    return dict(view, unified=reports.profile(view))


def route(handler):
    path = urlsplit(handler.path)
    query = parse_qs(path.query, max_num_fields=12, keep_blank_values=True)
    if any(len(values) != 1 for values in query.values()):
        return handler.fail(400, "Duplicate query field.")
    params = {k: v[0] for k, v in query.items()}
    send = handler.respond
    if path.path == "/api/health":
        return send(dict(status="operational", mode="READ_ONLY", scenarios=list(SCENARIOS),
                         writes_to_target=False, agentic_pipeline=True, streaming_telemetry=True,
                         detector="multi-signal threshold + stream-integrity checks"))
    if path.path == "/api/ready":
        return send(dict(ready=(ROOT/"web"/"intake.html").is_file()))
    if path.path == "/api/preflight":
        info = snapshot()
        info["session_remaining"] = getattr(handler.server, "remaining", 0)
        info["telemetry"]["otlp_port"] = getattr(handler.server, "otlp_port", None)
        return send(info)
    if path.path == "/api/generic-example":
        return send(json.loads((ROOT/"examples"/"generic_sql_incident.json").read_text(encoding="utf8")))
    if path.path == "/api/history":
        return send(dict(runs=runs.recent()))
    if path.path == "/api/otlp/metrics":
        return send(STORE.snapshot())
    if path.path == "/api/calibration":
        return send(holdout_benchmark.run())
    profile = params.get("scenario", "payment")
    if profile not in SCENARIOS:
        return handler.fail(400, "Unknown telemetry profile.")
    if path.path in ("/api/events", "/api/state"):
        return send(legacy_sample(profile, path.path == "/api/events"))
    if path.path == "/api/telemetry/stream":
        return send(next_observation(profile))
    if path.path == "/api/live-investigation":
        return send(stream(profile))
    if path.path not in ("/api/dashboard", "/api/report", "/api/assess", "/api/investigation"):
        return handler.fail(404, "Unknown endpoint.")
    fmt = params.get("format", "html" if path.path == "/api/report" else "json")
    if fmt not in ("html", "json"):
        return handler.fail(400, "Unknown output format.")
    if "run" in params:
        if set(params) - {"run", "format"}:
            return handler.fail(400, "A saved run cannot be modified.")
        view = runs.get(params["run"])
        if not view:
            return handler.fail(404, "Run unavailable or expired.")
    else:
        withdrawn = tuple(i for i in params.get("withdraw", "").split(",") if i)
        view = runs.create(profile, SCENARIOS[profile], params.get("case", "fault"),
                           params.get("source", "synthetic"), params.get("live") == "1", withdrawn,
                           snapshot_id=params.get("snapshot", ""))
    state, result = view["state"], view["result"]
    if path.path == "/api/dashboard":
        return send(with_report(view))
    if fmt == "html":
        return send(render(state, result), "text/html")
    if path.path == "/api/assess":
        return send(result["assessment"])
    if path.path == "/api/report":
        return send(dict(data=result["assessment"]["data"], title=state["title"], service=state["service"],
                         investigation=result, unified=reports.profile(view)))
    return send(result)
