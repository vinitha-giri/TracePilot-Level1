"""Read-only Level 2 recommendation planning."""
from .planner import analyze, plan
from .ranking import revision

__all__ = ["plan", "analyze", "handoff_key"]


def handoff_key(out):
    """Check cross-references on a trusted, schema-validated output. No review state is stored."""
    if out["executed"] is not False or out["schema_version"] != "1.0" or revision(out) != out["revision"]:
        raise ValueError("Invalid advisory revision")
    ids = {c["id"] for c in out["candidates"]}
    if len(ids) != len(out["candidates"]):
        raise ValueError("Ambiguous proposal")
    refs = set(out["evidence_refs"])
    for item in out["candidates"] + out["verified_causes"] + out["contributors"] + out["relationships"]:
        if not set(item["evidence_refs"] + item.get("risk_refs", [])) <= refs:
            raise ValueError("Unresolved evidence reference")
    if out["selected_id"] is None:
        return None
    winners = [c for c in out["candidates"] if c["rank"] == 1]
    if (len(winners) != 1 or winners[0]["id"] != out["selected_id"] or winners[0]["disposition"] != "eligible"
            or any(u.startswith("Development ablation") for u in out["uncertainty"])):
        raise ValueError("No unique eligible selection")
    return tuple(out[k] for k in ("incident_id", "investigation_id", "recommendation_id",
                                  "snapshot_id", "revision", "selected_id"))
