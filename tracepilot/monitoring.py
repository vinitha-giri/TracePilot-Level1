"""Continuous observation and bounded offline investigation of frozen synthetic snapshots."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math
import secrets
from statistics import median
import threading
from time import perf_counter

from tracepilot.diagnostics import SOURCES
from tracepilot import reports
from tracepilot.investigation import investigate
from tracepilot.platform_sim import Platform, STEP
from tracepilot.temporal import utc

WARMUP = 6
CONFIRM = 3
CLEAR = 3
OBJECTIVES = {"delivery_delay_seconds": 10, "loss_percent": 10, "error_percent": 5, "latency_ms": 200}


class Detector:
    """One state machine per component and objective. No access to fault controls."""
    def __init__(self, metric):
        self.metric = metric
        self.last = None
        self.reference = deque(maxlen=30)
        self.bad = []
        self.good = self.samples = 0
        self.active = False
        self.limit = OBJECTIVES[metric]

    def threshold(self):
        if self.metric != "latency_ms" or len(self.reference) < WARMUP:
            return OBJECTIVES[self.metric]
        center = median(self.reference)
        mad = median(abs(v-center) for v in self.reference)
        return min(OBJECTIVES[self.metric], max(120, round(center + 6*1.4826*mad)))

    def observe(self, at, value):
        when = utc(at)
        if self.last is not None:
            if when <= self.last:
                return None
            if when-self.last != STEP:
                self.bad.clear()
                self.good = 0
        self.last = when
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            self.bad.clear()
            self.good = 0
            return None
        self.samples += 1
        if self.active:
            self.good = self.good+1 if value <= .6*self.limit else 0
            if self.good >= CLEAR:
                self.active = False
                self.good = 0
                return "recovered"
            return None
        if not self.bad:
            self.limit = self.threshold()
        if value < self.limit:
            self.reference.append(value)
            if self.bad:
                self.bad.clear()
                return "transient"
            return None
        if self.samples <= WARMUP:
            return None
        self.bad.append(at)
        if len(self.bad) < CONFIRM:
            return "suspect" if len(self.bad) == 1 else None
        self.window_start = self.bad[0]
        self.bad.clear()
        self.active = True
        return "detected"


class Session:
    """Single writer. Each investigation receives a frozen, independently scoped reader."""
    def __init__(self, seed=17, speed=5, automatic=True):
        self.source = Platform(seed, automatic)
        self.speed = speed
        self.detectors = {}
        self.current = {}
        self.history = deque(maxlen=12)
        self.notices = deque(maxlen=24)
        self.baselines = {}
        self.series = deque(maxlen=60)

    def notice(self, at, kind, detail):
        self.notices.appendleft(dict(at=at, kind=kind, detail=detail))

    def step(self):
        at, signals = self.source.advance()
        jobs = []
        for target, metric, value in signals:
            key = (target, metric)
            if key not in self.detectors:
                self.detectors[key] = Detector(metric)
            detector = self.detectors[key]
            change = detector.observe(at, value)
            if change:
                self.notice(at, change, f"{target} · {metric.replace('_', ' ')} · {value:.1f}")
            if change == "detected":
                alert = dict(metric=metric, target=target, at=at, observed=value,
                             comparator=">=", threshold=detector.limit, window_start=detector.window_start)
                case = dict(id=secrets.token_hex(8), alert=alert, status="queued", recovered=None,
                            events=[], diagnosis=None, verdict=None)
                self.current[key] = case
                jobs.append((case, self.source.capture(alert)))
            elif change == "recovered":
                case = self.current.pop(key)
                case["recovered"] = at
                self.history.appendleft(case)
        frame = self.source.history[-1]
        typical = {}
        for name, value in frame["stats"].items():
            baseline = self.baselines.setdefault(name, deque(maxlen=30))
            typical[name] = median(baseline) if len(baseline) >= WARMUP else None
            if all(status == "healthy" for status in frame["health"].values()):
                baseline.append(value)
        self.series.append(dict(at=at, stats=frame["stats"], typical=typical))
        return jobs

    def entries(self):
        return [*self.current.values(), *self.history]

    def public(self):
        latest = self.source.history[-1] if self.source.history else {}
        def summary(case):
            return {k: list(v) if k=="events" else v for k,v in case.items() if k != "bundle"}
        return dict(tick=self.source.tick, step=STEP, speed=self.speed, seed=self.source.seed,
                    automatic=self.source.automatic, warmup=max(0, WARMUP-self.source.tick),
                    remaining=max(self.source.until.values(), default=self.source.tick)-self.source.tick,
                    series=list(self.series), nodes=latest.get("health", {}), edges=self.source.edges,
                    resources=latest.get("resources", []), runs=latest.get("runs", []),
                    incidents=[summary(case) for case in self.entries()], notices=list(self.notices),
                    objectives=[dict(target=t, metric=m, threshold=d.limit, count=len(d.bad),
                                     clearing=d.good, active=d.active) for (t,m),d in self.detectors.items()])


def diagnose(alert, snapshot, run_id, progress):
    """The only investigator inputs are signal and public sources. Never a simulator object."""
    events = []
    start = perf_counter()

    def read(name):
        if name not in SOURCES:
            raise ValueError("Disallowed read")
        return snapshot[name]

    def record(stage, detail, **fields):
        event = dict(run_id=run_id, sequence=len(events)+1, stage=stage, detail=detail,
                     at=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                     elapsed_ms=round((perf_counter()-start)*1000, 3), **fields)
        events.append(event)
        progress(event)

    result = investigate(read, alert_source=lambda: alert, tool_budget=5, record=True, on_event=record)
    result["usage"]["simulation_source"] = "Autonomous synthetic monitoring"
    result.update(events=events, run_id=run_id)
    result["unified"] = reports.shipment(result, result["usage"]["simulation_source"])
    return result


def complete(case, bundle):
    report = bundle["report"]
    case.update(status="complete", bundle=bundle, verdict=report["verdict"], diagnosis=report["diagnosis"],
                statement=(report["root_cause"] or report["finding"])["statement"],
                missing=report["missing"], reads=bundle["usage"]["tool_calls"],
                elapsed_ms=bundle["events"][-1]["elapsed_ms"])


class Monitor:
    """Daemon clock and two offline workers. A restart replaces the entire session."""
    def __init__(self):
        self.lock = threading.Lock()
        self.session = Session()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tracepilot")
        self.slots = threading.BoundedSemaphore(4)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="synthetic-clock", daemon=True)
        self.thread.start()

    def _loop(self):
        while not self.stop.is_set():
            with self.lock:
                session = self.session
                for case, snapshot in session.step():
                    if self.slots.acquire(blocking=False):
                        self.pool.submit(self._worker, session, case, snapshot)
                    else:
                        case["status"] = "overloaded"
                interval = STEP/session.speed
            self.stop.wait(interval)

    def _worker(self, session, case, snapshot):
        def progress(event):
            with self.lock:
                case["events"].append(event)

        try:
            with self.lock:
                if self.session is not session:
                    return
                case["status"] = "investigating"
            bundle = diagnose(case["alert"], snapshot, case["id"], progress)
            bundle["usage"]["simulation_seed"] = session.source.seed
            with self.lock:
                complete(case, bundle)
                session.notice(session.series[-1]["at"], "verified", case["statement"])
        except Exception:
            # A failed run is never shown as a diagnosis, and cannot take down the clock.
            with self.lock:
                case["status"] = "failed"
                session.notice(session.series[-1]["at"], "failed", "Investigation unavailable.")
        finally:
            self.slots.release()

    def state(self):
        with self.lock:
            return self.session.public()

    def report(self, run_id):
        with self.lock:
            return next((c.get("bundle") for c in self.session.entries() if c["id"] == run_id), None)

    def restart(self, seed, speed, automatic):
        with self.lock:
            self.session = Session(seed, speed, automatic)

    def inject(self, fault):
        with self.lock:
            self.session.source.inject(fault)

    def close(self):
        self.stop.set()
        self.thread.join()
        self.pool.shutdown(wait=True, cancel_futures=True)
