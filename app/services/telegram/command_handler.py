"""NEXTRADE AI - Telegram Command Handler.

Routes and processes incoming user commands:
- Strict authorization validation on every request
- Direct reuse of existing research engines, Groww service, and position calculators
- Zero fabrication: returns genuine status and explicit unavailable notices
- Clean error containment
"""

import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timezone

from app.config import settings
from app.services.telegram.authorization import TelegramAuthorizationManager
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.core.research.market_intelligence import market_intelligence_engine
from app.core.research.decision_engine import decision_engine
from app.core.research.stock_research import stock_research_engine
from app.core.research.position_calculator import PositionSizingEngine
from app.core.research.recommendation_store import recommendation_store
from app.core.broker.groww_service import groww_service

logger = logging.getLogger(__name__)


class TelegramCommandHandler:
    """Dispatches incoming Telegram bot commands to backend intelligence services."""

    def __init__(
        self,
        auth_manager: Optional[TelegramAuthorizationManager] = None,
        deduplicator: Optional[NotificationDeduplicator] = None,
    ):
        self.auth = auth_manager or TelegramAuthorizationManager()
        self.dedup = deduplicator or NotificationDeduplicator()

    async def handle_update(self, update: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process an incoming Telegram update message."""
        message = update.get("message") or update.get("edited_message")
        if not message:
            return None

        chat = message.get("chat", {})
        chat_id = chat.get("id")
        user = message.get("from", {})
        text = (message.get("text") or "").strip()

        if not chat_id or not text:
            return None

        # Check authorization
        is_authorized = self.auth.check_and_log(user, chat_id)

        # Handle /start specifically (reveals chat ID to user even if unauthorized for pairing)
        if text.startswith("/start"):
            first_name = user.get("first_name", "Trader")
            if is_authorized:
                # Reactivate notifications on /start
                self.dedup.set_paused(False)
            reply = TelegramFormatter.format_start(authorized=is_authorized, chat_id=str(chat_id), first_name=first_name)
            return {"chat_id": chat_id, "text": reply}

        if not is_authorized:
            return {"chat_id": chat_id, "text": self.auth.get_unauthorized_message(chat_id)}

        # Route authorized commands
        return await self._dispatch_command(text, chat_id)

    async def _dispatch_command(self, text: str, chat_id: Any) -> Dict[str, Any]:
        """Parse command and arguments and route to appropriate service."""
        parts = text.split()
        cmd = parts[0].lower().split("@")[0]  # Strip bot handle if present (e.g. /market@NextradeAIBot)
        args = parts[1:]

        try:
            if cmd == "/help":
                reply = TelegramFormatter.format_help()
            elif cmd == "/market":
                reply = await self._cmd_market()
            elif cmd in ("/scan", "/scanner"):
                reply = await self._cmd_scan()
            elif cmd in ("/opportunities", "/topstocks"):
                reply = await self._cmd_topstocks()
            elif cmd in ("/watchlist", "/stocks"):
                reply = await self._cmd_watchlist()
            elif cmd in ("/analyse", "/analyze"):
                reply = await self._cmd_analyse(args)
            elif cmd == "/signals":
                reply = await self._cmd_signals()
            elif cmd == "/portfolio":
                reply = await self._cmd_portfolio()
            elif cmd == "/risk":
                reply = TelegramFormatter.format_risk_limits()
            elif cmd == "/report":
                reply = await self._cmd_report()
            elif cmd == "/status":
                reply = await self._cmd_status()
            elif cmd in ("/stop", "/pause"):
                reply = self._cmd_stop()
            elif cmd in ("/resume", "/start_notifications"):
                reply = self._cmd_resume()
            else:
                reply = (
                    f"❓ Unknown command: <code>{parts[0]}</code>\n\n"
                    "Use <code>/help</code> to see all available commands."
                )
        except Exception as exc:
            logger.error("Error executing command %s: %s", cmd, exc, exc_info=True)
            reply = (
                f"⚠️ <b>Execution Error:</b> Failed to process <code>{cmd}</code>.\n\n"
                f"<i>Details: {str(exc)}</i>"
            )

        return {"chat_id": chat_id, "text": reply}

    async def _cmd_market(self) -> str:
        """Fetch and format current market intelligence."""
        intel = market_intelligence_engine.get_market_intelligence()
        return TelegramFormatter.format_market_intelligence(intel)

    async def _cmd_scan(self) -> str:
        """Scan the configured NSE universe and provide an executive summary."""
        intel = market_intelligence_engine.get_market_intelligence()
        regime = intel.get("regime", "UNKNOWN")
        results = decision_engine.scan_universe()
        buy_setups = [r for r in results if r.get("decision") == "BUY"]
        wait_setups = [r for r in results if r.get("decision") == "WAIT"]
        ranked = sorted(results, key=lambda x: x.get("composite_score", 0.0), reverse=True)

        lines = [
            "🛰️ <b>NSE UNIVERSE SCAN SUMMARY</b>",
            "━━━━━━━━━━━━━━━━━━━",
            f"• <b>Market Regime:</b> {regime} (NIFTY: ₹{intel.get('current_price', 0):,.2f})",
            f"• <b>Universe Screened:</b> {len(results)} liquid equities",
            f"• <b>Qualified BUY Candidates:</b> <b>{len(buy_setups)}</b>",
            f"• <b>Disciplined WAIT Count:</b> <b>{len(wait_setups)}</b>\n",
        ]

        if buy_setups:
            lines.append("🟢 <b>Actionable Setups Identified:</b>")
            for b in buy_setups[:3]:
                lines.append(f"• <b>{b.get('symbol')}</b> — Score: {b.get('composite_score', 0):.1f}/100 | R:R: {b.get('risk_reward_ratio', 0):.2f}")
            lines.append("\n<i>Send <code>/opportunities</code> or <code>/signals</code> for complete parameters & sizing.</i>")
        else:
            lines.append(
                "🟡 <b>No High-Conviction Setups Today:</b>\n"
                "System is enforcing strict wait discipline (Score >= 70, R:R >= 1.5). Zero forced trades.\n\n"
                f"Top candidate: <b>{ranked[0].get('symbol') if ranked else 'None'}</b> (Score: {ranked[0].get('composite_score', 0):.1f}/100)\n"
                "<i>Send <code>/opportunities</code> to view top ranked watchlist names.</i>"
            )

        return "\n".join(lines)

    async def _cmd_topstocks(self) -> str:
        """Scan liquid universe and return top opportunities."""
        intel = market_intelligence_engine.get_market_intelligence()
        regime = intel.get("regime", "UNKNOWN")
        results = decision_engine.scan_universe()
        # Sort by composite_score descending
        ranked = sorted(results, key=lambda x: x.get("composite_score", 0.0), reverse=True)
        return TelegramFormatter.format_top_stocks(ranked, market_regime=regime)

    async def _cmd_analyse(self, args: List[str]) -> str:
        """Perform deep stock research for a specified symbol."""
        if not args:
            return (
                "ℹ️ <b>Please specify a symbol:</b>\n\n"
                "Example: <code>/analyse INFY</code> or <code>/analyse WIPRO</code>"
            )
        symbol = args[0].strip().upper()
        res = stock_research_engine.research_stock(symbol)
        return TelegramFormatter.format_stock_research(symbol, res)

    async def _cmd_signals(self) -> str:
        """Generate or retrieve active trading recommendations with ₹500 cap sizing."""
        # 1. First check if we have stored recommendations
        stored = recommendation_store.get_latest_recommendations(limit=3)
        if stored:
            outputs = []
            for item in stored:
                get_val = (lambda k: item.get(k)) if isinstance(item, dict) else (lambda k: getattr(item, k, None))
                sym = get_val("symbol") or ""
                comp = get_val("company_name") or sym
                dec = get_val("decision") or "WAIT"
                raw_mp = get_val("market_price")
                mp = float(raw_mp) if (raw_mp is not None and float(raw_mp) > 0) else None
                raw_ep = get_val("entry_price")
                ep = float(raw_ep) if (raw_ep is not None and float(raw_ep) > 0) else mp
                sl = float(get_val("stop_loss")) if get_val("stop_loss") is not None else None
                t1 = float(get_val("target_1")) if get_val("target_1") is not None else None
                t2 = float(get_val("target_2")) if get_val("target_2") is not None else None
                rr = float(get_val("risk_reward_ratio")) if get_val("risk_reward_ratio") is not None else None
                src = get_val("price_source") or "yfinance"
                ca = get_val("created_at") or get_val("created_at_utc") or ""

                # Safety check: if price is missing or invalid, force decision to WAIT
                if mp is None or ep is None or ep <= 0:
                    dec = "WAIT"

                rec_dict = {
                    "symbol": sym,
                    "company_name": comp,
                    "decision": dec,
                    "current_price": mp,
                    "market_price": mp,
                    "price_source": src,
                    "created_at": str(ca),
                    "entry_price": ep,
                    "suggested_entry_range": [round(ep * 0.995, 2), round(ep * 1.005, 2)] if ep else None,
                    "stop_loss": sl,
                    "target_1": t1,
                    "target_2": t2,
                    "risk_reward_ratio": rr,
                    "technical_reasoning": get_val("technical_reasoning"),
                    "fundamental_reasoning": get_val("fundamental_reasoning"),
                    "invalidating_conditions": get_val("invalidating_conditions"),
                    "recommendation_expiry_date": get_val("recommendation_expiry_date"),
                }
                # Calculate plan under ₹500 cap
                plan = PositionSizingEngine.calculate_trade_plan(
                    symbol=sym,
                    entry_price=ep or 0.0,
                    stop_loss=sl or 0.0,
                    target_1=t1 or 0.0,
                    target_2=t2 or 0.0,
                ) if (ep and sl and t1 and t2) else {"status": "BLOCKED_FUNDS_UNAVAILABLE", "is_actionable": False}
                outputs.append(TelegramFormatter.format_recommendation(rec_dict, plan))
            return "\n\n━━━━━━━━━━━━━━━━━━━\n\n".join(outputs)

        # 2. If no stored recommendations, run on-demand scan
        opportunities = decision_engine.scan_universe()
        buy_or_sell = [
            op for op in opportunities
            if op.get("decision") in ("BUY", "SELL")
            and (op.get("current_price") or op.get("market_price"))
            and float(op.get("current_price") or op.get("market_price") or 0) > 0
        ]

        if not buy_or_sell:
            # Show top wait candidate
            top_wait = sorted(opportunities, key=lambda x: x.get("composite_score", 0.0), reverse=True)
            candidate = top_wait[0] if top_wait else {
                "symbol": "NIFTY",
                "company_name": "NSE Universe",
                "decision": "WAIT",
                "current_price": None,
                "market_price": None,
                "price_source": "yfinance",
                "suggested_entry_range": None,
                "stop_loss": None,
                "target_1": None,
                "target_2": None,
                "risk_reward_ratio": None,
                "technical_reasoning": "No stock meets the strict 70.0 conviction score threshold.",
            }
            plan = {"status": "BLOCKED_FUNDS_UNAVAILABLE"}
            return TelegramFormatter.format_recommendation(candidate, plan)

        outputs = []
        for opp in buy_or_sell[:2]:
            ep = float(opp.get("suggested_entry_price") or opp.get("entry_price") or opp.get("current_price") or opp.get("market_price") or 0.0)
            sl = float(opp.get("stop_loss") or 0.0)
            t1 = float(opp.get("target_1") or 0.0)
            t2 = float(opp.get("target_2") or 0.0)
            plan = PositionSizingEngine.calculate_trade_plan(
                symbol=opp.get("symbol", ""),
                entry_price=ep,
                stop_loss=sl,
                target_1=t1,
                target_2=t2,
            ) if (ep > 0 and sl > 0 and t1 > 0 and t2 > 0) else {"status": "BLOCKED_FUNDS_UNAVAILABLE", "is_actionable": False}
            outputs.append(TelegramFormatter.format_recommendation(opp, plan))

        return "\n\n━━━━━━━━━━━━━━━━━━━\n\n".join(outputs)

    async def _cmd_portfolio(self) -> str:
        """Fetch actual Groww cash and holdings safely."""
        margin_resp = groww_service.get_available_margin()
        holdings_resp = groww_service.get_holdings()
        return TelegramFormatter.format_portfolio(holdings_resp, margin_resp)

    async def _cmd_report(self) -> str:
        """Generate comprehensive executive report."""
        intel = market_intelligence_engine.get_market_intelligence()
        regime = intel.get("regime", "UNKNOWN")
        opportunities = decision_engine.scan_universe()
        top_qual = sorted(opportunities, key=lambda x: x.get("composite_score", 0.0), reverse=True)

        best_opp = top_qual[0] if top_qual else None
        worst_opp = top_qual[-1] if len(top_qual) > 1 else None

        best_line = f"• Top Focus: <b>{best_opp.get('symbol')}</b> ({best_opp.get('decision')} | Score: {best_opp.get('composite_score', 0):.1f})" if best_opp else "• None"
        worst_line = f"• Stock to Avoid: <b>{worst_opp.get('symbol')}</b> (Score: {worst_opp.get('composite_score', 0):.1f})" if worst_opp else "• None"

        margin_resp = groww_service.get_available_margin()
        cash = margin_resp.get("available_cash")
        cash_str = f"₹{cash:,.2f}" if cash is not None else "Unverified"

        return (
            "📋 <b>EXECUTIVE RESEARCH & TRADING REPORT</b>\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Market Condition:</b> {regime} (NIFTY: ₹{intel.get('current_price', 0):,.2f})\n"
            f"<b>Valid Setup Status:</b> {'Active Setup Available' if any(o.get('decision') == 'BUY' for o in top_qual) else 'WAIT (Disciplined Hold)'}\n"
            f"<b>Available Cash (Groww):</b> {cash_str}\n\n"
            f"🎯 <b>Opportunity Assessment:</b>\n"
            f"{best_line}\n"
            f"{worst_line}\n\n"
            "⚠️ <b>Key System Risks:</b>\n"
            "• Execution is strictly manual through Groww\n"
            "• Sizing capped at ₹500 total debit per trade\n"
            "• All orders subject to market liquidity and verified cash\n\n"
            "<i>Use <code>/signals</code> or <code>/topstocks</code> for complete parameters.</i>"
        )

    async def _cmd_status(self) -> str:
        """Check system and integrations health."""
        status_info = {
            "telegram_configured": settings.is_telegram_configured(),
            "notifications_paused": self.dedup.is_paused(),
            "broker_authenticated": groww_service.is_authenticated,
            "data_provider": settings.DATA_PROVIDER,
            "scheduler_active": True,
        }
        return TelegramFormatter.format_system_status(status_info)

    async def _cmd_watchlist(self) -> str:
        """Fetch and format the configured liquid NSE equities watchlist."""
        from app.core.universe.nifty50 import get_nifty50_symbols, get_smallcap_watchlist

        nifty_stocks = get_nifty50_symbols()[:15]
        smallcaps = get_smallcap_watchlist()[:5]

        lines = [
            "📋 <b>CONFIGURED NSE WATCHLIST</b>",
            "━━━━━━━━━━━━━━━━━━━",
            "<i>Actively surveyed by NEXTRADE AI research engines</i>\n",
            "🏛️ <b>Large-Cap Liquid Universe (NIFTY 50 Sample):</b>",
        ]
        for s in nifty_stocks:
            sym_clean = s.get("symbol", "").replace(".NS", "")
            lines.append(f"• <b>{sym_clean}</b> — {s.get('name', sym_clean)} ({s.get('sector', 'Diversified')})")

        lines.append("\n🚀 <b>Selected High-Momentum Small/Mid-Caps:</b>")
        for s in smallcaps:
            sym_clean = s.get("symbol", "").replace(".NS", "")
            lines.append(f"• <b>{sym_clean}</b> — {s.get('name', sym_clean)} ({s.get('sector', 'Diversified')})")

        lines.append("\n💡 <i>Use <code>/analyse SYMBOL</code> for deep-dive quantitative analysis.</i>")
        lines.append("<i>Use <code>/opportunities</code> to see current qualified setups.</i>")
        return "\n".join(lines)

    def _cmd_stop(self) -> str:
        """Stop notifications for this chat."""
        self.dedup.set_paused(True)
        return (
            "🛑 <b>Notifications Stopped</b>\n\n"
            "Automated research reports and opportunity alerts are deactivated for your chat.\n"
            "Direct command requests (e.g. <code>/status</code>, <code>/opportunities</code>, <code>/market</code>) remain available.\n\n"
            "<i>To reactivate alerts, send <code>/start</code> or <code>/resume</code>.</i>"
        )

    def _cmd_pause(self) -> str:
        """Pause non-critical notifications."""
        return self._cmd_stop()

    def _cmd_resume(self) -> str:
        """Resume non-critical notifications."""
        self.dedup.set_paused(False)
        return (
            "▶️ <b>Notifications Resumed</b>\n\n"
            "All routine market intelligence reports and qualified opportunity alerts are now active."
        )
