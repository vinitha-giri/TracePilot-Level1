"""Run from the repository root with py -3.13 -B -m level2.intelligence.demo."""
from html import escape
import json
from pathlib import Path

from . import plan
from .fixtures import invalid, joint, sample, single, sql

OUTPUT = Path("output/intelligence")


def cases():
    r, p = single()
    first = plan(r, policies=p, incident_id="filter-loss")
    yield "01-filter", "Verified filter regression", first
    r2, p2 = joint()
    yield "02-joint", "Two contributors, four interventions and a historical control", plan(r2, policies=p2)
    r3, p3 = invalid()
    yield "03-integrity", "Full throughput with four unintended records", plan(r3, policies=p3, incident_id="policy-conflict")
    yield "04-withdrawn", "Change evidence withdrawn", plan(r, policies=p, previous=first,
                                                          withdraw=["changes"], incident_id="filter-loss")
    yield "05-unfamiliar", "Unexplained failure", plan(sample(5))
    yield "06-database", "Database pool exhaustion", plan(sample(3))
    yield "07-changing", "Initiating and sustaining factors", plan(sample(2))
    yield "08-false-alarm", "Stale monitor", plan(sample(4))
    generic, observations = sql()
    yield "09-projection", "SQL projection with independent compiler evidence", plan(generic, observations=observations)


def show(value):
    return "—" if value is None else escape(str(value))


def details(c):
    v = c["validation"]
    facts = [("Basis", c["justification"]), ("Requires", *c["preconditions"]),
             ("Assumes", *c["assumptions"]), ("Expected", c["expected_effect"]),
             ("Limits", *c["limitations"]), ("Still needed", *c["needed"]), ("Remaining", *v["remaining"]),
             ("Evidence", *c["evidence_refs"])]
    lines = "".join(f"<dt>{title}</dt><dd>{show(' · '.join(values))}</dd>" for title, *values in facts if values)
    return f"""<details><summary>{show(c['strategy'])} · {show(c['target'])} · {show(c['disposition'])}</summary>
    <p>{show(c['change'])} {show(c['rationale'])}</p><dl>{lines}</dl>
    <p>Action confidence {show(c['confidence'])} · simulation confidence {show(v['confidence'])} ·
    duplicates {show(v['duplicates'])} · unintended {show(v['unintended'])} ·
    healthy regressions {v['regressions']}/{v['healthy_batches']}</p></details>"""


def section(index, title, out):
    chosen = next((c for c in out["candidates"] if c["id"] == out["selected_id"]), None)
    decision = chosen["change"] if chosen else out["abstention"]
    rows = ""
    for c in out["candidates"]:
        v = c["validation"]
        cells = [c["rank"], c["strategy"], c["disposition"], v["method"], v["observed_rows"],
                 v["predicted_rows"], v["recovered_rows"], v["residual_rows"], v["integrity"], v["regressions"]]
        rows += ("<tr class=chosen>" if c is chosen else "<tr>") + "".join(f"<td>{show(x)}</td>" for x in cells) + "</tr>"
    table = "" if not rows else f"""<div class=scroll><table><thead><tr><th>Rank</th><th>Strategy</th>
    <th>Status</th><th>Method</th><th>Observed</th><th>Predicted</th><th>Net</th><th>Shortfall</th>
    <th>Integrity</th><th>Regressions</th></tr></thead><tbody>{rows}</tbody></table></div>"""
    trace = "".join(f"<li>{show(x)}</li>" for x in out["decisions"] + out["contradictions"] + out["missing"] + out["uncertainty"])
    removed = ", ".join(out["invalidated_ids"])
    removed = f"<p>Withdrawn proposals · {show(removed)}</p>" if removed else ""
    return f"""<section><small>{index:02} / {show(out['domain'])} · {show(out['severity'])}</small>
    <h2>{show(title)}</h2><p>{show(out['summary'])}</p>
    <div class="{'yes' if chosen else 'hold'}"><strong>{'For review' if chosen else 'Abstain'}</strong> · {show(decision)}</div>
    <p><strong>Components</strong> · {show(", ".join(out["affected_components"]))}</p>
    <p>Diagnosis confidence {out['diagnosis_confidence']} · recommendation confidence {out['recommendation_confidence']}</p>
    {removed}{table}{''.join(details(c) for c in out['candidates'])}
    <h3>Decision record and open questions</h3><ul>{trace}</ul>
    <small>Revision {out['revision']}<br>Snapshot {out['snapshot_id']}</small></section>"""


def render(reports):
    body = "".join(section(i, title, out) for i, (_, title, out) in enumerate(reports, 1))
    return """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>TracePilot · Remediation intelligence</title><style>
*{box-sizing:border-box}body{overflow-wrap:anywhere;background:#eef3f5;color:#182c3c;margin:auto;max-width:1180px;padding:3vw;font:16px/1.5 system-ui}
header,section{padding:clamp(16px,3vw,36px);margin-bottom:22px;border-radius:14px;background:white}
header{background:#112e42;color:white}h1,h2{line-height:1.16;margin:.4em 0}h1{font-size:clamp(28px,4vw,46px)}
small{color:#4b6676;overflow-wrap:anywhere}header small{color:#81e3cb;letter-spacing:2px}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:14px;text-align:left;margin:12px 0}
td,th{white-space:nowrap;padding:9px 7px;border-bottom:1px solid #dfe8ee}th{background:#edf3f7}
.yes,.hold{padding:14px;border-left:4px solid #10725c}.yes,.chosen{background:#e3f7ef}
.hold{background:#fff1da;border-color:#b87315}details{padding:9px 0;border-bottom:1px solid #dce6ea}
summary{cursor:pointer;color:#075977;font-weight:600}dt{font-weight:bold}dd{margin:0 0 .5rem;overflow-wrap:anywhere}
@media print{section{break-before:page}.scroll{overflow:visible}table{font-size:9px}td,th{padding:3px}}
</style><header><small>TRACEPILOT / LEVEL 2</small><h1>Remediation intelligence</h1>
<p>Offline synthetic demonstration · advisory only · no changes executed</p>
<p>Row counts refer to one batch. A dash means unavailable. Historical input is a diagnostic control.
Integrity checks cover supplied categories and keys only. Policy, identity and compiler records are synthetic supplements.
Expand each strategy for assumptions, evidence and comparison.</p></header>""" + body + "</html>"


def main():
    reports = list(cases())
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for slug, title, report in reports:
        (OUTPUT / (slug + ".json")).write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
        print(title, "->", report["selected_id"] or report["abstention"])
    (OUTPUT / "report.html").write_text(render(reports), encoding="utf8")
    print((OUTPUT / "report.html").resolve())


if __name__ == "__main__":
    main()
