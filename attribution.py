"""Compatibility entry point for tracepilot.attribution."""
import sys
from tracepilot import attribution

sys.modules[__name__] = attribution
