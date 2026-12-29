"""Offline review-package builder for a recommendation 1.0 JSON handoff."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from level2.risk.risk_analyzer import assess_recommendations
from level2.approval.approval_package import build_package, write_package
from level2.approval.dashboard import write_dashboard


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a read-only TracePilot Level 2 approval package")
    parser.add_argument("handoff", help="Recommendation 1.0 JSON from the intelligence engine")
    parser.add_argument("--evidence", help="Optional JSON map of evidence IDs to trusted metadata")
    parser.add_argument("--contract-dir", help="Optional path to the teammate-owned level2/contracts directory; validates against its official schema")
    parser.add_argument("--out", default="output/level2-approval/review", help="Output prefix (default: output/level2-approval/review)")
    args = parser.parse_args()
    handoff = json.loads(Path(args.handoff).read_text(encoding="utf-8"))
    if args.contract_dir:
        from level2.approval.validate_contract_examples import validate_directory
        contract_root = Path(args.contract_dir)
        schema = json.loads((contract_root / "recommendation.schema.json").read_text(encoding="utf-8"))
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(handoff)
    else:
        print("WARNING: shared contract schema not supplied; only recommendation version and read-only boundary are checked.")
    evidence = json.loads(Path(args.evidence).read_text(encoding="utf-8")) if args.evidence else {}
    risk = assess_recommendations(handoff, evidence_catalog=evidence)
    package = build_package(handoff, risk, evidence_catalog=evidence)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    json_path, md_path = write_package(package, str(out))
    html_path = str(out) + ".html"
    write_dashboard(package, html_path)
    print("Created:", json_path, md_path, html_path)
    print("Read-only: no remediation or environment changes were performed.")


if __name__ == "__main__":
    main()
