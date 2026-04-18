"""
Coinbase broker adapter for cryptocurrency trading.
Uses the official coinbase-advanced-py SDK.
SECURITY: Only trade and view permissions — NO withdrawal access.
"""

import uuid
from datetime import datetime, timedelta
from typing import Optional
import pandas as pd
from loguru import logger

from brokers.base_broker import BaseBroker, Position, Order, AccountInfo
from config.settings import COINBASE_API_KEY, COINBASE_API_SECRET, IS_PAPER


class CoinbaseBroker(BaseBroker):
    """Coinbase Advanced Trade broker implementation for crypto."""

    def __init__(self):
        super().__init__(name="coinbase")
        self.client = None

    async def connect(self) -> bool:
        """Connect to Coinbase Advanced Trade API."""
        try:
            from coinbase.rest import RESTClient

            if not COINBASE_API_KEY or not COINBASE_API_SECRET:
                logger.warning("Coinbase API keys not configured. Running in demo mode.")
                self.connected = False
                return False

            self.client = RESTClient(
                api_key=COINBASE_API_KEY,
                api_secret=COINBASE_API_SECRET,
            )

            # Verify connection by fetching account info
            accounts = self.client.get_accounts()
            self.connected = True

            total_balance = 0
            if accounts and hasattr(accounts, 'accounts'):
                for acc in accounts.accounts:
                    if hasattr(acc, 'available_balance') and acc.available_balance:
                        total_balance += float(acc.available_balance.value or 0)

            logger.info(
                f"Connected to Coinbase ({'Sandbox' if IS_PAPER else 'Live'}) | "
                f"Total Balance: ${total_balance:.2f}"
            )
            return True

        except Exception as e:
            logger.error(f"Failed to connect to Coinbase: {e}")
            self.connected = False
            return False

    async def disconnect(self) -> None:
        """Disconnect from Coinbase."""
        self.client = None
        self.connected = False
        logger.info("Disconnected from Coinbase")

    async def get_account_info(self) -> AccountInfo:
        """Get Coinbase account balances."""
        if not self.client:
            raise ConnectionError("Not connected to Coinbase")

        try:
            accounts = self.client.get_accounts()
            total_balance = 0.0
            cash = 0.0

            if accounts and hasattr(accounts, 'accounts'):
                for acc in accounts.accounts:
                    bal = float(acc.available_balance.value or 0) if acc.available_balance else 0
                    total_balance += bal
                    if acc.currency == "USD":
                        cash = bal

            return AccountInfo(
                balance=total_balance,
                buying_power=cash,
                equity=total_balance,
                cash=cash,
                broker="coinbase",
            )

        except Exception as e:
            logger.error(f"Failed to get Coinbase account info: {e}")
            return AccountInfo(
                balance=0, buying_power=0, equity=0, cash=0, broker="coinbase"
            )

    async def get_positions(self) -> list[Position]:
        """Get all crypto positions (non-zero balances)."""
        if not self.client:
            return []

        try:
            accounts = self.client.get_accounts()
            positions = []

            if accounts and hasattr(accounts, 'accounts'):
                for acc in accounts.accounts:
                    bal = float(acc.available_balance.value or 0) if acc.available_balance else 0
                    if bal > 0 and acc.currency != "USD":
                        product_id = f"{acc.currency}-USD"
                        try:
                            product = self.client.get_product(product_id=product_id)
                            current_price = float(product.price) if product and product.price else 0
                        except Exception:
                            current_price = 0

                        market_value = bal * current_price
                        if market_value > 0.01:  # Ignore dust
                            positions.append(Position(
                                symbol=product_id,
                                side="long",
                                quantity=bal,
                                entry_price=0,  # Coinbase doesn't track avg entry easily
                                current_price=current_price,
                                unrealized_pnl=0,
                                unrealized_pnl_pct=0,
                                market_value=market_value,
                                broker="coinbase",
                            ))

            return positions

        except Exception as e:
            logger.error(f"Failed to get Coinbase positions: {e}")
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
        """
        Place a crypto order on Coinbase.
        
        Note: Coinbase doesn't support native bracket orders.
        Stop-loss and take-profit are managed by the bot's risk module.
        """
        if not self.client:
            raise ConnectionError("Not connected to Coinbase")

        try:
            client_order_id = str(uuid.uuid4())

            if order_type == "market":
                if side.lower() == "buy":
                    # For market buys, use quote_size (USD amount)
                    quote_size = str(round(quantity * (limit_price or await self.get_current_price(symbol)), 2))
                    result = self.client.market_order_buy(
                        client_order_id=client_order_id,
                        product_id=symbol,
                        quote_size=quote_size,
                    )
                else:
                    result = self.client.market_order_sell(
                        client_order_id=client_order_id,
                        product_id=symbol,
                        base_size=str(quantity),
                    )
            elif order_type == "limit":
                if side.lower() == "buy":
                    result = self.client.limit_order_gtc_buy(
                        client_order_id=client_order_id,
                        product_id=symbol,
                        base_size=str(quantity),
                        limit_price=str(round(limit_price, 2)),
                    )
                else:
                    result = self.client.limit_order_gtc_sell(
                        client_order_id=client_order_id,
                        product_id=symbol,
                        base_size=str(quantity),
                        limit_price=str(round(limit_price, 2)),
                    )
            else:
                raise ValueError(f"Unsupported order type for Coinbase: {order_type}")

            order_id = ""
            status = "pending"
            if result:
                if hasattr(result, 'order_id'):
                    order_id = result.order_id
                elif hasattr(result, 'success_response') and result.success_response:
                    order_id = result.success_response.order_id
                status = "submitted"

            order = Order(
                order_id=order_id or client_order_id,
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=limit_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                status=status,
                broker="coinbase",
            )

            logger.info(
                f"🪙 Coinbase Order Placed: {side.upper()} {quantity} {symbol} "
                f"(type={order_type}) → ID: {order.order_id}"
            )
            return order

        except Exception as e:
            logger.error(f"Failed to place Coinbase order: {e}")
            raise

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending Coinbase order."""
        if not self.client:
            return False

        try:
            self.client.cancel_orders(order_ids=[order_id])
            logger.info(f"Cancelled Coinbase order: {order_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to cancel Coinbase order {order_id}: {e}")
            return False

    async def get_order_status(self, order_id: str) -> Order:
        """Get status of a Coinbase order."""
        if not self.client:
            raise ConnectionError("Not connected to Coinbase")

        try:
            result = self.client.get_order(order_id=order_id)
            return Order(
                order_id=order_id,
                symbol=result.product_id if result else "",
                side=result.side if result else "",
                order_type=result.order_type if result else "market",
                quantity=float(result.filled_size or 0) if result else 0,
                status=result.status if result else "unknown",
                broker="coinbase",
            )
        except Exception as e:
            logger.error(f"Failed to get Coinbase order status: {e}")
            return Order(
                order_id=order_id, symbol="", side="", order_type="",
                quantity=0, status="error", broker="coinbase"
            )

    async def get_market_data(
        self,
        symbol: str,
        timeframe: str = "5Min",
        limit: int = 100,
    ) -> pd.DataFrame:
        """Fetch historical OHLCV candles from Coinbase."""
        if not self.client:
            raise ConnectionError("Not connected to Coinbase")

        try:
            # Map timeframes to Coinbase granularity
            granularity_map = {
                "1Min": "ONE_MINUTE",
                "5Min": "FIVE_MINUTE",
                "15Min": "FIFTEEN_MINUTE",
                "1Hour": "ONE_HOUR",
                "1Day": "ONE_DAY",
            }

            granularity = granularity_map.get(timeframe, "FIVE_MINUTE")

            # Calculate time range
            now = datetime.utcnow()
            tf_minutes = {
                "1Min": 1, "5Min": 5, "15Min": 15, "1Hour": 60, "1Day": 1440
            }
            minutes = tf_minutes.get(timeframe, 5) * limit
            start = now - timedelta(minutes=minutes)

            candles = self.client.get_candles(
                product_id=symbol,
                start=str(int(start.timestamp())),
                end=str(int(now.timestamp())),
                granularity=granularity,
            )

            if candles and hasattr(candles, 'candles') and candles.candles:
                data = []
                for c in candles.candles:
                    data.append({
                        "timestamp": datetime.fromtimestamp(int(c.start)),
                        "open": float(c.open),
                        "high": float(c.high),
                        "low": float(c.low),
                        "close": float(c.close),
                        "volume": float(c.volume),
                    })

                df = pd.DataFrame(data)
                df.sort_values("timestamp", inplace=True)
                df.set_index("timestamp", inplace=True)
                return df.tail(limit)

            return pd.DataFrame()

        except Exception as e:
            logger.error(f"Failed to fetch Coinbase data for {symbol}: {e}")
            return pd.DataFrame()

    async def get_current_price(self, symbol: str) -> float:
        """Get the current price of a crypto pair."""
        if not self.client:
            return 0.0

        try:
            product = self.client.get_product(product_id=symbol)
            if product and product.price:
                return float(product.price)
            return 0.0
        except Exception as e:
            logger.error(f"Failed to get price for {symbol}: {e}")
            return 0.0

    async def is_market_open(self) -> bool:
        """Crypto markets are always open."""
        return True
