"""NEXTRADE AI - AI Prediction Model Abstract Base Class."""

from abc import ABC, abstractmethod
from typing import Dict, Any, List
import pandas as pd


class BasePredictionModel(ABC):
    """Abstract interface for stock price direction prediction models."""

    @abstractmethod
    def predict_direction(
        self,
        symbol: str,
        df: pd.DataFrame,
        horizon_days: int = 5,
    ) -> Dict[str, Any]:
        """Generate directional prediction, confidence, and empirical feature attribution.

        Must include empirical backtest evidence and safety disclosures.
        """
        pass
