"""
Circuit Breaker — Safety mechanisms to halt trading.
Prevents catastrophic losses by stopping the bot under adverse conditions.
"""

from datetime import datetime, date
from loguru import logger

from config.settings import (
    MAX_DAILY_LOSS_PCT, MAX_CONSECUTIVE_LOSSES,
    MAX_DRAWDOWN_PCT, TOTAL_CAPITAL_USD,
)


class CircuitBreaker:
    """
    Safety system that halts trading under specific conditions:
    1. Daily loss exceeds 5% of capital
    2. 3 consecutive losing trades
    3. Account drawdown exceeds 15% from peak
    4. Extreme market volatility
    """

    def __init__(self):
        self.daily_pnl = 0.0
        self.consecutive_losses = 0
        self.peak_balance = TOTAL_CAPITAL_USD
        self.current_balance = TOTAL_CAPITAL_USD
        self.today = date.today()
        self.is_tripped = False
        self.trip_reason = ""
        self.trip_time = None

        # Thresholds
        self.max_daily_loss = TOTAL_CAPITAL_USD * MAX_DAILY_LOSS_PCT
        self.max_consecutive = MAX_CONSECUTIVE_LOSSES
        self.max_drawdown = MAX_DRAWDOWN_PCT

    def reset_daily(self):
        """Reset daily counters (called at start of each trading day)."""
        if date.today() != self.today:
            self.daily_pnl = 0.0
            self.today = date.today()
            # Only auto-reset if circuit breaker was daily-loss related
            if self.is_tripped and "daily" in self.trip_reason.lower():
                self.is_tripped = False
                self.trip_reason = ""
                logger.info("🔄 Daily circuit breaker reset")

    def record_trade_result(self, pnl: float, is_win: bool):
        """
        Record a trade result and check all circuit breaker conditions.
        
        Args:
            pnl: Profit/Loss amount in USD (negative for loss)
            is_win: Whether the trade was profitable
        """
        self.reset_daily()

        # Update daily P&L
        self.daily_pnl += pnl

        # Update consecutive losses
        if is_win:
            self.consecutive_losses = 0
        else:
            self.consecutive_losses += 1

        # Update balance
        self.current_balance += pnl
        if self.current_balance > self.peak_balance:
            self.peak_balance = self.current_balance

        # Check all circuit breaker conditions
        self._check_daily_loss()
        self._check_consecutive_losses()
        self._check_drawdown()

    def _check_daily_loss(self):
        """Check if daily loss limit exceeded."""
        if self.daily_pnl < -self.max_daily_loss:
            self._trip(
                f"Daily loss limit exceeded: ${self.daily_pnl:.2f} "
                f"(max: -${self.max_daily_loss:.2f})"
            )

    def _check_consecutive_losses(self):
        """Check if too many consecutive losses."""
        if self.consecutive_losses >= self.max_consecutive:
            self._trip(
                f"Consecutive losses: {self.consecutive_losses} "
                f"(max: {self.max_consecutive})"
            )

    def _check_drawdown(self):
        """Check if drawdown from peak exceeds limit."""
        if self.peak_balance > 0:
            drawdown = (self.peak_balance - self.current_balance) / self.peak_balance
            if drawdown >= self.max_drawdown:
                self._trip(
                    f"Max drawdown exceeded: {drawdown:.1%} "
                    f"(max: {self.max_drawdown:.0%}). "
                    f"Peak: ${self.peak_balance:.2f}, Current: ${self.current_balance:.2f}"
                )

    def check_volatility(self, vix_value: float = None, btc_change_1h: float = None):
        """
        Check for extreme market volatility conditions.
        
        Args:
            vix_value: Current VIX index value (US market fear gauge)
            btc_change_1h: BTC price change in last hour (%)
        """
        if vix_value and vix_value > 35:
            self._trip(f"Extreme volatility: VIX={vix_value:.1f} (threshold: 35)")

        if btc_change_1h and abs(btc_change_1h) > 5:
            self._trip(f"Crypto flash event: BTC {btc_change_1h:+.1f}% in 1 hour")

    def _trip(self, reason: str):
        """Trip the circuit breaker."""
        if not self.is_tripped:
            self.is_tripped = True
            self.trip_reason = reason
            self.trip_time = datetime.utcnow()
            logger.warning(f"🚨 CIRCUIT BREAKER TRIPPED: {reason}")

    def can_trade(self) -> tuple[bool, str]:
        """
        Check if trading is allowed.
        
        Returns:
            Tuple of (allowed: bool, reason: str)
        """
        self.reset_daily()

        if self.is_tripped:
            return False, f"Circuit breaker active: {self.trip_reason}"

        return True, "Trading allowed"

    def force_reset(self):
        """Manually reset the circuit breaker (use with caution)."""
        self.is_tripped = False
        self.trip_reason = ""
        self.consecutive_losses = 0
        logger.warning("⚠️ Circuit breaker manually reset")

    def get_status(self) -> dict:
        """Get current circuit breaker status."""
        drawdown = 0
        if self.peak_balance > 0:
            drawdown = (self.peak_balance - self.current_balance) / self.peak_balance

        return {
            "is_tripped": self.is_tripped,
            "trip_reason": self.trip_reason,
            "trip_time": self.trip_time.isoformat() if self.trip_time else None,
            "daily_pnl": round(self.daily_pnl, 4),
            "daily_loss_limit": round(self.max_daily_loss, 4),
            "consecutive_losses": self.consecutive_losses,
            "max_consecutive": self.max_consecutive,
            "current_balance": round(self.current_balance, 4),
            "peak_balance": round(self.peak_balance, 4),
            "drawdown_pct": round(drawdown, 4),
            "max_drawdown": self.max_drawdown,
        }
