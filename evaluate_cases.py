"""Score the authoritative investigation on externally written cases (authoring rules: EVALUATION_SPEC.md).

This tool cannot tell whether a case file is independent. That depends on who wrote it.
"""
import json, sys, time
from agentic import investigate
from signature import CAUSES, UNITS

VERDICTS = ("VERIFIED", "PROBABLE", "INCONCLUSIVE", "UNKNOWN", "NO_ANOMALY")
CATEGORIES = ("known", "normal", "unknown", "multiple", "misleading", "contradictory", "missing", "delayed", "gradual",
              "stale", "future", "incorrect-units", "lookalike", "deployment", "configuration", "pipeline")
REFUSAL_CATEGORIES = ("unknown", "lookalike")
DEFINITIONS = {
    "verdict_accuracy": "cases whose verdict is in expected_verdict / valid cases",
    "cause_accuracy": "cases whose VERIFIED cause set equals truth / valid cases",
    "accuracy": "cases with both verdict and cause match / valid cases",
    "precision": "TP/(TP+FP) over (case, candidate cause) pairs; only VERIFIED causes count as positive",
    "recall": "TP/(TP+FN)", "specificity": "TN/(TN+FP)", "f1": "2TP/(2TP+FP+FN)",
    "false_positive_rate": "FP/(FP+TN)", "false_negative_rate": "FN/(FN+TP)",
    "false_verification_rate": "cases with any wrong VERIFIED cause / cases with any VERIFIED cause",
    "unknown_rejection_rate": "unknown and lookalike cases with an accepted verdict and no VERIFIED cause / those cases",
    "multi_fault_exact": "cases with 2+ truth causes matched exactly (verdict and all causes) / those cases",
    "confusion_matrix": "rows expected, columns actual; an accepted verdict counts on the diagonal, otherwise the row is the first listed",
}

