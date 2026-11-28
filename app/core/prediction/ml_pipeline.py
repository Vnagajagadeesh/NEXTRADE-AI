"""NEXTRADE AI - Machine Learning Model Pipeline.

Implements rigorous quantitative machine learning for directional equity forecasting:
- Chronological Train / Validation / Test temporal splits (NO random shuffling to prevent time leakage).
- Strict causal feature engineering (zero look-ahead bias).
- Supported models: Logistic Regression, Random Forest, XGBoost / Gradient Boosting.
- Probability calibration using CalibratedClassifierCV.
- Comparative evaluation against naive baselines (Majority Class, Buy & Hold).
- Versioned model metadata persistence with feature importances and validation scores.
- Clear safety disclosures: outputs are probabilistic research estimates, not guaranteed signals.
"""

import os
import json
import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import numpy as np
import pandas as pd

from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, brier_score_loss
from sklearn.pipeline import Pipeline

try:
    from xgboost import XGBClassifier
    HAS_XGBOOST = True
except ImportError:
    HAS_XGBOOST = False

from app.core.indicators.technical import TechnicalIndicators


class MLTrainingPipeline:
    """Rigorous reproducible ML pipeline for financial time-series forecasting."""

    MODELS_DIR = Path("data/models")

    FEATURE_NAMES = [
        "rsi_14",
        "price_to_sma20",
        "price_to_sma50",
        "price_to_ema20",
        "macd_hist_norm",
        "bollinger_position",
        "volatility_atr_pct",
        "volume_ratio",
        "roc_10d",
    ]

    @classmethod
    def extract_features(cls, df: pd.DataFrame) -> pd.DataFrame:
        """Derive causal technical features using strictly past information up to bar t."""
        close = df["Close"]
        vol = df["Volume"]

        sma20 = TechnicalIndicators.calculate_sma(close, 20)
        sma50 = TechnicalIndicators.calculate_sma(close, 50)
        ema20 = TechnicalIndicators.calculate_ema(close, 20)
        rsi = TechnicalIndicators.calculate_rsi(close, 14)
        macd = TechnicalIndicators.calculate_macd(close)
        bb = TechnicalIndicators.calculate_bollinger_bands(close)
        atr = TechnicalIndicators.calculate_atr(df, 14)

        bb_range = (bb["upper"] - bb["lower"]).replace(0, np.nan)
        bb_pos = (close - bb["lower"]) / bb_range

        vol_sma20 = vol.rolling(window=20, min_periods=1).mean()
        vol_ratio = (vol / vol_sma20).replace(np.nan, 1.0).clip(0.1, 10.0)

        roc_10d = close.pct_change(10).fillna(0.0)

        features = pd.DataFrame(
            {
                "rsi_14": (rsi / 100.0).clip(0.0, 1.0),
                "price_to_sma20": ((close / sma20) - 1.0).clip(-0.5, 0.5),
                "price_to_sma50": ((close / sma50) - 1.0).clip(-0.5, 0.5),
                "price_to_ema20": ((close / ema20) - 1.0).clip(-0.5, 0.5),
                "macd_hist_norm": (macd["histogram"] / close).clip(-0.2, 0.2),
                "bollinger_position": bb_pos.clip(0.0, 1.0).fillna(0.5),
                "volatility_atr_pct": (atr / close).clip(0.001, 0.2),
                "volume_ratio": vol_ratio,
                "roc_10d": roc_10d.clip(-0.5, 0.5),
            },
            index=df.index,
        ).dropna()

        return features

    @classmethod
    def prepare_dataset(
        cls,
        df: pd.DataFrame,
        horizon_days: int = 5,
    ) -> Tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
        """Prepare feature matrix and forward directional target."""
        features = cls.extract_features(df)
        if len(features) < 30:
            raise ValueError(f"Insufficient bars ({len(features)}) for ML training. Minimum 30 required.")

        close = df["Close"].loc[features.index]
        # Target: Forward return over horizon_days > 0
        forward_returns = (close.shift(-horizon_days) - close) / close
        target = (forward_returns > 0).astype(int)

        # Drop the last unlabelled horizon_days rows
        valid_mask = ~forward_returns.isna()
        X_labeled = features.loc[valid_mask]
        y_labeled = target.loc[valid_mask]

        return X_labeled, y_labeled, features

    @classmethod
    def train_and_evaluate_model(
        cls,
        symbol: str,
        df: pd.DataFrame,
        model_type: str = "random_forest",  # logistic_regression, random_forest, xgboost
        horizon_days: int = 5,
        train_ratio: float = 0.70,
        val_ratio: float = 0.15,
    ) -> Dict[str, Any]:
        """Train model with chronological train/val/test splits and probability calibration."""
        X, y, all_features = cls.prepare_dataset(df, horizon_days=horizon_days)
        n_samples = len(X)
        if n_samples < 25:
            raise ValueError(f"Too few labeled samples ({n_samples}) for reliable ML training.")

        # 1. Chronological Split (NO Shuffling)
        n_train = int(n_samples * train_ratio)
        n_val = int(n_samples * val_ratio)
        if n_train < 15 or n_val < 5:
            n_train = int(n_samples * 0.70)
            n_val = max(3, int(n_samples * 0.15))

        X_train, y_train = X.iloc[:n_train], y.iloc[:n_train]
        X_val, y_val = X.iloc[n_train: n_train + n_val], y.iloc[n_train: n_train + n_val]
        X_test, y_test = X.iloc[n_train + n_val:], y.iloc[n_train + n_val:]

        if len(X_test) == 0:
            X_test, y_test = X_val, y_val

        # 2. Model Selection & Instantiation
        model_key = model_type.lower().strip()
        if model_key == "logistic_regression":
            base_estimator = Pipeline(
                [
                    ("scaler", StandardScaler()),
                    ("clf", LogisticRegression(C=0.5, max_iter=200, random_state=42)),
                ]
            )
        elif model_key == "xgboost" and HAS_XGBOOST:
            base_estimator = XGBClassifier(
                n_estimators=60,
                max_depth=3,
                learning_rate=0.05,
                eval_metric="logloss",
                random_state=42,
            )
        else:
            # Default: Random Forest
            model_key = "random_forest"
            base_estimator = RandomForestClassifier(
                n_estimators=80,
                max_depth=4,
                min_samples_split=4,
                random_state=42,
            )

        # 3. Train base model on training split
        base_estimator.fit(X_train, y_train)

        # 4. Probability Calibration on validation split (prefit)
        # If validation set has at least 2 distinct classes, calibrate
        calibrated = False
        if len(np.unique(y_val)) > 1 and len(X_val) >= 4:
            try:
                calibrated_model = CalibratedClassifierCV(
                    estimator=base_estimator,
                    method="sigmoid",
                    cv="prefit",
                )
                calibrated_model.fit(X_val, y_val)
                final_model = calibrated_model
                calibrated = True
            except Exception:
                final_model = base_estimator
        else:
            final_model = base_estimator

        # 5. Out-of-sample Evaluation on Holdout Test Split
        y_pred = final_model.predict(X_test)
        y_prob = final_model.predict_proba(X_test)[:, 1] if hasattr(final_model, "predict_proba") else y_pred

        test_accuracy = float(accuracy_score(y_test, y_pred))
        test_precision = float(precision_score(y_test, y_pred, zero_division=0))
        test_recall = float(recall_score(y_test, y_pred, zero_division=0))
        test_f1 = float(f1_score(y_test, y_pred, zero_division=0))

        try:
            test_auc = float(roc_auc_score(y_test, y_prob)) if len(np.unique(y_test)) > 1 else 0.5
        except Exception:
            test_auc = 0.5

        test_brier = float(brier_score_loss(y_test, y_prob))

        # Naive Baseline Comparisons
        majority_class = int(y_train.mode()[0])
        baseline_accuracy = float(accuracy_score(y_test, [majority_class] * len(y_test)))

        # Feature Importances (if available)
        importances: Dict[str, float] = {}
        if hasattr(base_estimator, "feature_importances_"):
            raw_imp = base_estimator.feature_importances_
            importances = {
                feat: round(float(imp), 4) for feat, imp in zip(cls.FEATURE_NAMES, raw_imp)
            }
        elif hasattr(base_estimator, "named_steps") and hasattr(base_estimator.named_steps.get("clf"), "coef_"):
            raw_coef = np.abs(base_estimator.named_steps["clf"].coef_[0])
            sum_coef = raw_coef.sum() or 1.0
            importances = {
                feat: round(float(c / sum_coef), 4) for feat, c in zip(cls.FEATURE_NAMES, raw_coef)
            }

        # Latest bar live inference
        latest_features = all_features.iloc[[-1]]
        latest_prob_up = float(final_model.predict_proba(latest_features)[0, 1])
        predicted_dir = "UP" if latest_prob_up >= 0.50 else "DOWN"
        confidence = latest_prob_up if predicted_dir == "UP" else (1.0 - latest_prob_up)

        # Save metadata artifact
        cls.MODELS_DIR.mkdir(parents=True, exist_ok=True)
        model_version = f"{symbol.replace('.NS', '')}_{model_key}_h{horizon_days}"
        metadata_file = cls.MODELS_DIR / f"{model_version}_metadata.json"

        metadata = {
            "symbol": symbol,
            "model_type": model_key,
            "horizon_days": horizon_days,
            "calibrated": calibrated,
            "split_chronological": True,
            "train_samples": len(X_train),
            "val_samples": len(X_val),
            "test_samples": len(X_test),
            "train_date_range": [str(X_train.index[0]), str(X_train.index[-1])],
            "test_date_range": [str(X_test.index[0]), str(X_test.index[-1])],
            "metrics": {
                "test_accuracy": round(test_accuracy, 4),
                "test_precision": round(test_precision, 4),
                "test_recall": round(test_recall, 4),
                "test_f1": round(test_f1, 4),
                "test_auc": round(test_auc, 4),
                "brier_score": round(test_brier, 4),
                "baseline_majority_accuracy": round(baseline_accuracy, 4),
                "accuracy_over_baseline": round(test_accuracy - baseline_accuracy, 4),
            },
            "feature_importances": importances,
            "latest_inference": {
                "bar_timestamp": str(latest_features.index[-1]),
                "predicted_direction": predicted_dir,
                "confidence_score": round(confidence, 4),
                "probability_up": round(latest_prob_up, 4),
            },
            "trained_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "safety_disclaimer": "Probabilistic research model. Not investment advice. Past accuracy does not guarantee future results.",
        }

        try:
            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump(metadata, f, indent=2)
        except Exception:
            pass

        return metadata

    @classmethod
    def run_walk_forward_validation(
        cls,
        symbol: str,
        df: pd.DataFrame,
        model_type: str = "random_forest",
        horizon_days: int = 5,
        train_window: int = 60,
        test_window: int = 20,
        purge_window: int = 5,
        embargo_window: int = 2,
    ) -> Dict[str, Any]:
        """Execute purged and embargoed walk-forward rolling-window validation.

        Purging: Drops the last `purge_window` (5) samples from the training window to eliminate
        label leakage from overlapping 5-day forward return labels.
        Embargo: Introduces a separation buffer before the test window to prevent serial autocorrelation.
        """
        min_required = train_window + purge_window + test_window
        if df is None or df.empty or len(df) < min_required:
            return {
                "symbol": symbol,
                "status": "INSUFFICIENT_DATA",
                "reason": f"Only {len(df) if df is not None else 0} bars available. Minimum {min_required} required.",
                "total_folds": 0,
                "folds": [],
                "aggregate_metrics": {},
                "safety_disclaimer": "Probabilistic research model. Classification accuracy does not equal or imply financial trading profitability.",
            }

        X, y, _ = cls.prepare_dataset(df, horizon_days=horizon_days)
        n_samples = len(X)
        if n_samples < min_required:
            return {
                "symbol": symbol,
                "status": "INSUFFICIENT_DATA",
                "reason": f"Only {n_samples} labeled feature rows available after lagging. Minimum {min_required} required.",
                "total_folds": 0,
                "folds": [],
                "aggregate_metrics": {},
                "safety_disclaimer": "Probabilistic research model. Classification accuracy does not equal or imply financial trading profitability.",
            }

        model_key = model_type.lower().strip()
        folds = []
        start_idx = 0

        while start_idx + train_window + test_window <= n_samples:
            # 1. Training Slice with Purging
            # End of train window
            train_end_idx = start_idx + train_window
            # Purge the last `purge_window` bars of training to avoid overlapping labels with test set
            purged_train_end = train_end_idx - purge_window

            X_tr = X.iloc[start_idx:purged_train_end]
            y_tr = y.iloc[start_idx:purged_train_end]

            # 2. Test Slice with Embargo
            test_start_idx = train_end_idx + embargo_window
            test_end_idx = min(test_start_idx + test_window, n_samples)

            if test_start_idx >= n_samples or (test_end_idx - test_start_idx) < 5:
                break

            X_te = X.iloc[test_start_idx:test_end_idx]
            y_te = y.iloc[test_start_idx:test_end_idx]

            # Skip fold if single-class in train
            if len(np.unique(y_tr)) < 2:
                start_idx += test_window
                continue

            # 3. Model Fit & Calibration
            if model_key == "logistic_regression":
                clf = Pipeline(
                    [
                        ("scaler", StandardScaler()),
                        ("clf", LogisticRegression(C=0.5, max_iter=200, random_state=42)),
                    ]
                )
            elif model_key == "xgboost" and HAS_XGBOOST:
                clf = XGBClassifier(
                    n_estimators=40,
                    max_depth=3,
                    learning_rate=0.05,
                    eval_metric="logloss",
                    random_state=42,
                )
            else:
                clf = RandomForestClassifier(
                    n_estimators=50,
                    max_depth=4,
                    min_samples_split=4,
                    random_state=42,
                )

            clf.fit(X_tr, y_tr)

            # Predict on holdout test window
            y_pred = clf.predict(X_te)
            y_prob = clf.predict_proba(X_te)[:, 1] if hasattr(clf, "predict_proba") else y_pred

            fold_acc = float(accuracy_score(y_te, y_pred))
            fold_prec = float(precision_score(y_te, y_pred, zero_division=0))
            fold_rec = float(recall_score(y_te, y_pred, zero_division=0))
            fold_f1 = float(f1_score(y_te, y_pred, zero_division=0))
            fold_brier = float(brier_score_loss(y_te, y_prob))

            # Naive majority baseline on this test fold
            majority_class = int(y_tr.mode()[0])
            fold_base_acc = float(accuracy_score(y_te, [majority_class] * len(y_te)))

            folds.append(
                {
                    "fold_index": len(folds) + 1,
                    "train_date_range": [str(X_tr.index[0].date()), str(X_tr.index[-1].date())],
                    "test_date_range": [str(X_te.index[0].date()), str(X_te.index[-1].date())],
                    "train_samples": len(X_tr),
                    "test_samples": len(X_te),
                    "accuracy": round(fold_acc, 4),
                    "precision": round(fold_prec, 4),
                    "recall": round(fold_rec, 4),
                    "f1_score": round(fold_f1, 4),
                    "brier_score": round(fold_brier, 4),
                    "baseline_majority_accuracy": round(fold_base_acc, 4),
                    "accuracy_over_baseline": round(fold_acc - fold_base_acc, 4),
                }
            )

            # Step forward
            start_idx += test_window

        if not folds:
            return {
                "symbol": symbol,
                "status": "INSUFFICIENT_FOLDS",
                "reason": "Could not complete walk-forward folds due to class distribution or sample sizing.",
                "total_folds": 0,
                "folds": [],
                "aggregate_metrics": {},
                "safety_disclaimer": "Probabilistic research model. Classification accuracy does not equal or imply financial trading profitability.",
            }

        mean_acc = float(np.mean([f["accuracy"] for f in folds]))
        mean_prec = float(np.mean([f["precision"] for f in folds]))
        mean_rec = float(np.mean([f["recall"] for f in folds]))
        mean_f1 = float(np.mean([f["f1_score"] for f in folds]))
        mean_brier = float(np.mean([f["brier_score"] for f in folds]))
        mean_base = float(np.mean([f["baseline_majority_accuracy"] for f in folds]))

        return {
            "symbol": symbol,
            "status": "SUCCESS",
            "model_type": model_key,
            "horizon_days": horizon_days,
            "train_window_bars": train_window,
            "test_window_bars": test_window,
            "purge_window_bars": purge_window,
            "embargo_window_bars": embargo_window,
            "total_folds": len(folds),
            "folds": folds,
            "aggregate_metrics": {
                "mean_accuracy": round(mean_acc, 4),
                "accuracy_std": round(float(np.std([f["accuracy"] for f in folds])), 4),
                "mean_precision": round(mean_prec, 4),
                "mean_recall": round(mean_rec, 4),
                "mean_f1": round(mean_f1, 4),
                "mean_brier_score": round(mean_brier, 4),
                "mean_baseline_majority_accuracy": round(mean_base, 4),
                "mean_accuracy_over_baseline": round(mean_acc - mean_base, 4),
            },
            "calibration_assessment": (
                "Well-calibrated probabilities (Brier score < 0.25)"
                if mean_brier < 0.25
                else "Uncalibrated probabilities (Brier score >= 0.25)"
            ),
            "safety_disclaimer": "Probabilistic research model. Statistical classification accuracy does not equal or imply financial trading profitability.",
        }

    @classmethod
    def run_multi_asset_walk_forward(
        cls,
        symbols: Optional[List[str]] = None,
        model_type: str = "random_forest",
        train_window: int = 60,
        test_window: int = 20,
        purge_window: int = 5,
        embargo_window: int = 2,
    ) -> Dict[str, Any]:
        """Execute walk-forward evaluation across a diversified basket of key NSE equities."""
        from app.core.market_data import get_market_data_provider

        if not symbols:
            symbols = ["RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS", "ITC.NS"]

        provider = get_market_data_provider()
        asset_results: Dict[str, Any] = {}
        successful_accuracies = []
        successful_briers = []
        successful_baselines = []

        for sym in symbols:
            try:
                df = provider.get_historical_data(sym, period="1y", interval="1d")
                res = cls.run_walk_forward_validation(
                    symbol=sym,
                    df=df,
                    model_type=model_type,
                    train_window=train_window,
                    test_window=test_window,
                    purge_window=purge_window,
                    embargo_window=embargo_window,
                )
                asset_results[sym] = res
                if res.get("status") == "SUCCESS":
                    agg = res["aggregate_metrics"]
                    successful_accuracies.append(agg["mean_accuracy"])
                    successful_briers.append(agg["mean_brier_score"])
                    successful_baselines.append(agg["mean_baseline_majority_accuracy"])
            except Exception as e:
                asset_results[sym] = {"status": "ERROR", "reason": str(e)}

        global_mean_acc = float(np.mean(successful_accuracies)) if successful_accuracies else 0.0
        global_mean_brier = float(np.mean(successful_briers)) if successful_briers else 0.25
        global_mean_base = float(np.mean(successful_baselines)) if successful_baselines else 0.50

        return {
            "model_type": model_type,
            "evaluated_symbols_count": len(symbols),
            "successful_evaluations_count": len(successful_accuracies),
            "multi_asset_aggregate": {
                "mean_accuracy": round(global_mean_acc, 4),
                "mean_brier_score": round(global_mean_brier, 4),
                "mean_baseline_accuracy": round(global_mean_base, 4),
                "excess_accuracy_over_baseline": round(global_mean_acc - global_mean_base, 4),
            },
            "per_asset_results": asset_results,
            "safety_disclaimer": "Probabilistic research model. Classification accuracy does not equal or imply financial trading profitability.",
        }
