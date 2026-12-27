"""Validate official intelligence handoffs against the shared contract.

This deliberately consumes the teammate-owned contract directory in place;
it does not copy or modify shared schema/example files.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from jsonschema import Draft202012Validator


def validate_directory(contract_dir: str) -> tuple[int, list[str]]:
    root = Path(contract_dir)
    schema_path = root / "recommendation.schema.json"
    examples_dir = root / "examples"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    files = sorted(examples_dir.glob("*.json"))
    if not files:
        raise FileNotFoundError(f"No JSON examples found under {examples_dir}")
    errors = []
    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        problems = sorted(validator.iter_errors(payload), key=lambda e: list(e.absolute_path))
        if problems:
            errors.extend(f"{path.name}: {list(e.absolute_path)}: {e.message}" for e in problems)
    return len(files), errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the intelligence team's v1 handoff examples")
    parser.add_argument("contract_dir", help="Path to level2/contracts from the shared intelligence branch")
    args = parser.parse_args()
    count, errors = validate_directory(args.contract_dir)
    if errors:
        print("FAILED:", *errors, sep="\n")
        raise SystemExit(1)
    print(f"Validated {count} shared recommendation examples successfully.")

if __name__ == "__main__": main()
