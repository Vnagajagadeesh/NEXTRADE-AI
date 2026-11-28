"""NEXTRADE AI - Execution Package."""

from app.core.execution.costs import calculate_indian_trade_charges
from app.core.execution.paper_engine import PaperExecutionEngine

__all__ = [
    "calculate_indian_trade_charges",
    "PaperExecutionEngine",
]
