"""
Strategy Ensemble — Multi-Strategy Combiner.
Combines signals from all strategies using weighted voting.
Only executes when combined confidence exceeds threshold.
"""

import pandas as pd
from typing import Optional
from loguru import logger

from strategies.base_strategy import BaseStrategy, Signal
from strategies.ema_crossover import EMACrossoverStrategy
from strategies.rsi_vwap import RSIVWAPStrategy
from strategies.macd_scalping import MACDScalpingStrategy
from strategies.politician_follow import PoliticianFollowStrategy
from config.settings import STRATEGY_WEIGHTS, ENSEMBLE_MIN_CONFIDENCE


class StrategyEnsemble:
    """
    Combines multiple strategy signals using weighted voting.
    
    Weights:
        - EMA Crossover:     30%
        - RSI + VWAP:        25%
        - MACD Scalping:     25%
        - Politician Follow: 20%
    
    Only executes trade if combined confidence > 60%.
    """

    def __init__(self):
        self.strategies = {
            "ema_crossover": EMACrossoverStrategy(),
            "rsi_vwap": RSIVWAPStrategy(),
            "macd_scalping": MACDScalpingStrategy(),
            "politician_follow": PoliticianFollowStrategy(),
        }
        self.weights = STRATEGY_WEIGHTS.copy()
        self.min_confidence = ENSEMBLE_MIN_CONFIDENCE

    def update_politician_data(self, politician_trades: list[dict]):
        """Pass politician trade data to the politician strategy."""
        self.strategies["politician_follow"].update_politician_data(politician_trades)

    def analyze(self, df: pd.DataFrame, symbol: str, latest: dict) -> tuple[Optional[Signal], list[Signal]]:
        """
        Run all strategies and combine their signals.
        
        Args:
            df: DataFrame with OHLCV + indicators
            symbol: Ticker symbol
            latest: Latest indicator values dict
        
        Returns:
            Tuple of (final_signal_or_None, list_of_all_individual_signals)
        """
        individual_signals = []

        # Run each strategy
        for name, strategy in self.strategies.items():
            try:
                signal = strategy.analyze(df, symbol, latest)
                individual_signals.append(signal)
            except Exception as e:
                logger.error(f"Strategy {name} failed for {symbol}: {e}")
                # On error, generate a HOLD signal
                individual_signals.append(Signal(
                    action="HOLD", symbol=symbol, confidence=0,
                    entry_price=latest.get("close", 0), stop_loss=0, take_profit=0,
                    strategy_name=name, reasoning=f"Error: {str(e)}"
                ))

        # ─── Weighted Voting ──────────────────────────────────
        buy_score = 0
        sell_score = 0
        total_weight = sum(self.weights.values())

        buy_signals = []
        sell_signals = []

        for signal in individual_signals:
            weight = self.weights.get(signal.strategy_name, 0)

            if signal.action == "BUY":
                buy_score += weight * signal.confidence
                buy_signals.append(signal)
            elif signal.action == "SELL":
                sell_score += weight * signal.confidence
                sell_signals.append(signal)

        # Normalize scores
        buy_score = buy_score / total_weight if total_weight > 0 else 0
        sell_score = sell_score / total_weight if total_weight > 0 else 0

        logger.debug(
            f"Ensemble for {symbol}: BUY={buy_score:.2%}, SELL={sell_score:.2%}, "
            f"threshold={self.min_confidence:.0%}"
        )

        # ─── Decision Logic ──────────────────────────────────

        # Rule 1: If both buy and sell are strong, don't trade (conflicting)
        if buy_score > 0.3 and sell_score > 0.3:
            logger.debug(f"Ensemble HOLD for {symbol}: Conflicting signals")
            return None, individual_signals

        # Rule 2: Check if BUY passes threshold
        if buy_score >= self.min_confidence and buy_score > sell_score:
            # Use the highest-confidence BUY signal for entry/exit levels
            best_buy = max(buy_signals, key=lambda s: s.confidence)

            final_signal = Signal(
                action="BUY",
                symbol=symbol,
                confidence=buy_score,
                entry_price=best_buy.entry_price,
                stop_loss=best_buy.stop_loss,
                take_profit=best_buy.take_profit,
                strategy_name="ensemble",
                reasoning=self._build_reasoning("BUY", buy_signals, buy_score),
            )

            logger.info(
                f"🎯 Ensemble BUY for {symbol} | Confidence: {buy_score:.0%} | "
                f"Strategies: {len(buy_signals)}/{len(individual_signals)} agree"
            )
            return final_signal, individual_signals

        # Rule 3: Check if SELL passes threshold
        if sell_score >= self.min_confidence and sell_score > buy_score:
            best_sell = max(sell_signals, key=lambda s: s.confidence)

            final_signal = Signal(
                action="SELL",
                symbol=symbol,
                confidence=sell_score,
                entry_price=best_sell.entry_price,
                stop_loss=best_sell.stop_loss,
                take_profit=best_sell.take_profit,
                strategy_name="ensemble",
                reasoning=self._build_reasoning("SELL", sell_signals, sell_score),
            )

            logger.info(
                f"🎯 Ensemble SELL for {symbol} | Confidence: {sell_score:.0%} | "
                f"Strategies: {len(sell_signals)}/{len(individual_signals)} agree"
            )
            return final_signal, individual_signals

        # No signal meets threshold
        return None, individual_signals

    def _build_reasoning(self, action: str, signals: list[Signal], score: float) -> str:
        """Build a human-readable reasoning string for the ensemble decision."""
        strategy_names = [s.strategy_name for s in signals]
        reasons = " | ".join([f"{s.strategy_name}: {s.reasoning[:50]}" for s in signals])
        return (
            f"Ensemble {action} (score={score:.0%}). "
            f"Agreeing strategies: {', '.join(strategy_names)}. "
            f"Details: [{reasons}]"
        )

    def update_weights_from_performance(self, strategy_performance: dict):
        """
        Adaptively adjust strategy weights based on recent performance.
        Called periodically (e.g., weekly).
        
        Args:
            strategy_performance: {strategy_name: {"wins": n, "losses": n, "pnl": float}}
        """
        if not strategy_performance:
            return

        # Calculate win rates
        win_rates = {}
        for name, perf in strategy_performance.items():
            total = perf.get("wins", 0) + perf.get("losses", 0)
            if total >= 10:  # Need minimum 10 trades for meaningful data
                win_rates[name] = perf["wins"] / total
            else:
                win_rates[name] = 0.5  # Default neutral weight

        if not win_rates:
            return

        # Normalize win rates to weights (keep minimum weight of 0.10)
        total_wr = sum(win_rates.values())
        if total_wr > 0:
            for name in win_rates:
                new_weight = max(win_rates[name] / total_wr, 0.10)
                old_weight = self.weights.get(name, 0.25)
                # Smooth transition (70% old, 30% new)
                self.weights[name] = old_weight * 0.7 + new_weight * 0.3

            logger.info(f"📊 Updated strategy weights: {self.weights}")
