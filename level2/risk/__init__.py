"""Independent risk and dependency impact assessment."""
from .risk_analyzer import assess_recommendations, build_risk_feedback
from .impact_analyzer import analyze_impact

__all__ = ["assess_recommendations", "build_risk_feedback", "analyze_impact"]
