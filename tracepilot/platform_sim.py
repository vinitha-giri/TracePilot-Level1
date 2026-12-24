"""Bounded synthetic shipment platform. Only the simulation operator imports this module."""
from collections import deque
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import random

from tracepilot.lab import row, stamp

STEP = 5  # source seconds
START = datetime(2027, 1, 5, 9, tzinfo=timezone.utc)
FAULTS = {
    "pool": "Connection pool exhaustion", "connect": "Database connection refusal",
    "cpu": "Worker CPU saturation", "rate": "Carrier rate limit", "api": "Carrier outage",
    "link": "Network timeout", "auth": "Invalid authentication", "deny": "Access denied",
    "routing": "Service discovery outage", "schema": "Breaking schema publication",
    "config": "Filter change", "drift": "Input distribution drift", "partial": "Partial write loss",
    "tracking": "Tracking API failure", "slow": "Tracking network slowdown",
    "parallel": "Concurrent upstream failures", "dual": "Database and tracking failures",
    "opaque": "Unexplained worker failure", "blip": "Transient spike", "stale": "Stale monitor",
}
EDGES = (("identity", "ingestion"), ("carrier_api", "ingestion"), ("uplink", "ingestion"),
         ("registry", "ingestion"), ("ingestion", "transform"), ("transform", "workers"),
         ("workers", "warehouse"), ("warehouse", "analytics"), ("analytics", "monitor"),
         ("warehouse", "tracking_api"))


