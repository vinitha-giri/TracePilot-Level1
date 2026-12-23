"""One stored snapshot per investigation; the dashboard and exported report read the same object."""
import hashlib, json, os, re, time, uuid
from pathlib import Path
from collections import OrderedDict
from datetime import datetime, timezone
from threading import Lock
import agents, prometheus, signature
from agentic import investigate
from otel_adapter import STORE
from telemetry_runtime import SCHEMAS, next_observation, evidence_for

MAX_RUNS = 200
_runs, _lock = OrderedDict(), Lock()

def _file(run_id):
    """Opt-in persistence: one file per run in TRACEPILOT_HISTORY_DIR."""
    root = os.environ.get("TRACEPILOT_HISTORY_DIR")
    return Path(root) / f"{run_id}.json" if root and re.fullmatch(r"RUN-[0-9a-f]{12}", run_id) else None

def _prune(folder):
    keep = max(1, int(os.environ.get("TRACEPILOT_HISTORY_MAX", "1000")))
    for old in sorted(folder.glob("RUN-*.json"), key=lambda p: p.stat().st_mtime_ns)[:-keep]:
        old.unlink(missing_ok=True)

def recent(limit=20):
    with _lock:
        ids = list(_runs)[::-1][:limit]
    root = os.environ.get("TRACEPILOT_HISTORY_DIR")
    if root and Path(root).is_dir():
        files = sorted(Path(root).glob("RUN-*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
        ids += [p.stem for p in files[:limit] if p.stem not in ids]
    rows = [v["result"] for v in map(get, ids) if v]
    rows.sort(key=lambda r: r["created_at"], reverse=True)
    return [{k: r[k] for k in ("run_id", "created_at", "outcome", "causes")} for r in rows[:limit]]

def get(run_id):
    with _lock:
        if run_id in _runs:
            return _runs[run_id]
    path = _file(run_id)
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return None

def create(key, scenario, case="fault", source="synthetic", live=False, withdrawn=()):
    if case not in signature.CASES or source not in ("synthetic", "otlp", "prometheus"):
        raise ValueError("unknown case or source")
    extra, detector, now, issues = None, None, time.time(), []
    if live:
        t = next_observation(key)
        detector = t["detection"]
        obs = [{"name": m["name"], "value": m["value"], "unit": m["unit"], "time": now, "source": "synthetic-stream"} for m in t["metrics"]]
        obs += signature.stream_confirmers(key, detector["detected"], now)
        # Scenario evidence describes the fault only, so it is not attached during normal samples.
        case = "fault" if detector["detected"] else "live-normal"
        extra = evidence_for(key, t) if detector["detected"] else None
    elif source == "otlp":
        obs, case = signature.from_otlp(key, STORE.snapshot()), "external"
    elif source == "prometheus":
        (obs, issues), case, now = prometheus.fetch(key), "external", time.time()
    else:
        obs = signature.synthetic(key, case, now)
    name, op, limit = signature.SYMPTOM[key]
    value = next((o["value"] for o in obs if o["name"] == name and not signature.problem(o, now)), "not available")
    run_id = "RUN-" + uuid.uuid4().hex[:12]
    service = signature.SERVICES[key]
    state = {"incident": run_id, "title": f"{service}: investigation of {name}", "service": service, "signal": name,
             "value": value, "threshold": f"{op} {limit}", "severity": "not assessed", "source": source}
    if source == "synthetic":
        state["declared_severity"] = scenario["severity"]
    result = investigate(key, state, extra, withdrawn, obs, case)
    result["assessment"]["data_issues"] += issues
    symptom = result["assessment"]["symptom"]["state"]
    base = {m.name: m.baseline for m in SCHEMAS[key]}
    nodes = sorted({n for edge in scenario["graph"] for n in edge[:2]} - {service})
    health = {"met": "symptom breached", "failed": "symptom within threshold"}.get(symptom, "unknown: " + symptom)
    result.update(run_id=run_id, created_at=datetime.now(timezone.utc).isoformat(), observations=[
        dict(o, baseline=base.get(o["name"]), age_seconds=max(0, round(now - o["time"])), excluded=signature.problem(o, now)) for o in obs])
    view = {"result": result, "state": state, "detector": detector,
            "services": [[service, health]] + [[n, "not measured"] for n in nodes],
            "topology": {"label": "Configured dependency map (illustrative, not measured)", "edges": scenario["graph"]}}
    agents.apply(key, result, scenario["graph"], source == "synthetic", now)
    result["evidence_sha256"] = hashlib.sha256(json.dumps(result["observations"], sort_keys=True).encode()).hexdigest()
    path = _file(run_id)
    if path:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(view), encoding="utf-8")
            os.replace(temp, path)
            _prune(path.parent)
        except OSError:
            result["assessment"]["data_issues"].append("history: run could not be saved")
    with _lock:
        _runs[run_id] = view
        while len(_runs) > MAX_RUNS:
            _runs.popitem(last=False)
    return view
