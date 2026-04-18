"""
EMA 9/21 Crossover Strategy.
Best for day trading on 5m and 15m timeframes.

BUY when:  EMA-9 crosses above EMA-21 + price above VWAP + RSI > 40 + volume above average
SELL when: EMA-9 crosses below EMA-21 + price below VWAP + RSI < 60 + volume above average
"""

import pandas as pd
from loguru import logger

from strategies.base_strategy import BaseStrategy, Signal
from config.settings import INDICATOR_PARAMS, STOP_LOSS_ATR_MULTIPLIERS, TAKE_PROFIT_ATR_MULTIPLIERS


class EMACrossoverStrategy(BaseStrategy):
    """EMA 9/21 crossover with VWAP and RSI confirmation."""

    def __init__(self):
        super().__init__(name="ema_crossover")

    def analyze(self, df: pd.DataFrame, symbol: str, latest: dict) -> Signal:
        """Analyze for EMA crossover signals."""
        price = latest.get("close", 0)
        atr = latest.get("atr", 0)

        if price == 0 or atr == 0:
            return self._make_hold_signal(symbol, price, "Insufficient data")

        # ─── BUY Signal Conditions ────────────────────────────
        buy_conditions = {
            "ema_cross_up": latest.get("ema_cross_up", False),
            "price_above_vwap": price > latest.get("vwap", 0),
            "rsi_not_overbought": latest.get("rsi", 50) > 40 and latest.get("rsi", 50) < 75,
            "above_ema_trend": price > latest.get("ema_50", 0) if latest.get("ema_50", 0) > 0 else True,
            "volume_ok": latest.get("volume", 0) > latest.get("volume_sma", 0) * 0.8 if latest.get("volume_sma", 0) > 0 else True,
        }

        buy_score = sum(buy_conditions.values()) / len(buy_conditions)

        if buy_conditions["ema_cross_up"] and buy_score >= 0.6:
            sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 1.5)
            tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 2.0)

            stop_loss = price - (atr * sl_multiplier)
            take_profit = price + (atr * tp_multiplier)

            reasons = [k for k, v in buy_conditions.items() if v]
            reasoning = f"EMA 9/21 bullish crossover. Confirmations: {', '.join(reasons)}"

            logger.debug(f"🟢 {self.name} BUY signal for {symbol}: {reasoning}")

            return Signal(
                action="BUY",
                symbol=symbol,
                confidence=min(buy_score, 0.95),
                entry_price=price,
                stop_loss=round(stop_loss, 4),
                take_profit=round(take_profit, 4),
                strategy_name=self.name,
                reasoning=reasoning,
            )

        # ─── SELL Signal Conditions ───────────────────────────
        sell_conditions = {
            "ema_cross_down": latest.get("ema_cross_down", False),
            "price_below_vwap": price < latest.get("vwap", 0),
            "rsi_not_oversold": latest.get("rsi", 50) < 60 and latest.get("rsi", 50) > 25,
            "below_ema_trend": price < latest.get("ema_50", 0) if latest.get("ema_50", 0) > 0 else True,
            "volume_ok": latest.get("volume", 0) > latest.get("volume_sma", 0) * 0.8 if latest.get("volume_sma", 0) > 0 else True,
        }

        sell_score = sum(sell_conditions.values()) / len(sell_conditions)

        if sell_conditions["ema_cross_down"] and sell_score >= 0.6:
            sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 1.5)
            tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 2.0)

            stop_loss = price + (atr * sl_multiplier)
            take_profit = price - (atr * tp_multiplier)

            reasons = [k for k, v in sell_conditions.items() if v]
            reasoning = f"EMA 9/21 bearish crossover. Confirmations: {', '.join(reasons)}"

            logger.debug(f"🔴 {self.name} SELL signal for {symbol}: {reasoning}")

            return Signal(
                action="SELL",
                symbol=symbol,
                confidence=min(sell_score, 0.95),
                entry_price=price,
                stop_loss=round(stop_loss, 4),
                take_profit=round(take_profit, 4),
                strategy_name=self.name,
                reasoning=reasoning,
            )

        return self._make_hold_signal(symbol, price, "No EMA crossover detected")
