"""
Global settings for the Trading Bot.
Loads configuration from .env file and provides typed access to all settings.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(PROJECT_ROOT / ".env")


# ─── Trading Mode ───────────────────────────────────────────────
TRADING_MODE = os.getenv("TRADING_MODE", "paper")  # "paper" or "live"
IS_PAPER = TRADING_MODE.lower() == "paper"

# ─── Capital ────────────────────────────────────────────────────
TOTAL_CAPITAL_INR = float(os.getenv("TOTAL_CAPITAL", "3000"))
USD_INR_RATE = 83.0  # Approximate conversion rate
TOTAL_CAPITAL_USD = TOTAL_CAPITAL_INR / USD_INR_RATE

US_ALLOCATION_PCT = float(os.getenv("US_ALLOCATION_PCT", "40")) / 100
CRYPTO_ALLOCATION_PCT = float(os.getenv("CRYPTO_ALLOCATION_PCT", "30")) / 100
CASH_RESERVE_PCT = float(os.getenv("CASH_RESERVE_PCT", "30")) / 100

US_CAPITAL_USD = TOTAL_CAPITAL_USD * US_ALLOCATION_PCT
CRYPTO_CAPITAL_USD = TOTAL_CAPITAL_USD * CRYPTO_ALLOCATION_PCT
CASH_RESERVE_USD = TOTAL_CAPITAL_USD * CASH_RESERVE_PCT

# ─── Risk Management ───────────────────────────────────────────
RISK_PER_TRADE_PCT = float(os.getenv("RISK_PER_TRADE_PCT", "1")) / 100
MAX_DAILY_LOSS_PCT = float(os.getenv("MAX_DAILY_LOSS_PCT", "5")) / 100
MAX_CONSECUTIVE_LOSSES = int(os.getenv("MAX_CONSECUTIVE_LOSSES", "3"))
MAX_OPEN_POSITIONS = int(os.getenv("MAX_OPEN_POSITIONS", "3"))
MAX_DRAWDOWN_PCT = float(os.getenv("MAX_DRAWDOWN_PCT", "15")) / 100

# ─── API Keys ──────────────────────────────────────────────────
ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "")

COINBASE_API_KEY = os.getenv("COINBASE_API_KEY", "")
COINBASE_API_SECRET = os.getenv("COINBASE_API_SECRET", "")

MARKETAUX_API_KEY = os.getenv("MARKETAUX_API_KEY", "")
FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "")

# ─── Technical Indicator Parameters ────────────────────────────
INDICATOR_PARAMS = {
    "ema_fast": 9,
    "ema_slow": 21,
    "ema_trend": 50,
    "rsi_period": 14,
    "rsi_overbought": 70,
    "rsi_oversold": 30,
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "atr_period": 14,
    "bb_period": 20,
    "bb_std": 2,
    "volume_avg_period": 20,
}

# ─── Strategy Weights (Ensemble) ──────────────────────────────
STRATEGY_WEIGHTS = {
    "ema_crossover": 0.30,
    "rsi_vwap": 0.25,
    "macd_scalping": 0.25,
    "politician_follow": 0.20,
}

ENSEMBLE_MIN_CONFIDENCE = 0.60  # Minimum confidence to execute trade

# ─── Watchlists ────────────────────────────────────────────────
US_WATCHLIST = [
    "AAPL", "MSFT", "GOOGL", "AMZN", "TSLA",
    "NVDA", "META", "AMD", "NFLX", "CRM",
    "PYPL", "INTC", "BA", "DIS", "JPM",
    "V", "MA", "COST", "WMT", "HD",
]

CRYPTO_WATCHLIST = [
    "BTC/USD", "ETH/USD", "SOL/USD", "BCH/USD", "XRP/USD",
    "LTC/USD", "AVAX/USD", "LINK/USD", "UNI/USD", "DOGE/USD",
]

# ─── Market Hours (in UTC) ─────────────────────────────────────
US_MARKET_OPEN_UTC = "13:30"   # 9:30 AM EST
US_MARKET_CLOSE_UTC = "20:00"  # 4:00 PM EST
CRYPTO_ALWAYS_OPEN = True

# ─── Scan Frequency (seconds) ─────────────────────────────────
US_SCAN_INTERVAL = 60        # Every 1 minute during market hours
CRYPTO_SCAN_INTERVAL = 300   # Every 5 minutes

# ─── Database ──────────────────────────────────────────────────
DATABASE_PATH = PROJECT_ROOT / "data" / "trading_bot.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"

# ─── Logging ───────────────────────────────────────────────────
LOG_DIR = PROJECT_ROOT / "logs"
LOG_LEVEL = "INFO"

# ─── Dashboard ─────────────────────────────────────────────────
DASHBOARD_HOST = "127.0.0.1"
DASHBOARD_PORT = 8000

# ─── Stop-Loss Multipliers ────────────────────────────────────
STOP_LOSS_ATR_MULTIPLIERS = {
    "ema_crossover": 1.5,
    "rsi_vwap": 0.5,
    "macd_scalping": 1.0,
    "politician_follow": 2.0,
}

TAKE_PROFIT_ATR_MULTIPLIERS = {
    "ema_crossover": 2.0,
    "rsi_vwap": 1.0,
    "macd_scalping": 1.5,
    "politician_follow": 3.0,
}
