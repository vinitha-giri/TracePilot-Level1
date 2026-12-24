"""Build a portable, synthetic judge demonstration. No providers or web server."""
from pathlib import Path

from tracepilot.demo import render
from tracepilot import reports
from tracepilot.investigation import investigate
from tracepilot.lab import CASES, Lab, parse_time
from tracepilot.planner import Planner
from evaluation.robustness import controls
from tracepilot.stub_demo import scripted


def recordings():
    """Select public inputs only. Scenario titles are navigation labels outside the solver."""
    for title, case in [
        ("Joint contributors", "joint"),
        ("Changing root causes", "filter then input shift"),
        ("Configuration failure", "silent"),
        ("Input drift", "drift"),
        ("Partial data loss", "partial drift under stable historical yield"),
        ("False alarm and recovery", "retry"),
        ("Insufficient evidence", "missing"),
        ("Breaking contract", "schema"),
        ("Access denial", "denied"),
        ("Concurrent failures", "simultaneous independent refusals"),
        ("Scripted investigation", "scripted"),
    ]:
        if case not in CASES and case != "scripted":
            snapshot = next(b.data for name, b, *_ in controls() if name == case)
            bundle = investigate(snapshot.__getitem__, record=True)
            seed = None
        else:
            seed = 17
            simulated = case == "scripted"
            lab = Lab("drift" if simulated else case, parse_time("2026-12-17T12:00:00Z"), seed)
            try:
                policy = Planner("stub", transport=scripted) if simulated else Planner()
                bundle = investigate(lab.snapshot.__getitem__, policy, record=True)
            finally:
                lab.close()
        bundle["usage"].update(simulation_source="synthetic recording", simulation_seed=seed)
        yield dict(title=title, **bundle)


def build():
    cases = list(recordings())
    for bundle in cases:
        bundle["unified"] = reports.shipment(bundle, "Recorded synthetic playback")
    return dict(cases[0], gallery=cases[1:])


if __name__ == "__main__":
    output = Path(__file__).resolve().parent / "output" / "dashboard.html"
    output.parent.mkdir(exist_ok=True)
    output.write_text(render(build()), encoding="utf-8")
    print(f"Open {output} in a browser with JavaScript enabled.")
