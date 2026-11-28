"""NEXTRADE AI - Groww Broker Integration Service (Phase 11.1 - READ-ONLY).

Implements the official Groww Python SDK (`growwapi`) for secure, read-only
broker integration:
- Authentication via API Key + Secret using `GrowwAPI.get_access_token()`
- Strict READ-ONLY policy: NO order placement, modification, or cancellation
- Anti-rapid-retry cooldown protection
- Clear tracking of authentication state, daily approvals, token expiration, and network errors
- Zero credential exposure in logs, exceptions, or payloads
- Zero mock substitution: explicitly reports unavailable/unconfigured status
"""

import os
import time
import base64
import json
import logging
from datetime import datetime, timezone, timedelta, time as dt_time
from typing import Dict, Any, Optional, List, Tuple, Union
import requests

from app.config import settings

logger = logging.getLogger(__name__)

# Try importing growwapi SDK components
try:
    from growwapi import GrowwAPI
    from growwapi.groww.client import (
        GrowwAPIException,
        GrowwAPIAuthenticationException,
        GrowwAPIAuthorisationException,
        GrowwAPIBadRequestException,
        GrowwAPINotFoundException,
        GrowwAPIRateLimitException,
        GrowwAPITimeoutException,
    )
    GROWW_SDK_AVAILABLE = True
except ImportError:
    GROWW_SDK_AVAILABLE = False
    GrowwAPI = None
    GrowwAPIException = Exception
    GrowwAPIAuthenticationException = Exception
    GrowwAPIAuthorisationException = Exception
    GrowwAPIBadRequestException = Exception
    GrowwAPINotFoundException = Exception
    GrowwAPIRateLimitException = Exception
    GrowwAPITimeoutException = Exception


