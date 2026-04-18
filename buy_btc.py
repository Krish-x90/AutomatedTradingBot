"""Quick script: Buy $1 of BTC on Alpaca paper trading."""
import asyncio
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from config.settings import ALPACA_API_KEY, ALPACA_SECRET_KEY

async def buy_btc():
    client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=True)

    account = client.get_account()
    print(f"Account Balance: ${float(account.equity):,.2f}")

    # Place $1 BTC order using notional (dollar amount)
    order_data = MarketOrderRequest(
        symbol="BTC/USD",
        notional=10.0,
        side=OrderSide.BUY,
        time_in_force=TimeInForce.GTC,
    )

    order = client.submit_order(order_data)
    print(f"Order Placed!")
    print(f"  Symbol: {order.symbol}")
    print(f"  Side: {order.side}")
    print(f"  Status: {order.status}")
    print(f"  Order ID: {order.id}")
    print(f"  Notional: $1.00")

asyncio.run(buy_btc())
