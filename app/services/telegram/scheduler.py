"""NEXTRADE AI - Telegram Automated Notification Scheduler & Event Dispatcher.

Enforces strict Asia/Kolkata schedule:
- 08:45 AM IST: Pre-market intelligence
- 09:20 AM IST: Opening market assessment
- 09:35 AM - 03:25 PM IST: Market hours opportunity scanner & price triggers
- 03:35 PM IST: Market closing report
- 06:00 PM IST: Fundamental, news, and research summary

Integrates with NotificationDeduplicator to prevent repetitive messages and respect user pause state.
"""

import asyncio
import logging
from datetime import datetime, timezone, time as dt_time
from typing import Optional, Dict, Any, List
from zoneinfo import ZoneInfo

from app.config import settings
from app.services.telegram.client import TelegramClient
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.core.research.market_intelligence import market_intelligence_engine
from app.core.research.decision_engine import decision_engine
from app.core.research.stock_research import stock_research_engine
from app.core.research.position_calculator import PositionSizingEngine
from app.core.broker.groww_service import groww_service
from app.core.broker.market_hours import NSE_HOLIDAYS_2026, is_nse_market_open

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")


class TelegramScheduler:
    """Manages scheduled research reports and event-driven market alerts."""

    def __init__(
        self,
        client: Optional[TelegramClient] = None,
        deduplicator: Optional[NotificationDeduplicator] = None,
    ):
        self.client = client or TelegramClient()
        self.dedup = deduplicator or NotificationDeduplicator()
        self._completed_daily_slots: set[str] = set()
        last_slot = self.dedup.get_state("last_completed_slot")
        if last_slot:
            self._completed_daily_slots.add(last_slot)
        self._last_evaluated_regime: Optional[str] = self.dedup.get_state("last_evaluated_regime")

    def get_current_ist_time(self) -> datetime:
        """Return current time in Asia/Kolkata timezone."""
        return datetime.now(IST)

    PRIORITY_LEVELS = ("CRITICAL", "HIGH", "NORMAL", "LOW", "INFORMATIONAL")

    async def broadcast(
        self,
        text: str,
        notification_type: str,
        symbol: Optional[str] = None,
        context_key: str = "GLOBAL",
        is_critical: bool = False,
        cooldown_seconds: Optional[int] = None,
        priority: str = "NORMAL",
    ) -> int:
        """Broadcast message to all authorized Telegram chats with priority & deduplication."""
        if priority not in self.PRIORITY_LEVELS:
            priority = "NORMAL"
        effective_critical = is_critical or (priority == "CRITICAL")
        authorized_chats = settings.authorized_telegram_chat_ids
        if not authorized_chats:
            logger.debug("No authorized Telegram chat IDs configured. Broadcast skipped.")
            return 0

        sent_count = 0
        for chat_id in authorized_chats:
            if not self.dedup.should_send(
                notification_type=notification_type,
                symbol=symbol,
                context_key=f"{chat_id}:{context_key}",
                cooldown_seconds=cooldown_seconds,
                is_critical=effective_critical,
            ):
                continue

            resp = await self.client.send_message(chat_id=chat_id, text=text)
            status = "SENT" if resp.get("ok") else "FAILED"
            err = resp.get("error")

            self.dedup.record_notification(
                notification_type=notification_type,
                symbol=symbol,
                title=f"{notification_type} Alert",
                context_key=f"{chat_id}:{context_key}",
                recipient_chat_id=str(chat_id),
                status=status,
                error_message=err,
            )

            if status == "SENT":
                sent_count += 1

        return sent_count

    async def run_pre_market_report(self) -> int:
        """08:45 AM IST: Pre-market intelligence."""
        logger.info("Executing Pre-Market Intelligence broadcast.")
        intel = market_intelligence_engine.get_market_intelligence()
        text = "🌅 <b>PRE-MARKET INTELLIGENCE (08:45 AM IST)</b>\n" + TelegramFormatter.format_market_intelligence(intel)
        today_key = self.get_current_ist_time().strftime("%Y-%m-%d")
        return await self.broadcast(
            text=text,
            notification_type="PRE_MARKET",
            context_key=f"pre_market_{today_key}",
            cooldown_seconds=86400,
        )

    async def run_opening_assessment(self) -> int:
        """09:20 AM IST: Opening market assessment."""
        logger.info("Executing Opening Market Assessment broadcast.")
        intel = market_intelligence_engine.get_market_intelligence()
        text = "🔔 <b>OPENING MARKET ASSESSMENT (09:20 AM IST)</b>\n" + TelegramFormatter.format_market_intelligence(intel)
        today_key = self.get_current_ist_time().strftime("%Y-%m-%d")
        return await self.broadcast(
            text=text,
            notification_type="OPENING",
            context_key=f"opening_{today_key}",
            cooldown_seconds=86400,
        )

    async def run_market_hours_scan(self) -> int:
        """Scan liquid universe during market hours and alert on qualified opportunities."""
        # 1. Check for Market Regime Change
        intel = market_intelligence_engine.get_market_intelligence()
        current_regime = intel.get("regime", "UNKNOWN")
        if self._last_evaluated_regime and current_regime != self._last_evaluated_regime:
            regime_alert = TelegramFormatter.format_event_alert(
                "REGIME_CHANGE",
                {
                    "message": f"Market regime transitioned from {self._last_evaluated_regime} to {current_regime}. Adjusting risk tolerance accordingly.",
                },
            )
            await self.broadcast(
                text=regime_alert,
                notification_type="REGIME_CHANGE",
                context_key=f"regime_{current_regime}",
                is_critical=True,
                cooldown_seconds=7200,
            )
        self._last_evaluated_regime = current_regime
        self.dedup.set_state("last_evaluated_regime", str(current_regime))

        # 2. Rejection of delayed or stale data for BUY setups
        if intel.get("data_quality") == "DEGRADED_NO_BENCHMARK":
            logger.warning("Stale/degraded market data detected. Suppressing opportunity alerts.")
            return 0

        # 3. Scan opportunities (Never dispatch actionable BUY alerts on delayed/stale prices)
        opportunities = decision_engine.scan_universe()
        buy_setups = [
            op for op in opportunities
            if op.get("decision") == "BUY" and bool(op.get("is_live_price", False))
        ]
        alerts_sent = 0

        for setup in buy_setups[:3]:  # Top 3 at most
            sym = setup.get("symbol", "")
            # Sizing with ₹500 cap
            plan = PositionSizingEngine.calculate_trade_plan(
                symbol=sym,
                entry_price=setup.get("entry_price", setup.get("current_price", 0.0)),
                stop_loss=setup.get("stop_loss", 0.0),
                target_1=setup.get("target_1", 0.0),
                target_2=setup.get("target_2", 0.0),
            )
            rec_text = "⚡ <b>HIGH-CONVICTION OPPORTUNITY DETECTED</b>\n" + TelegramFormatter.format_recommendation(setup, plan)
            today_str = self.get_current_ist_time().strftime("%Y-%m-%d")
            sent = await self.broadcast(
                text=rec_text,
                notification_type="SIGNAL",
                symbol=sym,
                context_key=f"{sym}_BUY_{today_str}",
                cooldown_seconds=14400,  # 4-hour cooldown per symbol
            )
            alerts_sent += sent

        # 4. Grouped Watchlist Movement & Volume Alerts (research-only, skips quiet hours)
        if not self.dedup.is_quiet_hours(self.get_current_ist_time()):
            alerts_sent += await self.run_watchlist_alerts()

        return alerts_sent

    async def run_watchlist_alerts(self, watchlist_entries: Optional[List[Dict[str, Any]]] = None) -> int:
        """Send a single grouped research alert for significant watchlist moves or volume spikes."""
        from app.core.research.watchlist_manager import WatchlistManager

        entries = watchlist_entries if watchlist_entries is not None else WatchlistManager(self.dedup).monitor_watchlist()
        flagged = [e for e in entries if e.get("alerts") and "DATA_UNAVAILABLE" not in e["alerts"]]
        if not flagged:
            return 0

        now_ist = self.get_current_ist_time()
        today_str = now_ist.strftime("%Y-%m-%d")
        lines = [
            "📡 <b>WATCHLIST MARKET INTELLIGENCE ALERT</b>",
            "━━━━━━━━━━━━━━━━━━━",
            "<i>Status: RESEARCH ONLY (Not an actionable BUY/SELL order)</i>\n",
        ]
        for item in flagged[:5]:
            cmp_val = item.get("current_price")
            cmp_str = f"₹{cmp_val:,.2f}" if cmp_val else "UNAVAILABLE"
            qual = "LIVE" if item.get("is_live_price") else "DELAYED/RESEARCH ONLY"
            src = item.get("data_source", "yfinance")
            alerts_str = ", ".join(item["alerts"])
            lines.append(
                f"• <b>{item['symbol']}</b> | {cmp_str} <i>[{qual}]</i>\n"
                f"  Trend: {item.get('trend', 'UNKNOWN')} | Trigger: <b>{alerts_str}</b>\n"
                f"  Source: {src} | Risk: Verify live depth in Groww before any decision."
            )

        lines.append(f"\n🕒 <i>Evaluated: {now_ist.strftime('%Y-%m-%d %H:%M IST')}</i>")
        return await self.broadcast(
            text="\n".join(lines),
            notification_type="WATCHLIST_ALERT",
            context_key=f"wl_grouped_{today_str}_{now_ist.hour}",
            cooldown_seconds=3600,
        )

    async def run_market_closing_report(self) -> int:
        """03:35 PM IST: Market closing report."""
        logger.info("Executing Market Closing Report broadcast.")
        intel = market_intelligence_engine.get_market_intelligence()
        text = "🏁 <b>MARKET CLOSING REPORT (03:35 PM IST)</b>\n" + TelegramFormatter.format_market_intelligence(intel)
        today_key = self.get_current_ist_time().strftime("%Y-%m-%d")
        return await self.broadcast(
            text=text,
            notification_type="CLOSING",
            context_key=f"closing_{today_key}",
            cooldown_seconds=86400,
        )

    async def run_evening_research_summary(self) -> int:
        """06:00 PM IST: Fundamental, sector, event, and research summary."""
        logger.info("Executing Evening Research Summary broadcast.")
        intel = market_intelligence_engine.get_market_intelligence()
        opportunities = decision_engine.scan_universe()
        top_qual = sorted(opportunities, key=lambda x: x.get("composite_score", 0.0), reverse=True)

        sectors = intel.get("sector_rankings") or []
        sec_lines = [
            f"• {s['sector']}: <b>{s['strength']}</b> ({s['average_return_20d']:+.2f}%)"
            for s in sectors[:3]
            if s.get("average_return_20d") is not None
        ]
        sec_block = ("\n\n🏭 <b>Sector Leaders (20d):</b>\n" + "\n".join(sec_lines)) if sec_lines else ""

        text = (
            "🌆 <b>EVENING QUANTITATIVE RESEARCH SUMMARY (06:00 PM IST)</b>\n"
            + TelegramFormatter.format_top_stocks(top_qual, market_regime=intel.get("regime", "UNKNOWN"))
            + sec_block
        )
        today_key = self.get_current_ist_time().strftime("%Y-%m-%d")
        return await self.broadcast(
            text=text,
            notification_type="EVENING",
            context_key=f"evening_{today_key}",
            cooldown_seconds=86400,
        )

    async def check_and_run_schedule(self) -> Optional[str]:
        """Check current IST time and trigger corresponding schedule slot if due."""
        now = self.get_current_ist_time()
        today = now.date()
        today_str = now.strftime("%Y-%m-%d")
        cur_time = now.time()

        # Check for weekends (Saturday=5, Sunday=6) and official NSE holidays
        is_weekday = now.weekday() < 5
        is_holiday = today in NSE_HOLIDAYS_2026
        is_trading_day = is_weekday and not is_holiday

        # Slot 1: 08:45 AM - 09:00 AM (Pre-Market)
        if dt_time(8, 45) <= cur_time < dt_time(9, 0):
            slot = f"PRE_MARKET_{today_str}"
            if slot not in self._completed_daily_slots:
                if is_holiday:
                    text = (
                        f"🏖️ <b>NSE EXCHANGE HOLIDAY NOTICE ({today_str})</b>\n\n"
                        f"The National Stock Exchange of India (NSE) Cash market is closed today for an official trading holiday.\n"
                        f"Continuous trading sessions and opportunity alerts are suspended until the next regular trading day."
                    )
                    await self.broadcast(
                        text=text,
                        notification_type="HOLIDAY",
                        context_key=f"holiday_{today_str}",
                        cooldown_seconds=86400,
                    )
                elif is_weekday:
                    await self.run_pre_market_report()
                self._completed_daily_slots.add(slot)
                self.dedup.set_state("last_completed_slot", slot)
                return "HOLIDAY" if is_holiday else ("PRE_MARKET" if is_weekday else None)

        # Slot 2: 09:20 AM - 09:35 AM (Opening Assessment - Trading days only)
        elif is_trading_day and dt_time(9, 20) <= cur_time < dt_time(9, 35):
            slot = f"OPENING_{today_str}"
            if slot not in self._completed_daily_slots:
                await self.run_opening_assessment()
                self._completed_daily_slots.add(slot)
                self.dedup.set_state("last_completed_slot", slot)
                return "OPENING"

        # Slot 3: Market Hours (09:35 AM - 03:25 PM - Trading days only)
        elif is_trading_day and dt_time(9, 35) <= cur_time < dt_time(15, 25):
            # Run opportunity scan periodically
            slot = f"MARKET_SCAN_{today_str}_{cur_time.hour}_{cur_time.minute // 30}"
            if slot not in self._completed_daily_slots:
                await self.run_market_hours_scan()
                self._completed_daily_slots.add(slot)
                self.dedup.set_state("last_completed_slot", slot)
                return "MARKET_SCAN"

        # Slot 4: 03:35 PM - 03:55 PM (Closing Report - Trading days only)
        elif is_trading_day and dt_time(15, 35) <= cur_time < dt_time(15, 55):
            slot = f"CLOSING_{today_str}"
            if slot not in self._completed_daily_slots:
                await self.run_market_closing_report()
                self._completed_daily_slots.add(slot)
                self.dedup.set_state("last_completed_slot", slot)
                return "CLOSING"

        # Slot 5: 06:00 PM - 06:30 PM (Evening Research Summary - Trading days only)
        elif is_trading_day and dt_time(18, 0) <= cur_time < dt_time(18, 30):
            slot = f"EVENING_{today_str}"
            if slot not in self._completed_daily_slots:
                await self.run_evening_research_summary()
                self._completed_daily_slots.add(slot)
                self.dedup.set_state("last_completed_slot", slot)
                return "EVENING"

        return None
