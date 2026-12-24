"""Compatibility entry point for tracepilot.providers."""
import sys
from tracepilot import providers

sys.modules[__name__] = providers
