"""Offline demonstration inputs only. The planner never imports these helpers."""
from pathlib import Path
import json

from evaluation.robustness import Snapshot
from tracepilot.engine import verify

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "docs/submission-examples/generated-outputs"


def sample(number):
    return json.loads(next(SAMPLES.glob(f"{number:02}-*/diagnosis-report.json")).read_bytes())


def batch(old, new, previous, current, permitted, aliases=None, duplicate=False):
    lab = Snapshot()
    lab.rule("old", -60, old)
    lab.batch("good", 0, previous, old)
    lab.rule("new", 30, new)
    lab.batch("bad", 60, current, new)
    data = {k: v["records"] for k, v in lab.data.items() if k != "alert"}
    report = verify(lab.data["alert"], data)[0]
    keys = {v: [f"{v}-{i}" for i in range(n)] for v, n in current.items()}
    if duplicate:
        first = next(iter(keys.values()))
        first[1] = first[0]
    contract = dict(id="consumer-policy", run_id=lab.ids["bad"], component="stage", field="band",
                    permitted=list(permitted), aliases=aliases or {}, keys=keys)
    return report, [contract]


def single():
    hist = {"A": 6, "B": 4}
    return batch("AB", "", hist, hist, "AB")


def invalid():
    hist = {"A": 6, "B": 4}
    return batch("AB", "C", hist, hist, "A")


def joint():
    # Synthetic independent metadata added for the demonstration. Level 1 has only counts.
    report = sample(1)
    policy = dict(id="region-policy", component="normalize", field="region", permitted=["IN", "SG"],
                  run_id="E-2bb19a4161cd", aliases={"SGP": "SG"},
                  keys={v: [f"{v}-{i}" for i in range(n)] for v, n in {"IN": 85, "SGP": 35}.items()})
    return report, [policy]


def workload():
    """Explicit synthetic checkout timings supplement the saved Level 1 counters."""
    report = sample(3)
    counter = next(e["record"] for e in report["evidence"] if e["source"] == "resources")
    trace = {k: counter[k] for k in ("component", "batch", "at")}
    trace.update(id="checkout-sample", counter_id=counter["id"], max_pool=26, timeouts=108,
                 releases_ms=[2000] * 16, arrivals_ms=[0] * 108, holds_ms=[100] * 108)
    return report, trace


def sql():
    report = sample(6)
    log = next(r for r in report["evidence"] if "schema_or_data_contract" in r.get("tags", []))
    trace = dict(id="compiler-trace", component=log["component"], at=log["timestamp"], log_id=log["id"],
                 error="undefined_column", previous=["order_id"], current=["order_id", "customer_region"],
                 delivered=["order_id"], missing_column="customer_region")
    return report, {"projection": trace}