def _number(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else float("nan")

def _expected(c, truth, category):
    if "expected_verdict" not in c:
        raise ValueError("expected_verdict is required")
    value = c["expected_verdict"]
    expected = [value] if isinstance(value, str) else value
    if not isinstance(expected, list) or not expected:
        raise ValueError("expected_verdict must be a verdict or a non-empty list of verdicts")
    if any(not isinstance(v, str) or v not in VERDICTS for v in expected) or len(set(expected)) != len(expected):
        raise ValueError("expected_verdict has an unknown, malformed or repeated value")
    if truth and expected != ["VERIFIED"]:
        raise ValueError("a case with truth causes must expect exactly VERIFIED")
    if not truth and "VERIFIED" in expected:
        raise ValueError("VERIFIED needs at least one truth cause")
    if category in REFUSAL_CATEGORIES and (truth or "NO_ANOMALY" in expected):
        raise ValueError(f"{category} cases need empty truth and may expect only UNKNOWN, INCONCLUSIVE or PROBABLE")
    if category == "normal" and expected != ["NO_ANOMALY"]:
        raise ValueError("normal cases must have empty truth and expect NO_ANOMALY")
    if category == "multiple" and len(truth) < 2:
        raise ValueError("multiple cases need at least two truth causes")
    if category == "known" and not truth:
        raise ValueError("known cases need a truth cause")
    return expected

def parse_case(c: dict, now: float):
    """Return (observations, expected verdicts). Raise ValueError for a malformed case."""
    if not isinstance(c, dict) or not isinstance(c.get("scenario"), str) or c["scenario"] not in CAUSES:
        raise ValueError("unknown or missing scenario")
    truth = c.get("truth")
    if not isinstance(truth, list) or any(not isinstance(t, str) or t not in CAUSES[c["scenario"]] for t in truth):
        raise ValueError("truth must list cause labels of this scenario")
    if len(set(truth)) != len(truth):
        raise ValueError("truth repeats a cause")
    category = c.get("category", c.get("kind"))
    if not isinstance(category, str) or category not in CATEGORIES:
        raise ValueError("category is required and must be one of: " + ", ".join(CATEGORIES))
    expected = _expected(c, truth, category)
    if "metrics" not in c and "readings" not in c:
        raise ValueError("needs metrics or readings")
    if not isinstance(c.get("metrics", {}), dict) or not isinstance(c.get("readings", []), list):
        raise ValueError("metrics must be an object and readings a list")
    readings = list(c.get("readings", []))
    for name, value in c.get("metrics", {}).items():
        if name not in UNITS:
            raise ValueError(f"unknown metric {name}")
        readings.append({"metric": name, "value": value, "unit": UNITS[name]})
    obs = []
    for r in readings:
        if not isinstance(r, dict) or not isinstance(r.get("metric"), str) or "value" not in r or "unit" not in r:
            raise ValueError("each reading needs metric, value and unit")
        age = _number(r.get("age_seconds", c.get("age_seconds", 0)))
        if age != age:
            raise ValueError("age_seconds must be a number")
        obs.append({"name": r["metric"], "value": _number(r["value"]), "unit": r["unit"], "time": now - age,
                    "source": str(r.get("source", "case-file"))})
    return obs, expected

def evaluate(cases: list) -> dict:
    if not isinstance(cases, list):
        raise ValueError("the case file must contain a JSON list")
    tp = fp = fn = tn = refusal = rejected = multi = multi_ok = 0
    verified_cases = false_verified = verdict_ok = cause_ok = exact_total = several = 0
    matrix = {row: {column: 0 for column in VERDICTS} for row in VERDICTS}
    kinds, invalid, rows, seen, outcomes = {}, [], [], set(), {v: 0 for v in VERDICTS}
    for index, c in enumerate(cases):
        now = time.time()
        case_id = c.get("id") if isinstance(c, dict) else None
        try:
            obs, expected = parse_case(c, now)
            if case_id is not None:
                if str(case_id) in seen:
                    raise ValueError("duplicate id")
                seen.add(str(case_id))
        except (ValueError, TypeError) as exc:
            invalid.append({"index": index, "id": case_id, "error": str(exc)})
            continue
        state = {"signal": "case", "value": "-", "threshold": "-", "severity": "-", "service": c["scenario"]}
        result = investigate(c["scenario"], state, observations=obs, case="external")
        outcome = result["outcome"]
        found = set(result["causes"]) if outcome == "VERIFIED" else set()
        truth, kind = set(c["truth"]), c.get("category", c.get("kind"))
        verdict_match, cause_match = outcome in expected, found == truth
        exact = verdict_match and cause_match
        outcomes[outcome] += 1
        verdict_ok += verdict_match
        cause_ok += cause_match
        exact_total += exact
        several += len(expected) > 1
        matrix[outcome if verdict_match else expected[0]][outcome] += 1
        tp += len(found & truth); fp += len(found - truth); fn += len(truth - found)
        tn += len(set(CAUSES[c["scenario"]]) - found - truth)
        verified_cases += bool(found)
        false_verified += bool(found - truth)
        if kind in REFUSAL_CATEGORIES:
            refusal += 1
            rejected += verdict_match and not found
        if len(truth) > 1:
            multi += 1
            multi_ok += exact
        group = kinds.setdefault(kind, {"cases": 0, "exact": 0})
        group["cases"] += 1
        group["exact"] += exact
        rows.append({"index": index, "id": case_id, "category": kind, "expected_verdict": expected, "actual_verdict": outcome,
                     "expected_causes": sorted(truth), "actual_causes": sorted(found),
                     "verdict_match": verdict_match, "cause_match": cause_match, "exact": exact})
    div = lambda a, b: round(a / b, 4) if b else None
    return {"cases": len(rows), "invalid_cases": invalid, "accuracy": div(exact_total, len(rows)),
            "verdict_accuracy": div(verdict_ok, len(rows)), "cause_accuracy": div(cause_ok, len(rows)),
            "precision": div(tp, tp + fp), "recall": div(tp, tp + fn), "specificity": div(tn, tn + fp),
            "f1": div(2 * tp, 2 * tp + fp + fn), "false_positive_rate": div(fp, fp + tn),
            "false_negative_rate": div(fn, fn + tp), "false_verification_rate": div(false_verified, verified_cases),
            "unknown_rejection_rate": div(rejected, refusal), "multi_fault_exact": div(multi_ok, multi),
            "counts": {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "verified_cases": verified_cases,
                       "refusal_cases": refusal, "multi_fault_cases": multi, "cases_accepting_several_verdicts": several},
            "outcomes": outcomes, "confusion_matrix_expected_by_actual": matrix, "by_kind": kinds,
            "brier_ece": "not applicable: no probabilities", "definitions": DEFINITIONS, "results": rows}

def dumps(report: dict) -> str:
    """Valid JSON with one line per entry, so a full report stays readable."""
    one = lambda v: json.dumps(v)
    def block(value):
        if isinstance(value, dict) and value:
            return "{\n" + ",\n".join(f"    {one(k)}: {one(v)}" for k, v in value.items()) + "\n  }"
        if isinstance(value, list) and value:
            return "[\n" + ",\n".join("    " + one(v) for v in value) + "\n  ]"
        return one(value)
    return "{\n" + ",\n".join(f"  {one(k)}: {block(v)}" for k, v in report.items()) + "\n}"

def main(argv):
    """Exit 0: every case valid. Exit 2: bad usage, unreadable file, no valid cases or any invalid case."""
    if len(argv) != 2:
        print("usage: python evaluate_cases.py cases.json", file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8-sig") as f:
            report = evaluate(json.load(f))
    except (OSError, ValueError) as exc:
        print(f"cannot evaluate: {exc}", file=sys.stderr)
        return 2
    print(dumps(report))
    return 2 if report["invalid_cases"] or not report["cases"] else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
