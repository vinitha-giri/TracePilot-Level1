"""Independent clock-tick reference versus event-driven simulation."""
from collections import deque
from random import Random
from unittest import TestCase

from . import analyze, handoff_key
from .fixtures import workload
from .queueing import simulate
from .test_planner import pick


def reference(releases, arrivals, holds, deadline, capacity):
    waiting = deque()
    busy = list(releases)
    expired, waits = 0, []
    for t in range(max(arrivals) + deadline + 1):
        busy = [finish for finish in busy if finish > t]
        waiting.extend(i for i, time in enumerate(arrivals) if time == t)
        while waiting and t - arrivals[waiting[0]] >= deadline:
            waiting.popleft()
            expired += 1
            waits.append(deadline)
        while waiting and len(busy) < capacity:
            i = waiting.popleft()
            busy.append(t + holds[i])
            waits.append(t - arrivals[i])
    return expired, round(sum(waits) / len(waits), 3)


class CheckoutTests(TestCase):
    def test_reference(self):
        rng = Random(521)
        for _ in range(100):
            inputs = ([rng.randint(1, 10) for _ in range(2)],
                      sorted(rng.choices(range(18), k=20)), rng.choices(range(1, 16), k=20),
                      rng.randint(1, 9), rng.randint(2, 6))
            result = simulate(*inputs)
            self.assertEqual((result["timeouts"], result["mean_wait_ms"]), reference(*inputs))

    def test_deadline_and_reuse(self):
        self.assertEqual(simulate([5], [0, 1], [99, 4], 5, 1)["completed"], 1)

    def test_pool_and_withdrawal(self):
        r, w = workload()
        out, detail = analyze(r, workload=w)
        self.assertEqual(pick(out), "pool_26")
        self.assertIsNotNone(handoff_key(out))
        self.assertEqual([q["intervention"]["timeouts"] for q in detail["queue"].values()], [93, 0])
        self.assertTrue(all(c["validation"]["predicted_rows"] is None for c in out["candidates"]))
        after, details = analyze(r, workload=w, previous=out, withdraw=[w["id"]])
        self.assertFalse(details["queue"])
        self.assertEqual(pick(after), "pool_exhaustion")
        self.assertIn(out["selected_id"], after["invalidated_ids"])

    def test_missing_stale_and_contradictory_measurements(self):
        r, w = workload()
        for update in (dict(batch="other"), dict(max_pool=50), dict(holds_ms=[]), dict(timeouts=0),
                       dict(releases_ms=[1] * 16), dict(arrivals_ms=[False] * 108)):
            out, details = analyze(r, workload=dict(w, **update))
            self.assertEqual(pick(out), "pool_exhaustion")
            self.assertFalse(details["queue"])
            self.assertTrue(out["missing"])