def calculate_groww_token_expiry(
    token: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> datetime:
    """Calculate the exact token expiry respecting Groww's documented 6:00 AM IST daily expiry
    and any actual exp claim present in the token.

    Groww API access tokens expire daily at 06:00 AM IST (Indian Standard Time, UTC+5:30).
    - If created before 06:00 AM IST, the token expires at 06:00 AM IST on the same calendar day.
    - If created at or after 06:00 AM IST, the token expires at 06:00 AM IST on the next calendar day.
    - If the token itself is a JWT with an 'exp' claim, the effective expiry is min(jwt_exp, cutoff_utc).
    """
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    elif created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    ist = timezone(timedelta(hours=5, minutes=30))
    created_ist = created_at.astimezone(ist)

    # Groww documented cutoff: daily at 06:00 AM IST
    if created_ist.hour < 6:
        cutoff_ist = created_ist.replace(hour=6, minute=0, second=0, microsecond=0)
    else:
        cutoff_ist = (created_ist + timedelta(days=1)).replace(
            hour=6, minute=0, second=0, microsecond=0
        )

    cutoff_utc = cutoff_ist.astimezone(timezone.utc)

    # Inspect token for actual JWT exp claim
    if token and isinstance(token, str):
        try:
            parts = token.split(".")
            if len(parts) >= 2:
                payload_b64 = parts[1]
                padding = len(payload_b64) % 4
                if padding:
                    payload_b64 += "=" * (4 - padding)
                payload_bytes = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
                payload_data = json.loads(payload_bytes.decode("utf-8"))
                exp_val = payload_data.get("exp")
                if exp_val and isinstance(exp_val, (int, float)):
                    jwt_exp = datetime.fromtimestamp(exp_val, tz=timezone.utc)
                    return min(jwt_exp, cutoff_utc)
        except Exception:
            pass

    return cutoff_utc


class GrowwService:
    """Dedicated, secure, read-only service for Groww broker integration.

    Safety Guarantees:
    - Pure read-only integration: zero order placement, modification, or cancellation.
    - Zero automated live trading: live trading remains hard-disabled.
    - Zero database mutation: paper-trading databases remain completely untouched.
    - Zero credential exposure: secrets and tokens are never returned or logged.
    - Rapid-retry defense: throttles authentication calls with cooldown period.
    - No mock data: returns explicit UNAVAILABLE status instead of fabricated data.
    - Daily 6:00 AM IST token expiration strictly enforced.
    """

    AUTH_COOLDOWN_SECONDS: float = 5.0

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
    ):
        self._explicit_api_key = api_key
        self._explicit_api_secret = api_secret

        # Client & token state
        self._client: Optional[Any] = None
        self._access_token: Optional[str] = None
        self._token_created_at: Optional[datetime] = None
        self._token_expires_at: Optional[datetime] = None
        self._token_status: str = "NOT_AUTHENTICATED"
        self._last_error: Optional[str] = None
        self._last_auth_attempt_time: float = 0.0
        self._last_successful_auth: Optional[datetime] = None
        self._last_successful_portfolio_read: Optional[datetime] = None

    @property
    def api_key(self) -> Optional[str]:
        """Read API Key securely from settings or environment."""
        if self._explicit_api_key is not None:
            return self._explicit_api_key
        return (
            getattr(settings, "GROWW_API_KEY", None)
            or os.environ.get("GROWW_API_KEY")
        )

    @property
    def api_secret(self) -> Optional[str]:
        """Read API Secret securely from settings or environment."""
        if self._explicit_api_secret is not None:
            return self._explicit_api_secret
        return (
            getattr(settings, "GROWW_API_SECRET", None)
            or os.environ.get("GROWW_API_SECRET")
        )

    @property
    def is_configured(self) -> bool:
        """Check whether both credentials are provided without revealing them."""
        key = self.api_key
        sec = self.api_secret
        return bool(key and str(key).strip() and sec and str(sec).strip())

    @property
    def is_authenticated(self) -> bool:
        """Check whether an active, valid access token is held.

        Enforces Groww's documented 6:00 AM daily expiry and actual API exp claim.
        """
        if not self._access_token or not self._client:
            return False
        if self._token_status != "AUTHENTICATED":
            return False
        now_utc = datetime.now(timezone.utc)
        if self._token_expires_at and now_utc >= self._token_expires_at:
            self._token_status = "EXPIRED"
            self._client = None
            self._access_token = None
            return False
        return True

    def get_connection_status(self) -> Dict[str, Any]:
        """Return safe, sanitized connection status without exposing credentials."""
        masked_key = None
        key = self.api_key
        if key and len(key) >= 6:
            masked_key = f"{key[:2]}***{key[-2:]}"
        elif key:
            masked_key = "***"

        return {
            "broker": "GROWW",
            "integration_mode": "READ_ONLY",
            "sdk_available": GROWW_SDK_AVAILABLE,
            "is_configured": self.is_configured,
            "api_key_configured": bool(key and str(key).strip()),
            "api_secret_configured": bool(self.api_secret and str(self.api_secret).strip()),
            "masked_api_key": masked_key,
            "is_authenticated": self.is_authenticated,
            "token_status": self._token_status,
            "token_created_at": (
                self._token_created_at.isoformat() if self._token_created_at else None
            ),
            "token_expires_at": (
                self._token_expires_at.isoformat() if self._token_expires_at else None
            ),
            "last_successful_auth": (
                self._last_successful_auth.isoformat() if self._last_successful_auth else None
            ),
            "last_successful_portfolio_read": (
                self._last_successful_portfolio_read.isoformat()
                if self._last_successful_portfolio_read
                else None
            ),
            "last_error": self._last_error,
            "read_only_enforced": True,
            "order_placement_supported": False,
            "live_trading_active": False,
        }

    def authenticate(self, force_refresh: bool = False) -> Dict[str, Any]:
        """Authenticate with Groww using API Key + Secret via GrowwAPI.get_access_token().

        Enforces anti-rapid-retry cooldown and sanitizes all errors.
        """
        if not GROWW_SDK_AVAILABLE:
            self._token_status = "SDK_UNAVAILABLE"
            self._last_error = "growwapi library is not installed in the environment."
            return {
                "success": False,
                "status": self._token_status,
                "message": self._last_error,
            }

        if not self.is_configured:
            self._token_status = "CREDENTIALS_MISSING"
            self._last_error = (
                "Groww API credentials missing. Set GROWW_API_KEY and GROWW_API_SECRET in .env."
            )
            return {
                "success": False,
                "status": self._token_status,
                "message": self._last_error,
            }

        # Return cached session if still valid and refresh not forced
        if not force_refresh and self.is_authenticated:
            return {
                "success": True,
                "status": "AUTHENTICATED",
                "message": "Existing Groww session is active and valid.",
                "token_created_at": (
                    self._token_created_at.isoformat() if self._token_created_at else None
                ),
                "token_expires_at": (
                    self._token_expires_at.isoformat() if self._token_expires_at else None
                ),
            }

        # Anti-rapid-retry cooldown check
        now = time.time()
        elapsed = now - self._last_auth_attempt_time
        if elapsed < self.AUTH_COOLDOWN_SECONDS:
            remaining = self.AUTH_COOLDOWN_SECONDS - elapsed
            msg = (
                f"Authentication rate limit cooldown active. "
                f"Please wait {remaining:.1f}s before retrying."
            )
            return {
                "success": False,
                "status": "COOLDOWN_ACTIVE",
                "message": msg,
            }

        self._last_auth_attempt_time = now

        try:
            # Official SDK: GrowwAPI.get_access_token(api_key=key, secret=secret)
            token = GrowwAPI.get_access_token(
                api_key=self.api_key.strip(),
                secret=self.api_secret.strip(),
            )

            if not token:
                raise ValueError("Groww API returned an empty authentication token.")

            self._access_token = token
            self._client = GrowwAPI(token=token)
            self._token_created_at = datetime.now(timezone.utc)
            self._token_expires_at = calculate_groww_token_expiry(
                token=token, created_at=self._token_created_at
            )
            self._last_successful_auth = self._token_created_at
            self._token_status = "AUTHENTICATED"
            self._last_error = None

            logger.info("Successfully authenticated with Groww API in READ-ONLY mode.")
            return {
                "success": True,
                "status": "AUTHENTICATED",
                "message": "Successfully authenticated with Groww Trading API.",
                "token_created_at": self._token_created_at.isoformat(),
                "token_expires_at": self._token_expires_at.isoformat(),
            }

        except GrowwAPIAuthorisationException as e:
            # 403: Daily approval required or unauthorized
            self._client = None
            self._access_token = None
            self._token_expires_at = None
            self._token_status = "DAILY_APPROVAL_REQUIRED"
            self._last_error = (
                "Groww API Authorization Error (403): Daily API approval required. "
                "Groww requires daily authorization for trading API access. "
                "Please open your Groww mobile app or web platform and approve API access for today."
            )
            logger.warning("Groww authentication requires daily user approval (403).")
            return {
                "success": False,
                "status": self._token_status,
                "message": self._last_error,
            }

        except GrowwAPIAuthenticationException as e:
            # 401: Invalid API key or secret
            self._client = None
            self._access_token = None
            self._token_expires_at = None
            self._token_status = "AUTHENTICATION_FAILED"
            self._last_error = (
                "Groww API Authentication Failed (401): Invalid GROWW_API_KEY or GROWW_API_SECRET."
            )
            logger.error("Groww authentication failed with 401 Unauthorized.")
            return {
                "success": False,
                "status": self._token_status,
                "message": self._last_error,
            }

        except GrowwAPIRateLimitException as e:
            # 429: Rate limited
            self._token_status = "RATE_LIMITED"
            self._last_error = "Groww API Rate Limit Exceeded (429). Please try again later."
            return {
                "success": False,
                "status": self._token_status,
                "message": self._last_error,
            }

        except Exception as e:
            self._client = None
            self._access_token = None
            self._token_expires_at = None
            err_str = str(e)

            # Classify error safely without exposing raw payload
            if "Daily approval" in err_str or "approval" in err_str.lower():
                self._token_status = "DAILY_APPROVAL_REQUIRED"
                self._last_error = (
                    "Daily approval required. Please approve API access in your Groww account."
                )
            elif "401" in err_str or "unauthorized" in err_str.lower():
                self._token_status = "AUTHENTICATION_FAILED"
                self._last_error = "Invalid Groww API credentials provided."
            elif (
                isinstance(e, (requests.ConnectionError, requests.Timeout, OSError))
                or "connection" in err_str.lower()
                or "timeout" in err_str.lower()
                or "getaddrinfo" in err_str.lower()
                or "network" in err_str.lower()
            ):
                self._token_status = "NETWORK_ERROR"
                self._last_error = "Network failure connecting to api.groww.in."
            else:
                self._token_status = "API_ERROR"
                self._last_error = f"Groww API error: {err_str[:120]}"

            logger.error("Groww authentication failed: %s", self._last_error)
            return {
                "success": False,
                "status": self._token_status,
                "message": self._last_error,
            }

    def get_user_profile(self) -> Dict[str, Any]:
        """Retrieve live user profile from Groww (READ-ONLY)."""
        auth_res = self._ensure_authenticated()
        if not auth_res["success"]:
            return {
                "success": False,
                "status": auth_res["status"],
                "message": auth_res["message"],
                "is_live": False,
                "data": None,
            }

        try:
            profile = self._client.get_user_profile(timeout=10)
            # Map against Groww's official response schema:
            # vendor_user_id, ucc, nse_enabled, bse_enabled, ddpi_enabled, active_segments
            mapped_profile = {
                "vendor_user_id": profile.get("vendor_user_id") if isinstance(profile, dict) else None,
                "ucc": profile.get("ucc") if isinstance(profile, dict) else None,
                "nse_enabled": bool(profile.get("nse_enabled", False)) if isinstance(profile, dict) and profile.get("nse_enabled") is not None else None,
                "bse_enabled": bool(profile.get("bse_enabled", False)) if isinstance(profile, dict) and profile.get("bse_enabled") is not None else None,
                "ddpi_enabled": bool(profile.get("ddpi_enabled", False)) if isinstance(profile, dict) and profile.get("ddpi_enabled") is not None else None,
                "active_segments": profile.get("active_segments", []) if isinstance(profile, dict) and isinstance(profile.get("active_segments"), list) else [],
            }
            return {
                "success": True,
                "status": "SUCCESS",
                "source": "GROWW_BROKER_API",
                "is_live": True,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "data": mapped_profile,
            }
        except GrowwAPIAuthenticationException:
            self._token_status = "EXPIRED"
            self._client = None
            self._access_token = None
            self._last_error = "Groww access token has expired. Re-authentication required."
            return {
                "success": False,
                "status": "TOKEN_EXPIRED",
                "message": self._last_error,
                "is_live": False,
                "data": None,
            }
        except Exception as e:
            msg = f"Failed to retrieve Groww profile: {str(e)[:120]}"
            logger.error(msg)
            return {
                "success": False,
                "status": "API_ERROR",
                "message": msg,
                "is_live": False,
                "data": None,
            }

    def get_available_margin(self) -> Dict[str, Any]:
        """Fetch fresh live available margin and clear cash from Groww.

        Returns dictionary with clear_cash, currency, and freshness timestamp.
        """
        auth_res = self._ensure_authenticated()
        if not auth_res["success"]:
            return {
                "success": False,
                "status": auth_res["status"],
                "clear_cash": None,
                "message": f"Groww authentication failed: {auth_res['message']}",
                "retrieved_at_utc": None,
            }

        try:
            margin_info = self._client.get_available_margin_details()
            now_iso = datetime.now(timezone.utc).isoformat()
            if isinstance(margin_info, dict):
                clear_cash = float(margin_info.get("clear_cash", margin_info.get("cnc_balance_available", 0.0)))
                return {
                    "success": True,
                    "status": "SUCCESS",
                    "clear_cash": clear_cash,
                    "raw_margin_details": margin_info,
                    "retrieved_at_utc": now_iso,
                }
            return {
                "success": False,
                "status": "INVALID_RESPONSE",
                "clear_cash": None,
                "message": "Groww margin API returned non-dict response.",
                "retrieved_at_utc": now_iso,
            }
        except GrowwAPIAuthenticationException:
            self._token_status = "EXPIRED"
            self._client = None
            self._access_token = None
            self._last_error = "Groww access token has expired during margin check."
            return {
                "success": False,
                "status": "TOKEN_EXPIRED",
                "clear_cash": None,
                "message": self._last_error,
                "retrieved_at_utc": None,
            }
        except Exception as e:
            msg = f"Failed to retrieve Groww available margin: {str(e)[:120]}"
            logger.warning(msg)
            return {
                "success": False,
                "status": "API_ERROR",
                "clear_cash": None,
                "message": msg,
                "retrieved_at_utc": None,
            }

    @staticmethod
    def _normalize_holding(raw: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize raw holding dictionary to clean, standardized fields."""
        sym = raw.get("trading_symbol") or raw.get("tradingSymbol") or raw.get("symbol") or ""
        isin = raw.get("isin") or raw.get("ISIN") or ""
        qty = (
            raw.get("quantity")
            if raw.get("quantity") is not None
            else raw.get("net_quantity", raw.get("netQuantity", 0))
        )
        avg_p = (
            raw.get("average_price")
            if raw.get("average_price") is not None
            else raw.get("averagePrice", raw.get("avg_price", 0.0))
        )
        pledge_q = raw.get("pledge_quantity", raw.get("pledgeQuantity", 0.0))
        t1_q = raw.get("t1_quantity", raw.get("t1Quantity", 0.0))
        free_q = raw.get("demat_free_quantity", raw.get("dematFreeQuantity", raw.get("free_quantity", 0.0)))
        locked_q = raw.get("demat_locked_quantity", raw.get("dematLockedQuantity", 0.0))

        return {
            "trading_symbol": str(sym).strip(),
            "tradingSymbol": str(sym).strip(),
            "isin": str(isin).strip(),
            "quantity": float(qty or 0),
            "average_price": float(avg_p or 0.0),
            "averagePrice": float(avg_p or 0.0),
            "pledge_quantity": float(pledge_q or 0.0),
            "t1_quantity": float(t1_q or 0.0),
            "demat_free_quantity": float(free_q or 0.0),
            "demat_locked_quantity": float(locked_q or 0.0),
        }

    @staticmethod
    def _normalize_position(raw: Dict[str, Any], default_segment: Optional[str] = "CASH") -> Dict[str, Any]:
        """Normalize raw position dictionary to clean, standardized fields."""
        sym = raw.get("trading_symbol") or raw.get("tradingSymbol") or raw.get("symbol") or ""
        seg = raw.get("segment") or default_segment or "CASH"
        exch = raw.get("exchange") or "NSE"
        qty = (
            raw.get("quantity")
            if raw.get("quantity") is not None
            else raw.get("net_quantity", raw.get("netQuantity", raw.get("credit_quantity", 0)))
        )
        price = (
            raw.get("net_price")
            if raw.get("net_price") is not None
            else raw.get("netPrice", raw.get("average_price", raw.get("averagePrice", 0.0)))
        )
        realised = raw.get("realised_pnl", raw.get("realisedPnl", raw.get("realized_pnl", 0.0)))
        unrealised = raw.get("unrealised_pnl", raw.get("unrealisedPnl", raw.get("unrealized_pnl", 0.0)))

        return {
            "trading_symbol": str(sym).strip(),
            "tradingSymbol": str(sym).strip(),
            "segment": str(seg).strip(),
            "exchange": str(exch).strip(),
            "quantity": float(qty or 0),
            "average_price": float(price or 0.0),
            "net_price": float(price or 0.0),
            "realised_pnl": float(realised or 0.0),
            "unrealised_pnl": float(unrealised or 0.0),
        }

    def get_holdings(self) -> Dict[str, Any]:
        """Retrieve live demat equity holdings from Groww (READ-ONLY)."""
        auth_res = self._ensure_authenticated()
        if not auth_res["success"]:
            return {
                "success": False,
                "status": auth_res["status"],
                "message": auth_res["message"],
                "is_live": False,
                "holdings": [],
                "count": 0,
            }

        try:
            res = self._client.get_holdings_for_user(timeout=10)
            holdings_list = []
            if isinstance(res, dict):
                if "holdings" in res and isinstance(res["holdings"], list):
                    holdings_list = res["holdings"]
                elif "payload" in res and isinstance(res["payload"], dict):
                    holdings_list = res["payload"].get("holdings", [])
                elif "payload" in res and isinstance(res["payload"], list):
                    holdings_list = res["payload"]
                else:
                    holdings_list = res.get("holdings", [])
            elif isinstance(res, list):
                holdings_list = res

            normalized_holdings = [
                self._normalize_holding(h) for h in holdings_list if isinstance(h, dict)
            ]
            self._last_successful_portfolio_read = datetime.now(timezone.utc)
            return {
                "success": True,
                "status": "SUCCESS",
                "source": "GROWW_BROKER_API",
                "is_live": True,
                "retrieved_at_utc": self._last_successful_portfolio_read.isoformat(),
                "count": len(normalized_holdings),
                "holdings": normalized_holdings,
            }
        except GrowwAPIAuthenticationException:
            self._token_status = "EXPIRED"
            self._client = None
            self._access_token = None
            self._last_error = "Groww access token has expired. Re-authentication required."
            return {
                "success": False,
                "status": "TOKEN_EXPIRED",
                "message": self._last_error,
                "is_live": False,
                "holdings": [],
                "count": 0,
            }
        except Exception as e:
            msg = f"Failed to retrieve Groww holdings: {str(e)[:120]}"
            logger.error(msg)
            return {
                "success": False,
                "status": "API_ERROR",
                "message": msg,
                "is_live": False,
                "holdings": [],
                "count": 0,
            }

    def get_positions(self, segment: Optional[str] = "CASH") -> Dict[str, Any]:
        """Retrieve live trading positions from Groww (READ-ONLY)."""
        auth_res = self._ensure_authenticated()
        if not auth_res["success"]:
            return {
                "success": False,
                "status": auth_res["status"],
                "message": auth_res["message"],
                "is_live": False,
                "positions": [],
                "count": 0,
            }

        try:
            res = self._client.get_positions_for_user(segment=segment, timeout=10)
            positions_list = []
            if isinstance(res, dict):
                if "positions" in res and isinstance(res["positions"], list):
                    positions_list = res["positions"]
                elif "payload" in res and isinstance(res["payload"], dict):
                    positions_list = res["payload"].get("positions", [])
                elif "payload" in res and isinstance(res["payload"], list):
                    positions_list = res["payload"]
                else:
                    positions_list = res.get("positions", [])
            elif isinstance(res, list):
                positions_list = res

            normalized_positions = [
                self._normalize_position(p, default_segment=segment)
                for p in positions_list
                if isinstance(p, dict)
            ]
            self._last_successful_portfolio_read = datetime.now(timezone.utc)
            return {
                "success": True,
                "status": "SUCCESS",
                "source": "GROWW_BROKER_API",
                "is_live": True,
                "retrieved_at_utc": self._last_successful_portfolio_read.isoformat(),
                "count": len(normalized_positions),
                "positions": normalized_positions,
            }
        except GrowwAPIAuthenticationException:
            self._token_status = "EXPIRED"
            self._client = None
            self._access_token = None
            self._last_error = "Groww access token has expired. Re-authentication required."
            return {
                "success": False,
                "status": "TOKEN_EXPIRED",
                "message": self._last_error,
                "is_live": False,
                "positions": [],
                "count": 0,
            }
        except Exception as e:
            msg = f"Failed to retrieve Groww positions: {str(e)[:120]}"
            logger.error(msg)
            return {
                "success": False,
                "status": "API_ERROR",
                "message": msg,
                "is_live": False,
                "positions": [],
                "count": 0,
            }

    @staticmethod
    def get_market_session() -> str:
        """Determine Indian equity market session based on current IST time.

        Market schedule (Mon-Fri):
        - 09:00 - 09:15 IST: PRE_OPEN
        - 09:15 - 15:30 IST: REGULAR_TRADING
        - 15:30 - 16:00 IST: POST_CLOSE
        - Other times / Saturday / Sunday: CLOSED
        """
        ist = timezone(timedelta(hours=5, minutes=30))
        now_ist = datetime.now(timezone.utc).astimezone(ist)
        # Weekday: 0 = Monday, 6 = Sunday
        if now_ist.weekday() >= 5:
            return "CLOSED"

        t = now_ist.time()
        if dt_time(9, 0) <= t < dt_time(9, 15):
            return "PRE_OPEN"
        elif dt_time(9, 15) <= t < dt_time(15, 30):
            return "REGULAR_TRADING"
        elif dt_time(15, 30) <= t < dt_time(16, 0):
            return "POST_CLOSE"
        else:
            return "CLOSED"

    def get_quote(
        self,
        trading_symbol: str = "WIPRO",
        exchange: str = "NSE",
        segment: str = "CASH",
        timeout: int = 10,
    ) -> Dict[str, Any]:
        """Fetch market quote for an equity instrument via Groww API (READ-ONLY).

        Args:
            trading_symbol: Instrument trading symbol (e.g. WIPRO).
            exchange: Exchange identifier ('NSE' or 'BSE').
            segment: Segment identifier ('CASH' or 'FNO').
            timeout: Network request timeout in seconds.
        """
        auth_res = self._ensure_authenticated()
        session_type = self.get_market_session()
        now_utc = datetime.now(timezone.utc).isoformat()

        if not auth_res["success"]:
            return {
                "success": False,
                "status": auth_res["status"],
                "access_category": (
                    "AUTHENTICATION_FAILED"
                    if auth_res["status"] in ("AUTH_FAILED", "TOKEN_EXPIRED")
                    else "CREDENTIALS_MISSING"
                ),
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": None,
                "retrieved_at_utc": now_utc,
                "quote_timestamp": None,
                "message": auth_res["message"],
                "data": None,
            }

        t0 = time.perf_counter()
        try:
            res = self._client.get_quote(
                trading_symbol=trading_symbol,
                exchange=exchange,
                segment=segment,
                timeout=timeout,
            )
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)

            payload = res if isinstance(res, dict) else {}
            if "payload" in payload and isinstance(payload["payload"], dict):
                payload = payload["payload"]

            ohlc = payload.get("ohlc") if isinstance(payload.get("ohlc"), dict) else {}

            # Extract price fields
            last_price = (
                payload.get("last_price")
                if payload.get("last_price") is not None
                else payload.get("ltp")
            )
            if last_price is not None:
                try:
                    last_price = float(last_price)
                except (ValueError, TypeError):
                    last_price = None

            prev_close = (
                payload.get("previous_close")
                if payload.get("previous_close") is not None
                else (payload.get("prev_close") or ohlc.get("close"))
            )
            if prev_close is not None:
                try:
                    prev_close = float(prev_close)
                except (ValueError, TypeError):
                    prev_close = None

            day_open = (
                payload.get("open")
                if payload.get("open") is not None
                else (payload.get("day_open") or ohlc.get("open"))
            )
            if day_open is not None:
                try:
                    day_open = float(day_open)
                except (ValueError, TypeError):
                    day_open = None

            day_high = (
                payload.get("high")
                if payload.get("high") is not None
                else (payload.get("day_high") or ohlc.get("high"))
            )
            if day_high is not None:
                try:
                    day_high = float(day_high)
                except (ValueError, TypeError):
                    day_high = None

            day_low = (
                payload.get("low")
                if payload.get("low") is not None
                else (payload.get("day_low") or ohlc.get("low"))
            )
            if day_low is not None:
                try:
                    day_low = float(day_low)
                except (ValueError, TypeError):
                    day_low = None

            volume = payload.get("volume") or payload.get("total_traded_volume")
            if volume is not None:
                try:
                    volume = int(volume)
                except (ValueError, TypeError):
                    volume = None

            day_change = payload.get("day_change") or payload.get("change")
            if day_change is not None:
                try:
                    day_change = float(day_change)
                except (ValueError, TypeError):
                    day_change = None

            day_change_perc = (
                payload.get("day_change_perc")
                if payload.get("day_change_perc") is not None
                else (payload.get("change_percent") or payload.get("pChange"))
            )
            if day_change_perc is not None:
                try:
                    day_change_perc = float(day_change_perc)
                except (ValueError, TypeError):
                    day_change_perc = None

            quote_ts = (
                payload.get("timestamp")
                or payload.get("quote_timestamp")
                or payload.get("time")
                or payload.get("last_trade_time")
            )
            if isinstance(quote_ts, (int, float)):
                if quote_ts > 1e11:
                    quote_ts = datetime.fromtimestamp(quote_ts / 1000.0, tz=timezone.utc).isoformat()
                else:
                    quote_ts = datetime.fromtimestamp(quote_ts, tz=timezone.utc).isoformat()
            elif quote_ts is not None:
                quote_ts = str(quote_ts)

            is_live = (session_type == "REGULAR_TRADING")
            access_cat = "LIVE_QUOTE" if is_live else "MARKET_CLOSED_QUOTE"

            return {
                "success": True,
                "status": "SUCCESS",
                "access_category": access_cat,
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": is_live,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": quote_ts,
                "message": f"Successfully retrieved quote for {exchange}:{trading_symbol}",
                "data": {
                    "last_price": last_price,
                    "previous_close": prev_close,
                    "day_open": day_open,
                    "day_high": day_high,
                    "day_low": day_low,
                    "volume": volume,
                    "day_change": day_change,
                    "day_change_perc": day_change_perc,
                    "raw": payload,
                },
            }
        except GrowwAPIAuthorisationException as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            msg = f"Groww API 403 Forbidden: Market data permission or subscription required ({str(e)[:100]})."
            logger.warning(msg)
            return {
                "success": False,
                "status": "FORBIDDEN",
                "access_category": "SUBSCRIPTION_REQUIRED",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": None,
                "message": msg,
                "data": None,
            }
        except GrowwAPIAuthenticationException as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            self._token_status = "EXPIRED"
            self._client = None
            self._access_token = None
            self._last_error = "Groww access token has expired. Re-authentication required."
            return {
                "success": False,
                "status": "TOKEN_EXPIRED",
                "access_category": "AUTHENTICATION_FAILED",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": None,
                "message": self._last_error,
                "data": None,
            }
        except GrowwAPINotFoundException as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            msg = f"Groww API 404 Not Found: Endpoint or symbol {trading_symbol} on {exchange} not found."
            logger.warning(msg)
            return {
                "success": False,
                "status": "NOT_FOUND",
                "access_category": "UNSUPPORTED_API_METHOD_OR_SYMBOL",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": None,
                "message": msg,
                "data": None,
            }
        except GrowwAPIRateLimitException as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            msg = f"Groww API 429 Rate Limit Exceeded: {str(e)[:100]}"
            return {
                "success": False,
                "status": "RATE_LIMITED",
                "access_category": "RATE_LIMIT_EXCEEDED",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": None,
                "message": msg,
                "data": None,
            }
        except (GrowwAPITimeoutException, requests.exceptions.Timeout) as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            msg = f"Groww API Timeout: {str(e)[:100]}"
            return {
                "success": False,
                "status": "TIMEOUT",
                "access_category": "TIMEOUT",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": None,
                "message": msg,
                "data": None,
            }
        except GrowwAPIException as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            err_str = str(e).lower()
            if "403" in err_str or "unauthorized" in err_str or "forbidden" in err_str or "subscription" in err_str:
                cat = "SUBSCRIPTION_REQUIRED"
                stat = "FORBIDDEN"
            elif "404" in err_str or "not found" in err_str:
                cat = "UNSUPPORTED_API_METHOD_OR_SYMBOL"
                stat = "NOT_FOUND"
            elif "401" in err_str:
                cat = "AUTHENTICATION_FAILED"
                stat = "TOKEN_EXPIRED"
            else:
                cat = "API_ERROR"
                stat = "API_ERROR"
            msg = f"Groww API Exception: {str(e)[:120]}"
            return {
                "success": False,
                "status": stat,
                "access_category": cat,
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": None,
                "message": msg,
                "data": None,
            }
        except Exception as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            msg = f"Unexpected error retrieving Groww quote: {str(e)[:120]}"
            logger.error(msg)
            return {
                "success": False,
                "status": "API_ERROR",
                "access_category": "UNEXPECTED_ERROR",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "trading_symbol": trading_symbol,
                "exchange": exchange,
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "quote_timestamp": None,
                "message": msg,
                "data": None,
            }

    def get_ltp(
        self,
        exchange_trading_symbols: Any = ("NSE_WIPRO",),
        segment: str = "CASH",
        timeout: int = 10,
    ) -> Dict[str, Any]:
        """Fetch Last Traded Price (LTP) for instruments via Groww API (READ-ONLY)."""
        auth_res = self._ensure_authenticated()
        session_type = self.get_market_session()
        now_utc = datetime.now(timezone.utc).isoformat()

        if not auth_res["success"]:
            return {
                "success": False,
                "status": auth_res["status"],
                "access_category": (
                    "AUTHENTICATION_FAILED"
                    if auth_res["status"] in ("AUTH_FAILED", "TOKEN_EXPIRED")
                    else "CREDENTIALS_MISSING"
                ),
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "symbols": list(exchange_trading_symbols) if isinstance(exchange_trading_symbols, (list, tuple)) else [str(exchange_trading_symbols)],
                "segment": segment,
                "latency_ms": None,
                "retrieved_at_utc": now_utc,
                "message": auth_res["message"],
                "data": None,
            }

        t0 = time.perf_counter()
        try:
            if isinstance(exchange_trading_symbols, list):
                symbols_tuple = tuple(exchange_trading_symbols)
            elif isinstance(exchange_trading_symbols, str):
                symbols_tuple = (exchange_trading_symbols,)
            else:
                symbols_tuple = tuple(exchange_trading_symbols)

            res = self._client.get_ltp(
                exchange_trading_symbols=symbols_tuple,
                segment=segment,
                timeout=timeout,
            )
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            payload = res if isinstance(res, dict) else {}
            if "payload" in payload and isinstance(payload["payload"], dict):
                payload = payload["payload"]

            is_live = (session_type == "REGULAR_TRADING")
            return {
                "success": True,
                "status": "SUCCESS",
                "access_category": "LIVE_LTP" if is_live else "MARKET_CLOSED_LTP",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": is_live,
                "symbols": list(symbols_tuple),
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "message": f"Successfully retrieved LTP for {len(symbols_tuple)} symbols",
                "data": payload,
            }
        except GrowwAPIAuthorisationException as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            msg = f"Groww API 403 Forbidden: Market data permission or subscription required ({str(e)[:100]})."
            return {
                "success": False,
                "status": "FORBIDDEN",
                "access_category": "SUBSCRIPTION_REQUIRED",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "symbols": list(exchange_trading_symbols) if isinstance(exchange_trading_symbols, (list, tuple)) else [str(exchange_trading_symbols)],
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "message": msg,
                "data": None,
            }
        except GrowwAPIException as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            err_str = str(e).lower()
            if "403" in err_str or "unauthorized" in err_str or "forbidden" in err_str or "subscription" in err_str:
                cat = "SUBSCRIPTION_REQUIRED"
                stat = "FORBIDDEN"
            elif "404" in err_str or "not found" in err_str:
                cat = "UNSUPPORTED_API_METHOD_OR_SYMBOL"
                stat = "NOT_FOUND"
            elif "401" in err_str:
                cat = "AUTHENTICATION_FAILED"
                stat = "TOKEN_EXPIRED"
            else:
                cat = "API_ERROR"
                stat = "API_ERROR"
            msg = f"Groww API Exception: {str(e)[:120]}"
            return {
                "success": False,
                "status": stat,
                "access_category": cat,
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "symbols": list(exchange_trading_symbols) if isinstance(exchange_trading_symbols, (list, tuple)) else [str(exchange_trading_symbols)],
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "message": msg,
                "data": None,
            }
        except Exception as e:
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            msg = f"Failed to retrieve Groww LTP: {str(e)[:120]}"
            return {
                "success": False,
                "status": "API_ERROR",
                "access_category": "API_ERROR",
                "market_session": session_type,
                "source": "GROWW_BROKER_API",
                "is_live": False,
                "symbols": list(exchange_trading_symbols) if isinstance(exchange_trading_symbols, (list, tuple)) else [str(exchange_trading_symbols)],
                "segment": segment,
                "latency_ms": latency_ms,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "message": msg,
                "data": None,
            }

    def test_connection(self) -> Dict[str, Any]:
        """Safe connection test endpoint.

        1. Checks configuration state.
        2. Attempts authentication.
        3. Attempts profile retrieval on success.
        4. Reports structured diagnostics with zero secrets.
        """
        if not self.is_configured:
            return {
                "connected": False,
                "status": "CREDENTIALS_MISSING",
                "broker": "GROWW",
                "read_only": True,
                "message": (
                    "GROWW_API_KEY and GROWW_API_SECRET are not configured in your environment. "
                    "Configure them in .env to enable Groww read-only portfolio sync."
                ),
                "tested_at_utc": datetime.now(timezone.utc).isoformat(),
            }

        auth_res = self.authenticate(force_refresh=True)
        if not auth_res["success"]:
            return {
                "connected": False,
                "status": auth_res["status"],
                "broker": "GROWW",
                "read_only": True,
                "message": auth_res["message"],
                "tested_at_utc": datetime.now(timezone.utc).isoformat(),
            }

        profile_res = self.get_user_profile()
        user_name = None
        user_profile = None
        if profile_res["success"] and profile_res.get("data"):
            pdata = profile_res["data"]
            ucc_val = pdata.get("ucc")
            masked_ucc = f"{str(ucc_val)[:2]}****{str(ucc_val)[-2:]}" if ucc_val and len(str(ucc_val)) >= 4 else "Authenticated Client"
            user_profile = {
                **pdata,
                "ucc": masked_ucc,
                "vendor_user_id": f"{str(pdata.get('vendor_user_id'))[:4]}****" if pdata.get("vendor_user_id") else None,
            }
            user_name = masked_ucc

        return {
            "connected": True,
            "status": "CONNECTED",
            "broker": "GROWW",
            "read_only": True,
            "user_name": user_name,
            "user_profile": user_profile,
            "message": "Successfully established secure, read-only connection with Groww API.",
            "token_created_at": (
                self._token_created_at.isoformat() if self._token_created_at else None
            ),
            "token_expires_at": (
                self._token_expires_at.isoformat() if self._token_expires_at else None
            ),
            "tested_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    def _ensure_authenticated(self) -> Dict[str, Any]:
        """Internal helper to verify or acquire valid session."""
        if self.is_authenticated:
            return {"success": True, "status": "AUTHENTICATED", "message": "Session valid."}
        return self.authenticate(force_refresh=False)


# Global singleton instance for application use
groww_service = GrowwService()
