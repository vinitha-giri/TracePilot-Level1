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
    for old in sorted((p for p in folder.glob("RUN-*.json") if re.fullmatch(r"RUN-[0-9a-f]{12}\.json", p.name)), key=lambda p: p.stat().st_mtime_ns)[:-keep]:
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

def create(key, scenario, case="fault", source="synthetic", live=False, withdrawn=(), *, planner_mode="offline", snapshot_id=""):
    if case not in signature.CASES or source not in ("synthetic", "otlp", "prometheus"):
        raise ValueError("unknown case or source")
    if live and source != "synthetic":
        raise ValueError("Live simulator cannot be combined with external telemetry")
    if planner_mode != "offline" and (source != "synthetic" or live):
        raise ValueError("Model planning requires a fresh synthetic case")
    extra, detector, now, issues = None, None, time.time(), []
    query_attempts = 0
    def count_query():
        nonlocal query_attempts
        query_attempts += 1

    replay = None
    if snapshot_id:
        captured = get(snapshot_id)
        if (not captured or source not in ("otlp", "prometheus") or captured["state"]["source"] != source
                or captured["result"]["assessment"]["scenario"] != key or "as_of" not in captured["result"]):
            raise ValueError("Unavailable or incompatible external snapshot")
        replay = captured["result"]
        obs, now = replay["observations"], replay["as_of"]
        issues = replay.get("adapter_issues", [])
    elif live:
        t = next_observation(key)
        detector = t["detection"]
        obs = [{"name": m["name"], "value": m["value"], "unit": m["unit"], "time": now, "source": "synthetic-stream"} for m in t["metrics"]]
        obs += t["confirmers"]
        extra = evidence_for(key, t) if detector["detected"] else None
    elif source == "otlp":
        obs, case = signature.from_otlp(key, STORE.snapshot()), "external"
    elif source == "prometheus":
        (obs, issues), case, now = prometheus.fetch(key, on_request=count_query), "external", time.time()
    else:
        obs = None  # Fresh synthetic readings are generated once by the lab.
    name, op, limit = signature.SYMPTOM[key]
    run_id = "RUN-" + uuid.uuid4().hex[:12]
    service = signature.SERVICES[key]
    state = {"incident": run_id, "title": f"{service}: investigation of {name}", "service": service, "signal": name,
             "value": None, "threshold": f"{op} {limit}", "severity": "not assessed", "source": source}
    result = investigate(key, state, extra, withdrawn, obs, case, planner_mode=planner_mode, as_of=now)
    state.update(value=result["observation"]["observed"], severity=result["observation"]["severity"])
    obs = result["observations"]
    result["assessment"]["data_issues"] += issues
    result["safety"].update(prometheus_requests=query_attempts,
                            external_connections=query_attempts + result["planner"]["model_calls"],
                            connection_count_basis="Request attempts, including failures")
    symptom = result["assessment"]["symptom"]["state"]
    base = {m.name: m.baseline for m in SCHEMAS[key]} if source == "synthetic" else {}
    graph = scenario["graph"] if source == "synthetic" else []
    label = "Illustrative synthetic dependencies" if graph else "No measured topology supplied"
    nodes = sorted({n for edge in graph for n in edge[:2]} - {service})
    health = {"met": "symptom breached", "failed": "symptom within threshold"}.get(symptom, "unknown: " + symptom)
    result.update(run_id=run_id, as_of=now, adapter_issues=issues, snapshot_of=snapshot_id or None,
                  created_at=datetime.now(timezone.utc).isoformat(), observations=[
        dict(o, baseline=base.get(o["name"])) for o in obs])
    view = {"result": result, "state": state, "detector": detector,
            "services": [[service, health]] + [[n, "not measured"] for n in nodes],
            "topology": {"label": label, "edges": graph}}
    agents.apply(key, result, graph, source == "synthetic", now, replay=replay)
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
