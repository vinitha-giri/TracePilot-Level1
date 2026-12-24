"""Compatibility entry point. Both commands serve the same unified console."""
from service import Handler, main
from telemetry_catalog import SCENARIOS

if __name__ == "__main__":
    main(default_port=8787)
