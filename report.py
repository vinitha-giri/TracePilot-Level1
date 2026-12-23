"""Self-contained, escaped HTML investigation report. No scripts, no external assets."""
from html import escape

def _list(items):
    return "<ul>" + "".join(f"<li>{escape(str(i))}</li>" for i in items) + "</ul>" if items else "<p>None.</p>"

def render(state: dict, result: dict) -> str:
    ev = {e["id"]: f"{e['id']} [{e['kind']}, weight {e['weight']}] {e['observation']} (source: {e['source'] or 'stream'}; observed: {e['observed_at'] or 'not recorded'})" for e in result["evidence"]}
    hyps = "".join(f"<h3>{escape(h['title'])} (score {h['evidence_score']})</h3><b>Supports</b>{_list([ev[i] for i in h['supporting_evidence']])}"
                   f"<b>Contradicts</b>{_list([ev[i] for i in h['contradicting_evidence']])}" for h in result["hypotheses"])
    data = ", ".join(result["assessment"]["data"])
    agents = _list([f"{a['agent']} [{a['status']}]: {a['observations']}. {a['reasoning_summary']}" for a in result["agents"]]) + _list([f"{a['agent']}: {a['started_at']}, {a['duration_ms']} ms, received {a['received']}, rejected {a['rejected']}" for a in result["agents"]])
    conditions = _list([f"{h['cause']}: {h['status']}. {h['explanation']}" for h in result["assessment"]["hypotheses"]]) + _list([f"{h['cause']} ({h['status']}): {c['condition']} = {c['state']}; {'; '.join(c['evidence'])}"
                        for h in result["assessment"]["hypotheses"] for c in h["conditions"]])
    cause = result["outcome"] + (": " + " + ".join(result["causes"]) if result["causes"] else "")
    sections = [
        ("Run", f"<p>{escape(str(result.get('run_id', 'not stored')))} {escape(str(result.get('created_at', '')))}</p>"),
        ("Snapshot and clocks", f"<p>Values are as captured for this run and are not refreshed. {escape(result['time_basis'])}</p>"),
        ("Causality", f"<p>{escape(result['causality_note'])}</p>"),
        ("Observations", _list([f"{o['name']}={o['value']}{o['unit']} from {o['source']}, age {o['age_seconds']}s" for o in result.get("observations", [])])),
        ("Agent execution", agents),
        ("Verification conditions and provenance", conditions),
        ("Investigation agents", _list([f"{r['agent']} [{r['status']}] {r['started_at']}: findings {r['findings']}; rejected {r['rejected']}; contradictions {r['contradictions']}; missing {r['missing']}; evidence {r['evidence']}" for r in result.get("agent_reports", [])])),
        ("Data issues", _list(result["assessment"]["data_issues"])),
        ("What happened", f"<p>{escape(state['title'])}</p>"),
        ("Abnormal signal", f"<p>{escape(result['agents'][0]['observations'])}</p>"),
        ("Affected components", f"<p>{escape(state['service'])}</p>"),
        ("Evidence collected", _list(ev.values())),
        ("Withdrawn evidence", _list(result["withdrawn_evidence"])),
        ("Hypotheses, support and contradiction", hyps),
        ("Conclusion and why", f"<p><b>{escape(cause)}</b></p><p>{escape(result['verification']['reason'])}</p>"),
        ("Structured root-cause diagnosis", f"<p><b>Where:</b> {escape(str((result.get('diagnosis') or {}).get('where') or state['service']))}</p><p><b>Why:</b> {escape(str((result.get('diagnosis') or {}).get('why') or result['verification']['reason']))}</p><p><b>Supporting evidence IDs:</b> {escape(', '.join((result.get('diagnosis') or {}).get('supporting_evidence', [])) or 'No verified evidence set')}</p>"),
        ("Investigation planning", f"<p>Mode: {escape(str((result.get('planner') or {}).get('mode', 'not recorded')))}. {escape(str((result.get('planner') or {}).get('rationale', '')))}</p><p>The planner may prioritise evidence; it cannot set the final verdict.</p>"),
        ("Reliability", f"<p>Investigation confidence: {'Not scored' if result['confidence'] is None else str(result['confidence']) + '/100 heuristic score, not a probability'}. {escape(result['uncertainty'])}</p>"),
        ("Leading hypothesis score", f"<p>{escape(result['leading_hypothesis']['title'] + ': ' + str(result['leading_hypothesis']['evidence_score'])) if result['leading_hypothesis'] else 'None'}. Evidence ranking only: a separate calculation from investigation confidence, not a verdict.</p>"),
        ("What would improve certainty", f"<p>{escape(result['next_step'])}</p>"),
    ]
    return ("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
            "<title>TracePilot report</title><style>body{font:15px/1.5 system-ui,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem}"
            "h2{border-bottom:1px solid #ccd;margin-top:1.6rem}</style>"
            f"<h1>Investigation report {escape(state['incident'])}: {escape(result['outcome'])}</h1>"
            f"<p><b>Data source: {escape(data)}.</b> {'SYNTHETIC DATA.' if data == 'synthetic' else 'Origin not verified.'} Read-only investigation.</p>"
            + "".join(f"<h2>{t}</h2>{b}" for t, b in sections) + "</html>")
