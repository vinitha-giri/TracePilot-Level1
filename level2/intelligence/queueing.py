"""Conditional FCFS checkout replay. A timeout never consumes a lease."""
from heapq import heapify, heapreplace

from tracepilot.engine import identifier
from .strategies import candidate


def simulate(releases, arrivals, holds, deadline, capacity):
    """All times are integer milliseconds relative to the start of the trace."""
    free = list(releases) + [0] * (capacity - len(releases))
    heapify(free)
    waits, completed_at = [], []
    for arrival, hold in zip(arrivals, holds, strict=True):
        start = max(arrival, free[0])
        wait = start - arrival
        waits.append(min(wait, deadline))
        if wait < deadline:
            completed_at.append(start + hold)
            heapreplace(free, start + hold)
    end = max(completed_at + [arrivals[-1] + waits[-1]])
    return dict(capacity=capacity, timeouts=len(arrivals) - len(completed_at),
                completed=len(completed_at), mean_wait_ms=round(sum(waits) / len(waits), 3),
                peak_wait_ms=max(waits), elapsed_ms=end,
                throughput_per_s=round(1000 * len(completed_at) / end, 4))


def checked(event, snapshot, trace):
    row, = [r for r in snapshot["data"]["resources"] if r["id"] in event["evidence_ids"]
            and r["component"] == event["component"]]
    identifier(trace["id"])
    if any(trace[k] != row[k] for k in ("component", "batch", "at")) or trace["counter_id"] != row["id"]:
        raise ValueError("Mismatched trace")
    releases, arrivals, holds = (trace[k] for k in ("releases_ms", "arrivals_ms", "holds_ms"))
    if not all(isinstance(values, list) and 0 < len(values) <= 4096 and
               all(type(n) is int and 0 <= n <= 86_400_000 for n in values)
               for values in (releases, arrivals, holds)):
        raise ValueError("Missing or invalid timing evidence")
    limit = trace["max_pool"]
    if (type(limit) is not int or not row["pool_size"] < limit <= row["pool_size"] + row["sessions_free"]
            or limit > 4096 or not min(holds) or not min(releases) or arrivals[0] != 0
            or sorted(arrivals) != arrivals or len(releases) != row["pool_size"]
            or len(arrivals) != len(holds) or len(arrivals) != row["requested"]
            or type(trace["timeouts"]) is not int or trace["timeouts"] != row["requested"]):
        raise ValueError("Inconsistent capacity, outcomes or duration evidence")
    args = releases, arrivals, holds, row["deadline_ms"]
    baseline = simulate(*args, row["pool_size"])
    if baseline["timeouts"] != trace["timeouts"]:
        raise ValueError("Trace cannot reproduce the measured failure")
    return args, baseline, limit


def proposals(event, trace, validated, results, suggestions):
    args, before, limit = validated
    minimum = before["capacity"] + 1
    for size in sorted({minimum, limit, *(n for n in suggestions if minimum <= n <= limit)}):
        after = simulate(*args, size)
        c = candidate(event, f"pool_{size}", f"Evaluate a client pool of {size} leases within the measured ceiling.",
                      "Confirm the session allocation and service-time trace still apply.",
                      "Reduce checkout expirations.", "Validate contention under concurrent database work",
                      refs=[trace["id"]])
        c.update(assumptions=["FCFS checkout, no retries, idle new leases and unchanged sampled hold times.",
                              "A checkout at its deadline expires. Each admitted operation releases one lease."],
                 limitations=["Throughput counts completed lease holds, not successful database writes."],
                 confidence="low")
        c["validation"].update(method="simulated", feasible=True, confidence="medium",
                               remaining=[f"{after['timeouts']} checkout timeouts remain.",
                                          "Database contention and write success remain unmeasured."])
        if after["timeouts"] >= before["timeouts"]:
            c.update(disposition="rejected", confidence="none", rationale="No reduction in timeouts.")
        results[c["id"]] = dict(observed_timeouts=trace["timeouts"], baseline=before, intervention=after)
        yield c
