"""
Broker-specific configurations for Alpaca and Coinbase.
"""

from config.settings import IS_PAPER


# ─── Alpaca Configuration ──────────────────────────────────────
ALPACA_CONFIG = {
    "paper": {
        "base_url": "https://paper-api.alpaca.markets",
        "data_url": "https://data.alpaca.markets",
        "stream_url": "wss://stream.data.alpaca.markets",
    },
    "live": {
        "base_url": "https://api.alpaca.markets",
        "data_url": "https://data.alpaca.markets",
        "stream_url": "wss://stream.data.alpaca.markets",
    },
    "rate_limit": {
        "orders_per_minute": 200,
        "data_requests_per_minute": 200,
    },
    "fees": {
        "commission": 0.0,       # Alpaca is commission-free
        "estimated_slippage": 0.0005,  # 0.05% estimated slippage
    },
    "fractional_shares": True,   # Critical for small capital
    "supported_order_types": ["market", "limit", "stop", "stop_limit", "trailing_stop"],
    "supported_timeframes": ["1Min", "5Min", "15Min", "1Hour", "1Day"],
}

# ─── Coinbase Configuration ────────────────────────────────────
COINBASE_CONFIG = {
    "sandbox": {
        "base_url": "https://api-public.sandbox.exchange.coinbase.com",
    },
    "live": {
        "base_url": "https://api.coinbase.com",
    },
    "rate_limit": {
        "requests_per_second": 10,
        "orders_per_second": 5,
    },
    "fees": {
        "taker_fee": 0.006,      # 0.6% taker fee
        "maker_fee": 0.004,      # 0.4% maker fee
        "estimated_slippage": 0.001,  # 0.1% crypto slippage
    },
    "fractional_trading": True,
    "supported_order_types": ["market", "limit"],
    "min_order_size_usd": 1.0,   # Minimum $1 order
}

# ─── Active Mode ───────────────────────────────────────────────
def get_alpaca_urls():
    """Get active Alpaca URLs based on trading mode."""
    mode = "paper" if IS_PAPER else "live"
    return ALPACA_CONFIG[mode]

def get_coinbase_urls():
    """Get active Coinbase URLs based on trading mode."""
    mode = "sandbox" if IS_PAPER else "live"
    return COINBASE_CONFIG[mode]
