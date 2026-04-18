"""
Politician Follow Strategy.
Generates signals based on congressional trading activity.
Medium-term strategy with higher conviction but lower frequency.

BUY when: Multiple politicians buying same stock + technical alignment
SELL when: Multiple politicians selling + technical alignment
"""

import pandas as pd
from datetime import datetime, timedelta
from loguru import logger

from strategies.base_strategy import BaseStrategy, Signal
from config.settings import STOP_LOSS_ATR_MULTIPLIERS, TAKE_PROFIT_ATR_MULTIPLIERS


class PoliticianFollowStrategy(BaseStrategy):
    """Follow high-conviction politician trades with technical confirmation."""

    def __init__(self):
        super().__init__(name="politician_follow")
        self.politician_signals = {}   # {symbol: {action, count, confidence, last_updated}}

    def update_politician_data(self, politician_trades: list[dict]):
        """
        Process politician trades and generate internal signals.
        Called periodically by the data layer (politician_tracker).
        
        Args:
            politician_trades: List of dicts with keys:
                - symbol, trade_type, politician_name, party,
                  amount_range, disclosure_date, committee
        """
        self.politician_signals.clear()

        if not politician_trades:
            return

        # Group trades by symbol
        symbol_trades = {}
        cutoff = datetime.utcnow() - timedelta(days=30)  # Last 30 days only

        for trade in politician_trades:
            disclosure = trade.get("disclosure_date")
            if disclosure and isinstance(disclosure, datetime) and disclosure < cutoff:
                continue

            symbol = trade.get("symbol", "").upper()
            if not symbol:
                continue

            if symbol not in symbol_trades:
                symbol_trades[symbol] = {"purchases": [], "sales": []}

            trade_type = trade.get("trade_type", "").lower()
            if "purchase" in trade_type or "buy" in trade_type:
                symbol_trades[symbol]["purchases"].append(trade)
            elif "sale" in trade_type or "sell" in trade_type:
                symbol_trades[symbol]["sales"].append(trade)

        # Generate signals from aggregated data
        for symbol, trades in symbol_trades.items():
            buy_count = len(trades["purchases"])
            sell_count = len(trades["sales"])

            # Count unique politicians
            buy_politicians = set(t.get("politician_name", "") for t in trades["purchases"])
            sell_politicians = set(t.get("politician_name", "") for t in trades["sales"])

            # ─── BUY Signal Logic ─────────────────────────────
            if buy_count >= 1 and buy_count > sell_count:
                confidence = 0.40  # Base confidence

                # Multiple unique politicians = higher confidence
                if len(buy_politicians) >= 3:
                    confidence += 0.30
                elif len(buy_politicians) >= 2:
                    confidence += 0.20
                else:
                    confidence += 0.05

                # Check for committee members
                for trade in trades["purchases"]:
                    if trade.get("committee"):
                        confidence += 0.10
                        break

                # Large trade amounts
                for trade in trades["purchases"]:
                    amount = trade.get("amount_range", "")
                    if "$100,001" in amount or "$250,001" in amount or "$500,001" in amount:
                        confidence += 0.15
                        break
                    elif "$50,001" in amount:
                        confidence += 0.10
                        break

                confidence = min(confidence, 0.95)

                self.politician_signals[symbol] = {
                    "action": "BUY",
                    "count": buy_count,
                    "unique_politicians": len(buy_politicians),
                    "confidence": confidence,
                    "politicians": list(buy_politicians),
                    "last_updated": datetime.utcnow(),
                }

            # ─── SELL Signal Logic ────────────────────────────
            elif sell_count >= 2 and sell_count > buy_count:
                confidence = 0.35

                if len(sell_politicians) >= 3:
                    confidence += 0.25
                elif len(sell_politicians) >= 2:
                    confidence += 0.15

                confidence = min(confidence, 0.85)

                self.politician_signals[symbol] = {
                    "action": "SELL",
                    "count": sell_count,
                    "unique_politicians": len(sell_politicians),
                    "confidence": confidence,
                    "politicians": list(sell_politicians),
                    "last_updated": datetime.utcnow(),
                }

        if self.politician_signals:
            logger.info(
                f"🏛️ Politician strategy: {len(self.politician_signals)} symbols with signals"
            )

    def analyze(self, df: pd.DataFrame, symbol: str, latest: dict) -> Signal:
        """
        Analyze politician trades for this symbol with technical confirmation.
        """
        price = latest.get("close", 0)
        atr = latest.get("atr", 0)

        if price == 0 or atr == 0:
            return self._make_hold_signal(symbol, price, "Insufficient data")

        # Check if we have any politician signals for this symbol
        pol_signal = self.politician_signals.get(symbol)

        if not pol_signal:
            return self._make_hold_signal(symbol, price, "No politician activity for this symbol")

        # Verify signal isn't stale (max 7 days)
        if (datetime.utcnow() - pol_signal["last_updated"]).days > 7:
            return self._make_hold_signal(symbol, price, "Politician data too old")

        action = pol_signal["action"]
        base_confidence = pol_signal["confidence"]

        # ─── Technical Confirmation ───────────────────────────
        # Only trade if technicals agree (don't blindly follow politicians)
        tech_score = 0
        tech_checks = 0

        if action == "BUY":
            # Technical checks for BUY
            checks = {
                "above_ema_21": price > latest.get("ema_21", 0) if latest.get("ema_21", 0) > 0 else False,
                "rsi_not_overbought": latest.get("rsi", 50) < 70,
                "above_vwap": price > latest.get("vwap", 0) if latest.get("vwap", 0) > 0 else False,
                "macd_positive": latest.get("macd_hist", 0) > 0,
            }
            tech_score = sum(checks.values())
            tech_checks = len(checks)

            if tech_score < 2:
                return self._make_hold_signal(
                    symbol, price,
                    f"Politicians buying but technicals unfavorable ({tech_score}/{tech_checks} checks passed)"
                )

            sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 2.0)
            tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 3.0)

            stop_loss = price - (atr * sl_multiplier)
            take_profit = price + (atr * tp_multiplier)

        else:  # SELL
            checks = {
                "below_ema_21": price < latest.get("ema_21", 0) if latest.get("ema_21", 0) > 0 else False,
                "rsi_not_oversold": latest.get("rsi", 50) > 30,
                "below_vwap": price < latest.get("vwap", 0) if latest.get("vwap", 0) > 0 else False,
                "macd_negative": latest.get("macd_hist", 0) < 0,
            }
            tech_score = sum(checks.values())
            tech_checks = len(checks)

            if tech_score < 2:
                return self._make_hold_signal(
                    symbol, price,
                    f"Politicians selling but technicals unfavorable ({tech_score}/{tech_checks} checks passed)"
                )

            sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 2.0)
            tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 3.0)

            stop_loss = price + (atr * sl_multiplier)
            take_profit = price - (atr * tp_multiplier)

        # Combine politician confidence with technical score
        tech_boost = (tech_score / tech_checks) * 0.2
        final_confidence = min(base_confidence + tech_boost, 0.95)

        politicians_str = ", ".join(pol_signal["politicians"][:3])
        reasoning = (
            f"{pol_signal['count']} politician trade(s) ({pol_signal['unique_politicians']} unique) "
            f"for {action}. Politicians: {politicians_str}. "
            f"Technical score: {tech_score}/{tech_checks}"
        )

        logger.debug(f"🏛️ {self.name} {action} signal for {symbol}: {reasoning}")

        return Signal(
            action=action,
            symbol=symbol,
            confidence=final_confidence,
            entry_price=price,
            stop_loss=round(stop_loss, 4),
            take_profit=round(take_profit, 4),
            strategy_name=self.name,
            reasoning=reasoning,
        )
