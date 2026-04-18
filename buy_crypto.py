"""Quick script: Buy $100 of multiple cryptocurrencies on Alpaca paper trading."""
import asyncio
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from config.settings import ALPACA_API_KEY, ALPACA_SECRET_KEY

async def buy_crypto():
    client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=True)

    assets = ["BTC/USD", "ETH/USD", "XRP/USD", "TRX/USD"]
    amount = 100.0

    print("Submitting market orders...")
    for symbol in assets:
        try:
            order_data = MarketOrderRequest(
                symbol=symbol,
                notional=amount,
                side=OrderSide.BUY,
                time_in_force=TimeInForce.GTC,
            )
            order = client.submit_order(order_data)
            print(f"✅ Ordered ${amount} of {symbol}. Set status: {order.status}")
        except Exception as e:
            print(f"❌ Failed to order {symbol}: {e}")

asyncio.run(buy_crypto())
