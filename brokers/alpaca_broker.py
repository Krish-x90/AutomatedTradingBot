"""
Alpaca broker adapter for US stock trading.
Supports paper trading and live trading with fractional shares.
Uses the official alpaca-py SDK.
"""

from datetime import datetime, timedelta
from typing import Optional
import pandas as pd
from loguru import logger

from brokers.base_broker import BaseBroker, Position, Order, AccountInfo
from config.settings import ALPACA_API_KEY, ALPACA_SECRET_KEY, IS_PAPER


class AlpacaBroker(BaseBroker):
    """Alpaca broker implementation for US stock market."""

    def __init__(self):
        super().__init__(name="alpaca")
        self.trading_client = None
        self.data_client = None
        self.crypto_data_client = None

    async def connect(self) -> bool:
        """Connect to Alpaca API."""
        try:
            from alpaca.trading.client import TradingClient
            from alpaca.data.historical import StockHistoricalDataClient, CryptoHistoricalDataClient
            
            if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
                logger.warning("Alpaca API keys not configured. Running in demo mode.")
                self.connected = False
                return False

            # Initialize trading client
            self.trading_client = TradingClient(
                api_key=ALPACA_API_KEY,
                secret_key=ALPACA_SECRET_KEY,
                paper=IS_PAPER,
            )

            # Initialize data clients
            self.data_client = StockHistoricalDataClient(
                api_key=ALPACA_API_KEY,
                secret_key=ALPACA_SECRET_KEY,
            )
            self.crypto_data_client = CryptoHistoricalDataClient(
                api_key=ALPACA_API_KEY,
                secret_key=ALPACA_SECRET_KEY,
            )

            # Verify connection
            account = self.trading_client.get_account()
            self.connected = True
            logger.info(
                f"Connected to Alpaca ({'Paper' if IS_PAPER else 'Live'}) | "
                f"Balance: ${float(account.equity):.2f} | "
                f"Buying Power: ${float(account.buying_power):.2f}"
            )
            return True

        except Exception as e:
            logger.error(f"Failed to connect to Alpaca: {e}")
            self.connected = False
            return False

    async def disconnect(self) -> None:
        """Disconnect from Alpaca."""
        self.trading_client = None
        self.data_client = None
        self.connected = False
        logger.info("Disconnected from Alpaca")

    async def get_account_info(self) -> AccountInfo:
        """Get Alpaca account information."""
        if not self.trading_client:
            raise ConnectionError("Not connected to Alpaca")

        account = self.trading_client.get_account()
        return AccountInfo(
            balance=float(account.equity),
            buying_power=float(account.buying_power),
            equity=float(account.equity),
            cash=float(account.cash),
            broker="alpaca",
        )

    async def get_positions(self) -> list[Position]:
        """Get all open positions on Alpaca."""
        if not self.trading_client:
            return []

        try:
            raw_positions = self.trading_client.get_all_positions()
            positions = []
            for pos in raw_positions:
                positions.append(Position(
                    symbol=pos.symbol,
                    side="long" if float(pos.qty) > 0 else "short",
                    quantity=abs(float(pos.qty)),
                    entry_price=float(pos.avg_entry_price),
                    current_price=float(pos.current_price),
                    unrealized_pnl=float(pos.unrealized_pl),
                    unrealized_pnl_pct=float(pos.unrealized_plpc) * 100,
                    market_value=float(pos.market_value),
                    broker="alpaca",
                ))
            return positions

        except Exception as e:
            logger.error(f"Failed to get Alpaca positions: {e}")
            return []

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
        """Place an order on Alpaca with optional bracket (stop-loss + take-profit)."""
        if not self.trading_client:
            raise ConnectionError("Not connected to Alpaca")

        try:
            from alpaca.trading.requests import (
                MarketOrderRequest, LimitOrderRequest,
                StopLossRequest, TakeProfitRequest,
            )
            from alpaca.trading.enums import OrderSide, TimeInForce, OrderClass

            order_side = OrderSide.BUY if side.lower() == "buy" else OrderSide.SELL

            # Build bracket order if stop-loss and/or take-profit provided
            if stop_loss and take_profit:
                # Bracket order (entry + stop-loss + take-profit)
                if order_type == "market":
                    order_request = MarketOrderRequest(
                        symbol=symbol,
                        qty=quantity,
                        side=order_side,
                        time_in_force=TimeInForce.DAY,
                        order_class=OrderClass.BRACKET,
                        stop_loss=StopLossRequest(stop_price=round(stop_loss, 2)),
                        take_profit=TakeProfitRequest(limit_price=round(take_profit, 2)),
                    )
                else:
                    order_request = LimitOrderRequest(
                        symbol=symbol,
                        qty=quantity,
                        side=order_side,
                        time_in_force=TimeInForce.DAY,
                        limit_price=round(limit_price, 2),
                        order_class=OrderClass.BRACKET,
                        stop_loss=StopLossRequest(stop_price=round(stop_loss, 2)),
                        take_profit=TakeProfitRequest(limit_price=round(take_profit, 2)),
                    )
            elif stop_loss:
                # OTO with stop-loss only
                if order_type == "market":
                    order_request = MarketOrderRequest(
                        symbol=symbol,
                        qty=quantity,
                        side=order_side,
                        time_in_force=TimeInForce.DAY,
                        order_class=OrderClass.OTO,
                        stop_loss=StopLossRequest(stop_price=round(stop_loss, 2)),
                    )
                else:
                    order_request = LimitOrderRequest(
                        symbol=symbol,
                        qty=quantity,
                        side=order_side,
                        time_in_force=TimeInForce.DAY,
                        limit_price=round(limit_price, 2),
                        order_class=OrderClass.OTO,
                        stop_loss=StopLossRequest(stop_price=round(stop_loss, 2)),
                    )
            else:
                # Simple order
                if order_type == "market":
                    order_request = MarketOrderRequest(
                        symbol=symbol,
                        qty=quantity,
                        side=order_side,
                        time_in_force=TimeInForce.DAY,
                    )
                else:
                    order_request = LimitOrderRequest(
                        symbol=symbol,
                        qty=quantity,
                        side=order_side,
                        time_in_force=TimeInForce.DAY,
                        limit_price=round(limit_price, 2),
                    )

            # Submit the order
            result = self.trading_client.submit_order(order_data=order_request)

            order = Order(
                order_id=str(result.id),
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=limit_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                status=str(result.status.value) if result.status else "pending",
                filled_price=float(result.filled_avg_price) if result.filled_avg_price else None,
                broker="alpaca",
            )

            logger.info(
                f"📈 Alpaca Order Placed: {side.upper()} {quantity} {symbol} "
                f"(type={order_type}, SL={stop_loss}, TP={take_profit}) "
                f"→ ID: {order.order_id}"
            )
            return order

        except Exception as e:
            logger.error(f"Failed to place Alpaca order: {e}")
            raise

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending Alpaca order."""
        if not self.trading_client:
            return False

        try:
            self.trading_client.cancel_order_by_id(order_id)
            logger.info(f"Cancelled Alpaca order: {order_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to cancel Alpaca order {order_id}: {e}")
            return False

    async def get_order_status(self, order_id: str) -> Order:
        """Get status of an Alpaca order."""
        if not self.trading_client:
            raise ConnectionError("Not connected to Alpaca")

        result = self.trading_client.get_order_by_id(order_id)
        return Order(
            order_id=str(result.id),
            symbol=result.symbol,
            side=str(result.side.value),
            order_type=str(result.order_type.value) if result.order_type else "market",
            quantity=float(result.qty) if result.qty else 0,
            status=str(result.status.value) if result.status else "unknown",
            filled_price=float(result.filled_avg_price) if result.filled_avg_price else None,
            filled_at=result.filled_at,
            broker="alpaca",
        )

    async def get_market_data(
        self,
        symbol: str,
        timeframe: str = "5Min",
        limit: int = 100,
    ) -> pd.DataFrame:
        """Fetch historical OHLCV data from Alpaca."""
        if not self.data_client or not self.crypto_data_client:
            raise ConnectionError("Alpaca data clients not initialized")

        try:
            from alpaca.data.requests import StockBarsRequest, CryptoBarsRequest
            from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

            # Parse timeframe string
            tf_map = {
                "1Min": TimeFrame(1, TimeFrameUnit.Minute),
                "5Min": TimeFrame(5, TimeFrameUnit.Minute),
                "15Min": TimeFrame(15, TimeFrameUnit.Minute),
                "1Hour": TimeFrame(1, TimeFrameUnit.Hour),
                "1Day": TimeFrame(1, TimeFrameUnit.Day),
            }

            tf = tf_map.get(timeframe, TimeFrame(5, TimeFrameUnit.Minute))

            # Calculate start time based on limit
            if "Min" in timeframe:
                minutes = int(timeframe.replace("Min", ""))
                start = datetime.utcnow() - timedelta(minutes=minutes * limit * 2)
            elif "Hour" in timeframe:
                start = datetime.utcnow() - timedelta(hours=limit * 2)
            else:
                start = datetime.utcnow() - timedelta(days=limit * 2)

            is_crypto = "/" in symbol

            if is_crypto:
                request = CryptoBarsRequest(
                    symbol_or_symbols=symbol,
                    timeframe=tf,
                    start=start,
                    limit=limit,
                )
                bars = self.crypto_data_client.get_crypto_bars(request)
            else:
                request = StockBarsRequest(
                    symbol_or_symbols=symbol,
                    timeframe=tf,
                    start=start,
                    limit=limit,
                )
                bars = self.data_client.get_stock_bars(request)

            # Convert to DataFrame
            if symbol in bars.data and bars.data[symbol]:
                data = []
                for bar in bars.data[symbol]:
                    data.append({
                        "timestamp": bar.timestamp,
                        "open": float(bar.open),
                        "high": float(bar.high),
                        "low": float(bar.low),
                        "close": float(bar.close),
                        "volume": float(bar.volume),
                    })
                df = pd.DataFrame(data)
                df.set_index("timestamp", inplace=True)
                return df.tail(limit)

            return pd.DataFrame()

        except Exception as e:
            logger.error(f"Failed to fetch Alpaca data for {symbol}: {e}")
            return pd.DataFrame()

    async def get_current_price(self, symbol: str) -> float:
        """Get the latest price for a stock or crypto."""
        try:
            from alpaca.data.requests import StockLatestQuoteRequest, CryptoLatestQuoteRequest

            is_crypto = "/" in symbol

            if is_crypto:
                request = CryptoLatestQuoteRequest(symbol_or_symbols=symbol)
                quote = self.crypto_data_client.get_crypto_latest_quote(request)
            else:
                request = StockLatestQuoteRequest(symbol_or_symbols=symbol)
                quote = self.data_client.get_stock_latest_quote(request)

            if symbol in quote:
                return float(quote[symbol].ask_price)
            return 0.0

        except Exception as e:
            logger.error(f"Failed to get price for {symbol}: {e}")
            return 0.0

    async def is_market_open(self) -> bool:
        """Check if the US stock market is currently open."""
        if not self.trading_client:
            return False

        try:
            clock = self.trading_client.get_clock()
            return clock.is_open
        except Exception as e:
            logger.error(f"Failed to check market status: {e}")
            return False
