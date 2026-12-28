"""Audit four preserved Phase 4C result/usage pairs offline. Never run a provider."""

import json
from collections import Counter
from pathlib import Path

from level2.intelligence.gemini import token_coverage, totals

PUBLIC = Path(__file__).with_name("phase4c-summary.json")
LOCAL = PUBLIC.parents[2] / "output/intelligence/phase4c"


def audit(folder):
    runs, summary, model = {}, None, None
    for step in ("smoke", "joint", "unsafe", "compare"):
        saved = json.loads((folder / f"{step}-live.json").read_bytes())
        usage = json.loads((folder / f"{step}-live-usage.json").read_bytes())
        calls = usage["calls"]
        if step == "compare":
            summary = saved["result"]["summary"]
            model = usage["model"]
        if (
            usage != saved["usage"]
            or usage["mode"] != "live"
            or not calls
            or usage["external_requests"] != len(calls)
            or any(c["mode"] != "live" or c["model"] != usage["model"] for c in calls)
        ):
            raise ValueError("Inconsistent live receipts")
        runs[step] = dict(
            attempts=len(calls),
            status=dict(Counter(c["status"] for c in calls)),
            tokens=totals(calls),
            token_coverage=token_coverage(calls),
        )
    # Only the comparison counts toward the five-incident experiment.
    if summary["D"]["provider_attempts"] != runs["compare"]["attempts"]:
        raise ValueError("Attempt count mismatch")
    fields = (
        "incidents supported_accuracy unsafe_per_selection appropriate_abstention citation_resolution "
        "model_discoveries model_reads evidence_reads provider_attempts outcomes median_ms p95_ms "
        "cpu_ms peak_python_bytes"
    ).split()
    return dict(
        model=model,
        scope="Historical development cases before downstream risk review",
        runs=runs,
        comparison={arm: {k: summary[arm][k] for k in fields} for arm in ("C", "D")},
    )


if __name__ == "__main__":
    if audit(LOCAL) != json.loads(PUBLIC.read_bytes()):
        raise SystemExit("The local receipts differ from the published summary.")
    print("Historical aggregates match all four preserved receipts. No model calls.")
