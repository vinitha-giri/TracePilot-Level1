"""Projection of local investigation results into bounded review inputs and safe citations."""

from datetime import datetime, timezone

from level2.intelligence import fixtures
from level2.intelligence.evidence import digest, freeze, opaque

EXAMPLES = {
    "joint": "Joint contributors",
    "single": "Configuration regression",
    "unsafe": "Unsafe full recovery",
    "pool": "Database pool exhaustion",
    "changing": "Changing root causes",
    "unknown": "Unknown incident",
    "false": "False alarm",
    "sql": "SQL projection mismatch",
}


def subset(row, fields):
    return {k: row[k] for k in fields.split() if k in row}


def usage(record):
    return subset(
        record,
        "mode requested_model model_calls provider_attempts failed_attempts fallback "
        "prompt_tokens completion_tokens total_tokens estimated_usd tool_calls duration_ms",
    )


def generic(report):
    # Never retain descriptions, arbitrary alert text, origins, raw logs or user instructions.
    root = report.get("root_cause") or {}
    alert = subset(report["alert"], "target at")
    alert["target"] = opaque(alert.get("target"))
    for name in ("observed", "threshold"):
        if type(report["alert"].get(name)) in (int, float):
            alert[name] = report["alert"][name]
    if report["alert"].get("comparator") in ("<", ">", "<=", ">=", "=="):
        alert["comparator"] = report["alert"]["comparator"]
    fields = (
        "id source component timestamp tags interpretation indicates_healthy untrusted_instruction_detected"
    )
    evidence = [subset(e, fields) for e in report["evidence"]]
    for e in evidence:
        e["component"] = opaque(e.get("component"))
    return dict(
        incident_id=opaque(report.get("incident_id")),
        alert=alert,
        status=report["status"],
        root_cause=dict(
            component=opaque(root.get("component", "unknown")), evidence_ids=root.get("evidence_ids", [])
        ),
        classification=subset(report["classification"], "severity"),
        evidence=evidence,
    )


def source(title, origin, report, accounting=None, **options):
    if "classification" in report:
        report = generic(report)
    elif "assessment" in report:
        report = dict(
            assessment=subset(report["assessment"], "scenario"),
            observations=report["observations"],
            as_of=report["as_of"],
        )
    else:
        report = subset(report, "alert evidence")
    return freeze(
        dict(
            title=title,
            origin=origin,
            report=report,
            investigation_usage=usage(accounting or {}),
            options=options,
        )
    )


def shipment(title, origin, bundle):
    return source(title, origin, bundle["report"], bundle["usage"], observations=bundle["observations"])


def example(name, recorded=None):
    """The supplements are lab inputs only. No live source or upload is enriched."""
    options = {}
    if name in ("joint", "single", "unsafe"):
        factory = {"joint": fixtures.joint, "single": fixtures.single, "unsafe": fixtures.invalid}[name]
        report, options["policies"] = factory()
    elif name == "pool":
        report, options["workload"] = fixtures.workload()
    elif name == "sql":
        report, options["observations"] = fixtures.sql()
    else:
        report = fixtures.sample({"changing": 2, "false": 4, "unknown": 5}[name])
    if recorded:
        if recorded["report"] != report:
            raise ValueError("Recorded report changed")
        options["observations"] = recorded["observations"]
    return source(EXAMPLES[name], "Synthetic lab", report, recorded["usage"] if recorded else None, **options)


def gallery_sources(bundles):
    by_key, keys = {}, []
    for i, item in enumerate(bundles):
        if item["report"] == fixtures.sample(1):
            keys.append("example/joint")
            by_key[keys[-1]] = example("joint", item)
        else:
            keys.append("gallery/" + str(i))
            by_key[keys[-1]] = shipment(item["title"], "Recorded lab", item)
    return by_key, keys


def citations(inputs):
    """Index real source records. The planner's retained set will filter this index."""
    report, options = inputs["report"], inputs["options"]
    catalog = {}
    fields = (
        "rows_in rows_out outcome observed threshold metric comparator last_write_utc "
        "downstream allowed field dimensions http_status capacity in_use timeouts "
        "active waiting limit used blocked status requested leased pool_size committed "
        "deadline_ms wait_ms sessions_free connect_errors rejected"
    )

    def add(ref, source_name, row, details, kind="Observed"):
        if ref in catalog:
            raise ValueError("Duplicate evidence reference")
        at = row.get("at") or row.get("timestamp")
        if not at and isinstance(row.get("time"), (float, int)):
            at = datetime.fromtimestamp(row["time"], timezone.utc).isoformat()
        catalog[ref] = dict(
            source=source_name,
            kind=kind,
            at=at,
            component=opaque(row.get("component", row.get("target", row.get("name", "unknown")))),
            facts=details,
        )

    observations = options.get("observations")
    if "classification" in report:
        for row in report["evidence"]:
            add(
                opaque(row["id"]),
                opaque(row["source"]),
                row,
                subset(row, "tags interpretation indicates_healthy untrusted_instruction_detected"),
            )
        if observations:
            proof = observations["projection"]
            add(
                proof["id"],
                "projection",
                proof,
                subset(proof, "error current delivered previous"),
                "Synthetic",
            )
    elif "assessment" in report:
        for row in report["observations"]:
            if not row.get("withdrawn") and not row.get("excluded"):
                add(opaque(row["id"]), opaque(row["source"]), row, subset(row, "value baseline unit"))
    else:
        add("alert", "alert", report["alert"], subset(report["alert"], fields))
        if observations is None:
            entries = ((e["source"], e["record"]) for e in report["evidence"] if e["source"] != "alert")
        else:
            entries = ((name, r) for name, rows in observations.items() for r in rows)
        for name, row in entries:
            add(row["id"], name, row, subset(row, fields))
    for policy in options.get("policies", []):
        facts = subset(policy, "run_id field permitted aliases")
        facts["identities"] = sum(len(rows) for rows in policy["keys"].values())
        add(policy["id"], "policy", policy, facts, "Synthetic")
    if options.get("workload"):
        trace = options["workload"]
        add(trace["id"], "workload", trace, subset(trace, "counter_id max_pool timeouts"), "Synthetic")
    return catalog


def withdrawal_refs(inputs, source_name):
    if not source_name:
        return []
    if source_name == "Unrelated changes":
        # This gallery control removes only the records outside the diagnosed causal chain.
        observations = inputs["options"]["observations"]
        cited = {r["record"]["id"] for r in inputs["report"]["evidence"]}
        return [r["id"] for r in observations["changes"] if r["id"] not in cited]
    if source_name not in inputs["options"].get("observations", {}):
        raise ValueError("Unknown source")
    return [source_name]


def generic_source(result):
    inputs = source("Generic investigation", "Generic JSON", result)
    return "generic/" + digest(inputs)[:20], inputs