class Platform:
    """An interval is one scheduled lot plus a variable number of client requests.

    Dependency calls are parallel preconditions for ingestion. Tracking serves a
    cached read model while the shipment write path is blocked.
    """
    def __init__(self, seed=17, automatic=True):
        self.rng = random.Random(seed)
        self.seed = seed
        self.automatic = automatic
        self.tick = 0
        self.history = deque(maxlen=60)
        self.until = {}
        self.batch_size = self.rng.randint(75, 130)
        self.watermark = self.seen = START
        self.backlog = 0
        self.edges = [row(START, node, downstream=down) for node, down in EDGES]
        self.policies = deque([row(START, "transform", field="region", allowed=["IN", "SG"])], maxlen=8)
        self.requirement = row(START, "transform", required=["shipment_id"])
        self.versions = deque([row(START, "ingestion", fields=["shipment_id", "region"])], maxlen=8)
        self.deployments = deque(maxlen=3)

    def inject(self, fault, ticks=16):
        if fault not in FAULTS or type(ticks) is not int or not 1 <= ticks <= 90:
            raise ValueError("Invalid simulator control")
        parts = {"parallel": ("auth", "rate"), "dual": ("pool", "tracking"),
                 "blip": ("cpu",)}.get(fault, (fault,))
        for part in parts:
            end = self.tick + (1 if fault == "blip" else ticks)
            self.until[part] = max(end, self.until.get(part, 0))

    def advance(self):
        if self.automatic and self.tick % 54 == 24 and not self.until:
            self.inject(self.rng.choice(list(FAULTS)[:17]))
        self.tick += 1
        self.until = {k: v for k, v in self.until.items() if v >= self.tick}
        active = self.until
        now = START + timedelta(seconds=self.tick * STEP)
        at = stamp(now)
        batch = "B-" + hashlib.sha256(f"{self.seed}/{at}".encode()).hexdigest()[:12]
        rand = self.rng.randint
        calls = 145 + int(48 * math.sin(self.tick / 8)) + rand(-14, 14)
        # A scheduled lot can be served by many concurrent requests.
        lot = self.batch_size * (1 + self.tick // 36 % 2)
        runs, resources, health = [], [], {}

        def measure(node, **values):
            resources.append(row(now, node, batch=batch, **values))

        def run(node, state, incoming, outgoing, waiting=(), **fields):
            runs.append(row(now, node, batch=batch, outcome=state, rows_in=incoming, rows_out=outgoing,
                            waiting_for=list(waiting), **fields))
            health[node] = {"success": "healthy", "failed": "failed", "blocked": "waiting"}[state]

        api = 429 if "rate" in active else 503 if "api" in active else 200
        auth = 401 if "auth" in active else 403 if "deny" in active else 200
        transit = rand(550, 820) if "link" in active else rand(8, 25)
        remote_ms = rand(15, 50)
        deadline = 400
        endpoints = 0 if "routing" in active else 3
        for node, status in (("carrier_api", api), ("identity", auth)):
            errors = calls if status >= 400 else 0
            measure(node, requests=calls, errors=errors, status=status, response_ms=remote_ms)
            run(node, "failed" if errors else "success", calls, calls-errors, http_status=status)
        timeout = transit + remote_ms >= deadline
        measure("uplink", network_ms=transit, service_ms=remote_ms, deadline_ms=deadline,
                timeouts=calls if timeout else 0)
        run("uplink", "failed" if timeout else "success", calls, 0 if timeout else calls)
        measure("registry", endpoints=endpoints, lookup_errors=int(not endpoints))
        run("registry", "success" if endpoints else "failed", 1, int(bool(endpoints)))
        blockers = [n for n, status in health.items() if status == "failed"]
        delivered = ["tracking_id" if "schema" in active else "shipment_id", "region"]
        if self.versions[-1]["fields"] != delivered:
            self.versions.append(row(now, "ingestion", fields=delivered))
        run("ingestion", "blocked" if blockers else "success", lot, 0 if blockers else lot, blockers,
            **({} if blockers else dict(http_status=200, received_fields=delivered)))

        allowed = ["IND", "SGP"] if "config" in active else ["IN", "SG"]
        if allowed != self.policies[-1]["allowed"]:
            self.policies.append(row(now, "transform", field="region", allowed=allowed))
        if self.tick % 13 == 2:
            self.deployments.append(row(now, "tracking_api", field="locale", allowed=[self.rng.choice(["EN", "FR"])]))
        mix = rand(20, lot-15)
        groups = ("IND", "SGP") if "drift" in active else ("IN", "SG")
        counts = dict(zip(groups, [mix, lot-mix]))
        eligible = sum(n for code, n in counts.items() if code in allowed)
        if blockers:
            eligible = 0
            run("transform", "blocked", 0, 0, ["ingestion"])
        elif not set(self.requirement["required"]).issubset(delivered):
            eligible = 0
            run("transform", "failed", lot, 0)
        else:
            run("transform", "success", lot, eligible, dimensions={"region": counts},
                applied_filter=hashlib.sha256(json.dumps(allowed).encode()).hexdigest()[:12])
            if not eligible:
                health["transform"] = "failed"

        # Saturation only blocks the batch if the scheduler withholds its whole execution window.
        cpu = 100 if "cpu" in active or self.tick % 23 == 9 else rand(27, 59)
        withheld = STEP*1000 if "cpu" in active else 0
        measure("workers", cpu_pct=cpu, runnable=eligible, throttled_ms=withheld, deadline_ms=STEP*1000)
        processed = eligible if withheld < STEP*1000 and "opaque" not in active else 0
        run("workers", "blocked" if not eligible else "success" if processed else "failed",
            eligible, processed, ["transform"] if not eligible else [])

        # Pool occupancy and server acceptance are separate gates.
        capacity = 16
        leased = capacity if "pool" in active else rand(2, 9)
        free = 0 if "connect" in active else rand(24, 40)
        wait = 2000 if leased >= capacity else rand(2, 9)
        acquired = bool(free and wait < 1500)
        attempted = processed if acquired else 0
        rejected = attempted // 3 if "partial" in active else 0
        committed = attempted - rejected
        measure("warehouse", pool_size=capacity, leased=leased, sessions_free=free, wait_ms=wait,
                deadline_ms=1500, connect_errors=int(bool(processed and not free and leased < capacity)),
                requested=processed, committed=committed, rejected=rejected)
        run("warehouse", "blocked" if not processed else "failed" if not acquired else "success",
            processed, committed, ["workers"] if not processed else [], expected_rows_out=processed)
        if rejected:
            health["warehouse"] = "failed"
        # Queued work drains in spare capacity. The watermark tracks new successful lots.
        if committed:
            self.backlog = max(0, self.backlog-2*lot)
            self.watermark = now
        elif eligible:
            self.backlog = min(self.backlog+eligible, lot*90)
        run("analytics", "success" if committed else "blocked", lot, committed,
            ["warehouse"] if committed < lot else [], expected_rows_out=lot)
        if rejected:
            health["analytics"] = "waiting"
        if "stale" not in active:
            self.seen = self.watermark
        health["monitor"] = "healthy" if self.seen == self.watermark else "stale"
        direct = [row(now, "analytics", batch=batch, last_write_utc=stamp(self.watermark),
                      expected=lot, delivered=committed)]
        lag = int((now-self.seen).total_seconds())
        # Count a partial delivery separately from a delayed (unpublished) lot.
        loss = 100*(lot-committed)/lot if committed else None
        network_ms = rand(340, 470) if "slow" in active else rand(10, 32)
        duration = network_ms + remote_ms
        failures = calls if "tracking" in active else 0
        status = 503 if failures else 200
        run("tracking_api", "failed" if failures else "success", calls, calls-failures, http_status=status)
        measure("tracking_api", requests=calls, errors=failures, status=status,
                network_ms=network_ms, service_ms=remote_ms, response_ms=duration,
                cpu_pct=99 if self.tick % 11 == 1 else rand(12, 40))
        if duration >= 200 and not failures:
            health["tracking_api"] = "slow"
        direct.append(row(now, "tracking_api", batch=batch, requests=calls, errors=failures,
                          duration_ms=duration))
        signals = [("analytics", "delivery_delay_seconds", lag), ("analytics", "loss_percent", loss),
                   ("tracking_api", "error_percent", 100*failures/calls),
                   ("tracking_api", "latency_ms", duration)]
        stats = dict(requests=calls, response_ms=duration, status=api, cpu=cpu, free=free,
                     pool=round(100*leased/capacity), network_ms=transit, auth_errors=calls if auth>=400 else 0,
                     incoming=lot, outgoing=committed, lag=lag, queue=self.backlog, errors=failures)
        self.history.append(dict(at=at, metrics=direct, runs=runs, resources=resources, health=health, stats=stats))
        return at, signals

    def capture(self, alert):
        """A public snapshot, with no controls, scenario name, evaluation labels or seed."""
        frames = list(self.history)[-8:]
        sources = {name: [item for frame in frames for item in frame[name]]
                   for name in ("runs", "metrics", "resources")}
        sources.update(lineage=self.edges, changes=[*self.policies, *self.deployments],
                       contracts=[self.requirement, *self.versions])
        return {key: dict(as_of=alert["at"], source=key, records=list(rows)) for key, rows in sources.items()}
