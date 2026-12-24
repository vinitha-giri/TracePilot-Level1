"""Compatibility entry point for tracepilot.demo."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("tracepilot.demo", run_name="__main__")
else:
    from tracepilot import demo
    sys.modules[__name__] = demo
