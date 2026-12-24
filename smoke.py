"""Compatibility entry point for tracepilot.smoke."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("tracepilot.smoke", run_name="__main__")
else:
    from tracepilot import smoke
    sys.modules[__name__] = smoke
