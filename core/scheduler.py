"""
Market-Hours Aware Scheduler.
Manages the bot's execution timing based on market hours.
"""

import asyncio
from datetime import datetime, time
from loguru import logger

from config.settings import US_SCAN_INTERVAL, CRYPTO_SCAN_INTERVAL


class TradingScheduler:
    """
    Scheduler that manages when the bot should scan each market.
    US stocks: Only during market hours (9:30 AM - 4:00 PM EST)
    Crypto: 24/7 but reduced frequency at night
    """

    # US Market hours in UTC
    US_OPEN = time(13, 30)    # 9:30 AM EST
    US_CLOSE = time(20, 0)    # 4:00 PM EST
    US_PREMARKET = time(9, 0)  # 4:00 AM EST (pre-market opens)

    def __init__(self):
        self.is_running = False

    def is_us_market_hours(self) -> bool:
        """Check if it's during US regular trading hours (UTC)."""
        now = datetime.utcnow().time()
        return self.US_OPEN <= now <= self.US_CLOSE

    def is_us_premarket(self) -> bool:
        """Check if it's US pre-market hours."""
        now = datetime.utcnow().time()
        return self.US_PREMARKET <= now < self.US_OPEN

    def is_crypto_active_hours(self) -> bool:
        """
        Crypto trades 24/7 but we reduce scan frequency during
        low-volume hours (roughly 2 AM - 8 AM UTC).
        """
        hour = datetime.utcnow().hour
        return not (2 <= hour <= 8)

    def get_scan_interval(self, market: str) -> int:
        """
        Get the appropriate scan interval for a market.
        
        Args:
            market: "us" or "crypto"
        
        Returns:
            Scan interval in seconds
        """
        if market == "us":
            if self.is_us_market_hours():
                return US_SCAN_INTERVAL         # 60s during market hours
            elif self.is_us_premarket():
                return US_SCAN_INTERVAL * 5     # 5min during pre-market
            else:
                return 0  # Don't scan when market is closed

        elif market == "crypto":
            if self.is_crypto_active_hours():
                return CRYPTO_SCAN_INTERVAL     # 300s during active hours
            else:
                return CRYPTO_SCAN_INTERVAL * 2  # 600s during quiet hours

        return 60

    def get_next_market_event(self) -> dict:
        """Get information about the next market event."""
        now = datetime.utcnow()
        current_time = now.time()

        if current_time < self.US_OPEN:
            return {
                "event": "US Market Open",
                "time": self.US_OPEN.isoformat(),
                "status": "Pre-market" if current_time >= self.US_PREMARKET else "Closed",
            }
        elif current_time < self.US_CLOSE:
            return {
                "event": "US Market Close",
                "time": self.US_CLOSE.isoformat(),
                "status": "Open",
            }
        else:
            return {
                "event": "US Market Open (next day)",
                "time": self.US_OPEN.isoformat(),
                "status": "After-hours",
            }

    def should_scan(self, market: str) -> bool:
        """Check if we should scan this market now."""
        if market == "us":
            return self.is_us_market_hours() or self.is_us_premarket()
        elif market == "crypto":
            return True  # Always scan crypto
        return False
