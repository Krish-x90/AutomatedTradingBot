"""
Performance Analytics.
Calculates Sharpe ratio, max drawdown, win rate, profit factor, etc.
"""

import numpy as np
from loguru import logger


class PerformanceAnalyzer:
    """Analyzes backtest and live trading performance."""

    def analyze(
        self,
        trades: list[dict],
        equity_curve: list[dict],
        initial_capital: float,
        final_capital: float,
    ) -> dict:
        """
        Generate comprehensive performance report.
        
        Args:
            trades: List of trade dicts with pnl, is_win, etc.
            equity_curve: List of {timestamp, equity} dicts
            initial_capital: Starting capital
            final_capital: Ending capital
        
        Returns:
            Performance report dict
        """
        if not trades:
            return self._empty_report(initial_capital)

        # ─── Basic Stats ──────────────────────────────────────
        total_trades = len(trades)
        wins = [t for t in trades if t.get("is_win", False)]
        losses = [t for t in trades if not t.get("is_win", False)]

        win_count = len(wins)
        loss_count = len(losses)
        win_rate = win_count / total_trades if total_trades > 0 else 0

        # ─── P&L Stats ────────────────────────────────────────
        pnl_values = [t.get("pnl", 0) for t in trades]
        total_pnl = sum(pnl_values)
        total_pnl_pct = (total_pnl / initial_capital) * 100 if initial_capital > 0 else 0

        avg_win = np.mean([t["pnl"] for t in wins]) if wins else 0
        avg_loss = np.mean([t["pnl"] for t in losses]) if losses else 0

        largest_win = max([t["pnl"] for t in wins]) if wins else 0
        largest_loss = min([t["pnl"] for t in losses]) if losses else 0

        # ─── Profit Factor ────────────────────────────────────
        gross_profit = sum([t["pnl"] for t in wins]) if wins else 0
        gross_loss = abs(sum([t["pnl"] for t in losses])) if losses else 0.001
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

        # ─── Sharpe Ratio ─────────────────────────────────────
        if len(pnl_values) > 1:
            returns = np.array(pnl_values) / initial_capital
            sharpe = self._calculate_sharpe(returns)
        else:
            sharpe = 0.0

        # ─── Max Drawdown ─────────────────────────────────────
        max_drawdown, max_drawdown_pct = self._calculate_max_drawdown(equity_curve)

        # ─── Consecutive Losses ───────────────────────────────
        max_consecutive_losses = self._max_consecutive(trades, False)
        max_consecutive_wins = self._max_consecutive(trades, True)

        # ─── Trade Duration Stats ─────────────────────────────
        exit_reasons = {}
        for t in trades:
            reason = t.get("exit_reason", "unknown")
            exit_reasons[reason] = exit_reasons.get(reason, 0) + 1

        # ─── Strategy Breakdown ───────────────────────────────
        strategy_stats = {}
        for t in trades:
            strat = t.get("strategy", "unknown")
            if strat not in strategy_stats:
                strategy_stats[strat] = {"wins": 0, "losses": 0, "pnl": 0}
            if t.get("is_win"):
                strategy_stats[strat]["wins"] += 1
            else:
                strategy_stats[strat]["losses"] += 1
            strategy_stats[strat]["pnl"] += t.get("pnl", 0)

        return {
            # Overview
            "total_trades": total_trades,
            "win_count": win_count,
            "loss_count": loss_count,
            "win_rate": round(win_rate, 4),

            # P&L
            "total_pnl": round(total_pnl, 4),
            "total_pnl_pct": round(total_pnl_pct, 2),
            "initial_capital": round(initial_capital, 4),
            "final_capital": round(final_capital, 4),
            "avg_win": round(avg_win, 4),
            "avg_loss": round(avg_loss, 4),
            "largest_win": round(largest_win, 4),
            "largest_loss": round(largest_loss, 4),

            # Risk Metrics
            "profit_factor": round(profit_factor, 4),
            "sharpe_ratio": round(sharpe, 4),
            "max_drawdown": round(max_drawdown, 4),
            "max_drawdown_pct": round(max_drawdown_pct, 4),
            "max_consecutive_losses": max_consecutive_losses,
            "max_consecutive_wins": max_consecutive_wins,

            # Breakdown
            "exit_reasons": exit_reasons,
            "strategy_stats": strategy_stats,
            "trades": trades,
            "equity_curve": equity_curve,
        }

    def _calculate_sharpe(self, returns: np.ndarray, risk_free_rate: float = 0.0) -> float:
        """Calculate annualized Sharpe ratio."""
        excess_returns = returns - risk_free_rate
        if len(excess_returns) < 2 or np.std(excess_returns) == 0:
            return 0.0
        # Annualize: sqrt(252) for daily, sqrt(252*78) for 5-min bars
        annualization = np.sqrt(252)
        return float(np.mean(excess_returns) / np.std(excess_returns) * annualization)

    def _calculate_max_drawdown(self, equity_curve: list[dict]) -> tuple[float, float]:
        """Calculate maximum drawdown from equity curve."""
        if not equity_curve:
            return 0.0, 0.0

        equities = [e["equity"] for e in equity_curve]
        peak = equities[0]
        max_dd = 0
        max_dd_pct = 0

        for eq in equities:
            if eq > peak:
                peak = eq
            drawdown = peak - eq
            drawdown_pct = drawdown / peak if peak > 0 else 0

            if drawdown > max_dd:
                max_dd = drawdown
                max_dd_pct = drawdown_pct

        return max_dd, max_dd_pct

    def _max_consecutive(self, trades: list[dict], is_win: bool) -> int:
        """Find maximum consecutive wins or losses."""
        max_streak = 0
        current_streak = 0

        for t in trades:
            if t.get("is_win") == is_win:
                current_streak += 1
                max_streak = max(max_streak, current_streak)
            else:
                current_streak = 0

        return max_streak

    def _empty_report(self, capital: float) -> dict:
        """Return an empty performance report."""
        return {
            "total_trades": 0, "win_count": 0, "loss_count": 0, "win_rate": 0,
            "total_pnl": 0, "total_pnl_pct": 0, "initial_capital": capital,
            "final_capital": capital, "avg_win": 0, "avg_loss": 0,
            "largest_win": 0, "largest_loss": 0, "profit_factor": 0,
            "sharpe_ratio": 0, "max_drawdown": 0, "max_drawdown_pct": 0,
            "max_consecutive_losses": 0, "max_consecutive_wins": 0,
            "exit_reasons": {}, "strategy_stats": {}, "trades": [], "equity_curve": [],
        }
