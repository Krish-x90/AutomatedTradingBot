"""
MACD Histogram Scalping Strategy.
Best for catching momentum moves on 5m timeframes.

BUY when:  MACD histogram turns positive + MACD crosses signal + volume spike + above EMA-21
SELL when: MACD histogram turns negative + MACD crosses signal + volume spike + below EMA-21
"""

import pandas as pd
from loguru import logger

from strategies.base_strategy import BaseStrategy, Signal
from config.settings import STOP_LOSS_ATR_MULTIPLIERS, TAKE_PROFIT_ATR_MULTIPLIERS


class MACDScalpingStrategy(BaseStrategy):
    """MACD momentum scalping with volume and EMA confirmation."""

    def __init__(self):
        super().__init__(name="macd_scalping")

    def analyze(self, df: pd.DataFrame, symbol: str, latest: dict) -> Signal:
        """Analyze for MACD momentum signals."""
        price = latest.get("close", 0)
        atr = latest.get("atr", 0)
        macd_hist = latest.get("macd_hist", 0)
        prev_macd_hist = latest.get("prev_macd_hist", 0)

        if price == 0 or atr == 0:
            return self._make_hold_signal(symbol, price, "Insufficient data")

        # ─── BUY Signal: Bullish MACD momentum ───────────────
        buy_conditions = {
            "macd_cross_up": latest.get("macd_cross_up", False),
            "histogram_positive": macd_hist > 0,
            "histogram_growing": macd_hist > prev_macd_hist,
            "price_above_ema21": price > latest.get("ema_21", 0) if latest.get("ema_21", 0) > 0 else True,
            "volume_spike": latest.get("volume_spike", False),
            "rsi_favorable": 35 < latest.get("rsi", 50) < 70,
        }

        # MACD crossover or histogram turn is required
        if buy_conditions["macd_cross_up"] or (buy_conditions["histogram_positive"] and prev_macd_hist <= 0):
            buy_score = sum(buy_conditions.values()) / len(buy_conditions)

            if buy_score >= 0.5:
                sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 1.0)
                tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 1.5)

                stop_loss = price - (atr * sl_multiplier)
                take_profit = price + (atr * tp_multiplier)

                reasons = [k for k, v in buy_conditions.items() if v]
                hist_val = f"{macd_hist:.4f}"
                reasoning = (
                    f"MACD bullish momentum (hist={hist_val}). "
                    f"Confirmations: {', '.join(reasons)}"
                )

                logger.debug(f"🟢 {self.name} BUY signal for {symbol}: {reasoning}")

                return Signal(
                    action="BUY",
                    symbol=symbol,
                    confidence=min(buy_score + 0.05, 0.90),
                    entry_price=price,
                    stop_loss=round(stop_loss, 4),
                    take_profit=round(take_profit, 4),
                    strategy_name=self.name,
                    reasoning=reasoning,
                )

        # ─── SELL Signal: Bearish MACD momentum ──────────────
        sell_conditions = {
            "macd_cross_down": latest.get("macd_cross_down", False),
            "histogram_negative": macd_hist < 0,
            "histogram_falling": macd_hist < prev_macd_hist,
            "price_below_ema21": price < latest.get("ema_21", 0) if latest.get("ema_21", 0) > 0 else True,
            "volume_spike": latest.get("volume_spike", False),
            "rsi_favorable": 30 < latest.get("rsi", 50) < 65,
        }

        if sell_conditions["macd_cross_down"] or (sell_conditions["histogram_negative"] and prev_macd_hist >= 0):
            sell_score = sum(sell_conditions.values()) / len(sell_conditions)

            if sell_score >= 0.5:
                sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 1.0)
                tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 1.5)

                stop_loss = price + (atr * sl_multiplier)
                take_profit = price - (atr * tp_multiplier)

                reasons = [k for k, v in sell_conditions.items() if v]
                hist_val = f"{macd_hist:.4f}"
                reasoning = (
                    f"MACD bearish momentum (hist={hist_val}). "
                    f"Confirmations: {', '.join(reasons)}"
                )

                logger.debug(f"🔴 {self.name} SELL signal for {symbol}: {reasoning}")

                return Signal(
                    action="SELL",
                    symbol=symbol,
                    confidence=min(sell_score + 0.05, 0.90),
                    entry_price=price,
                    stop_loss=round(stop_loss, 4),
                    take_profit=round(take_profit, 4),
                    strategy_name=self.name,
                    reasoning=reasoning,
                )

        return self._make_hold_signal(symbol, price, "No MACD momentum signal")
