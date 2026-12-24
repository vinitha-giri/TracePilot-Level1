"""Continuous synthetic telemetry lab and explainable multi-signal anomaly detection.

The simulator is intentionally local and deterministic per process. It never opens
network connections to monitored systems. It is a competition demonstration adapter,
not a production telemetry connector.
"""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from profile_fixtures import FAULT_VALUES, stream_confirmers
import time

@dataclass(frozen=True)
class MetricDefinition:
    name: str
    unit: str
    baseline: float
    threshold: float
    direction: str
    description: str

SCHEMAS: dict[str, tuple[MetricDefinition, ...]] = {
    "payment": (
        MetricDefinition("api_latency_p95", "ms", 320, 1000, "above", "Payment API p95 latency"),
        MetricDefinition("pool_utilization", "%", 42, 85, "above", "Database connection pool utilization"),
        MetricDefinition("http_5xx_rate", "%", .2, 1.0, "above", "Payment API server error rate"),
        MetricDefinition("db_query_p95", "ms", 38, 250, "above", "Database query p95 latency"),
    ),
    "freshness": (
        MetricDefinition("freshness_lag", "min", 3, 10, "above", "Inventory source freshness lag"),
        MetricDefinition("producer_heartbeat_age", "sec", 30, 90, "above", "Age of last CDC producer heartbeat"),
        MetricDefinition("ingest_rate", "rows/min", 2400, 100, "below", "Rows entering the inventory stream"),
        MetricDefinition("consumer_cpu", "%", 11, 85, "above", "Stream consumer CPU utilization"),
    ),
    "deploy": (
        MetricDefinition("http_5xx_rate", "%", .18, 1.0, "above", "Checkout API server error rate"),
        MetricDefinition("tax_dependency_errors", "errors/min", 2, 100, "above", "Tax dependency connection failures"),
        MetricDefinition("orders_db_p95", "ms", 30, 250, "above", "Orders database p95 latency"),
        MetricDefinition("payment_dependency_p95", "ms", 105, 500, "above", "Payment dependency p95 latency"),
    ),
}

class SyntheticTelemetryStream:
    def __init__(self, history_size: int = 120):
        self._lock = Lock()
        self._seq: dict[str, int] = {k: 0 for k in SCHEMAS}
        self._history: dict[str, deque] = {k: deque(maxlen=history_size) for k in SCHEMAS}

    def next(self, scenario: str) -> dict[str, Any]:
        if scenario not in SCHEMAS:
            raise ValueError("Unknown telemetry scenario")
        with self._lock:
            self._seq[scenario] += 1
            seq = self._seq[scenario]
            # First 4 observations are baseline; later observations contain an incident.
            incident_phase = seq > 4
            values = {}
            metrics = []
            for definition in SCHEMAS[scenario]:
                base = definition.baseline
                # Small repeatable baseline variation, avoiding random test flakiness.
                normal = base * (1 + (((seq * 7) % 9) - 4) * .006)
                value = FAULT_VALUES[scenario][definition.name] if incident_phase else normal
                values[definition.name] = round(value, 3)
                breached = value > definition.threshold if definition.direction == "above" else value < definition.threshold
                metrics.append({"name": definition.name, "description": definition.description,
                    "value": round(value, 3), "unit": definition.unit,
                    "baseline": definition.baseline, "threshold": definition.threshold,
                    "direction": definition.direction, "anomalous": bool(breached)})
            point = {"sequence": seq, "timestamp": datetime.now(timezone.utc).isoformat(),
                     "scenario": scenario, "values": values}
            self._history[scenario].append(point)
            return {"confirmers": stream_confirmers(scenario, incident_phase, time.time()),
                    "point": point, "metrics": metrics, "history": list(self._history[scenario]),
                    "source": "TracePilot synthetic streaming telemetry", "mode": "SYNTHETIC_READ_ONLY"}

class MultiSignalAnomalyDetector:
    """Transparent threshold + persistence detector; no opaque score or scenario labels."""
    def detect(self, stream_payload: dict[str, Any]) -> dict[str, Any]:
        anomalies=[]
        for m in stream_payload.get("metrics", []):
            value=float(m["value"]); threshold=float(m["threshold"])
            breached=value>threshold if m["direction"]=="above" else value<threshold
            if breached:
                distance=(value-threshold)/max(abs(threshold),1e-9) if m["direction"]=="above" else (threshold-value)/max(abs(threshold),1e-9)
                anomalies.append({"signal":m["name"],"value":value,"unit":m["unit"],
                    "threshold":threshold,"direction":m["direction"],
                    "severity":"critical" if distance>=2 else "warning",
                    "deviation_ratio":round(distance,3),"reason":f"Observed value {value:g} {m['unit']} breached {m['direction']} threshold {threshold:g} {m['unit']}."})
        # Missing-sample guard: report gaps when sequence numbers are not contiguous.
        history=stream_payload.get("history", [])
        gap=False
        if len(history)>=2:
            gap=history[-1]["sequence"] != history[-2]["sequence"]+1
        return {"detected":bool(anomalies or gap),"count":len(anomalies),"anomalies":anomalies,
                "data_gap":gap,"detector":"multi-signal threshold + stream-integrity checks",
                "read_only":True,"confidence":"not applicable; detector reports rule matches, not root-cause probability"}

STREAM = SyntheticTelemetryStream()
DETECTOR = MultiSignalAnomalyDetector()

def next_observation(scenario: str) -> dict[str, Any]:
    payload=STREAM.next(scenario)
    payload["detection"]=DETECTOR.detect(payload)
    return payload


def evidence_for(scenario: str, payload: dict[str, Any]):
    """Attach stream provenance only. The verifier derives support from actual values."""
    from agentic import Evidence
    return [Evidence(
        id=f"LIVE-{payload['point']['sequence']:04d}-{m['name']}",
        kind="stream_metric", signal=m["name"], source="synthetic-stream",
        observed_at=payload["point"]["timestamp"],
        observation=f"{m['name']} observed {m['value']} {m['unit']}.",
        interpretation="See the measured value and threshold in the assessment.")
        for m in payload["metrics"]]
