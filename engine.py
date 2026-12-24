"""Compatibility entry point for tracepilot.engine."""
import sys
from tracepilot import engine

sys.modules[__name__] = engine
