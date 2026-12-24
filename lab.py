"""Compatibility entry point for tracepilot.lab."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("tracepilot.lab", run_name="__main__")
else:
    from tracepilot import lab
    sys.modules[__name__] = lab
