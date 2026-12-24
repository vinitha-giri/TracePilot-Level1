"""Compatibility entry point for evaluation.single_prompt."""
import sys
from evaluation import single_prompt

sys.modules[__name__] = single_prompt
