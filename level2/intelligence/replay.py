"""Simulate local allowlist edits using reverified Level 1 histograms and optional contracts."""
from collections import Counter
from tracepilot.engine import identifier
from .strategies import candidate


def policy_for(event, policies):
    """Only a trusted caller supplies policy attestations, separately from logs."""
    replay = event["replay"]
    matches = [p for p in policies if p["run_id"] == event["run_id"]]
    if not matches:
        return {}
    if len(matches) != 1:
        raise ValueError("Conflicting contracts")
    p = matches[0]
    if p["component"] != event["component"] or p["field"] != replay["field"]:
        raise ValueError("Wrong policy target")
    identifier(p["id"])
    values = p["permitted"]
    if not isinstance(values, list) or not values or len(set(values)) != len(values):
        raise ValueError("Invalid contract")
    for value in values:
        identifier(value)
    for source, destination in p.get("aliases", {}).items():
        if (source not in replay["counts"] or not replay["counts"][source] or source in values
                or destination not in values or not replay["previous_counts"].get(destination)):
            raise ValueError("Unsubstantiated semantic mapping")
    if "keys" in p:
        if set(p["keys"]) != set(replay["counts"]):
            raise ValueError("Incomplete identity coverage")
        for value, keys in p["keys"].items():
            if (not isinstance(keys, list) or len(keys) != replay["counts"][value]
                    or not all(isinstance(k, str) and k for k in keys)):
                raise ValueError("Identity coverage does not match counts")
    if "reversible" in p and type(p["reversible"]) is not bool:
        raise ValueError("Invalid reversibility attestation")
    return p


def accepted(counts, rule, aliases):
    return {v: aliases.get(v, v) for v, n in counts.items() if n and aliases.get(v, v) in rule}


def simulate(replay, policy, rule, aliases, healthy_batches):
    before, observed = replay["matrix"][0][0], replay["matrix"][1][1]
    hist = replay["counts"]
    passed = accepted(hist, rule, aliases)
    predicted = sum(hist[v] for v in passed)
    unintended = duplicates = None
    if policy:
        unintended = sum(hist[v] for v, value in passed.items() if value not in policy["permitted"])
        if "keys" in policy:
            identities = Counter(k for v in passed for k in policy["keys"][v])
            duplicates = predicted - len(identities)
    changed = sum(accepted(hist, rule, aliases) != accepted(hist, replay["previous"], {})
                  for hist in healthy_batches)
    failed = bool(unintended or duplicates)
    integrity = "fail" if failed else "pass" if duplicates is not None else "unknown"
    remaining = ["End-to-end delivery and other fields remain untested."]
    if predicted < before:
        remaining.append(f"{before - predicted} rows below the historical output.")
    if changed:
        remaining.append("A healthy batch would change accepted categories or values.")
    if failed:
        remaining.append("Accepted rows violate the supplied contract or key uniqueness.")
    return dict(method="simulated", feasible=True, observed_rows=observed, predicted_rows=predicted,
                recovered_rows=predicted - observed, residual_rows=max(0, before - predicted),
                integrity=integrity, duplicates=duplicates, unintended=unintended, healthy_batches=len(healthy_batches),
                regressions=changed, remaining=remaining, confidence="high" if integrity == "pass" else "medium")


def edits(event, policy, exact=False):
    r = event["replay"]
    current, old = set(r["current"]), set(r["previous"])
    aliases = policy.get("aliases", {})
    field = r["field"]
    if "configuration" in event["causes"] and old != current:
        yield "restore_filter", f"Restore the previous {field} allowlist.", old, {}, 1
    if policy:
        repair = (set(policy["permitted"]) & set(r["counts"])) - current
        if repair and current | repair != old:
            yield "extend_filter", f"Admit the observed permitted {field} values missing from the rule.", current | repair, {}, 1
        permitted = set(policy["permitted"])
        if (exact and "configuration" in event["causes"] and "keys" in policy
                and permitted <= {v for v, n in r["counts"].items() if n}
                and permitted not in (old, current, current | repair)):
            yield "policy_filter", f"Constrain {field} to the observed categories in {policy['id']}.", permitted, {}, 1
    if aliases and "input_shift" in event["causes"]:
        yield "normalize", f"Canonicalize observed {field} aliases using the cited contract.", current, aliases, 1
        if old != current and "configuration" in event["causes"]:
            yield "combined", f"Canonicalize {field} aliases and restore the previous rule.", old, aliases, 2


def proposals(event, policy, validate, hint=None, *, exact=False):
    r = event["replay"]
    refs = [policy["id"]] if policy else []
    if "input_shift" in event["causes"]:
        control = candidate(event, "historical_input", "Compare historical input under the current filter.",
                            "Hold the current rule fixed.", "Isolate input sensitivity.", "Producer intent")
        control.update(disposition="diagnostic", confidence="none", limitations=["Historical data is not a repair."],
                       rationale="Diagnostic control only. Cannot replace the affected batch.")
        if validate:
            control["validation"].update(method="historical_replay", feasible=True, observed_rows=r["after"],
                                         predicted_rows=r["matrix"][0][1], confidence="medium",
                                         remaining=["Current input remains unchanged."])
        yield control
        if not policy.get("aliases"):
            request = candidate(event, "verify_mapping", "Obtain producer confirmation of category semantics.",
                                "Establish a versioned equivalence.", "Resolve input drift.", "Observed-to-canonical mapping")
            request.update(disposition="investigate", confidence="none", rationale="No supported normalization mapping.")
            request["validation"]["method"] = "unsupported"
            yield request
    options = sorted(edits(event, policy, exact), key=lambda edit: edit[0] != hint)
    for name, change, rule, aliases, scope in options:
        if name in ("restore_filter", "combined"):
            change += f" Use the rule from {r['evidence_ids'][2]}."
        if aliases:
            change += f" Apply only equivalences in {policy['id']} to this input."
        item = candidate(event, name, change, "Confirm intended policy and batch identity.",
                         "Restore permitted output without accepting invalid records.",
                         "Independent field contract and unique row identities", scope=scope, refs=refs)
        item.update(reversible=policy.get("reversible"), assumptions=["Other pipeline stages remain unchanged."],
                    limitations=["Throughput and sampled key checks cannot establish business correctness or downstream delivery."])
        if policy:
            item["needed"] = [] if "keys" in policy else ["Unique row identities"]
            if rule - set(policy["permitted"]):
                item["limitations"].append("The rule includes categories outside the supplied policy. Check future input.")
                item["needed"].append("Policy for additional allowlist categories")
        else:
            item.update(disposition="investigate", confidence="none", rationale="Previous behavior alone cannot prove policy intent.")
        if validate:
            result = item["validation"] = simulate(r, policy, rule, aliases, event["healthy"])
            if result["integrity"] == "fail" or result["regressions"] or result["recovered_rows"] <= 0:
                item.update(disposition="rejected", confidence="none",
                            rationale=f"Integrity {result['integrity']}, healthy regressions {result['regressions']}, "
                                      f"net rows {result['recovered_rows']:+d}.")
            elif policy:
                item["confidence"] = "medium" if result["integrity"] == "pass" else "low"
        if policy and rule - set(policy["permitted"]):
            if item["validation"]["confidence"] == "high":
                item["validation"]["confidence"] = "medium"
            if item["disposition"] == "eligible":
                item.update(disposition="investigate", confidence="none",
                            rationale="Confirm all categories in the proposed rule before review.")
        if item["disposition"] == "eligible" and event["role"] == "contributing" and len(event["causes"]) > 1:
            item["limitations"].append("Conditional attribution. Independent operational cause remains unresolved.")
        yield item
