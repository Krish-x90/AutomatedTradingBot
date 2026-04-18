"""
Trading Bot — Main Entry Point
CLI interface for running the bot, backtesting, and launching the dashboard.

Usage:
    python main.py run                  # Start trading bot
    python main.py run --market us      # US stocks only
    python main.py run --market crypto  # Crypto only
    python main.py backtest             # Run backtesting
    python main.py dashboard            # Launch web dashboard
    python main.py status               # Check bot status
"""

import asyncio
import sys
import os
import click
from loguru import logger

# Fix Windows terminal encoding for emoji support
if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from core.logger import setup_logging


@click.group()
def cli():
    """🤖 Trading Bot — Algorithmic trading for US Stocks & Crypto"""
    setup_logging()


@cli.command()
@click.option('--market', default='all', help='Market to trade: us, crypto, or all')
def run(market):
    """Start the trading bot."""
    from core.bot import TradingBot
    from config.settings import IS_PAPER, TOTAL_CAPITAL_INR

    click.echo("=" * 60)
    click.echo(f"🤖 Trading Bot v1.0")
    click.echo(f"   Mode: {'📝 PAPER' if IS_PAPER else '💰 LIVE'}")
    click.echo(f"   Capital: ₹{TOTAL_CAPITAL_INR:.0f}")
    click.echo(f"   Markets: {market.upper()}")
    click.echo("=" * 60)

    if not IS_PAPER:
        click.echo("\n⚠️  WARNING: You are running in LIVE mode!")
        click.echo("   Real money will be used for trading.")
        if not click.confirm("Are you sure?"):
            click.echo("Aborted.")
            return

    bot = TradingBot()

    try:
        asyncio.run(bot.start())
    except KeyboardInterrupt:
        click.echo("\n🛑 Bot stopped by user")
        asyncio.run(bot.stop())


@cli.command()
@click.option('--symbol', default='AAPL', help='Symbol to backtest')
@click.option('--timeframe', default='5Min', help='Candle timeframe')
@click.option('--bars', default=2000, help='Number of historical bars')
@click.option('--capital', default=36.0, help='Initial capital in USD')
@click.option('--market', default='us', help='Market: us or crypto')
def backtest(symbol, timeframe, bars, capital, market):
    """Run backtesting on historical data."""
    from backtest.backtester import Backtester
    from brokers.alpaca_broker import AlpacaBroker
    from brokers.coinbase_broker import CoinbaseBroker

    click.echo(f"🔬 Backtesting {symbol} ({timeframe}) | {bars} bars | ${capital}")

    async def _run():
        bt = Backtester()

        if market == "us":
            broker = AlpacaBroker()
            await broker.connect()
        else:
            broker = CoinbaseBroker()
            await broker.connect()

        if not broker.connected:
            click.echo("❌ Could not connect to broker. Check API keys in .env")
            return

        report = await bt.run_backtest(
            broker=broker,
            symbol=symbol,
            timeframe=timeframe,
            lookback_bars=bars,
            initial_capital=capital,
            market=market,
        )

        # Print report
        click.echo("\n" + "=" * 50)
        click.echo(f"📊 BACKTEST RESULTS: {symbol}")
        click.echo("=" * 50)
        click.echo(f"  Total Trades:    {report['total_trades']}")
        click.echo(f"  Win Rate:        {report['win_rate']:.0%}")
        click.echo(f"  Total P&L:       ${report['total_pnl']:.4f} ({report['total_pnl_pct']:+.2f}%)")
        click.echo(f"  Profit Factor:   {report['profit_factor']:.2f}")
        click.echo(f"  Sharpe Ratio:    {report['sharpe_ratio']:.2f}")
        click.echo(f"  Max Drawdown:    {report['max_drawdown_pct']:.2%}")
        click.echo(f"  Avg Win:         ${report['avg_win']:.4f}")
        click.echo(f"  Avg Loss:        ${report['avg_loss']:.4f}")
        click.echo(f"  Max Consec Loss: {report['max_consecutive_losses']}")
        click.echo(f"  Initial Capital: ${report['initial_capital']:.2f}")
        click.echo(f"  Final Capital:   ${report['final_capital']:.2f}")

        if report.get("strategy_stats"):
            click.echo("\n📈 Strategy Breakdown:")
            for name, stats in report["strategy_stats"].items():
                total = stats["wins"] + stats["losses"]
                wr = stats["wins"] / total if total > 0 else 0
                click.echo(f"  {name:20s} | WR: {wr:.0%} | P&L: ${stats['pnl']:.4f}")

        click.echo("=" * 50)

        await broker.disconnect()

    asyncio.run(_run())


@cli.command()
def dashboard():
    """Launch the web dashboard."""
    from dashboard.app import run_dashboard
    from config.settings import DASHBOARD_HOST, DASHBOARD_PORT

    click.echo(f"🚀 Starting dashboard at http://{DASHBOARD_HOST}:{DASHBOARD_PORT}")
    click.echo("   Press Ctrl+C to stop")
    run_dashboard()


@cli.command()
def status():
    """Check current bot and account status."""
    from brokers.alpaca_broker import AlpacaBroker
    from brokers.coinbase_broker import CoinbaseBroker
    from config.settings import IS_PAPER, TOTAL_CAPITAL_INR

    async def _status():
        click.echo("=" * 50)
        click.echo(f"🤖 Trading Bot Status")
        click.echo(f"   Mode: {'PAPER' if IS_PAPER else 'LIVE'}")
        click.echo(f"   Capital: ₹{TOTAL_CAPITAL_INR:.0f}")
        click.echo("=" * 50)

        # Check Alpaca
        alpaca = AlpacaBroker()
        if await alpaca.connect():
            info = await alpaca.get_account_info()
            positions = await alpaca.get_positions()
            click.echo(f"\n📈 Alpaca (US Stocks)")
            click.echo(f"   Balance:  ${info.balance:.2f}")
            click.echo(f"   Buying:   ${info.buying_power:.2f}")
            click.echo(f"   Positions: {len(positions)}")
            for p in positions:
                click.echo(f"     → {p.symbol}: {p.quantity} @ ${p.entry_price:.2f} (P&L: ${p.unrealized_pnl:.2f})")
            await alpaca.disconnect()
        else:
            click.echo("\n📈 Alpaca: ❌ Not connected (check API keys)")

        # Check Coinbase
        coinbase = CoinbaseBroker()
        if await coinbase.connect():
            info = await coinbase.get_account_info()
            positions = await coinbase.get_positions()
            click.echo(f"\n🪙 Coinbase (Crypto)")
            click.echo(f"   Balance:  ${info.balance:.2f}")
            click.echo(f"   Cash:     ${info.cash:.2f}")
            click.echo(f"   Positions: {len(positions)}")
            for p in positions:
                click.echo(f"     → {p.symbol}: {p.quantity:.6f} (${p.market_value:.2f})")
            await coinbase.disconnect()
        else:
            click.echo("\n🪙 Coinbase: ❌ Not connected (check API keys)")

        click.echo("\n" + "=" * 50)

    asyncio.run(_status())


if __name__ == "__main__":
    cli()
