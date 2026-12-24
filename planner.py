"""Compatibility entry point for tracepilot.planner."""
import sys
from tracepilot import planner

sys.modules[__name__] = planner
