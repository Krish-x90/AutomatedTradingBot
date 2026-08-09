# 🤖 Trading Bot — US Stocks & Crypto

![Trading Bot Dashboard](assets/screenshot.png)

Algorithmic trading bot with paper trading support, 4 strategies, politician trade intelligence, and a real-time web dashboard.

## ⚡ Quick Start


```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Add your API keys to .env
# Edit .env and fill in your Alpaca + Coinbase keys

# 3. Run in paper trading mode
python main.py run

# 4. Launch the dashboard
python main.py dashboard
# Visit http://127.0.0.1:8000
```

## 🎯 Features

- **Dual Market**: US stocks (Alpaca) + Crypto (Coinbase)
- **4 Strategies**: EMA Crossover, RSI+VWAP, MACD Momentum, Politician Follow
- **Risk Management**: 1% rule, ATR stop-losses, circuit breakers
- **Politician Intel**: Scrapes congressional trading data
- **Web Dashboard**: Real-time P&L, equity curve, trade history
- **Paper Trading**: Test without risking real money
- **Backtesting**: Test strategies on historical data

## 📊 Commands

| Command | Description |
|---------|-------------|
| `python main.py run` | Start the bot |
| `python main.py backtest --symbol AAPL` | Backtest a symbol |
| `python main.py dashboard` | Launch web dashboard |
| `python main.py status` | Check accounts & positions |

## ⚠️ Disclaimer

This bot is for educational purposes. No trading bot can guarantee profits. Never trade money you cannot afford to lose.
