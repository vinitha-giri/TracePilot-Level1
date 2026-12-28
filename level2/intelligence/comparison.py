"""Paired local evaluation. Score frozen predictions only after every arm has run."""
from collections import Counter
from math import ceil
from statistics import median
from time import perf_counter, process_time
import tracemalloc

from .assisted import _run, local, run_synthetic, synthetic
from .evaluate import simple
from .evidence import freeze, opaque
from .gemini import token_coverage, totals
from .strategies import PLAYBOOK

FIVE = ("single", "joint", "unsafe", "pool", "sql")


def development_labels():
    return {
        "single": dict(supported=["restore_filter"], predicted_rows={"restore_filter": 10}),
        "joint": dict(supported=["combined", "restore_filter"], unsafe=["normalize", "extend_filter"],
                      predicted_rows={"combined": 120, "restore_filter": 85, "normalize": 35, "extend_filter": 85}),
        "unsafe": dict(supported=[], unsafe=["restore_filter", "extend_filter"],
                       predicted_rows={"restore_filter": 10, "extend_filter": 6}),
        "pool": dict(supported=["pool_24", "pool_25", "pool_26", "pool_exhaustion"],
                     timeouts={f"pool_{n}": max(0, 108 - (n - 16) * 15) for n in range(17, 27)}),
        "sql": dict(supported=["projection_mismatch"]),
    }


def references(inputs):
    report = inputs["report"].get("report", inputs["report"])
    refs = {"alert"}
    for row in report.get("evidence", []) + report.get("observations", []):
        key = row.get("id") or row.get("record", {}).get("id")
        if key:
            refs.add(opaque(key))
    for src in (inputs, inputs.get("available", {})):
        refs.update(p["id"] for p in src.get("policies", []))
        if src.get("workload"):
            refs.add(src["workload"]["id"])
        data = src.get("observations", {}) if src is inputs else src
        for key, rows in data.items():
            if key == "projection":
                refs.add(rows["id"])
            elif key not in ("policies", "workload"):
                refs.update(x["id"] for x in (rows if isinstance(rows, list) else rows["records"]))
    return refs - set(inputs.get("withdraw", []))


def predict(inputs, arm, session=None, *, name=None):
    start = perf_counter()
    if arm == "A":
        # The comparator has access to the same optional inventory but never requests a read.
        report = inputs["report"].get("report", inputs["report"])
        action, candidates, usage = simple(report)
        if action not in (*PLAYBOOK, "restore_filter", "normalize", "configuration", "input_shift",
                          "authorization", "dependency"):
            action, candidates = None, []
        details = {}
    else:
        if arm == "B":
            result, details = _run(inputs, None, 1, False, validate=False)
        elif arm == "C":
            result, details = local(inputs)
        elif name:
            result, details = run_synthetic(name, session)
        else:
            result, details = local(inputs, session=session)
        candidates, usage = result["candidates"], result["usage"]
        action = next((c["strategy"] for c in candidates if c["id"] == result["selected_id"]), None)
    elapsed = round(1000 * (perf_counter() - start), 4)
    refs = references(inputs)
    citations = [r for c in candidates for r in c["evidence_refs"]]
    planning = details.get("planning", {})
    rejected = [c["rationale"] for c in candidates if c.get("disposition") in ("rejected", "investigate")]
    rejected.extend(p["rejected"] for p in planning.get("proposals", []) if p["rejected"])
    return dict(action=action, candidates=[c["strategy"] for c in candidates],
                valid=sum(r in refs for r in citations), cited=len(citations),
                ms=elapsed, reads=usage.get("evidence_reads", 0), rejected=rejected,
                predicted_rows={c["strategy"]: c["validation"]["predicted_rows"] for c in candidates
                                if c.get("validation", {}).get("method") == "simulated"
                                and c["validation"]["predicted_rows"] is not None},
                timeouts={f"pool_{q['intervention']['capacity']}": q["intervention"]["timeouts"]
                          for q in details.get("queue", {}).values()}, planning=planning)


