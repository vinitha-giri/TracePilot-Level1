"""Local shipment telemetry lab for development. Run as an isolated producer process.

The simulator owns its in-memory database. The HTTP interface only exposes
read-only telemetry. A run's evidence is frozen as of the first alert.
Python 3.10+ standard library. See README.md for usage.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from collections import Counter
import random
import sqlite3
import time

CASES = ("silent", "drift", "schema", "throttle", "monitor", "missing", "denied", "joint", "retry")
VARIANTS = (*CASES, "changing")
SOURCES = ("lineage", "metrics", "runs", "contracts", "changes")
TICK_SECONDS = 5


def stamp(dt):
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_time(raw):
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Include a UTC offset or Z, e.g. 2026-12-17T12:00:00Z")
    return dt.astimezone(timezone.utc).replace(second=0, microsecond=0)


def row(t, component, **details):
    """Content-based evidence IDs carry no answer label."""
    data = dict(at=stamp(t), component=component, **details)
    key = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {"id": "E-" + key[:12], **data}


class Lab:
    def __init__(self, case, end=None, seed=None, *, vary=False):
        choices = VARIANTS if vary else CASES
        if case not in choices + ("blind",):
            raise ValueError("Unknown simulation")
        rng = random.Random(seed)
        self.case = rng.choice(choices) if case == "blind" else case
        # Missing telemetry deliberately obscures two distinct possible faults.
        self.fault = rng.choice(("schema", "throttle")) if self.case == "missing" else self.case
        self.end = end or datetime.now(timezone.utc).replace(second=0, microsecond=0)
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE scans (shipment_id TEXT, processed_at TEXT)")
        self.db.execute("CREATE INDEX ix_processed ON scans(processed_at)")
        self.db.execute("CREATE VIEW shipment_view AS SELECT max(processed_at) AS watermark FROM scans")
        self.step = -18
        self.cache = None
        self.history = []
        self.initial_codes = ("IN", "SG")
        self.new_codes = ("IND", "SGP")
        self.mix = (85, 35)
        self.denial = 403
        self.restore = -8
        if vary:
            self.mix = (rng.randint(30, 180), rng.randint(10, 110))
            self.denial = rng.choice((401, 403))
            self.restore = rng.randint(-12, -3)
            self.initial_codes, self.new_codes = rng.choice([
                (("IN","SG"), ("IND","SGP")), (("MY","AU"), ("MYS","AUS")),
                (("US","CA"), ("USA","CAN"))])
            if end is None:
                self.end -= timedelta(minutes=rng.randrange(1440))
        self.pending_retry = None
        while self.step < 0:
            self.advance()
        self.snapshot = self.freeze()
        if vary:
            # Vary identifiers only at the simulator boundary, including retry links.
            suffix = f"_{rng.randrange(65536):04x}"
            names = {
                "scan_api": rng.choice(("scan_api", "hub_api", "track_api")) + suffix,
                "normalize": rng.choice(("normalize", "transform", "sort")) + suffix,
                "shipment_view": rng.choice(("parcels", "shipments", "cargo", "freight")) + suffix,
                "freshness_monitor": "watch" + suffix,
                "invoice_export": "billing" + suffix,
            }
            self.snapshot["alert"]["target"] = names["shipment_view"]
            ids = {}
            for source in SOURCES:
                for record in self.snapshot[source]["records"]:
                    for k in ("component", "downstream"):
                        if k in record:
                            record[k] = names[record[k]]
                    if "retry_of" in record:
                        record["retry_of"] = ids[record["retry_of"]]
                    old = record.pop("id")
                    ids[old] = record["id"] = "E-" + hashlib.sha256(
                        json.dumps(record, sort_keys=True).encode()).hexdigest()[:12]

    def when(self, n):
        return self.end + timedelta(minutes=n)

    def upstream(self):
        """Model an HTTP API locally, without making network calls."""
        changed = self.step > -15
        if changed and self.fault == "throttle":
            return 429, {}
        if changed and self.fault == "denied":
            return self.denial, {}
        key = "tracking_id" if changed and self.fault == "schema" else "shipment_id"
        return 200, {key: "S" + str(1000 + self.step)}

    def watermark(self):
        return self.db.execute("SELECT watermark FROM shipment_view").fetchone()[0]

    def advance(self):
        self.step += 1
        t = self.when(self.step)
        status, payload = self.upstream()
        retry = self.pending_retry
        self.pending_retry = None
        if retry:
            # Reprocess exactly the failed payload with the recovered writer.
            payload = retry["payload"]
        result = "success"
        problem = None
        # Use an actual batch. The stream contains region codes, not personal data.
        values = self.new_codes if self.fault == "drift" and self.step > -15 else self.initial_codes
        if self.fault == "joint" and self.step > -15:
            values = (self.initial_codes[0], self.new_codes[1])
        if self.fault == "changing" and self.step >= self.restore:
            values = self.new_codes
        codes = [values[0]] * self.mix[0] + [values[1]] * self.mix[1]
        batch = [dict(payload, region=code) for code in codes] if payload else []
        accepted = list(self.initial_codes)
        if (self.fault == "silent" and self.step > -15 or
                self.fault == "changing" and -15 < self.step < self.restore):
            accepted = list(self.new_codes)
        if self.fault == "joint" and self.step > -15:
            accepted = [self.initial_codes[1], self.new_codes[0]]
        eligible = [r for r in batch if r["region"] in accepted]
        if status != 200:
            result, problem = "blocked", "Source request returned HTTP " + str(status)
        else:
            try:
                # This mapping really runs. A renamed field breaks the insert.
                with self.db:
                    if self.fault == "retry" and self.step == -14:
                        raise sqlite3.OperationalError("Temporary writer outage")
                    self.db.executemany("INSERT INTO scans VALUES (?, ?)",
                                        [(r["shipment_id"] + "-" + str(i), stamp(t))
                                         for i, r in enumerate(eligible)])
            except sqlite3.OperationalError:
                if self.fault != "retry" or self.step != -14:
                    raise
                result, problem = "failed", "Temporary writer outage"
            except KeyError as exc:
                result, problem = "failed", "Missing required field " + str(exc)
        self.latest_write = self.watermark()
        if self.step <= -15 or self.fault not in ("monitor", "retry") or (self.step + 15) % 30 == 0:
            self.cache = self.latest_write
        if self.step <= 0:
            self.history.extend([
                row(t, "scan_api", http_status=status, received_fields=sorted(batch[0]) if batch else []),
                row(t, "normalize", outcome=result, error=problem,
                    **({"retry_of": retry["id"]} if retry else {}),
                    applied_filter=hashlib.sha256(json.dumps(accepted).encode()).hexdigest()[:12],
                    rows_in=len(batch), rows_out=len(eligible) if result == "success" else 0,
                    dimensions={"region": dict(Counter(r["region"] for r in batch))} if batch else {}),
            ])

            if self.fault == "retry" and result == "failed":
                self.pending_retry = dict(id=self.history[-1]["id"], payload=payload)

    def freeze(self):
        lag = int((self.end - parse_time(self.cache)).total_seconds() // 60)
        if lag < 15:
            raise RuntimeError("No lag alert")
        alert = dict(at=stamp(self.end), target="shipment_view", metric="reported_lag_minutes",
                     observed=lag, threshold=15, comparator=">=")
        result = {"alert": alert}
        old = self.when(-15)
        first = self.when(-14)
        line = [row(old, a, downstream=b) for a, b in
                [("scan_api", "normalize"), ("normalize", "shipment_view"),
                 ("shipment_view", "freshness_monitor")]]
        metrics = [
            row(self.end, "shipment_view", measured_by="direct SQL",
                last_write_utc=self.watermark(), expected_period_minutes=1),
            row(self.end, "freshness_monitor", measured_by="monitor cache",
                latest_observed_write_utc=self.cache),
        ]
        # An unrelated recent change is deliberate. Check graph membership.
        changes = [row(self.when(-3), "invoice_export", change="CSV delimiter changed")]
        contracts = [row(old, "scan_api", fields=["shipment_id", "region"]),
                     row(old, "normalize", required=["shipment_id"])]
        if self.fault == "drift":
            changes.append(row(old - timedelta(minutes=3), "normalize", field="region",
                               allowed=list(self.initial_codes)))
        if self.fault in ("silent", "joint", "changing"):
            changes.extend([
                row(old - timedelta(minutes=3), "normalize", field="region", allowed=list(self.initial_codes)),
                row(first - timedelta(seconds=15), "normalize", field="region",
                    allowed=list(self.new_codes) if self.fault != "joint" else
                    [self.initial_codes[1], self.new_codes[0]]),
            ])
        if self.fault == "changing":
            changes.append(row(self.when(self.restore) - timedelta(seconds=15), "normalize",
                               field="region", allowed=list(self.initial_codes)))
        if self.fault == "schema":
            changes.append(row(first - timedelta(seconds=15), "scan_api",
                               change="Producer contract published", revision=2))
            contracts.append(row(first - timedelta(seconds=15), "scan_api", fields=["tracking_id", "region"]))
        if self.fault in ("monitor", "retry"):
            changes.append(row(first - timedelta(seconds=15), "freshness_monitor",
                               change="Refresh interval updated", previous_minutes=1, current_minutes=30))
        for name, rows in zip(SOURCES, [line, metrics, self.history, contracts, changes]):
            incomplete = self.case == "missing" and name in {"runs", "contracts", "changes"}
            ordered = sorted(rows, key=lambda rec: rec["at"])
            if incomplete:
                ordered = [rec for rec in ordered if rec["at"] <= stamp(old)]
            result[name] = dict(
                as_of=stamp(self.end), source=name, records=ordered,
                unavailable_after=stamp(old) if incomplete else None,
            )
        return result

    def live(self):
        return dict(clock_utc=stamp(self.when(self.step)), latest_write_utc=self.latest_write,
                    simulated_seconds_per_tick=60, real_seconds_per_tick=TICK_SECONDS)

    def close(self):
        self.db.close()


class Telemetry(BaseHTTPRequestHandler):
    """No file serving, user-supplied queries, write routes or external requests."""
    def log_message(self, *args):
        pass

    def send_json(self, status, body):
        wire = (json.dumps(body, indent=2) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(wire)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(wire)

    def do_GET(self):
        lab = self.server.lab
        if self.path == "/":
            return self.send_json(200, dict(input="/alert", evidence=["/"+n for n in SOURCES],
                observer_only="/live", clock="Five real seconds per simulated minute"))
        if self.path == "/live":
            return self.send_json(200, lab.live())
        name = self.path[1:]
        if name in lab.snapshot:
            return self.send_json(200, lab.snapshot[name])
        return self.send_json(404, {"error": "Unknown path"})

    def no_write(self):
        self.send_json(405, {"error": "Read-only telemetry"})

    do_POST = do_PUT = do_DELETE = do_PATCH = no_write


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=(*VARIANTS, "blind"), default="silent")
    p.add_argument("--seed", type=int, help="Random selection only. Use --at to fix timestamps.")
    p.add_argument("--at", type=parse_time, help="Alert time, e.g. 2026-12-17T12:00:00Z")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--vary", action="store_true", help="Vary synthetic names, times, batches and fault settings")
    args = p.parse_args()
    if args.case == "changing" and not args.vary:
        p.error("changing requires --vary")
    lab = Lab(args.case, args.at, args.seed, vary=args.vary)
    try:
        with HTTPServer(("127.0.0.1", args.port), Telemetry) as server:
            server.lab = lab
            server.timeout = 0.25
            url = "http://127.0.0.1:" + str(server.server_port)
            print("Local synthetic shipment pipeline running at", url, flush=True)
            print("Open", url + "/alert", "or run python -B -m tracepilot.probe --port", server.server_port, "in a second terminal.")
            print("Evidence is fixed at alert time. /live shows the advancing lab clock.")
            print("Ctrl+C stops the lab and reveals the exercise.", flush=True)
            next_tick = time.monotonic() + TICK_SECONDS
            while True:
                server.handle_request()
                if time.monotonic() >= next_tick:
                    lab.advance()
                    next_tick += TICK_SECONDS
    except KeyboardInterrupt:
        print("\nExercise:", lab.case)
    finally:
        lab.close()


if __name__ == "__main__":
    main()
