"""
Risk Manager — Position sizing and risk calculations.
Implements the 1% rule and ensures no single trade can blow up the account.
"""

from loguru import logger
from config.settings import (
    TOTAL_CAPITAL_USD, RISK_PER_TRADE_PCT,
    MAX_OPEN_POSITIONS, US_CAPITAL_USD, CRYPTO_CAPITAL_USD,
)


class RiskManager:
    """
    Core risk management engine.
    Calculates position sizes, validates trades, and enforces risk limits.
    """

    def __init__(self):
        self.total_capital = TOTAL_CAPITAL_USD
        self.us_capital = US_CAPITAL_USD
        self.crypto_capital = CRYPTO_CAPITAL_USD
        self.risk_per_trade = RISK_PER_TRADE_PCT
        self.max_positions = MAX_OPEN_POSITIONS
        self.current_open_positions = 0

    def update_capital(self, total_usd: float, us_usd: float = None, crypto_usd: float = None):
        """Update capital based on current account balances."""
        self.total_capital = total_usd
        if us_usd is not None:
            self.us_capital = us_usd
        if crypto_usd is not None:
            self.crypto_capital = crypto_usd

    def calculate_position_size(
        self,
        entry_price: float,
        stop_loss_price: float,
        market: str = "us",
    ) -> dict:
        """
        Calculate the safe position size based on the 1% rule.
        
        Args:
            entry_price: Planned entry price
            stop_loss_price: Planned stop-loss price
            market: "us" or "crypto"
        
        Returns:
            Dict with: quantity, risk_amount, position_value, risk_pct
        """
        # Determine which capital pool to use
        capital = self.us_capital if market == "us" else self.crypto_capital

        # Calculate risk amount (1% of total capital, NOT market capital)
        risk_amount = self.total_capital * self.risk_per_trade

        # Calculate stop-loss distance
        sl_distance = abs(entry_price - stop_loss_price)

        if sl_distance == 0:
            logger.warning("Stop-loss distance is zero — cannot calculate position size")
            return {
                "quantity": 0,
                "risk_amount": risk_amount,
                "position_value": 0,
                "risk_pct": 0,
                "approved": False,
                "reason": "Stop-loss distance is zero",
            }

        # Position size in units (shares/coins)
        quantity = risk_amount / sl_distance

        # Position value in USD
        position_value = quantity * entry_price

        # Check if we have enough capital
        if position_value > capital:
            # Reduce position to fit available capital
            quantity = capital / entry_price
            position_value = capital
            actual_risk = quantity * sl_distance
            actual_risk_pct = actual_risk / self.total_capital

            logger.warning(
                f"Position size capped by available capital (${capital:.2f}). "
                f"Actual risk: ${actual_risk:.2f} ({actual_risk_pct:.1%})"
            )
        else:
            actual_risk_pct = self.risk_per_trade

        # Final check: position must be meaningful
        min_position = 1.0 if market == "us" else 0.50  # Min $1 for stocks, $0.50 for crypto
        if position_value < min_position:
            return {
                "quantity": 0,
                "risk_amount": risk_amount,
                "position_value": position_value,
                "risk_pct": actual_risk_pct,
                "approved": False,
                "reason": f"Position too small (${position_value:.2f} < ${min_position})",
            }

        result = {
            "quantity": round(quantity, 6),
            "risk_amount": round(risk_amount, 4),
            "position_value": round(position_value, 4),
            "risk_pct": round(actual_risk_pct, 4),
            "approved": True,
            "reason": "Position size approved",
        }

        logger.debug(
            f"Position sizing: {quantity:.6f} units @ ${entry_price:.2f} = "
            f"${position_value:.2f} | Risk: ${risk_amount:.4f} ({actual_risk_pct:.1%})"
        )

        return result

    def can_open_position(self, current_positions: int = None) -> tuple[bool, str]:
        """
        Check if we can open a new position.
        
        Returns:
            Tuple of (allowed: bool, reason: str)
        """
        if current_positions is not None:
            self.current_open_positions = current_positions

        if self.current_open_positions >= self.max_positions:
            return False, f"Max positions reached ({self.current_open_positions}/{self.max_positions})"

        return True, "Position allowed"

    def validate_trade(
        self,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        market: str = "us",
        current_positions: int = 0,
    ) -> dict:
        """
        Full trade validation — checks position sizing, limits, and risk/reward.
        
        Returns:
            Dict with: approved, quantity, risk_amount, position_value, reason
        """
        # Check position count
        can_open, reason = self.can_open_position(current_positions)
        if not can_open:
            return {"approved": False, "reason": reason, "quantity": 0}

        # Calculate position size
        sizing = self.calculate_position_size(entry_price, stop_loss, market)

        if not sizing["approved"]:
            return sizing

        # Validate risk-reward ratio (minimum 1:1)
        risk = abs(entry_price - stop_loss)
        reward = abs(take_profit - entry_price)
        rr_ratio = reward / risk if risk > 0 else 0

        if rr_ratio < 1.0:
            return {
                "approved": False,
                "reason": f"Risk-reward ratio too low ({rr_ratio:.1f}:1, min 1:1)",
                "quantity": 0,
            }

        sizing["rr_ratio"] = round(rr_ratio, 2)
        return sizing
