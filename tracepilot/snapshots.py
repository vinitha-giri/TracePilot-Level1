"""Strict boundary for one local, normalized public observation. No URLs or file access."""
import json
import re

from evaluation.benchmark import public
from tracepilot.engine import clean_alert, clean_record, utc
from tracepilot.providers import strict_json

MAX_UPLOAD = 256 * 1024
FIELDS = {
    "metrics": {"last_write_utc", "latest_observed_write_utc"},
    "lineage": {"downstream", "valid_until"},
    "runs": {"outcome", "rows_in", "rows_out", "expected_rows_out", "retry_of",
             "dimensions", "applied_filter", "http_status", "received_fields"},
    "contracts": {"fields", "required"},
    "changes": {"field", "allowed"},
}
COMMON = {"id", "component", "at"}


def require(condition):
    if not condition:
        raise ValueError("Unsupported observation")


def validate_row(source, row, end, ids):
    require(isinstance(row, dict) and COMMON <= row.keys() <= COMMON | FIELDS[source])
    require(utc(row["at"]) <= end and row["id"] not in ids)
    require(clean_record(row) == row)
    ids.add(row["id"])
    keys = row.keys() - COMMON
    if source == "metrics":
        require(len(keys) == 1 and utc(row[next(iter(keys))]) <= utc(row["at"]))
    elif source == "lineage":
        require("downstream" in keys and row["component"] != row["downstream"])
    elif source == "runs":
        require("outcome" in keys or "http_status" in keys)
        if "outcome" in keys:
            require({"rows_in", "rows_out"} <= keys)
        else:
            require(keys <= {"http_status", "received_fields"})
        if "dimensions" in keys:
            require(len(row["dimensions"]) <= 16)
        require(row.get("retry_of") != row["id"])
    elif source == "contracts":
        require(len(keys) == 1)
    elif source == "changes":
        require(keys == FIELDS[source])
    for key in ("allowed", "received_fields", "fields", "required"):
        if key in row:
            require(len(set(row[key])) == len(row[key]) <= 128)


def parse_snapshot(text):
    """Validate every source, including sources the investigator may never read."""
    require(isinstance(text, str) and len(text.encode("utf8")) <= MAX_UPLOAD)
    case = strict_json(text.removeprefix("\ufeff"))
    require(isinstance(case, dict) and isinstance(case.get("id"), str))
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case["id"]))
    data = public(case)
    end = utc(clean_alert(data["alert"])["at"])
    ids = set()
    for source, envelope in data.items():
        if source == "alert":
            continue
        require(isinstance(envelope["records"], list) and utc(envelope["as_of"]) == end)
        gap = envelope.get("unavailable_after")
        if gap is not None:
            require(utc(gap) <= end)
        for row in envelope["records"]:
            validate_row(source, row, end, ids)
    require(len(ids) <= 256)
    return data  # No case identifier or evaluation labels.


def samples():
    """Public example inputs only. No expected answers, service metadata or credentials."""
    from evaluation.robustness import Snapshot, filtered
    reduced = Snapshot()
    reduced.run("earlier", -60, 100, 80)
    reduced.run("good", 0, 50, 40)
    reduced.run("drop", 60, 50, 12)
    unknown = Snapshot()
    unknown.failure("fault", 90)
    results = {}
    for number, (name, sample) in enumerate([
        ("filter", filtered()), ("throughput", reduced), ("unknown", unknown)
    ], 1):
        text = json.dumps(dict(id=f"Example{number}", snapshot=sample.data), indent=2)
        parse_snapshot(text)
        results[f"/samples/{name}.json"] = text.encode()
    return results
