"""Transparent comparative ordering and one-way independent constraints."""
from .evidence import digest, opaque


def revision(out):
    return digest({k: v for k, v in out.items() if k not in ("revision", "usage")})


def restrictions(out, feedback):
    if not isinstance(feedback, dict):
        raise ValueError("Expected independent assessment object")
    if (set(feedback) != {"base_revision", "snapshot_id", "decisions"}
            or feedback["snapshot_id"] != out["snapshot_id"] or feedback["base_revision"] != out["revision"]
            or not isinstance(feedback["decisions"], list) or not feedback["decisions"]):
        raise ValueError("Invalid or stale risk assessment")
    effects = {}
    known = {c["id"] for c in out["candidates"]}
    for entry in feedback["decisions"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("candidate_id"), str):
            raise ValueError("Invalid candidate reference")
        key = entry["candidate_id"]
        if (set(entry) != {"candidate_id", "effect", "assessment_ref"} or key not in known or key in effects
                or entry["effect"] not in ("downgrade", "disqualify")
                or opaque(entry["assessment_ref"]) != entry["assessment_ref"]):
            raise ValueError("Invalid risk reference or effect")
        effects[key] = entry["effect"]
    return effects


def order(c, effects, queue):
    projected = queue.get(c["id"], {}).get("intervention", {})
    v = c["validation"]
    return (effects.get(c["id"]) == "downgrade", v["integrity"] != "pass",
            v["method"] != "simulated", projected.get("timeouts", 0), projected.get("capacity", 0),
            len(c["needed"]), len(c["assumptions"]),
            v["residual_rows"] if v["residual_rows"] is not None else float("inf"),
            c["scope"], c["reversible"] is not True)


def rank(out, effects, queue):
    out.update(selected_id=None, recommendation_confidence="none")
    eligible = []
    for c in out["candidates"]:
        c["rank"] = None
        if c["disposition"] != "eligible":
            continue
        effect = effects.get(c["id"])
        if effect == "disqualify" or out["contradictions"]:
            c.update(disposition="rejected", confidence="none",
                     rationale="Disqualified by independent assessment." if effect == "disqualify"
                     else "Unresolved counterevidence prevents selection.")
            continue
        if effect == "downgrade":
            c["confidence"] = "low"
        eligible.append(c)
    if not eligible:
        out["abstention"] = out["abstention"] or "No supported eligible intervention. Investigate further."
        return
    if len({c["target"] for c in eligible}) > 1 or (
            len(eligible) > 1 and len({c["justification"] for c in eligible}) > 1):
        out["abstention"] = "Independent interventions lack a common outcome measure. Review separately."
        for c in eligible:
            c["rationale"] = out["abstention"]
        return
    eligible.sort(key=lambda c: order(c, effects, queue))
    winner = eligible[0]
    best = order(winner, effects, queue)
    tied = len(eligible) > 1 and best == order(eligible[1], effects, queue)
    reasons = ["independent downgrade", "weaker integrity coverage", "less simulation coverage", "more checkout timeouts",
               "more leases for the same timeout count",
               "more missing evidence", "more assumptions", "larger residual shortfall",
               "broader change", "less reversibility evidence"]
    scores = []
    for c in eligible:
        score = order(c, effects, queue)
        if score not in scores:
            scores.append(score)
        c["rank"] = len(scores)
        if score != best:
            why = next(label for label, x, y in zip(reasons, best, score) if x != y)
            c["rationale"] = f"Compared with {winner['strategy']}, {why}."
        elif tied:
            c.update(rank=None, rationale="Equivalent support. No justified preference.")
        else:
            v = c["validation"]
            c["rationale"] = ("Only eligible proposal." if len(eligible) == 1 else "Preferred after evidence and integrity checks.")
            if c["id"] in queue:
                c["rationale"] += " Fewest modeled timeouts with the smallest tested pool at that count."
                continue
            c["rationale"] += (f" Residual {v['residual_rows']} rows, integrity {v['integrity']}, scope {c['scope']}."
                               if v["method"] == "simulated" else " Effect remains unvalidated.")
        if effects.get(c["id"]) == "downgrade":
            c["rationale"] += " Independent downgrade applied."
    if tied:
        out["abstention"] = "Indistinguishable support. Obtain discriminating evidence."
    else:
        out.update(selected_id=winner["id"], recommendation_confidence=winner["confidence"], abstention=None)
