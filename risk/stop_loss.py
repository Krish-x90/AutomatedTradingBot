"""
ATR-based dynamic stop-loss and take-profit manager.
Uses market volatility to set intelligent exit levels.
"""

from loguru import logger


class StopLossManager:
    """
    Manages stop-loss and take-profit levels based on ATR.
    Supports trailing stops and partial profit booking.
    """

    def __init__(self):
        self.active_stops = {}  # {order_id: {stop_loss, take_profit, trailing, partial_booked}}

    def calculate_levels(
        self,
        entry_price: float,
        atr: float,
        side: str,
        sl_multiplier: float = 1.5,
        tp_multiplier: float = 2.0,
    ) -> dict:
        """
        Calculate stop-loss and take-profit levels based on ATR.
        
        Args:
            entry_price: Trade entry price
            atr: Current ATR value
            side: "buy" (long) or "sell" (short)
            sl_multiplier: ATR multiplier for stop-loss distance
            tp_multiplier: ATR multiplier for take-profit distance
        
        Returns:
            Dict with stop_loss, take_profit, trailing_stop, partial_exit
        """
        sl_distance = atr * sl_multiplier
        tp_distance = atr * tp_multiplier

        if side.lower() == "buy":
            stop_loss = entry_price - sl_distance
            take_profit = entry_price + tp_distance
            partial_exit = entry_price + sl_distance  # 1:1 R:R for partial
            trailing_stop = entry_price - sl_distance
        else:
            stop_loss = entry_price + sl_distance
            take_profit = entry_price - tp_distance
            partial_exit = entry_price - sl_distance
            trailing_stop = entry_price + sl_distance

        result = {
            "stop_loss": round(stop_loss, 4),
            "take_profit": round(take_profit, 4),
            "partial_exit": round(partial_exit, 4),  # Close 50% here
            "trailing_stop": round(trailing_stop, 4),
            "sl_distance": round(sl_distance, 4),
            "tp_distance": round(tp_distance, 4),
            "rr_ratio": round(tp_distance / sl_distance, 2) if sl_distance > 0 else 0,
        }

        logger.debug(
            f"Stop-loss levels: SL=${result['stop_loss']}, TP=${result['take_profit']}, "
            f"R:R={result['rr_ratio']}:1"
        )

        return result

    def register_stop(
        self,
        order_id: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        side: str,
    ):
        """Register an active stop-loss for monitoring."""
        self.active_stops[order_id] = {
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "side": side,
            "trailing_stop": stop_loss,
            "highest_price": entry_price if side == "buy" else 999999,
            "lowest_price": 999999 if side == "buy" else entry_price,
            "partial_booked": False,
        }

    def update_trailing_stop(
        self,
        order_id: str,
        current_price: float,
        trail_atr: float = None,
    ) -> dict:
        """
        Update trailing stop-loss based on current price.
        
        Returns:
            Dict with: hit_stop, hit_target, new_stop, action
        """
        if order_id not in self.active_stops:
            return {"hit_stop": False, "hit_target": False, "action": "none"}

        stop = self.active_stops[order_id]
        side = stop["side"]
        result = {"hit_stop": False, "hit_target": False, "action": "none", "new_stop": stop["trailing_stop"]}

        if side == "buy":
            # Update highest price
            if current_price > stop["highest_price"]:
                stop["highest_price"] = current_price

                # Trail the stop-loss up
                if trail_atr:
                    new_stop = current_price - trail_atr
                else:
                    # Trail by maintaining original distance percentage
                    sl_pct = abs(stop["entry_price"] - stop["stop_loss"]) / stop["entry_price"]
                    new_stop = current_price * (1 - sl_pct)

                if new_stop > stop["trailing_stop"]:
                    stop["trailing_stop"] = round(new_stop, 4)
                    result["new_stop"] = stop["trailing_stop"]

            # Check if stop hit
            if current_price <= stop["trailing_stop"]:
                result["hit_stop"] = True
                result["action"] = "close_long"
                logger.info(f"🛑 Trailing stop hit for {order_id} at ${current_price}")

            # Check if target hit
            if current_price >= stop["take_profit"]:
                result["hit_target"] = True
                result["action"] = "close_long"
                logger.info(f"🎯 Take profit hit for {order_id} at ${current_price}")

        else:  # sell/short
            if current_price < stop["lowest_price"]:
                stop["lowest_price"] = current_price

                if trail_atr:
                    new_stop = current_price + trail_atr
                else:
                    sl_pct = abs(stop["stop_loss"] - stop["entry_price"]) / stop["entry_price"]
                    new_stop = current_price * (1 + sl_pct)

                if new_stop < stop["trailing_stop"]:
                    stop["trailing_stop"] = round(new_stop, 4)
                    result["new_stop"] = stop["trailing_stop"]

            if current_price >= stop["trailing_stop"]:
                result["hit_stop"] = True
                result["action"] = "close_short"

            if current_price <= stop["take_profit"]:
                result["hit_target"] = True
                result["action"] = "close_short"

        return result

    def check_partial_exit(self, order_id: str, current_price: float) -> bool:
        """
        Check if we should book partial profits (50% at 1:1 R:R).
        Returns True if partial exit should be taken.
        """
        if order_id not in self.active_stops:
            return False

        stop = self.active_stops[order_id]

        if stop["partial_booked"]:
            return False  # Already took partial

        entry = stop["entry_price"]
        sl = stop["stop_loss"]
        risk = abs(entry - sl)

        if stop["side"] == "buy":
            if current_price >= entry + risk:  # 1:1 R:R reached
                stop["partial_booked"] = True
                # Move stop to breakeven
                stop["trailing_stop"] = entry
                logger.info(f"📊 Partial profit at 1:1 for {order_id}. Stop moved to breakeven.")
                return True
        else:
            if current_price <= entry - risk:
                stop["partial_booked"] = True
                stop["trailing_stop"] = entry
                return True

        return False

    def remove_stop(self, order_id: str):
        """Remove an active stop when position is closed."""
        self.active_stops.pop(order_id, None)
