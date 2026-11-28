"""NEXTRADE AI - NSE Market Hours & Holiday Calendar Service.

Enforces strict Indian market session rules for NSE Equity Cash segment:
- Continuous trading session: Monday through Friday, 09:15 to 15:30 IST.
- Rejection of orders on Saturdays, Sundays, and official NSE trading holidays.
- Rejection of pre-market (09:00 - 09:08) or post-close execution attempts.
"""

from datetime import datetime, date, time as dt_time, timezone, timedelta
from typing import Tuple, Optional, Set

# Indian Standard Time (UTC+5:30)
IST = timezone(timedelta(hours=5, minutes=30))

# Official NSE Equity Trading Holidays for 2026 (YYYY-MM-DD)
NSE_HOLIDAYS_2026: Set[date] = {
    date(2026, 1, 26),  # Republic Day
    date(2026, 2, 17),  # Mahashivratri
    date(2026, 3, 3),   # Holi
    date(2026, 3, 20),  # Id-Ul-Fitr (Ramzan Id)
    date(2026, 4, 3),   # Good Friday
    date(2026, 4, 14),  # Dr. Baba Saheb Ambedkar Jayanti
    date(2026, 5, 1),   # Maharashtra Day
    date(2026, 5, 27),  # Bakri Id / Eid ul-Adha
    date(2026, 6, 26),  # Muharram
    date(2026, 8, 15),  # Independence Day (Saturday)
    date(2026, 10, 2),  # Mahatma Gandhi Jayanti
    date(2026, 10, 20), # Dussehra
    date(2026, 11, 8),  # Diwali Laxmi Pujan (Standard session closed, Muhurat separate)
    date(2026, 11, 10), # Diwali Balipratipada
    date(2026, 11, 24), # Gurunanak Jayanti
    date(2026, 12, 25), # Christmas
}

# Continuous cash trading window: 09:15:00 to 15:30:00 IST
PRE_OPEN_TIME = dt_time(9, 0, 0)
MARKET_OPEN_TIME = dt_time(9, 15, 0)
MARKET_CLOSE_TIME = dt_time(15, 30, 0)
SPECIAL_SESSIONS_2026: Set[date] = {
    date(2026, 11, 8),  # Diwali Muhurat Trading
}


def get_market_calendar_status(dt_override: Optional[datetime] = None) -> dict:
    """Return structured NSE calendar status (Phase 56): PRE_MARKET, MARKET_OPEN, MARKET_CLOSED, SPECIAL_SESSION, HOLIDAY, or UNKNOWN."""
    if dt_override is not None:
        dt_utc = dt_override.replace(tzinfo=timezone.utc) if dt_override.tzinfo is None else dt_override
        now_ist = dt_utc.astimezone(IST)
    else:
        now_ist = datetime.now(timezone.utc).astimezone(IST)

    today = now_ist.date()
    cur_t = now_ist.time()
    calendar_outdated = today.year > 2026

    # Approximate monthly expiry check (last Thursday of month)
    next_week = today + timedelta(days=7)
    is_monthly_expiry = (now_ist.weekday() == 3 and next_week.month != today.month)

    if calendar_outdated:
        status = "UNKNOWN"
        reason = f"NSE holiday calendar is verified for 2026 only; {today.year} calendar requires update."
        is_trading_day = now_ist.weekday() < 5
    elif today in SPECIAL_SESSIONS_2026:
        status = "SPECIAL_SESSION"
        reason = f"{today.isoformat()} is a special NSE trading session (e.g. Muhurat)."
        is_trading_day = True
    elif now_ist.weekday() >= 5:
        status = "MARKET_CLOSED"
        reason = "Weekend (Saturday/Sunday)."
        is_trading_day = False
    elif today in NSE_HOLIDAYS_2026:
        status = "HOLIDAY"
        reason = f"{today.isoformat()} is an official NSE 2026 holiday."
        is_trading_day = False
    elif PRE_OPEN_TIME <= cur_t < MARKET_OPEN_TIME:
        status = "PRE_MARKET"
        reason = "NSE pre-open session (09:00–09:15 IST)."
        is_trading_day = True
    elif MARKET_OPEN_TIME <= cur_t <= MARKET_CLOSE_TIME:
        status = "MARKET_OPEN"
        reason = "NSE continuous cash session open (09:15–15:30 IST)."
        is_trading_day = True
    else:
        status = "MARKET_CLOSED"
        reason = "Outside continuous trading hours (09:15–15:30 IST)."
        is_trading_day = True

    return {
        "status": status,
        "is_trading_day": is_trading_day,
        "is_monthly_expiry_day": is_monthly_expiry,
        "calendar_year_covered": 2026,
        "calendar_outdated": calendar_outdated,
        "ist_timestamp": now_ist.isoformat(),
        "reason": reason,
    }


def is_nse_market_open(dt_override: Optional[datetime] = None) -> Tuple[bool, str]:
    """Check if the NSE Cash continuous trading market is currently open.
    
    Args:
        dt_override: Optional datetime for deterministic testing. If naive, assumed UTC.
        
    Returns:
        Tuple of (is_open: bool, reason_or_status: str)
    """
    if dt_override is not None:
        if dt_override.tzinfo is None:
            dt_utc = dt_override.replace(tzinfo=timezone.utc)
        else:
            dt_utc = dt_override
        now_ist = dt_utc.astimezone(IST)
    else:
        now_ist = datetime.now(timezone.utc).astimezone(IST)

    today = now_ist.date()
    current_time = now_ist.time()

    # 1. Weekend Check (0 = Monday, ..., 5 = Saturday, 6 = Sunday)
    weekday = now_ist.weekday()
    if weekday == 5:
        return False, "NSE Cash market is closed today (Saturday weekend)."
    if weekday == 6:
        return False, "NSE Cash market is closed today (Sunday weekend)."

    # 2. Exchange Holiday Check
    if today in NSE_HOLIDAYS_2026:
        return False, f"NSE Cash market is closed today ({today.strftime('%Y-%m-%d')} is an official exchange holiday)."

    # 3. Time Window Check (09:15 - 15:30 IST)
    if current_time < MARKET_OPEN_TIME:
        return (
            False,
            f"NSE Cash market is not open yet. Current IST time is {current_time.strftime('%H:%M:%S')}. "
            f"Continuous trading session opens at {MARKET_OPEN_TIME.strftime('%H:%M:%S')} IST.",
        )

    if current_time > MARKET_CLOSE_TIME:
        return (
            False,
            f"NSE Cash market is closed for the day. Current IST time is {current_time.strftime('%H:%M:%S')}. "
            f"Continuous trading session closed at {MARKET_CLOSE_TIME.strftime('%H:%M:%S')} IST.",
        )

    return True, f"NSE Cash market is OPEN (Current IST: {current_time.strftime('%H:%M:%S')})."
