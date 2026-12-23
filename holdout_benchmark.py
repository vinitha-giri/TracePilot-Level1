"""Seeded synthetic stress benchmark for the Phase 3 ranking and verification agents.

LIMITATIONS: cases are synthetic and generated from the same hypothesis vocabulary as
the rules. "Holdout" means these noisy cases are not the hand-written demo cases; it is
NOT independent real-world data. Results say nothing about production accuracy.
"""
from __future__ import annotations
import argparse, hashlib, json, random
from agentic import RULES, Evidence, InvestigatorAgent, HypothesisAgent, VerifierAgent
from calibration import audit

# (probability an item is missing, probability it points to the wrong cause)
LEVELS = {"clean": (0.0, 0.0), "moderate": (0.2, 0.15), "severe": (0.4, 0.35)}
KINDS = ("metric", "trace", "change", "health", "job")

def _pick(rng, items):
    return items[int(rng.random() * len(items))]

def run(seed: int = 2026, per_cell: int = 50) -> dict:
    if not 1 <= per_cell <= 1000:
        raise ValueError("per_cell must be between 1 and 1000")
    rng = random.Random(seed)
    levels, records, verified_records = {}, [], []
    tp = fp = known = unknown = tn = 0
    for level, (drop, wrong) in {**LEVELS, "unknown_cause": (0.0, 0.0)}.items():
        total = verified = correct_verified = top_correct = 0
        for scenario, rule in RULES.items():
            keys = [h.key for h in rule["hypotheses"]]
            for case in range(per_cell):
                truth = None if level == "unknown_cause" else _pick(rng, keys)
                evidence = []
                for i in range(5):
                    if rng.random() < drop:
                        continue
                    if truth is None:
                        # Open-world holdout: an unknown cause must not be relabelled as
                        # random support for one of the known hypotheses. The evidence is
                        # observable but has no valid mapping to the closed hypothesis set.
                        supports, against = (), ()
                        kind = "unknown_signal"
                    else:
                        target = _pick(rng, [k for k in keys if k != truth]) if rng.random() < wrong else truth
                        others = tuple(k for k in keys if k != target)
                        supports, against = ((target,), ()) if i < 4 else ((), others)
                        kind = KINDS[i]
                    evidence.append(Evidence(f"S-{case}-{i}", kind, "synthetic", "synthetic",
                                             supports, against, round(0.7 + rng.random() * 0.9, 3)))
                selected, _ = InvestigatorAgent().investigate(evidence, rule["hypotheses"])
                ranked = HypothesisAgent().generate(rule["hypotheses"], selected)
                verdict = VerifierAgent().verify(ranked, selected)
                hit = ranked[0]["key"] == truth
                record = (verdict["confidence"] / 100, int(hit))
                records.append(record)
                total += 1
                top_correct += hit
                passed = verdict["status"] == "VERIFIED"
                known += truth is not None
                unknown += truth is None
                tp += passed and hit
                fp += passed and not hit
                tn += truth is None and not passed
                if verdict["status"] == "VERIFIED":
                    verified += 1
                    correct_verified += hit
                    verified_records.append(record)
        levels[level] = {"cases": total, "top_accuracy": round(top_correct / total, 4),
                         "coverage": round(verified / total, 4), "wrong_verified": verified - correct_verified,
                         "verified_accuracy": round(correct_verified / verified, 4) if verified else None}
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / known
    metrics = {"precision": precision, "recall": recall, "specificity": tn / unknown,
               "f1": 2 * precision * recall / (precision + recall) if tp else 0.0,
               "false_positive_rate": 1 - tn / unknown, "false_negative_rate": 1 - recall}
    result = {"metrics": {k: round(v, 4) for k, v in metrics.items()}, "data": "SYNTHETIC", "seed": seed, "per_cell": per_cell, "levels": levels,
              "calibration_all": audit(records), "calibration_verified": audit(verified_records),
              "confidence_modified": False,
              "protocol": "Known-cause cases use noisy support labels; unknown-cause cases are out-of-vocabulary observations with no valid support mapping to the candidate set.",
              "limitations": "Synthetic cases are generated from the benchmark's declared mechanism; they are not independent real-world or production evidence. Unknown-cause results test abstention when candidate support is absent, not detection of every possible novel failure."}
    result["sha256"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Synthetic holdout stress benchmark")
    ap.add_argument("--seed", type=int, default=2026); ap.add_argument("--per-cell", type=int, default=50)
    args = ap.parse_args()
    print(json.dumps(run(args.seed, args.per_cell), indent=2))
