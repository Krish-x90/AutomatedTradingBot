"""Quick script: Sell BTC position on Alpaca paper trading."""
import asyncio
from alpaca.trading.client import TradingClient
from config.settings import ALPACA_API_KEY, ALPACA_SECRET_KEY

async def sell_btc():
    client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=True)

    try:
        orders = client.close_all_positions(cancel_orders=True)
        print(f"Positions Closed! Sent liquidation orders.")
        for order in orders:
            if hasattr(order, 'id'):
                print(f"  Order ID: {order.id}, Status: {order.status}")
            else:
                print(f"  Closed: {order.symbol if hasattr(order, 'symbol') else order}")
    except Exception as e:
        print(f"Failed to close positions: {e}")

asyncio.run(sell_btc())
