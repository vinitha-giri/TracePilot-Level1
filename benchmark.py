"""Compatibility entry point for evaluation.benchmark."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("evaluation.benchmark", run_name="__main__")
else:
    from evaluation import benchmark
    sys.modules[__name__] = benchmark
