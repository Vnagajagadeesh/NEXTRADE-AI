"""NEXTRADE AI - Market Data Validation & Cleaning Pipeline.

Ensures data integrity for quantitative analysis, screening, and ML inference:
- OHLCV column validation and DatetimeIndex enforcement.
- Duplicate candle detection and resolution.
- Chronological sorting (eliminates out-of-order bars).
- Missing value imputation and NaN boundary checks.
- Price boundary and logical integrity validation:
  - High >= max(Open, Close)
  - Low <= min(Open, Close)
  - Low <= High
  - Close > 0, Volume >= 0
- Stale data detection.
"""

import datetime
from typing import Dict, Any, Optional, Tuple
import pandas as pd
import numpy as np


class MarketDataValidator:
    """Validates, cleans, and audits financial market data series."""

    REQUIRED_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]

    @classmethod
    def clean_and_validate_ohlcv(
        cls,
        df: pd.DataFrame,
        symbol: str = "UNKNOWN",
        max_stale_days: int = 5,
        reference_time: Optional[datetime.datetime] = None,
    ) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """Clean raw OHLCV DataFrame, enforcing strict mathematical and temporal integrity.

        Returns:
            Tuple of (cleaned_df, validation_audit_report).
        """
        audit: Dict[str, Any] = {
            "symbol": symbol,
            "raw_rows": len(df) if isinstance(df, pd.DataFrame) else 0,
            "cleaned_rows": 0,
            "duplicates_removed": 0,
            "out_of_order_count": 0,
            "missing_candles_count": 0,
            "max_consecutive_missing": 0,
            "has_material_gaps": False,
            "missing_values_imputed": 0,
            "imputation_applied": False,
            "anomalies_corrected": 0,
            "invalid_high_count": 0,
            "invalid_low_count": 0,
            "invalid_spread_count": 0,
            "non_positive_close_count": 0,
            "zero_or_missing_volume_count": 0,
            "is_valid": True,
            "is_stale": False,
            "is_observation_eligible": True,
            "data_quality_grade": "PRISTINE",
            "degradation_reasons": [],
            "rejection_reason": None,
            "last_bar_timestamp": None,
        }

        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            audit["is_valid"] = False
            audit["is_observation_eligible"] = False
            audit["data_quality_grade"] = "REJECTED_FOR_OBSERVATION"
            audit["rejection_reason"] = "Empty or null DataFrame provided."
            return pd.DataFrame(columns=cls.REQUIRED_COLUMNS), audit

        clean_df = df.copy()

        # 1. Column Verification & Normalization
        missing_cols = [col for col in cls.REQUIRED_COLUMNS if col not in clean_df.columns]
        if missing_cols:
            audit["is_valid"] = False
            audit["is_observation_eligible"] = False
            audit["data_quality_grade"] = "REJECTED_FOR_OBSERVATION"
            audit["rejection_reason"] = f"Missing required OHLCV columns: {missing_cols}"
            return clean_df, audit

        clean_df = clean_df[cls.REQUIRED_COLUMNS]

        # 2. Datetime Index Validation & Chronological Sorting
        if not isinstance(clean_df.index, pd.DatetimeIndex):
            try:
                clean_df.index = pd.to_datetime(clean_df.index)
            except Exception as e:
                audit["is_valid"] = False
                audit["is_observation_eligible"] = False
                audit["data_quality_grade"] = "REJECTED_FOR_OBSERVATION"
                audit["rejection_reason"] = f"Unable to parse DatetimeIndex: {e}"
                return clean_df, audit

        # Detect out-of-order timestamps
        if not clean_df.index.is_monotonic_increasing:
            diffs = clean_df.index.to_series().diff()
            out_of_order = int((diffs < pd.Timedelta(0)).sum())
            audit["out_of_order_count"] = max(1, out_of_order)
            clean_df = clean_df.sort_index()

        # 3. Duplicate Candle Detection
        duplicates_mask = clean_df.index.duplicated(keep="last")
        dup_count = int(duplicates_mask.sum())
        if dup_count > 0:
            clean_df = clean_df[~duplicates_mask]
            audit["duplicates_removed"] = dup_count

        # 4. Detect Missing & Consecutive Missing Candles (Material Gap Detection)
        if len(clean_df) >= 2:
            deltas = clean_df.index.to_series().diff().dropna()
            median_delta = deltas.median()
            if median_delta > pd.Timedelta(0):
                is_daily = median_delta >= pd.Timedelta(hours=20)
                # Gaps greater than normal expected interval (accounting for weekends if daily)
                gap_threshold = pd.Timedelta(days=4) if is_daily else (median_delta * 1.8)
                large_gaps = deltas[deltas > gap_threshold]
                for gap in large_gaps:
                    estimated_missing = int(gap / median_delta) - 1
                    if is_daily:
                        estimated_missing = max(1, estimated_missing - 2)
                    audit["missing_candles_count"] += estimated_missing
                    if estimated_missing > audit["max_consecutive_missing"]:
                        audit["max_consecutive_missing"] = estimated_missing

                if audit["max_consecutive_missing"] >= 3:
                    audit["has_material_gaps"] = True

        # 5. Detect Pre-Clean Anomaly Counts
        invalid_high_mask = clean_df["High"] < clean_df[["Open", "Close"]].max(axis=1)
        invalid_low_mask = clean_df["Low"] > clean_df[["Open", "Close"]].min(axis=1)
        invalid_spread_mask = clean_df["Low"] > clean_df["High"]
        non_positive_close_mask = clean_df["Close"] <= 0
        zero_or_missing_vol_mask = clean_df["Volume"].isna() | (clean_df["Volume"] <= 0)

        audit["invalid_high_count"] = int(invalid_high_mask.sum())
        audit["invalid_low_count"] = int(invalid_low_mask.sum())
        audit["invalid_spread_count"] = int(invalid_spread_mask.sum())
        audit["non_positive_close_count"] = int(non_positive_close_mask.sum())
        audit["zero_or_missing_volume_count"] = int(zero_or_missing_vol_mask.sum())
        total_anomalies = (
            audit["invalid_high_count"]
            + audit["invalid_low_count"]
            + audit["invalid_spread_count"]
            + audit["non_positive_close_count"]
        )

        # 6. Missing Values & NaN Handling
        initial_nans = int(clean_df.isna().sum().sum())
        if initial_nans > 0:
            clean_df["Close"] = clean_df["Close"].ffill().bfill()
            clean_df["Open"] = clean_df["Open"].fillna(clean_df["Close"])
            clean_df["High"] = clean_df["High"].fillna(clean_df[["Open", "Close"]].max(axis=1))
            clean_df["Low"] = clean_df["Low"].fillna(clean_df[["Open", "Close"]].min(axis=1))
            clean_df["Volume"] = clean_df["Volume"].fillna(0)
            audit["missing_values_imputed"] = initial_nans
            audit["imputation_applied"] = True

        clean_df = clean_df.dropna()

        if clean_df.empty:
            audit["is_valid"] = False
            audit["is_observation_eligible"] = False
            audit["data_quality_grade"] = "REJECTED_FOR_OBSERVATION"
            audit["rejection_reason"] = "DataFrame empty after dropping invalid rows."
            return clean_df, audit

        # 7. Price Boundary & Logical Consistency Corrections (for mathematical calculation)
        clean_df = clean_df[clean_df["Close"] > 0]
        if clean_df.empty:
            audit["is_valid"] = False
            audit["is_observation_eligible"] = False
            audit["data_quality_grade"] = "REJECTED_FOR_OBSERVATION"
            audit["rejection_reason"] = "All Close prices non-positive."
            return clean_df, audit

        max_oc = clean_df[["Open", "Close"]].max(axis=1)
        high_violations = clean_df["High"] < max_oc
        if high_violations.any():
            clean_df.loc[high_violations, "High"] = max_oc[high_violations]
            audit["anomalies_corrected"] += int(high_violations.sum())

        min_oc = clean_df[["Open", "Close"]].min(axis=1)
        low_violations = clean_df["Low"] > min_oc
        if low_violations.any():
            clean_df.loc[low_violations, "Low"] = min_oc[low_violations]
            audit["anomalies_corrected"] += int(low_violations.sum())

        clean_df["Low"] = clean_df["Low"].clip(lower=0.01)
        clean_df["High"] = np.maximum(clean_df["High"], clean_df["Low"])
        clean_df["Volume"] = clean_df["Volume"].clip(lower=0)

        # 8. Stale Data Detection
        last_timestamp = clean_df.index[-1]
        audit["last_bar_timestamp"] = str(last_timestamp)
        now = reference_time if reference_time is not None else datetime.datetime.now(datetime.timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=datetime.timezone.utc)
        if hasattr(last_timestamp, "tzinfo") and last_timestamp.tzinfo is not None:
            last_dt_utc = last_timestamp.astimezone(datetime.timezone.utc)
        else:
            last_dt_utc = last_timestamp.replace(tzinfo=datetime.timezone.utc)

        age_days = (now - last_dt_utc).total_seconds() / 86400.0
        if age_days > max_stale_days:
            audit["is_stale"] = True

        # 9. Observation Eligibility & Quality Classification
        is_observation_eligible = True
        degradation_reasons = []

        if audit["has_material_gaps"]:
            is_observation_eligible = False
            degradation_reasons.append(f"Material data gap ({audit['max_consecutive_missing']} consecutive missing candles)")

        if audit["imputation_applied"]:
            is_observation_eligible = False
            degradation_reasons.append(f"Imputed missing values ({initial_nans} NaNs forward-filled)")

        if total_anomalies > 0:
            anomaly_rate = total_anomalies / max(1, len(clean_df))
            if total_anomalies >= 3 or anomaly_rate > 0.05:
                is_observation_eligible = False
                degradation_reasons.append(f"Excessive OHLC anomalies ({total_anomalies} invalid bars, {anomaly_rate*100:.1f}%)")
            else:
                degradation_reasons.append(f"Minor OHLC anomalies corrected ({total_anomalies} bars)")

        if audit["is_stale"]:
            is_observation_eligible = False
            degradation_reasons.append("Data series is stale")

        if not is_observation_eligible:
            audit["data_quality_grade"] = "REJECTED_FOR_OBSERVATION" if (audit["has_material_gaps"] or audit["imputation_applied"]) else "DEGRADED"
        elif total_anomalies > 0 or dup_count > 0 or audit["out_of_order_count"] > 0:
            audit["data_quality_grade"] = "DEGRADED"
        else:
            audit["data_quality_grade"] = "PRISTINE"

        audit["is_observation_eligible"] = is_observation_eligible
        audit["degradation_reasons"] = degradation_reasons
        audit["cleaned_rows"] = len(clean_df)
        return clean_df, audit
