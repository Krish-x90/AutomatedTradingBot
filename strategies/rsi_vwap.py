"""
RSI + VWAP Scalping Strategy.
Best for quick scalps on 1m and 5m timeframes.

BUY when:  RSI < 30 (oversold) + price bounces off VWAP + bullish candle + near lower BB
SELL when: RSI > 70 (overbought) + price rejects VWAP + bearish candle + near upper BB
"""

import pandas as pd
from loguru import logger

from strategies.base_strategy import BaseStrategy, Signal
from config.settings import INDICATOR_PARAMS, STOP_LOSS_ATR_MULTIPLIERS, TAKE_PROFIT_ATR_MULTIPLIERS


class RSIVWAPStrategy(BaseStrategy):
    """RSI oversold/overbought with VWAP confluence for scalping."""

    def __init__(self):
        super().__init__(name="rsi_vwap")

    def analyze(self, df: pd.DataFrame, symbol: str, latest: dict) -> Signal:
        """Analyze for RSI + VWAP scalping signals."""
        price = latest.get("close", 0)
        atr = latest.get("atr", 0)
        rsi = latest.get("rsi", 50)
        vwap = latest.get("vwap", 0)
        prev_rsi = latest.get("prev_rsi", 50)

        if price == 0 or atr == 0:
            return self._make_hold_signal(symbol, price, "Insufficient data")

        # ─── BUY Signal: Oversold bounce ──────────────────────
        buy_conditions = {
            "rsi_oversold": rsi < INDICATOR_PARAMS["rsi_oversold"],
            "rsi_turning_up": rsi > prev_rsi,   # RSI starting to recover
            "near_vwap": abs(price - vwap) / price < 0.005 if vwap > 0 else False,  # Within 0.5% of VWAP
            "price_above_vwap": price >= vwap * 0.998 if vwap > 0 else False,  # At or above VWAP
            "bullish_candle": latest.get("is_bullish", False),
            "near_bb_lower": price <= latest.get("bb_lower", price) * 1.01 if latest.get("bb_lower", 0) > 0 else False,
        }

        # Core conditions must be met (RSI oversold is mandatory)
        if buy_conditions["rsi_oversold"]:
            buy_score = sum(buy_conditions.values()) / len(buy_conditions)

            if buy_score >= 0.5:
                sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 0.5)
                tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 1.0)

                stop_loss = price - (atr * sl_multiplier)
                take_profit = price + (atr * tp_multiplier)

                reasons = [k for k, v in buy_conditions.items() if v]
                reasoning = f"RSI oversold ({rsi:.1f}) + VWAP bounce. Confirmations: {', '.join(reasons)}"

                logger.debug(f"🟢 {self.name} BUY signal for {symbol}: {reasoning}")

                return Signal(
                    action="BUY",
                    symbol=symbol,
                    confidence=min(buy_score + 0.1, 0.90),
                    entry_price=price,
                    stop_loss=round(stop_loss, 4),
                    take_profit=round(take_profit, 4),
                    strategy_name=self.name,
                    reasoning=reasoning,
                )

        # ─── SELL Signal: Overbought rejection ────────────────
        sell_conditions = {
            "rsi_overbought": rsi > INDICATOR_PARAMS["rsi_overbought"],
            "rsi_turning_down": rsi < prev_rsi,
            "near_vwap": abs(price - vwap) / price < 0.005 if vwap > 0 else False,
            "price_below_vwap": price <= vwap * 1.002 if vwap > 0 else False,
            "bearish_candle": latest.get("is_bearish", False),
            "near_bb_upper": price >= latest.get("bb_upper", price) * 0.99 if latest.get("bb_upper", 0) > 0 else False,
        }

        if sell_conditions["rsi_overbought"]:
            sell_score = sum(sell_conditions.values()) / len(sell_conditions)

            if sell_score >= 0.5:
                sl_multiplier = STOP_LOSS_ATR_MULTIPLIERS.get(self.name, 0.5)
                tp_multiplier = TAKE_PROFIT_ATR_MULTIPLIERS.get(self.name, 1.0)

                stop_loss = price + (atr * sl_multiplier)
                take_profit = price - (atr * tp_multiplier)

                reasons = [k for k, v in sell_conditions.items() if v]
                reasoning = f"RSI overbought ({rsi:.1f}) + VWAP rejection. Confirmations: {', '.join(reasons)}"

                logger.debug(f"🔴 {self.name} SELL signal for {symbol}: {reasoning}")

                return Signal(
                    action="SELL",
                    symbol=symbol,
                    confidence=min(sell_score + 0.1, 0.90),
                    entry_price=price,
                    stop_loss=round(stop_loss, 4),
                    take_profit=round(take_profit, 4),
                    strategy_name=self.name,
                    reasoning=reasoning,
                )

        return self._make_hold_signal(symbol, price, f"RSI neutral ({rsi:.1f}), no VWAP confluence")
