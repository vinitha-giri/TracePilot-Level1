"""Compatibility entry point for tracepilot.investigation."""
import sys
from tracepilot import investigation

sys.modules[__name__] = investigation
