"""Level 1 approval package (JSON and Markdown). Diagnosis only: no remediation."""
import json, platform, sys
from datetime import datetime, timezone
from pathlib import Path
from generic_investigator import investigate_bundle

def build(r: dict) -> dict:
    x, c = r.get("explanation", {}), r["classification"]
    return {"incident_id": r["incident_id"], "status": r["status"], "detection": x.get("abnormal_signal", "No abnormality detected."),
            "severity": c.get("severity"), "failure_domain": c["failure_domain"],
            "affected_component": x.get("leading_component"), "downstream_components": x.get("downstream_candidates", []),
            "timeline": x.get("timeline", []), "hypotheses": r["hypotheses"],
            "diagnosis": r["root_cause"]["statement"] if r["root_cause"] else "INCONCLUSIVE: no root cause established",
            "confidence": r["confidence"], "evidence": [{k: e.get(k) for k in ("id", "source", "component", "timestamp", "description")} for e in r["evidence"]],
            "supporting_evidence": x.get("supporting_evidence_ids", []), "contradicting_evidence": x.get("contradicting_evidence_ids", []),
            "rejected_evidence": x.get("rejected_evidence", []), "changes_considered": x.get("changes_considered", []),
            "causal_chain": x.get("causal_chain", []), "dependencies": r.get("dependency_edges", []),
            "missing_evidence": r["missing_evidence"], "next_checks": x.get("verification_needed", []),
            "read_only": True, "writes_performed": False, "human_approval": {"required": True, "status": "PENDING"},
            "execution": {"engine": "generic_investigator (deterministic, no AI model)", "python": platform.python_version(),
                          "generated_at": datetime.now(timezone.utc).isoformat()}}

def _flat(v) -> str:
    # One line, with Markdown/HTML control characters neutralised: values may hold untrusted text.
    s = v if isinstance(v, str) else json.dumps(v)
    return " ".join(s.split()).replace("<", "&lt;").replace("[", "\\[").replace("`", "'")

def render_markdown(p: dict) -> str:
    out = ["# Incident approval package: " + _flat(p["incident_id"]), "",
           "Read-only diagnosis. Human approval required (PENDING). No remediation was executed."]
    for key, value in p.items():
        if key in ("incident_id", "human_approval", "read_only", "writes_performed"):
            continue
        out += ["", "## " + key.replace("_", " ").title()]
        out += ["- " + _flat(i) for i in value] or ["None."] if isinstance(value, list) else [_flat(value)]
    return "\n".join(out) + "\n"

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: approval_package.py bundle.json output_prefix")
    package = build(investigate_bundle(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))))
    Path(sys.argv[2] + ".json").write_text(json.dumps(package, indent=2), encoding="utf-8")
    Path(sys.argv[2] + ".md").write_text(render_markdown(package), encoding="utf-8")
