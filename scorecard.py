"""Compatibility entry point for evaluation.scorecard."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("evaluation.scorecard", run_name="__main__")
else:
    from evaluation import scorecard
    sys.modules[__name__] = scorecard
