"""Generate an explicitly scripted protocol demonstration without a provider."""
import json
from pathlib import Path
from demo import render
from investigation import investigate
from lab import Lab, parse_time
from planner import Planner
from test_revision import envelope, stub_response


def scripted(body):
    context = json.loads(body["messages"][1]["content"])
    order = ["configuration", "input_shift"]
    if context["observations"].get("filter_changed") is False:
        order.reverse()
    plan = stub_response(context, order, "changes" if context["previous"] else "runs")
    response = envelope(plan)
    response.pop("usage")  # A script consumes no provider tokens.
    return response


if __name__ == "__main__":
    lab = Lab("drift", parse_time("2026-12-17T12:00:00Z"), 17)
    try:
        bundle = investigate(lab.snapshot.__getitem__, Planner("stub", transport=scripted))
    finally:
        lab.close()
    bundle["usage"].update(simulation_seed=17, simulation_source="development snapshot")
    out = Path(__file__).resolve().parent / "output" / "scripted"
    out.mkdir(exist_ok=True)
    for d in bundle["usage"]["decisions"]:
        print("Scripted stub", d["hypotheses"][0]["hypothesis_id"], d["tool"])
    (out/"index.html").write_text(render(bundle), encoding="utf8")
    (out/"usage.json").write_text(json.dumps(bundle["usage"], indent=2), encoding="utf8")