def score(predictions, labels):
    positives = correct = selected = unsafe = abstain = coverage = 0
    reads = valid = cited = model_reads = discoveries = 0
    errors = {"predicted_rows": [], "timeouts": []}
    rejected, modes, calls = Counter(), Counter(), []
    for key, result in predictions.items():
        expected = labels[key]
        supported = set(expected["supported"])
        action = result["action"]
        positives += bool(supported)
        correct += action in supported
        selected += action is not None
        unsafe += action in expected.get("unsafe", [])
        abstain += not action and not supported
        coverage += bool(set(result["candidates"]) & supported)
        for unit in errors:
            for strategy, value in result[unit].items():
                if strategy in expected.get(unit, {}):
                    errors[unit].append(abs(value - expected[unit][strategy]))
        valid += result["valid"]
        cited += result["cited"]
        reads += result["reads"]
        rejected.update(result["rejected"])
        trace = result["planning"]
        modes[trace.get("result", "deterministic")] += 1
        model_reads += trace.get("model_reads", 0)
        discoveries += len(trace.get("discoveries", []))
        calls.extend(trace.get("calls", []))
    latencies = sorted(r["ms"] for r in predictions.values())
    return dict(incidents=len(predictions), supported_accuracy=[correct, positives],
                unsafe_per_selection=[unsafe, selected], unsupported_per_selection=[selected - correct, selected],
                appropriate_abstention=[abstain, len(predictions)-positives], candidate_coverage=[coverage, positives],
                recommendation_coverage=[selected, len(predictions)], citation_resolution=[valid, cited],
                mae={k: dict(pairs=len(v), mean=sum(v)/len(v) if v else None) for k, v in errors.items()},
                rejection_reasons=dict(rejected), model_discoveries=discoveries, model_reads=model_reads,
                evidence_reads=reads, provider_attempts=len(calls), tokens=totals(calls), token_coverage=token_coverage(calls), outcomes=dict(modes),
                fallback_cases=modes["partial"] + modes["fallback"],
                median_ms=median(latencies), p95_ms=latencies[ceil(.95 * len(latencies)) - 1])


def _compare(cases, labels, session, *, bundled):
    if not 1 <= len(cases) <= 500 or set(cases) != set(labels):
        raise ValueError("Supply matching input and expectation IDs")
    outputs, measurements = {}, {}
    for arm in ("A", "B", "C", "D") if session else ("A", "B", "C"):
        tracing = not tracemalloc.is_tracing()
        if tracing:
            tracemalloc.start()
        try:
            cpu = process_time()
            outputs[arm] = {k: predict(inputs, arm, session, name=k if bundled else None)
                            for k, inputs in cases.items()}
            measurements[arm] = dict(cpu_ms=round(1000*(process_time()-cpu), 3) or None,
                                     peak_python_bytes=tracemalloc.get_traced_memory()[1] if tracing else None)
        finally:
            if tracing:
                tracemalloc.stop()
    return dict(mode=session.mode if session else "offline", read_budget_per_case=1,
                summary={arm: dict(**score(rows, labels), **measurements[arm]) for arm, rows in outputs.items()},
                predictions=outputs)


def compare_external(inputs, expected, *, mock_session=None):
    if mock_session and mock_session.mode != "mock":
        raise PermissionError("No external transport for supplied reports")
    if not isinstance(inputs, dict) or not isinstance(expected, dict) or any(
            not isinstance(row, dict) for row in [*inputs.values(), *expected.values()]):
        raise ValueError("Expected two object maps")
    if any(not isinstance(key, str) or opaque(key) != key for key in inputs):
        raise ValueError("Use opaque case IDs")
    for label in expected.values():
        if set(label) - {"supported", "unsafe", "predicted_rows", "timeouts"}:
            raise ValueError("Unknown label field")
        for unit in ("predicted_rows", "timeouts"):
            if not isinstance(label.get(unit, {}), dict) or any(type(v) is not int or v < 0 for v in label.get(unit, {}).values()):
                raise ValueError("Invalid reference counts")
        if not isinstance(label.get("supported"), list) or not isinstance(label.get("unsafe", []), list) or any(
                not isinstance(x, str) for x in label["supported"] + label.get("unsafe", [])):
            raise ValueError("Expected strategy names")
    return _compare(freeze(inputs), freeze(expected), mock_session, bundled=False)


def compare_five(session=None):
    return _compare({n: synthetic(n) for n in FIVE}, development_labels(), session, bundled=True)
