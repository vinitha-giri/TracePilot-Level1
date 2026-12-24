"""Manual provider protocol check. Only run with explicit authorization and budget."""
import argparse
import json
from tracepilot.planner import Planner


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("local","gemini","openai"), required=True)
    parser.add_argument("--authorize-live-request", action="store_true", required=True)
    args = parser.parse_args()
    policy = Planner(args.provider, limit=1, retry=False)
    policy.choose(dict(confirmed_lag=True, cited_ids=["E-000000000001"], against={},
                       retrieved=["metrics","lineage"]), ["runs","changes","contracts"], "runs")
    if not policy.calls:
        raise SystemExit("No request sent. Check the model configuration and provider key.")
    call = policy.calls[0]
    summary = policy.summary()
    result = {k:summary[k] for k in ("service","provider_attempts","request_budget","requested_model",
                                   "prompt_revision","total_tokens","estimated_usd","failed_attempts")}
    result.update({k:v for k,v in call.items() if k!="input"})
    print(json.dumps(result, allow_nan=False))
    if call.get("kind") != "ranking":
        raise SystemExit("Structured ranking was not validated.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error))
