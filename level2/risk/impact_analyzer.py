"""Conservative dependency impact analysis over contract relationships."""
from __future__ import annotations
from collections import deque


def analyze_impact(handoff: dict, candidate: dict | None = None, *, evidence_catalog: dict | None = None, max_depth: int = 8) -> dict:
    """Trace downstream nodes using only explicit source->target relationships.

    The analyzer does not infer missing edges. If the candidate target cannot
    be matched exactly to a graph node, it reports impact as unknown.
    """
    edges = handoff.get("relationships", [])
    nodes = set(handoff.get("affected_components", []))
    adjacency: dict[str, list[tuple[str, dict]]] = {}
    evidence_catalog = evidence_catalog or {}
    unresolved_edges = []
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        if not source or not target:
            continue
        edge_refs = list(edge.get("evidence_refs", []))
        missing_refs = sorted(set(edge_refs) - set(evidence_catalog))
        if missing_refs:
            unresolved_edges.append({"source": source, "target": target, "missing_evidence_refs": missing_refs})
            continue
        nodes.update((source, target))
        adjacency.setdefault(source, []).append((target, edge))
    target = (candidate or {}).get("target")
    roots = [n for n in nodes if target and (n == target)]
    if not roots and not candidate:
        roots = list(handoff.get("affected_components", []))
    if not roots:
        return {"candidate_id": (candidate or {}).get("id"), "status": "UNKNOWN",
                "root_target": target, "downstream_components": [], "edges_used": [],
                "unresolved": (["Candidate target did not exactly match a node in the supplied, evidence-resolved dependency relationships."]
                               + (["Some dependency edges have unresolved evidence references."] if unresolved_edges else [])),
                "unresolved_edges": unresolved_edges, "evidence_refs": [], "read_only": True}
    seen = set(roots)
    queue = deque((r, 0) for r in roots)
    downstream, used, evidence = [], [], set()
    while queue:
        node, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for nxt, edge in adjacency.get(node, []):
            used.append({"source": node, "target": nxt, "relation": edge.get("relation"),
                         "evidence_refs": list(edge.get("evidence_refs", []))})
            evidence.update(edge.get("evidence_refs", []))
            if nxt not in seen:
                seen.add(nxt)
                downstream.append({"component": nxt, "depth": depth + 1,
                                   "relation": edge.get("relation"),
                                   "evidence_refs": list(edge.get("evidence_refs", []))})
                queue.append((nxt, depth + 1))
    return {"candidate_id": (candidate or {}).get("id"), "status": "PARTIAL" if downstream else "NO_DOWNSTREAM_EDGE_OBSERVED",
            "root_target": target or roots[0], "downstream_components": downstream,
            "edges_used": used, "unresolved": (["No downstream edge was observed; this does not prove absence of impact."] if not downstream else [])
            + (["Some dependency edges have unresolved evidence references and were excluded."] if unresolved_edges else []),
            "unresolved_edges": unresolved_edges, "evidence_refs": sorted(evidence), "read_only": True}


def analyze_all(handoff: dict, *, evidence_catalog: dict | None = None) -> dict:
    return {"incident_id": handoff["incident_id"], "snapshot_id": handoff["snapshot_id"],
            "revision": handoff["revision"],
            "candidate_impacts": [analyze_impact(handoff, c, evidence_catalog=evidence_catalog) for c in handoff.get("candidates", [])],
            "read_only": True, "writes_performed": False}
