"""Compatibility entry point for evaluation.evaluate."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("evaluation.evaluate", run_name="__main__")
else:
    from evaluation import evaluate
    sys.modules[__name__] = evaluate
