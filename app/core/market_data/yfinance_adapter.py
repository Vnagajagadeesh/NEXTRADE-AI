"""NEXTRADE AI - Yahoo Finance Market Data Adapter.

Retrieves historical data and quotes for NSE stocks using yfinance.
Transparently declares limitations:
- 15-minute delayed quotes.
- Non-commercial, research & personal education use only.
- Gracefully falls back to MockMarketDataProvider if network is unavailable or requests fail.
"""

import logging
import time
import datetime
from typing import Dict, Any, Optional
import pandas as pd
import yfinance as yf

from app.core.market_data.base import MarketDataProvider
from app.core.market_data.mock_adapter import MockMarketDataProvider
from app.core.market_data.validator import MarketDataValidator
from app.core.market_data.session import IST_TZ

logger = logging.getLogger(__name__)


class YFinanceAdapter(MarketDataProvider):
    """Yahoo Finance adapter with caching, outage tracking, and offline fallback."""

    def __init__(self, cache_ttl: int = 300, clock_skew_tolerance: float = 0.0):
        self._cache_ttl = cache_ttl
        # Explicit clock skew tolerance (seconds) for provider server clock differences.
        # Default is 0.0s (strictly reject any future timestamp).
        # Any source timestamp where source_epoch > (fetch_epoch + clock_skew_tolerance) is strictly rejected.
        self._clock_skew_tolerance = float(clock_skew_tolerance)
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._quote_cache: Dict[str, Dict[str, Any]] = {}
        self._fallback_provider = MockMarketDataProvider()
        self._outages_count: int = 0
        self._last_outage_reason: Optional[str] = None
        self._last_successful_fetch: Optional[float] = None

    @property
    def is_eod_finalized(self) -> bool:
        """Yahoo Finance does not certify official EOD closing settlement finalization."""
        return False

    @property
    def has_finalization_evidence(self) -> bool:
        """Yahoo Finance does not provide official NSE Bhavcopy or exchange closing auction proof."""
        return False

    def get_eod_finalization_evidence(
        self,
        target_date: Optional[datetime.date] = None,
        symbols: Optional[list] = None,
    ) -> Dict[str, Any]:
        """Return explicit diagnostic declaring lack of official exchange settlement finalization evidence.
        
        Yahoo Finance is a delayed vendor feed (~15m delay) and cannot supply certified Bhavcopy
        settlement records or cryptographic exchange clearance digests.
        """
        sym_list = symbols or []
        return {
            "target_date": target_date,
            "is_finalized": False,
            "has_evidence": False,
            "evidence_source": "YFinanceAdapter",
            "symbols_evidence": {sym: False for sym in sym_list},
            "rejection_reason": (
                "Yahoo Finance is an external delayed vendor feed (~15m delay) intended for research "
                "and paper simulation. It does not provide official NSE Bhavcopy clearing evidence or "
                "certified volume-weighted closing auction settlement proof."
            ),
        }

    @staticmethod
    def _format_human_age(age_seconds: float) -> str:
        """Format seconds into readable age string."""
        if age_seconds < 0:
            return "UNKNOWN_AGE"
        if age_seconds < 60:
            return f"{int(age_seconds)}s"
        if age_seconds < 3600:
            return f"{int(age_seconds // 60)}m {int(age_seconds % 60)}s"
        if age_seconds < 86400:
            return f"{int(age_seconds // 3600)}h {int((age_seconds % 3600) // 60)}m"
        return f"{int(age_seconds // 86400)}d {int((age_seconds % 86400) // 3600)}h"

    def _normalize_symbol(self, symbol: str) -> str:
        s = symbol.strip().upper()
        if s.startswith("^"):
            return s
        if not s.endswith(".NS") and not s.endswith(".BO"):
            s = f"{s}.NS"
        return s

    def get_latest_price(self, symbol: str) -> float:
        norm_sym = self._normalize_symbol(symbol)
        now = time.time()

        # Check cache
        if norm_sym in self._cache:
            entry = self._cache[norm_sym]
            if now - entry["timestamp"] < self._cache_ttl:
                return entry["price"]

        try:
            ticker = yf.Ticker(norm_sym)
            fast_info = getattr(ticker, "fast_info", None)
            price = None
            if fast_info:
                price = getattr(fast_info, "last_price", None)

            if price is None or price <= 0:
                hist = ticker.history(period="1d", interval="1d", timeout=2.0)
                if not hist.empty:
                    price = float(hist["Close"].iloc[-1])

            if price and price > 0:
                price = round(float(price), 2)
                self._cache[norm_sym] = {"price": price, "timestamp": now}
                self._last_successful_fetch = now
                return price
        except Exception as e:
            self._outages_count += 1
            self._last_outage_reason = str(e)
            logger.warning(f"yfinance failed for {norm_sym} ({e}). Falling back to simulated feed.")

        return self._fallback_provider.get_latest_price(norm_sym)

    def get_historical_data(
        self,
        symbol: str,
        period: str = "1mo",
        interval: str = "1d",
    ) -> pd.DataFrame:
        norm_sym = self._normalize_symbol(symbol)
        try:
            ticker = yf.Ticker(norm_sym)
            df = ticker.history(period=period, interval=interval, timeout=2.5)
            if not df.empty and len(df) >= 5:
                # Ensure correct column names
                cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
                clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(df[cols], symbol=norm_sym)
                if audit["is_valid"] and not clean_df.empty:
                    self._last_successful_fetch = time.time()
                    clean_df.attrs["is_synthetic_fallback"] = False
                    clean_df.attrs["data_source"] = "YAHOO_FINANCE_DELAYED"
                    clean_df.attrs["is_live_price"] = False
                    return clean_df
        except Exception as e:
            self._outages_count += 1
            self._last_outage_reason = str(e)
            logger.warning(f"yfinance history failed for {norm_sym} ({e}). Falling back to simulated data.")

        fallback_df = self._fallback_provider.get_historical_data(norm_sym, period=period, interval=interval)
        fallback_df.attrs["is_synthetic_fallback"] = True
        fallback_df.attrs["data_source"] = "SYNTHETIC_FALLBACK"
        fallback_df.attrs["is_live_price"] = False
        return fallback_df

    def get_market_quote(self, symbol: str) -> Dict[str, Any]:
        norm_sym = self._normalize_symbol(symbol)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        now_ist = datetime.datetime.now(IST_TZ)
        fetch_epoch = time.time()
        fetch_iso = now_utc.isoformat()
        fetch_ist_str = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")

        # ── 1. Cache Integrity Check ──
        if norm_sym in self._quote_cache:
            entry = self._quote_cache[norm_sym]
            cached_at = entry.get("cached_at", 0.0)
            if (fetch_epoch - cached_at) < self._cache_ttl:
                cached_quote = entry["quote"].copy()
                source_epoch = entry.get("source_epoch")
                timestamp_type = entry.get("timestamp_type", "UNVERIFIED_SOURCE")
                is_bar_complete = entry.get("is_bar_complete", True)

                # Dynamically recompute true data age from original source timestamp on every cache read
                if source_epoch and source_epoch > 0:
                    cached_raw_age = fetch_epoch - source_epoch
                    if cached_raw_age < 0:
                        cached_is_future = True
                        cached_age = round(cached_raw_age, 1)
                        cached_age_human = f"FUTURE_DATED ({-cached_raw_age:.1f}s in future)"
                    else:
                        cached_is_future = False
                        cached_age = round(cached_raw_age, 1)
                        cached_age_human = self._format_human_age(cached_age)
                else:
                    cached_is_future = False
                    cached_age = -1.0
                    cached_age_human = "UNKNOWN_AGE"

                cached_quote["data_age_seconds"] = cached_age
                cached_quote["data_age_human"] = cached_age_human
                cached_quote["fetch_timestamp_utc"] = fetch_iso
                cached_quote["fetch_timestamp_ist"] = fetch_ist_str
                cached_quote["is_from_cache"] = True

                # Market session & freshness threshold re-evaluation on cache hit
                from app.core.market_data.session import MarketSessionManager
                session_status = MarketSessionManager.get_market_session_status(now_ist)
                is_market_open = session_status.get("is_open", False)
                session_label = session_status.get("status", "CLOSED")

                if cached_is_future or (source_epoch and source_epoch > (fetch_epoch + self._clock_skew_tolerance)):
                    cached_quote["is_stale"] = True
                    cached_quote["is_eligible_for_observation"] = False
                    skew = (source_epoch - fetch_epoch) if source_epoch else 0.0
                    cached_quote["staleness_reason"] = f"Future-dated cached source timestamp detected ({skew:.1f}s ahead of local fetch time)"
                    cached_quote["feed_status"] = "STALE_DATA_DETECTED"
                elif not is_market_open:
                    cached_quote["is_stale"] = True
                    cached_quote["is_eligible_for_observation"] = False
                    cached_quote["feed_status"] = "MARKET_CLOSED_OFFLINE_QUOTE"
                    cached_quote["staleness_reason"] = f"Market is currently {session_label}. Quote represents closing price."
                elif source_epoch is None or timestamp_type == "UNVERIFIED_SOURCE":
                    cached_quote["is_stale"] = True
                    cached_quote["is_eligible_for_observation"] = False
                    cached_quote["staleness_reason"] = "Missing source exchange timestamp: Trustworthy source timestamp evidence unavailable from provider"
                elif timestamp_type == "INTRADAY_BAR" and not is_bar_complete:
                    cached_quote["is_stale"] = True
                    cached_quote["is_eligible_for_observation"] = False
                    cached_quote["staleness_reason"] = "Incomplete/forming intraday candle bar"
                elif cached_age > 1800:
                    # Stale cached quote rejection
                    cached_quote["is_stale"] = True
                    cached_quote["is_eligible_for_observation"] = False
                    cached_quote["staleness_reason"] = (
                        f"Cached quote exceeded 30-minute freshness threshold ({cached_age_human} old)"
                    )
                    cached_quote["feed_status"] = "STALE_DATA_DETECTED"
                else:
                    cached_quote["is_stale"] = False
                    cached_quote["is_eligible_for_observation"] = True
                    cached_quote["staleness_reason"] = None
                    cached_quote["feed_status"] = "ONLINE_EXTERNAL_DELAYED"

                return cached_quote

        # ── 2. Live / External Quote Fetch ──
        try:
            ticker = yf.Ticker(norm_sym)
            fast_info = getattr(ticker, "fast_info", None)
            last_price = None
            prev_close = None

            if fast_info:
                last_price = getattr(fast_info, "last_price", None)
                prev_close = getattr(fast_info, "previous_close", None)

            if last_price is None or last_price <= 0:
                hist = ticker.history(period="1d", interval="1d", timeout=2.5)
                if not hist.empty:
                    last_price = float(hist["Close"].iloc[-1])
                    prev_close = float(hist["Open"].iloc[-1])

            if last_price and last_price > 0:
                last_price = round(float(last_price), 2)
                prev_close = round(float(prev_close), 2) if prev_close else last_price
                change = round(last_price - prev_close, 2)
                change_pct = round((change / prev_close) * 100, 2) if prev_close > 0 else 0.0

                # ── Timestamp Provenance Separation ──
                source_epoch: Optional[float] = None
                timestamp_type: str = "UNVERIFIED_SOURCE"
                is_bar_complete: bool = True
                bar_interval_seconds: Optional[int] = None

                # Step 2a: Check if provider genuinely supplies an exchange quote timestamp
                # Inspect fast_info or ticker.info
                quote_ts = None
                if fast_info:
                    quote_ts = getattr(fast_info, "regular_market_time", None)

                if quote_ts is None:
                    try:
                        ticker_info = getattr(ticker, "info", {})
                        if isinstance(ticker_info, dict):
                            quote_ts = ticker_info.get("regularMarketTime")
                    except Exception:
                        quote_ts = None

                if quote_ts is not None and isinstance(quote_ts, (int, float)) and float(quote_ts) > 0:
                    q_epoch = float(quote_ts)
                    # Record quote timestamp (future anomalies beyond 86400s ignored as invalid)
                    if q_epoch <= (fetch_epoch + 86400):
                        source_epoch = q_epoch
                        timestamp_type = "EXCHANGE_QUOTE"
                        is_bar_complete = True
                        bar_interval_seconds = None

                # Step 2b: If no direct quote timestamp, inspect intraday 1m bar
                if source_epoch is None:
                    try:
                        hist_1m = ticker.history(period="1d", interval="1m", timeout=2.5)
                        if not hist_1m.empty:
                            last_bar_ts = hist_1m.index[-1]
                            bar_epoch = last_bar_ts.to_pydatetime().timestamp()
                            source_epoch = bar_epoch
                            timestamp_type = "INTRADAY_BAR"
                            bar_interval_seconds = 60  # 1-minute bar interval
                            # Verify bar completeness: 1m bar starting at bar_epoch completes at bar_epoch + 60s
                            is_bar_complete = fetch_epoch >= (bar_epoch + 60)
                    except Exception:
                        pass

                # Calculate data age from genuine source timestamp (never local fetch time)
                if source_epoch is not None:
                    source_dt_utc = datetime.datetime.fromtimestamp(source_epoch, tz=datetime.timezone.utc)
                    source_dt_ist = datetime.datetime.fromtimestamp(source_epoch, tz=IST_TZ)
                    source_iso = source_dt_utc.isoformat()
                    source_ist_str = source_dt_ist.strftime("%Y-%m-%d %H:%M:%S IST")
                    raw_age = fetch_epoch - source_epoch
                    if raw_age < 0:
                        is_future_dated = True
                        data_age_seconds = round(raw_age, 1)
                        age_human = f"FUTURE_DATED ({-raw_age:.1f}s in future)"
                    else:
                        is_future_dated = False
                        data_age_seconds = round(raw_age, 1)
                        age_human = self._format_human_age(data_age_seconds)
                else:
                    source_iso = None
                    source_ist_str = None
                    data_age_seconds = -1.0
                    age_human = "UNKNOWN_AGE"
                    is_future_dated = False

                # ── Market Session Awareness ──
                from app.core.market_data.session import MarketSessionManager
                session_status = MarketSessionManager.get_market_session_status(now_ist)
                is_market_open = session_status.get("is_open", False)
                session_label = session_status.get("status", "CLOSED")

                # ── Staleness & Observation Eligibility Evaluation ──
                is_stale = False
                staleness_reason: Optional[str] = None

                if last_price <= 0:
                    is_stale = True
                    staleness_reason = f"Invalid quote price (₹{last_price})"
                elif source_epoch is None:
                    is_stale = True
                    staleness_reason = "Missing source exchange timestamp: Trustworthy source timestamp evidence unavailable from provider"
                elif is_future_dated or source_epoch > (fetch_epoch + self._clock_skew_tolerance):
                    is_stale = True
                    skew_sec = source_epoch - fetch_epoch
                    staleness_reason = f"Future-dated source timestamp detected ({source_ist_str}, {skew_sec:.1f}s ahead of local fetch time)"
                elif timestamp_type == "INTRADAY_BAR" and not is_bar_complete:
                    is_stale = True
                    staleness_reason = "Incomplete/forming intraday candle bar"
                elif is_market_open and data_age_seconds > 1800:
                    is_stale = True
                    staleness_reason = f"Quote is {age_human} old during open market hours (exceeds 30-minute staleness limit)"
                elif not is_market_open:
                    is_stale = True
                    staleness_reason = f"Market is currently {session_label}. Quote represents closing price ({source_ist_str or 'unknown'})."

                is_eligible = (
                    (not is_stale)
                    and (not is_future_dated)
                    and (last_price > 0)
                    and (source_epoch is not None)
                    and is_market_open
                    and is_bar_complete
                )

                self._last_successful_fetch = fetch_epoch
                quote = {
                    "symbol": norm_sym,
                    "latest_price": last_price,
                    "change": change,
                    "change_percent": change_pct,
                    "high": round(float(getattr(fast_info, "day_high", last_price * 1.01)), 2) if fast_info else last_price * 1.01,
                    "low": round(float(getattr(fast_info, "day_low", last_price * 0.99)), 2) if fast_info else last_price * 0.99,
                    "volume": int(getattr(fast_info, "three_month_average_volume", 500000)) if fast_info else 500000,
                    "source": "YFINANCE_NSE",
                    "classification": "EXTERNAL_DELAYED_15MIN",
                    "is_simulated": False,
                    "is_eligible_for_observation": is_eligible,
                    "delay_minutes": 15,
                    "timestamp_type": timestamp_type,
                    "bar_interval_seconds": bar_interval_seconds,
                    "is_bar_complete": is_bar_complete,
                    "source_timestamp_utc": source_iso,
                    "source_timestamp_ist": source_ist_str,
                    "fetch_timestamp_utc": fetch_iso,
                    "fetch_timestamp_ist": fetch_ist_str,
                    "timestamp_utc": source_iso,
                    "timestamp_ist": source_ist_str,
                    "data_age_seconds": round(data_age_seconds, 1),
                    "data_age_human": age_human,
                    "is_stale": is_stale,
                    "staleness_reason": staleness_reason,
                    "is_from_cache": False,
                    "feed_status": (
                        "ONLINE_EXTERNAL_DELAYED"
                        if not is_stale
                        else ("MARKET_CLOSED_OFFLINE_QUOTE" if not is_market_open else "STALE_DATA_DETECTED")
                    ),
                    "disclaimer": "Market data via Yahoo Finance. Exchange quotes are typically delayed 15 minutes. Permitted for non-commercial research & education.",
                }

                # Store quote in cache
                self._quote_cache[norm_sym] = {
                    "quote": quote.copy(),
                    "source_epoch": source_epoch,
                    "timestamp_type": timestamp_type,
                    "is_bar_complete": is_bar_complete,
                    "cached_at": fetch_epoch,
                }
                return quote
        except Exception as e:
            self._outages_count += 1
            self._last_outage_reason = str(e)
            logger.warning(f"yfinance quote failed for {norm_sym} ({e}). Transparent fallback active.")

        fallback_quote = self._fallback_provider.get_market_quote(norm_sym)
        fallback_quote["source"] = "SYNTHETIC_FALLBACK"
        fallback_quote["classification"] = "SYNTHETIC_FALLBACK"
        fallback_quote["is_simulated"] = True
        fallback_quote["is_eligible_for_observation"] = False
        fallback_quote["timestamp_type"] = "SYNTHETIC_FALLBACK"
        fallback_quote["feed_status"] = "OUTAGE_FALLBACK_ACTIVE"
        fallback_quote["fallback_reason"] = self._last_outage_reason
        fallback_quote["fetch_timestamp_utc"] = fetch_iso
        fallback_quote["fetch_timestamp_ist"] = fetch_ist_str
        fallback_quote["delay_minutes"] = 0
        fallback_quote["is_stale"] = True
        fallback_quote["staleness_reason"] = f"External feed outage ({self._last_outage_reason}). Synthetic fallback active."
        fallback_quote["disclaimer"] += " (Notice: YFinance external connection unavailable; transparent synthetic fallback engaged)"
        return fallback_quote

    def get_feed_health(self) -> Dict[str, Any]:
        """Return operational health and outage diagnostics."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        is_healthy = self._outages_count == 0 or (self._last_successful_fetch is not None and (time.time() - self._last_successful_fetch < 600))
        return {
            "provider_name": "YFinanceAdapter",
            "feed_type": "EXTERNAL_DELAYED_15MIN",
            "classification": "EXTERNAL_DELAYED_15MIN" if is_healthy else "SYNTHETIC_FALLBACK",
            "is_external": True,
            "is_connected": is_healthy,
            "is_observation_eligible": is_healthy,
            "total_outages_detected": self._outages_count,
            "last_outage_reason": self._last_outage_reason,
            "last_successful_fetch_utc": (
                datetime.datetime.fromtimestamp(self._last_successful_fetch, tz=datetime.timezone.utc).isoformat()
                if self._last_successful_fetch
                else None
            ),
            "last_checked_utc": now_iso,
            "status": "HEALTHY_EXTERNAL" if is_healthy else "DEGRADED_USING_FALLBACK",
            "is_eod_finalization_supported": False,
            "has_finalization_evidence": False,
            "finalization_limitation": "Yahoo Finance delayed feed does not provide official NSE Bhavcopy clearing evidence.",
            "disclaimer": "External feed uses Yahoo Finance with ~15 minute exchange delay. Outages are logged transparently. Uncertified for official EOD settlement finalization.",
        }

