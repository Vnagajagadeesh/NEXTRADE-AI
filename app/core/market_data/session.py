"""NEXTRADE AI - Indian Market Session & Timezone Manager.

Provides NSE market hours awareness, session status, and timezone normalization.
- Market: National Stock Exchange of India (NSE)
- Timezone: Asia/Kolkata (IST = UTC+05:30)
- Trading Hours:
  - Pre-market: 09:00 - 09:15 IST
  - Regular Trading: 09:15 - 15:30 IST
  - Post-market / Closing: 15:30 - 16:00 IST
  - Closed: Weekends (Saturday & Sunday) and Outside Hours
"""

import datetime
from typing import Dict, Any, Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo  # type: ignore

IST_TZ = ZoneInfo("Asia/Kolkata")
UTC_TZ = datetime.timezone.utc

# Official National Stock Exchange of India (NSE) Calendar Metadata
NSE_CALENDAR_SOURCE: str = "https://www.nseindia.com/resources/exchange-communication-holidays (NSE Circular Ref No: 161/2025, Capital Market / Equity Trading Holidays for 2026)"
NSE_CALENDAR_VERIFICATION_DATE: str = "2026-11-22"

# Official NSE Equity Segment Trading Holidays for Calendar Year 2026 (Weekday Market Closures)
NSE_WEEKDAY_HOLIDAYS_2026: Dict[datetime.date, str] = {
    datetime.date(2026, 1, 15): "Maharashtra Municipal Corporation Election",
    datetime.date(2026, 1, 26): "Republic Day",
    datetime.date(2026, 3, 3): "Holi",
    datetime.date(2026, 3, 26): "Shri Ram Navami",
    datetime.date(2026, 3, 31): "Shri Mahavir Jayanti",
    datetime.date(2026, 4, 3): "Good Friday",
    datetime.date(2026, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti",
    datetime.date(2026, 5, 1): "Maharashtra Day",
    datetime.date(2026, 5, 28): "Bakri Id",
    datetime.date(2026, 6, 26): "Muharram",
    datetime.date(2026, 9, 14): "Ganesh Chaturthi",
    datetime.date(2026, 10, 2): "Mahatma Gandhi Jayanti",
    datetime.date(2026, 10, 20): "Dussehra",
    datetime.date(2026, 11, 10): "Diwali - Balipratipada",
    datetime.date(2026, 11, 24): "Prakash Gurpurb Sri Guru Nanak Dev (Gurunanak Jayanti)",
    datetime.date(2026, 12, 25): "Christmas",
}

# Holidays Falling on Weekends (Saturday / Sunday) in Calendar Year 2026
# (No separate weekday market closure)
NSE_WEEKEND_HOLIDAYS_2026: Dict[datetime.date, str] = {
    datetime.date(2026, 2, 15): "Mahashivratri (Sunday)",
    datetime.date(2026, 3, 21): "Id-Ul-Fitr / Ramadan Eid (Saturday)",
    datetime.date(2026, 8, 15): "Independence Day (Saturday)",
    datetime.date(2026, 11, 8): "Diwali - Laxmi Pujan (Sunday)",
}

# Complete union of all NSE holidays for calendar lookup
NSE_HOLIDAYS: Dict[datetime.date, str] = {
    **NSE_WEEKDAY_HOLIDAYS_2026,
    **NSE_WEEKEND_HOLIDAYS_2026,
}

# Special Trading Sessions (Festive Muhurat / Mock Sessions)
# These are non-regular sessions and must NOT count as ordinary observation sessions.
NSE_SPECIAL_SESSIONS: Dict[datetime.date, Dict[str, Any]] = {
    datetime.date(2026, 11, 8): {
        "name": "Diwali - Laxmi Pujan (Muhurat Trading)",
        "session_type": "MUHURAT_TRADING",
        "is_regular_trading_session": False,
        "start_time": datetime.time(18, 15),
        "end_time": datetime.time(19, 15),
        "description": "Special 1-hour festive token trading session. Non-regular trading session, excluded from ordinary observation counts.",
    }
}


class MarketSessionManager:
    """Manages NSE market sessions and calendar status."""

    @staticmethod
    def now_ist() -> datetime.datetime:
        """Current datetime in Indian Standard Time (IST)."""
        return datetime.datetime.now(IST_TZ)

    @staticmethod
    def now_utc() -> datetime.datetime:
        """Current datetime in UTC."""
        return datetime.datetime.now(UTC_TZ)

    @classmethod
    def get_market_session_status(
        cls, dt: Optional[datetime.datetime] = None
    ) -> Dict[str, Any]:
        """Determine whether the Indian equity market is currently OPEN, PRE-MARKET, or CLOSED.

        Parameters:
            dt: Optional datetime to evaluate (defaults to current time).

        Returns:
            Dict containing session status, current IST time, and session metadata.
        """
        if dt is None:
            now_ist = cls.now_ist()
        else:
            if dt.tzinfo is None:
                now_ist = dt.replace(tzinfo=IST_TZ)
            else:
                now_ist = dt.astimezone(IST_TZ)

        weekday = now_ist.weekday()  # Monday is 0, Sunday is 6
        is_weekend = weekday in (5, 6)

        current_time = now_ist.time()
        pre_market_start = datetime.time(9, 0)
        market_open = datetime.time(9, 15)
        market_close = datetime.time(15, 30)
        post_market_close = datetime.time(16, 0)

        current_date = now_ist.date()
        is_holiday = current_date in NSE_HOLIDAYS
        holiday_name = NSE_HOLIDAYS.get(current_date, "")
        is_special = current_date in NSE_SPECIAL_SESSIONS
        special_info = NSE_SPECIAL_SESSIONS.get(current_date, {})

        is_regular_session = False
        if is_special:
            start_t = special_info["start_time"]
            end_t = special_info["end_time"]
            if start_t <= current_time < end_t:
                status = "SPECIAL_SESSION_OPEN"
                reason = f"NSE Special Session Active: {special_info['name']} ({special_info.get('description', '')})"
                is_open = True
            else:
                status = "CLOSED"
                reason = f"Special Session Outside Active Hours: {special_info['name']} (Trading window: {start_t.strftime('%H:%M')} - {end_t.strftime('%H:%M')} IST)"
                is_open = False
        elif is_weekend:
            status = "CLOSED"
            reason = "WEEKEND (NSE trading is closed on Saturday & Sunday)"
            is_open = False
        elif is_holiday:
            status = "CLOSED"
            reason = f"NSE MARKET HOLIDAY ({holiday_name})"
            is_open = False
        elif pre_market_start <= current_time < market_open:
            status = "PRE_MARKET"
            reason = "NSE Pre-Market Session (Order collection & price discovery: 09:00 - 09:15 IST)"
            is_open = False
        elif market_open <= current_time < market_close:
            status = "REGULAR_OPEN"
            reason = "NSE Regular Trading Session Active (09:15 - 15:30 IST)"
            is_open = True
            is_regular_session = True
        elif market_close <= current_time < post_market_close:
            status = "POST_MARKET"
            reason = "NSE Post-Market / Closing Session (15:30 - 16:00 IST)"
            is_open = False
        else:
            status = "CLOSED"
            reason = "Outside Regular NSE Trading Hours (Market opens 09:15 IST on next business day)"
            is_open = False

        # Calculate next market open time
        next_open = cls._calculate_next_open(now_ist)

        return {
            "is_open": is_open,
            "status": status,
            "is_regular_session": is_regular_session,
            "reason": reason,
            "current_time_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "current_time_utc": now_ist.astimezone(UTC_TZ).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "exchange": "NSE",
            "timezone": "Asia/Kolkata (UTC+05:30)",
            "regular_hours": "09:15 - 15:30 IST (Mon-Fri)",
            "calendar_source": NSE_CALENDAR_SOURCE,
            "calendar_verification_date": NSE_CALENDAR_VERIFICATION_DATE,
            "next_market_open_ist": next_open.strftime("%Y-%m-%d %H:%M:%S IST"),
        }

    @classmethod
    def _calculate_next_open(cls, current_ist: datetime.datetime) -> datetime.datetime:
        """Compute the next regular market open datetime (09:15 IST)."""
        target = current_ist.replace(hour=9, minute=15, second=0, microsecond=0)

        # If today is a weekday, not a holiday, and current time is before 09:15, open is today
        if current_ist.weekday() < 5 and current_ist.date() not in NSE_HOLIDAYS and current_ist.time() < datetime.time(9, 15):
            return target

        # Otherwise advance to next business day
        days_to_add = 1
        candidate = target + datetime.timedelta(days=days_to_add)
        while candidate.weekday() in (5, 6) or candidate.date() in NSE_HOLIDAYS:  # skip weekends and holidays
            days_to_add += 1
            candidate = target + datetime.timedelta(days=days_to_add)

        return candidate
