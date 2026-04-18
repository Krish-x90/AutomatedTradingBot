"""
Abstract base class for all broker adapters.
Defines a unified interface — no withdrawal methods allowed.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
import pandas as pd


@dataclass
class Position:
    """Represents an open position."""
    symbol: str
    side: str              # "long" or "short"
    quantity: float
    entry_price: float
    current_price: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    market_value: float
    broker: str


@dataclass
class Order:
    """Represents a placed order."""
    order_id: str
    symbol: str
    side: str              # "buy" or "sell"
    order_type: str        # "market", "limit", "stop", etc.
    quantity: float
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    status: str = "pending"  # pending, filled, cancelled, rejected
    filled_price: Optional[float] = None
    filled_at: Optional[datetime] = None
    broker: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class AccountInfo:
    """Account balance and buying power info."""
    balance: float          # Total account value in USD
    buying_power: float     # Available to trade
    equity: float           # Total equity including positions
    cash: float             # Cash available
    broker: str = ""


class BaseBroker(ABC):
    """
    Abstract broker interface.
    All broker implementations must inherit from this class.
    
    SECURITY NOTE: No withdraw() method is defined.
    The bot should NEVER have withdrawal capabilities.
    """

    def __init__(self, name: str):
        self.name = name
        self.connected = False

    @abstractmethod
    async def connect(self) -> bool:
        """Establish connection to the broker. Returns True if successful."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Cleanly disconnect from the broker."""
        pass

    @abstractmethod
    async def get_account_info(self) -> AccountInfo:
        """Get account balance, buying power, and equity."""
        pass

    @abstractmethod
    async def get_positions(self) -> list[Position]:
        """Get all open positions."""
        pass

    @abstractmethod
    async def place_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "market",
        limit_price: Optional[float] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
    ) -> Order:
        """
        Place an order.
        
        Args:
            symbol: Ticker symbol (e.g., "AAPL" or "BTC-USD")
            side: "buy" or "sell"
            quantity: Number of shares/coins (supports fractional)
            order_type: "market", "limit", "stop", "trailing_stop"
            limit_price: Price for limit orders
            stop_loss: Stop-loss price
            take_profit: Take-profit price
        
        Returns:
            Order object with order details
        """
        pass

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order. Returns True if successful."""
        pass

    @abstractmethod
    async def get_order_status(self, order_id: str) -> Order:
        """Get the current status of an order."""
        pass

    @abstractmethod
    async def get_market_data(
        self,
        symbol: str,
        timeframe: str = "5Min",
        limit: int = 100,
    ) -> pd.DataFrame:
        """
        Fetch OHLCV market data.
        
        Args:
            symbol: Ticker symbol
            timeframe: Candle timeframe ("1Min", "5Min", "15Min", "1Hour", "1Day")
            limit: Number of candles to fetch
        
        Returns:
            DataFrame with columns: open, high, low, close, volume, timestamp
        """
        pass

    @abstractmethod
    async def get_current_price(self, symbol: str) -> float:
        """Get the current price of a symbol."""
        pass

    @abstractmethod
    async def is_market_open(self) -> bool:
        """Check if the market is currently open for trading."""
        pass

    # ─── NO WITHDRAWAL METHOD ──────────────────────────────────
    # This is intentionally omitted for security.
    # The bot should NEVER have access to withdraw funds.
