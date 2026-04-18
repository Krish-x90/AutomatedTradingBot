"""
Backtesting Engine.
Tests trading strategies against historical data to evaluate performance
before risking real capital.
"""

import pandas as pd
import numpy as np
from datetime import datetime
from loguru import logger
from typing import Optional

from data.market_data import MarketDataEngine
from strategies.strategy_ensemble import StrategyEnsemble
from risk.risk_manager import RiskManager
from risk.circuit_breaker import CircuitBreaker
from backtest.performance import PerformanceAnalyzer


class Backtester:
    """
    Historical backtesting engine.
    Replays market data through strategies and simulates trades.
    """

    def __init__(self):
        self.market_data = MarketDataEngine()
        self.ensemble = StrategyEnsemble()
        self.risk_manager = RiskManager()
        self.trades = []         # Completed trade records
        self.equity_curve = []   # Balance over time
        self.initial_capital = 0

    async def run_backtest(
        self,
        broker,
        symbol: str,
        timeframe: str = "5Min",
        lookback_bars: int = 2000,
        initial_capital: float = 36.0,  # ~₹3000 in USD
        market: str = "us",
        slippage_pct: float = 0.0005,
        fee_pct: float = 0.001,
    ) -> dict:
        """
        Run a backtest for a single symbol.
        
        Args:
            broker: Broker adapter for data fetching
            symbol: Ticker to backtest
            timeframe: Candle timeframe
            lookback_bars: Number of historical bars
            initial_capital: Starting capital in USD
            market: "us" or "crypto"
            slippage_pct: Simulated slippage percentage
            fee_pct: Simulated fee percentage
        
        Returns:
            Performance report dict
        """
        logger.info(f"🔬 Starting backtest: {symbol} ({timeframe}) | Capital: ${initial_capital}")

        self.initial_capital = initial_capital
        self.trades = []
        self.equity_curve = []

        # Fetch historical data
        df = await broker.get_market_data(symbol, timeframe, lookback_bars)
        if df.empty or len(df) < 100:
            logger.error(f"Insufficient data for backtest: {len(df)} bars")
            return {"error": "Insufficient data"}

        # Compute indicators
        df = self.market_data.compute_indicators(df)
        if df.empty:
            return {"error": "Failed to compute indicators"}

        # Simulation state
        capital = initial_capital
        position = None  # {side, entry_price, quantity, stop_loss, take_profit}
        circuit = CircuitBreaker()
        circuit.current_balance = capital
        circuit.peak_balance = capital

        # Walk through each bar
        for i in range(1, len(df)):
            current = df.iloc[i]
            previous = df.iloc[i-1]

            current_price = current["close"]
            timestamp = df.index[i] if hasattr(df.index[i], 'isoformat') else datetime.utcnow()

            # Record equity
            position_value = 0
            if position:
                if position["side"] == "buy":
                    position_value = position["quantity"] * (current_price - position["entry_price"])
                else:
                    position_value = position["quantity"] * (position["entry_price"] - current_price)

            self.equity_curve.append({
                "timestamp": timestamp,
                "equity": capital + position_value,
            })

            # ─── Check open position for exit ──────────────────
            if position:
                should_exit = False
                exit_reason = ""

                if position["side"] == "buy":
                    # Check stop-loss
                    if current["low"] <= position["stop_loss"]:
                        should_exit = True
                        exit_price = position["stop_loss"]
                        exit_reason = "stop_loss"
                    # Check take-profit
                    elif current["high"] >= position["take_profit"]:
                        should_exit = True
                        exit_price = position["take_profit"]
                        exit_reason = "take_profit"
                else:  # sell/short
                    if current["high"] >= position["stop_loss"]:
                        should_exit = True
                        exit_price = position["stop_loss"]
                        exit_reason = "stop_loss"
                    elif current["low"] <= position["take_profit"]:
                        should_exit = True
                        exit_price = position["take_profit"]
                        exit_reason = "take_profit"

                if should_exit:
                    # Apply slippage
                    if position["side"] == "buy":
                        exit_price *= (1 - slippage_pct)
                    else:
                        exit_price *= (1 + slippage_pct)

                    # Calculate P&L
                    if position["side"] == "buy":
                        gross_pnl = (exit_price - position["entry_price"]) * position["quantity"]
                    else:
                        gross_pnl = (position["entry_price"] - exit_price) * position["quantity"]

                    fees = position["quantity"] * exit_price * fee_pct
                    net_pnl = gross_pnl - fees

                    capital += net_pnl + (position["quantity"] * position["entry_price"])
                    is_win = net_pnl > 0

                    self.trades.append({
                        "symbol": symbol,
                        "side": position["side"],
                        "entry_price": position["entry_price"],
                        "exit_price": round(exit_price, 4),
                        "quantity": position["quantity"],
                        "pnl": round(net_pnl, 4),
                        "pnl_pct": round(net_pnl / (position["quantity"] * position["entry_price"]) * 100, 2),
                        "fees": round(fees, 4),
                        "exit_reason": exit_reason,
                        "strategy": position.get("strategy", "ensemble"),
                        "is_win": is_win,
                        "timestamp": timestamp,
                    })

                    circuit.record_trade_result(net_pnl, is_win)
                    position = None

            # ─── Check for new entry signal ────────────────────
            if position is None:
                # Check circuit breaker
                can_trade, reason = circuit.can_trade()
                if not can_trade:
                    continue

                # Build latest values dict
                latest = self.market_data.get_latest_values(df.iloc[max(0, i-1):i+1])
                if not latest:
                    continue

                # Run ensemble
                signal, _ = self.ensemble.analyze(
                    df.iloc[max(0, i-50):i+1],
                    symbol,
                    latest,
                )

                if signal and signal.action in ["BUY", "SELL"]:
                    # Validate with risk manager
                    validation = self.risk_manager.validate_trade(
                        signal.entry_price,
                        signal.stop_loss,
                        signal.take_profit,
                        market=market,
                        current_positions=0,
                    )

                    if validation["approved"] and validation["quantity"] > 0:
                        entry_price = current_price * (1 + slippage_pct if signal.action == "BUY" else 1 - slippage_pct)
                        quantity = min(validation["quantity"], capital / entry_price)

                        if quantity * entry_price >= 1.0:
                            capital -= quantity * entry_price
                            position = {
                                "side": signal.action.lower(),
                                "entry_price": round(entry_price, 4),
                                "quantity": round(quantity, 6),
                                "stop_loss": signal.stop_loss,
                                "take_profit": signal.take_profit,
                                "strategy": signal.strategy_name,
                            }

        # Close any remaining position at last price
        if position:
            last_price = df.iloc[-1]["close"]
            if position["side"] == "buy":
                pnl = (last_price - position["entry_price"]) * position["quantity"]
            else:
                pnl = (position["entry_price"] - last_price) * position["quantity"]

            capital += pnl + (position["quantity"] * position["entry_price"])
            self.trades.append({
                "symbol": symbol, "side": position["side"],
                "entry_price": position["entry_price"],
                "exit_price": last_price, "quantity": position["quantity"],
                "pnl": round(pnl, 4), "exit_reason": "end_of_data",
                "is_win": pnl > 0, "timestamp": datetime.utcnow(),
            })

        # Generate performance report
        analyzer = PerformanceAnalyzer()
        report = analyzer.analyze(self.trades, self.equity_curve, initial_capital, capital)

        logger.info(
            f"🔬 Backtest complete: {symbol} | "
            f"Trades: {report['total_trades']} | "
            f"Win Rate: {report['win_rate']:.0%} | "
            f"P&L: ${report['total_pnl']:.2f} ({report['total_pnl_pct']:+.1f}%) | "
            f"Sharpe: {report['sharpe_ratio']:.2f}"
        )

        return report
