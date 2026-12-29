"""Local CLI. Only named, bundled synthetic cases can reach the live transport."""
import argparse
import json
from pathlib import Path
import time

from tracepilot.providers import strict_json
from .assisted import run_synthetic
from .comparison import compare_external, compare_five
from .demo import OUTPUT
from .gemini import DEFAULT, Session, token_coverage, totals

FOLDER = OUTPUT / "phase4c"
LIMITS = {"smoke": 1, "joint": 2, "unsafe": 2, "pool": 2, "compare": 10}


def load(path):
    if path.stat().st_size > 8_000_000:
        raise ValueError("Local file too large")
    return strict_json(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf8")


def fresh(receipt, model):
    return (receipt.get("model") == model and receipt.get("mode") == "live" and receipt.get("ok") is True
            and 0 <= time.time() - receipt["timestamp"] < 1800)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=[*LIMITS, "external", "challenges"])
    parser.add_argument("--mode", choices=["offline", "mock", "live"], default="offline")
    parser.add_argument("--authorize-requests", type=int, default=0)
    parser.add_argument("--model", default=DEFAULT)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--retries", type=int, default=0)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--expected", type=Path)
    args = parser.parse_args(argv)
    step, mode = args.step, args.mode
    cap = LIMITS.get(step, 0)
    if step == "external":
        if not args.inputs or not args.expected or mode != "offline" or args.authorize_requests:
            parser.error("External input requires two local files and offline mode")
        try:
            result = compare_external(load(args.inputs), load(args.expected))
        except (ValueError, TypeError, AttributeError, OSError, KeyError, IndexError, RecursionError):
            parser.error("Invalid local input, observation or label. Nothing sent.")
        path = FOLDER / "external-offline.json"
        save(path, result)
        print(path.resolve())
        return 0
    if args.inputs or args.expected:
        parser.error("File inputs are restricted to offline external evaluation")
    if step == "challenges":
        if mode != "mock" or args.authorize_requests:
            parser.error("Challenges require --mode mock")
        from .experiments import challenges
        path = FOLDER / "challenges-mock.json"
        save(path, challenges())
        print(path.resolve())
        return 0
    receipt = FOLDER / "availability.json"
    session = None
    if mode == "live":
        if not 1 <= args.authorize_requests <= cap:
            parser.error(f"This step requires --authorize-requests between 1 and {cap}")
        if step != "smoke" and (not receipt.is_file() or not fresh(load(receipt), args.model)):
            parser.error("First run a one-request live smoke check for this model within 30 minutes")
        session = Session(args.authorize_requests, model=args.model, timeout=args.timeout,
                          retries=args.retries, authorize=True)
    elif args.authorize_requests:
        parser.error("Only live mode accepts external authorization")
    elif mode == "mock":
        from .experiments import scripted
        session = Session(cap, transport=scripted, model=args.model, timeout=args.timeout, retries=args.retries)
    elif step == "smoke":
        parser.error("Select mock or explicitly authorized live mode for a smoke check")
    if step == "compare":
        result = compare_five(session)
        print(json.dumps(result["summary"], indent=2))
    else:
        out, details = run_synthetic("single" if step == "smoke" else step, session, smoke=step == "smoke")
        result = dict(recommendation=out, details=details)
        print(out["abstention"] or out["selected_id"], details["planning"].get("result", "offline"))
    calls = session.calls if session else []
    usage = dict(mode=mode, model=session.model if session else None, cap=session.cap if session else 0,
                 requests=len(calls), external_requests=len(calls) if mode == "live" else 0,
                 tokens=totals(calls), token_coverage=token_coverage(calls), calls=calls)
    if step == "smoke":
        success = len(calls) == 1 and calls[0]["status"] == "structured"
        if mode == "live":
            save(receipt, dict(model=args.model, mode=mode, timestamp=time.time(), ok=success))
        print("Structured smoke check", "passed" if success else "failed")
    destination = FOLDER / f"{step}-{mode}.json"
    save(destination, dict(result=result, usage=usage))
    save(FOLDER / f"{step}-{mode}-usage.json", usage)
    print(destination.resolve(), [c["status"] for c in calls])
    return int(any(c["status"] != "structured" for c in calls) or (step == "smoke" and not success)
               or (mode == "live" and not calls))


if __name__ == "__main__":
    raise SystemExit(main())
