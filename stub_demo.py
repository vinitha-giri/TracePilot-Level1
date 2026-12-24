"""Compatibility entry point for tracepilot.stub_demo."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("tracepilot.stub_demo", run_name="__main__")
else:
    from tracepilot import stub_demo
    sys.modules[__name__] = stub_demo
