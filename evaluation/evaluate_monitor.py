"""Known monitoring development trials. The simulator and investigator never import labels."""
from collections import Counter
import json
from statistics import mean
from time import perf_counter, process_time
import tracemalloc

from tracepilot.monitoring import Session, OBJECTIVES, diagnose, complete
from tracepilot.platform_sim import STEP, START
from tracepilot.temporal import utc

# Each trial covers four objective windows, including off-target negatives.
DELAY = "delivery_delay_seconds"
CASES = {
    "pool": {DELAY: ["pool_exhaustion"]},
    "connect": {DELAY: ["connection_failure"]},
    "cpu": {DELAY: ["cpu_saturation"]},
    "rate": {DELAY: ["rate_limiting"]},
    "api": {DELAY: ["api_failure"]},
    "auth": {DELAY: ["authentication"]},
    "deny": {DELAY: ["permission"]},
    "routing": {DELAY: ["discovery_failure"]},
    "link": {DELAY: ["network_timeout"]},
    "config": {DELAY: ["configuration"]},
    "schema": {DELAY: ["contract"]},
    "drift": {DELAY: ["input_shift"]},
    "partial": {"loss_percent": ["write_rejection"]},
    "slow": {"latency_ms": ["network_latency"]},
    "tracking": {"error_percent": ["api_failure"]},
    "parallel": {DELAY: ["rate_limiting", "authentication"]},
    "dual": {DELAY: ["pool_exhaustion"], "error_percent": ["api_failure"]},
    "opaque": {DELAY: []},
    "missing counters": {DELAY: []},
    "stale": {}, "healthy": {}, "blip": {}, "short slowdown": {}, "brief refusal": {},
}
SEEDS = (17, 91, 453)


def trial(name, seed):
    session = Session(seed, automatic=False)
    elapsed = []
    for i in range(48):
        if i == 12 and name != "healthy":
            control, ticks = {"short slowdown": ("slow", 2), "brief refusal": ("rate", 3),
                              "missing counters": ("pool", 16)}.get(name, (name, 16))
            session.source.inject(control, ticks)
        for case, snapshot in session.step():
            if name == "missing counters":
                snapshot.pop("resources")
            start = perf_counter()
            result = diagnose(case["alert"], snapshot, case["id"], case["events"].append)
            complete(case, result)
            elapsed.append(1000*(perf_counter()-start))
    return session.entries(), elapsed


def evaluate():
    counts = Counter()
    detection, reads, elapsed, issues = [], [], [], []
    clock, cpu = perf_counter(), process_time()
    for seed in SEEDS:
        for name, gold in CASES.items():
            cases, duration = trial(name, seed)
            elapsed.extend(duration)
            seen = set()
            for case in cases:
                metric = case["alert"]["metric"]
                reads.append(case["reads"])
                if case["recovered"]:
                    counts["recovered"] += 1
                if case["verdict"] == "false_alarm":
                    counts["dismissed"] += 1
                if metric in seen:
                    counts["duplicates"] += 1
                    continue
                seen.add(metric)
                actual = set(case["diagnosis"]["causes"])
                expected = set(gold.get(metric, []))
                if actual-expected:
                    counts["false_blame"] += 1
                t = utc(case["alert"]["at"])-START.timestamp()-13*STEP
                if metric in gold and 0 <= t < 16*STEP:
                    counts["tp"] += 1
                    detection.append(t)
                    if case["verdict"] == "incident" and actual == expected:
                        counts["correct" if expected else "abstained"] += 1
                    else:
                        issues.append([seed, name, metric, sorted(actual)])
                else:
                    counts["fp"] += 1
                    issues.append([seed, name, metric, case["verdict"]])
            counts["positive"] += len(gold)
            counts["negative"] += len(OBJECTIVES)-len(gold)
            counts["unknown"] += sum(not factors for factors in gold.values())
    wall, used = perf_counter()-clock, process_time()-cpu
    # Keep allocation tracing out of latency measurements. Exercise a full retention window.
    tracemalloc.start()
    session = Session(17)
    for _ in range(810):
        for case, snapshot in session.step():
            complete(case, diagnose(case["alert"], snapshot, case["id"], case["events"].append))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    pos, neg, tp, fp = (counts[k] for k in ("positive", "negative", "tp", "fp"))
    return dict(trials=len(CASES)*len(SEEDS), seeds=SEEDS, windows=pos+neg, tp=tp, fp=fp,
                tn=neg-fp, fn=pos-tp, precision=tp/(tp+fp), recall=tp/pos,
                false_positive_rate=fp/neg, exact_roots=counts["correct"], attributable=pos-counts["unknown"],
                root_accuracy=counts["correct"]/(pos-counts["unknown"]), false_blame=counts["false_blame"],
                abstained=counts["abstained"], expected_abstentions=counts["unknown"],
                recovered=counts["recovered"], dismissed=counts["dismissed"], duplicates=counts["duplicates"],
                mean_detection_sim_seconds=mean(detection), mean_diagnosis_wall_ms=mean(elapsed),
                reads=sum(reads), mean_reads=mean(reads), reports=len(reads), wall_seconds=wall,
                process_cpu_seconds=used, retention_peak_mib=peak/1024**2,
                exceptions=issues)


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
