"""Read-only confidence calibration audit (Brier score, ECE). Never alters confidence."""
from __future__ import annotations
import argparse, json, math

def audit(records, bins: int = 10) -> dict:
    """records: iterable of (confidence in [0, 1], correct as bool/0/1)."""
    rows = list(records)
    if not isinstance(bins, int) or bins < 1:
        raise ValueError("bins must be a positive integer")
    if not rows:
        return {"count": 0, "brier_score": None, "ece": None, "bins": []}
    for p, y in rows:
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or not 0 <= p <= 1 or y not in (0, 1):
            raise ValueError("need confidence in [0, 1] and a 0/1 outcome")
    table, ece = [], 0.0
    for i in range(bins):
        group = [(p, y) for p, y in rows if min(int(p * bins), bins - 1) == i]
        if not group:
            continue
        conf = sum(p for p, _ in group) / len(group)
        acc = sum(y for _, y in group) / len(group)
        ece += len(group) / len(rows) * abs(acc - conf)
        table.append({"lower": i / bins, "upper": (i + 1) / bins, "count": len(group),
                      "mean_confidence": round(conf, 4), "accuracy": round(acc, 4)})
    return {"count": len(rows), "brier_score": round(sum((p - y) ** 2 for p, y in rows) / len(rows), 4),
            "ece": round(ece, 4), "bins": table}

def main():
    ap = argparse.ArgumentParser(description="Audit a JSON list of {confidence: 0..1, correct: bool}")
    ap.add_argument("file"); ap.add_argument("--bins", type=int, default=10)
    args = ap.parse_args()
    with open(args.file, encoding="utf-8") as handle:
        rows = json.load(handle)
    print(json.dumps(audit([(r["confidence"], r["correct"]) for r in rows], args.bins), indent=2))

if __name__ == "__main__":
    main()
