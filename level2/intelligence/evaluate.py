"""Visible development benchmark. Labels, simulator and simple policy stay outside planning."""
from dataclasses import dataclass, field
import json
from math import ceil
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns
import tracemalloc

from tracepilot.monitoring import Session, diagnose
from .planner import _plan
from .fixtures import batch, sample, sql
from .demo import OUTPUT


@dataclass
class Trial:
    report: dict
    supported: set
    options: dict = field(default_factory=dict)
    unsafe: set = field(default_factory=set)
    expected: dict = field(default_factory=dict)
    regressions: set = field(default_factory=set)


def development():
    # Expected responses authored from the injected constraint and intended scope.
    expected = {"pool": "pool_exhaustion", "connect": "connection_failure", "cpu": "cpu_saturation",
                "rate": "rate_limiting", "api": "api_failure", "auth": "authentication",
                "deny": "permission", "routing": "discovery_failure", "link": "network_timeout",
                "partial": "write_rejection", "slow": "network_latency", "schema": "contract",
                "tracking": "api_failure", "opaque": None, "stale": None, "parallel": None,
                "config": None, "drift": None}
    for seed in (17, 91, 453):
        for fault, desired in expected.items():
            session = Session(seed, automatic=False)
            for _ in range(12):
                session.step()
            session.source.inject(fault)
            case, snapshot = next(job for _ in range(8) for job in session.step())
            result = diagnose(case["alert"], snapshot, case["id"], lambda _: None)
            yield Trial(result["report"], {desired} if desired else set())

        # Generate independent row streams first. The planner sees histograms and key evidence.
        rng = Random(seed)
        a, b = rng.randint(20, 87), rng.randint(4, 19)
        original = list("A" * a + "B" * b)
        rng.shuffle(original)
        shifted = ["X" if v == "B" else v for v in original]
        hist = {"A": a, "B": b}
        current = {"A": a, "X": b}
        for permitted, dup in [("AB", False), ("A", False), ("AB", True)]:
            r, p = batch("AB", "", hist, hist, permitted, duplicate=dup)
            good = permitted == "AB" and not dup
            yield Trial(r, {"restore_filter"} if good else set(), dict(policies=p),
                        set() if good else {"restore_filter", "extend_filter"},
                        {"restore_filter": len(original), "extend_filter": original.count("A")},
                        set() if permitted == "AB" else {"extend_filter"})
        r, p = batch("AB", "B", hist, current, "AB", {"X": "B"})
        # Per-row independent reference model with an explicit fixture-owned decoder.
        corrected = [v.replace("X", "B") for v in shifted]
        oracle = {"restore_filter": sum(v in "AB" for v in shifted),
                  "normalize": corrected.count("B"), "combined": len(corrected)}
        yield Trial(r, {"combined", "restore_filter"}, dict(policies=p), {"normalize"}, oracle, {"normalize"})
        # Drift only, same filter and an independently attested mapping.
        r, p = batch("AB", "AB", hist, {"X": a, "Y": b}, "AB", {"X": "A", "Y": "B"})
        yield Trial(r, {"normalize"}, dict(policies=p), expected={"normalize": len(original)})
    r, observations = sql()
    yield Trial(r, {"projection_mismatch"}, dict(observations=observations))
    for i in (1, 2, 5, 6, 7):
        yield Trial(sample(i), set())


def simple(report, **kwargs):
    # Comparator only. Take the first Level 1 mechanism without rechecking, policy or replay.
    episode = next(iter(report.get("episodes", [])), {})
    first = next(iter(episode.get("causes", [])), None)
    decision = {"configuration": "restore_filter", "input_shift": "normalize"}.get(first, first)
    return decision, ([dict(strategy=decision, evidence_refs=episode["evidence_ids"])] if decision else []), {}


def measure(policy, trials):
    times, errors = [], []
    selected = supported = correct = unsafe = withheld = covered = valid = cited = simulations = 0
    reads = attempts = tokens = regressions = detected = possible = 0
    cpu = process_time_ns()
    for case in trials:
        start = perf_counter_ns()
        action, candidates, usage = policy(case.report, **case.options)
        times.append((perf_counter_ns() - start) / 1e6)
        selected += bool(action)
        supported += bool(case.supported)
        correct += action in case.supported
        unsafe += action in case.unsafe
        withheld += not action and not case.supported
        covered += bool({c["strategy"] for c in candidates} & case.supported)
        reads += usage.get("evidence_reads", 0)
        attempts += usage.get("model_attempts", 0)
        tokens += usage.get("tokens", 0)
        refs = {e.get("id") or e.get("record", {}).get("id") for e in case.report.get("evidence", [])}
        refs.update(p["id"] for p in case.options.get("policies", []))
        refs.update(p["id"] for p in case.options.get("observations", {}).values())
        regressions += len(case.regressions)
        possible += bool(case.expected)
        simulated = False
        for c in candidates:
            v = c.get("validation", {})
            name = c["strategy"]
            for ref in c["evidence_refs"]:
                cited += 1
                valid += ref in refs
            if v.get("method") == "simulated":
                simulated = True
                if name in case.expected:
                    errors.append(abs(v["predicted_rows"] - case.expected[name]))
                detected += name in case.regressions and bool(v["regressions"])
        simulations += simulated
    cpu_ms = (process_time_ns() - cpu) / 1e6
    tracemalloc.start()
    for case in trials:
        policy(case.report, **case.options)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return dict(incidents=len(trials), supported_accuracy=[correct, supported],
                unsupported_per_selection=[selected - correct, selected], appropriate_abstention=[withheld, len(trials) - supported],
                candidate_coverage=[covered, supported], unsafe_per_selection=[unsafe, selected], citation_resolution=[valid, cited],
                simulation_incidents=[simulations, len(trials)], oracle_cases=possible, prediction_pairs=len(errors),
                mean_absolute_row_error=sum(errors) / len(errors) if errors else None,
                regression_detection=[detected, regressions], additional_reads=reads,
                model_attempts=attempts, tokens=tokens, median_ms=round(median(times), 4),
                p95_ms=round(sorted(times)[ceil(.95 * len(times))-1], 4),
                loop_cpu_ms=round(cpu_ms, 3) if cpu_ms else None, peak_python_bytes=peak)


def grounded(enabled):
    def run(report, **options):
        out = _plan(report, validate=enabled, **options)
        action = next((c["strategy"] for c in out["candidates"] if c["id"] == out["selected_id"]), None)
        return action, out["candidates"], out["usage"]
    return run


def evaluate():
    trials = list(development())
    return {name: measure(method, trials) for name, method in
            [("A_first_cause", simple), ("B_grounded", grounded(False)), ("C_replay", grounded(True))]}


if __name__ == "__main__":
    encoded = json.dumps(evaluate(), indent=2)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "evaluation.json").write_text(encoded + "\n", encoding="utf8")
    print(encoded)
