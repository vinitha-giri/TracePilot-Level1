"""Generate an explicitly scripted protocol demonstration without a provider."""
import json
from pathlib import Path
from tracepilot.demo import render
from tracepilot.investigation import investigate
from tracepilot.lab import Lab, parse_time
from tracepilot.planner import Planner


def scripted(body):
    context = json.loads(body["messages"][1]["content"])
    order = ["configuration", "input_shift"]
    if context["observations"].get("filter_changed") is False:
        order.reverse()
    source = "changes" if context["previous"] else "runs"
    facts = context["observations"]
    hypotheses = [dict(factors=[name], next_tool=source,
                       expected_observation=context["predictions"][name][source],
                       cited_ids=facts["cited_ids"], counterevidence=facts["against"].get(name, []))
                  for name in order]
    return dict(model="scripted", choices=[dict(message=dict(content=json.dumps(
        {"hypotheses": hypotheses})))])


if __name__ == "__main__":
    lab = Lab("drift", parse_time("2026-12-17T12:00:00Z"), 17)
    try:
        bundle = investigate(lab.snapshot.__getitem__, Planner("stub", transport=scripted), record=True)
    finally:
        lab.close()
    bundle["usage"].update(simulation_seed=17, simulation_source="development snapshot")
    out = Path(__file__).resolve().parents[1] / "output" / "scripted"
    out.mkdir(parents=True, exist_ok=True)
    for d in bundle["usage"]["decisions"]:
        print("Scripted stub", d["hypotheses"][0]["hypothesis_id"], d["tool"])
    (out/"index.html").write_text(render(bundle), encoding="utf8")
    (out/"usage.json").write_text(json.dumps(bundle["usage"], indent=2), encoding="utf8")
