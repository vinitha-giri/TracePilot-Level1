"""Compatibility entry point for tracepilot.probe."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("tracepilot.probe", run_name="__main__")
else:
    from tracepilot import probe
    sys.modules[__name__] = probe
