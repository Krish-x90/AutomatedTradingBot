"""
Bot Orchestrator — The main brain of the trading bot.
Coordinates all components: data fetching, strategy analysis,
risk management, order execution, and monitoring.
"""

import asyncio
from datetime import datetime
from loguru import logger

from config.settings import (
    US_WATCHLIST, CRYPTO_WATCHLIST, IS_PAPER,
    US_SCAN_INTERVAL, CRYPTO_SCAN_INTERVAL,
)
from brokers.alpaca_broker import AlpacaBroker
from brokers.coinbase_broker import CoinbaseBroker
from data.market_data import MarketDataEngine
from data.politician_tracker import PoliticianTracker
from data.news_sentiment import NewsSentimentAnalyzer
from strategies.strategy_ensemble import StrategyEnsemble
from risk.risk_manager import RiskManager
from risk.stop_loss import StopLossManager
from risk.circuit_breaker import CircuitBreaker
from database.db import get_session
from database.models import Trade, Signal, AccountSnapshot


class TradingBot:
    """
    Main trading bot orchestrator.
    Connects everything together and runs the trading loop.
    """

    def __init__(self):
        # Brokers
        self.alpaca = AlpacaBroker()
        self.coinbase = CoinbaseBroker()

        # Data
        self.market_data = MarketDataEngine()
        self.politician_tracker = PoliticianTracker()
        self.news_analyzer = NewsSentimentAnalyzer()

        # Strategy
        self.ensemble = StrategyEnsemble()

        # Risk
        self.risk_manager = RiskManager()
        self.stop_loss_manager = StopLossManager()
        self.circuit_breaker = CircuitBreaker()

        # State
        self.is_running = False
        self.is_paused = False
        self.scan_count = 0
        self.signals_generated = 0
        self.trades_executed = 0

    async def start(self):
        """Start the trading bot."""
        logger.info("=" * 60)
        logger.info(f"🤖 Trading Bot Starting ({'PAPER' if IS_PAPER else 'LIVE'} mode)")
        logger.info("=" * 60)

        # Connect to brokers
        alpaca_ok = await self.alpaca.connect()
        coinbase_ok = await self.coinbase.connect()

        if not alpaca_ok and not coinbase_ok:
            logger.error("❌ No broker connections established. Add API keys to .env file.")
            logger.info("The bot will run in DEMO mode (no actual trades)")

        # Load politician data
        try:
            politician_trades = await self.politician_tracker.fetch_latest_trades()
            self.ensemble.update_politician_data(politician_trades)
        except Exception as e:
            logger.warning(f"Politician data fetch failed (non-critical): {e}")

        self.is_running = True
        logger.info("✅ Bot is ready and running!")

        # Start the main trading loop
        await self._trading_loop()

    async def stop(self):
        """Stop the trading bot gracefully."""
        logger.info("🛑 Stopping trading bot...")
        self.is_running = False
        await self.alpaca.disconnect()
        await self.coinbase.disconnect()
        logger.info("Bot stopped.")

    async def pause(self):
        """Pause the bot (stops opening new positions but monitors existing ones)."""
        self.is_paused = True
        logger.info("⏸ Bot paused — monitoring existing positions only")

    async def resume(self):
        """Resume the bot from paused state."""
        self.is_paused = False
        logger.info("▶ Bot resumed — full trading active")

    async def _trading_loop(self):
        """Main trading loop — scans markets and manages positions."""
        while self.is_running:
            try:
                self.circuit_breaker.reset_daily()

                # ─── Monitor existing positions ────────────────
                await self._check_open_positions()

                if not self.is_paused:
                    # ─── Scan US Stocks ────────────────────────
                    if self.alpaca.connected:
                        is_us_open = await self.alpaca.is_market_open()
                        if is_us_open:
                            await self._scan_market(
                                broker=self.alpaca,
                                watchlist=US_WATCHLIST,
                                market="us",
                                timeframe="5Min",
                            )

                    # ─── Scan Crypto ───────────────────────────
                    if self.alpaca.connected:
                        await self._scan_market(
                            broker=self.alpaca,
                            watchlist=CRYPTO_WATCHLIST,
                            market="crypto",
                            timeframe="5Min",
                        )

                # ─── Periodic tasks ───────────────────────────
                self.scan_count += 1

                # Refresh politician data every 100 scans
                if self.scan_count % 100 == 0:
                    try:
                        politician_trades = await self.politician_tracker.fetch_latest_trades()
                        self.ensemble.update_politician_data(politician_trades)
                    except Exception:
                        pass

                # Take daily snapshot every 50 scans
                if self.scan_count % 50 == 0:
                    await self._take_snapshot()

                # Sleep until next scan
                await asyncio.sleep(US_SCAN_INTERVAL)

            except KeyboardInterrupt:
                logger.info("Keyboard interrupt received")
                await self.stop()
                break
            except Exception as e:
                logger.error(f"Error in trading loop: {e}")
                await asyncio.sleep(10)  # Wait before retrying

    async def _scan_market(
        self,
        broker,
        watchlist: list[str],
        market: str,
        timeframe: str = "5Min",
    ):
        """Scan a watchlist for trading opportunities."""
        can_trade, reason = self.circuit_breaker.can_trade()
        if not can_trade:
            logger.warning(f"Circuit breaker active: {reason}")
            return

        for symbol in watchlist:
            try:
                # Get market data with indicators
                df = await self.market_data.get_data_with_indicators(
                    broker, symbol, timeframe, limit=200
                )

                if df.empty or len(df) < 30:
                    continue

                # Get latest indicator values
                latest = self.market_data.get_latest_values(df)
                if not latest or latest.get("close", 0) == 0:
                    continue

                # Run strategy ensemble
                signal, individual_signals = self.ensemble.analyze(df, symbol, latest)

                # Log all signals for tracking
                self._save_signal_to_db(signal, individual_signals)

                if signal and signal.action in ["BUY", "SELL"]:
                    self.signals_generated += 1

                    # Check news sentiment (safety filter)
                    try:
                        sentiment = await self.news_analyzer.get_sentiment(symbol)
                        if signal.action == "BUY" and sentiment.get("score", 0) < -0.3:
                            logger.info(
                                f"🚫 BUY signal blocked for {symbol}: "
                                f"Negative sentiment ({sentiment['score']:.2f})"
                            )
                            continue
                    except Exception:
                        pass  # Sentiment failure shouldn't block trading

                    # Validate with risk manager
                    current_positions = len(await broker.get_positions())
                    validation = self.risk_manager.validate_trade(
                        signal.entry_price,
                        signal.stop_loss,
                        signal.take_profit,
                        market=market,
                        current_positions=current_positions,
                    )

                    if validation.get("approved"):
                        await self._execute_trade(
                            broker=broker,
                            signal=signal,
                            quantity=validation["quantity"],
                            market=market,
                        )
                    else:
                        logger.debug(
                            f"Trade rejected for {symbol}: {validation.get('reason')}"
                        )

            except Exception as e:
                logger.error(f"Error scanning {symbol}: {e}")
                continue

    async def _execute_trade(self, broker, signal, quantity: float, market: str):
        """Execute a trade based on a validated signal."""
        try:
            order = await broker.place_order(
                symbol=signal.symbol,
                side=signal.action.lower(),
                quantity=quantity,
                order_type="market",
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
            )

            # Save to database
            session = get_session()
            trade = Trade(
                symbol=signal.symbol,
                side=signal.action,
                entry_price=signal.entry_price,
                quantity=quantity,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                strategy_used=signal.strategy_name,
                broker=broker.name,
                market=market,
                order_id=order.order_id,
                status="open",
                confidence=signal.confidence,
                reasoning=signal.reasoning,
            )
            session.add(trade)
            session.commit()
            session.close()

            # Register stop-loss monitoring
            self.stop_loss_manager.register_stop(
                order.order_id,
                signal.entry_price,
                signal.stop_loss,
                signal.take_profit,
                signal.action.lower(),
            )

            self.trades_executed += 1

            logger.info(
                f"{'📈' if signal.action == 'BUY' else '📉'} "
                f"TRADE EXECUTED: {signal.action} {quantity:.6f} {signal.symbol} "
                f"@ ${signal.entry_price:.2f} | "
                f"SL: ${signal.stop_loss:.2f} | TP: ${signal.take_profit:.2f} | "
                f"Strategy: {signal.strategy_name} | "
                f"Confidence: {signal.confidence:.0%}"
            )

        except Exception as e:
            logger.error(f"Failed to execute trade for {signal.symbol}: {e}")

    async def _check_open_positions(self):
        """Monitor open positions for stop-loss and take-profit."""
        session = get_session()
        try:
            open_trades = session.query(Trade).filter(Trade.status == "open").all()

            for trade in open_trades:
                try:
                    broker = self.alpaca if trade.broker == "alpaca" else self.coinbase
                    if not broker.connected:
                        continue

                    current_price = await broker.get_current_price(trade.symbol)
                    if current_price == 0:
                        continue

                    # Check stop-loss / take-profit
                    result = self.stop_loss_manager.update_trailing_stop(
                        trade.order_id, current_price
                    )

                    if result.get("hit_stop") or result.get("hit_target"):
                        # Close position
                        exit_side = "sell" if trade.side == "BUY" else "buy"
                        try:
                            await broker.place_order(
                                symbol=trade.symbol,
                                side=exit_side,
                                quantity=trade.quantity,
                                order_type="market",
                            )
                        except Exception as e:
                            logger.error(f"Failed to close position {trade.symbol}: {e}")
                            continue

                        # Calculate P&L
                        if trade.side == "BUY":
                            pnl = (current_price - trade.entry_price) * trade.quantity
                        else:
                            pnl = (trade.entry_price - current_price) * trade.quantity

                        pnl_pct = (pnl / (trade.entry_price * trade.quantity)) * 100

                        # Update trade record
                        trade.exit_price = current_price
                        trade.pnl = round(pnl, 4)
                        trade.pnl_pct = round(pnl_pct, 2)
                        trade.status = "closed"
                        trade.exit_time = datetime.utcnow()

                        # Update circuit breaker
                        self.circuit_breaker.record_trade_result(pnl, pnl > 0)

                        # Remove stop
                        self.stop_loss_manager.remove_stop(trade.order_id)

                        exit_reason = "🎯 TP" if result.get("hit_target") else "🛑 SL"
                        logger.info(
                            f"{exit_reason} {trade.symbol}: "
                            f"P&L: ${pnl:.4f} ({pnl_pct:+.2f}%)"
                        )

                    # Check for partial profit
                    elif self.stop_loss_manager.check_partial_exit(
                        trade.order_id, current_price
                    ):
                        logger.info(f"📊 Partial profit taken for {trade.symbol}")

                except Exception as e:
                    logger.error(f"Error checking position {trade.symbol}: {e}")

            session.commit()
        except Exception as e:
            logger.error(f"Error checking positions: {e}")
        finally:
            session.close()

    async def _take_snapshot(self):
        """Take a daily account snapshot for the equity curve."""
        try:
            total_balance = 0
            us_balance = 0
            crypto_balance = 0

            if self.alpaca.connected:
                us_info = await self.alpaca.get_account_info()
                us_balance = us_info.balance
                total_balance += us_balance

            if self.coinbase.connected:
                crypto_info = await self.coinbase.get_account_info()
                crypto_balance = crypto_info.balance
                total_balance += crypto_balance

            if total_balance > 0:
                session = get_session()
                snapshot = AccountSnapshot(
                    total_balance_usd=total_balance,
                    us_balance_usd=us_balance,
                    crypto_balance_usd=crypto_balance,
                    daily_pnl=self.circuit_breaker.daily_pnl,
                    peak_balance=self.circuit_breaker.peak_balance,
                    drawdown_pct=self.circuit_breaker.get_status()["drawdown_pct"],
                )
                session.add(snapshot)
                session.commit()
                session.close()

                # Update risk manager with latest balances
                self.risk_manager.update_capital(total_balance, us_balance, crypto_balance)

        except Exception as e:
            logger.error(f"Failed to take snapshot: {e}")

    def _save_signal_to_db(self, final_signal, individual_signals: list):
        """Save signals to database for analysis."""
        try:
            session = get_session()
            for sig in individual_signals:
                if sig.action != "HOLD":
                    db_signal = Signal(
                        strategy=sig.strategy_name,
                        symbol=sig.symbol,
                        action=sig.action,
                        confidence=sig.confidence,
                        entry_price=sig.entry_price,
                        stop_loss=sig.stop_loss,
                        take_profit=sig.take_profit,
                        reasoning=sig.reasoning[:500],
                        was_executed=False,
                    )
                    session.add(db_signal)
            session.commit()
            session.close()
        except Exception:
            pass

    def get_status(self) -> dict:
        """Get current bot status."""
        return {
            "is_running": self.is_running,
            "is_paused": self.is_paused,
            "mode": "paper" if IS_PAPER else "live",
            "scan_count": self.scan_count,
            "signals_generated": self.signals_generated,
            "trades_executed": self.trades_executed,
            "circuit_breaker": self.circuit_breaker.get_status(),
            "alpaca_connected": self.alpaca.connected,
            "coinbase_connected": self.coinbase.connected,
        }
