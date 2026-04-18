"""
Market data fetcher and technical indicators calculator.
Fetches OHLCV data from brokers and computes all technical indicators
using pandas-ta for strategy analysis.
"""

import pandas as pd
import ta
from loguru import logger
from typing import Optional
from datetime import datetime, timedelta

from config.settings import INDICATOR_PARAMS


class MarketDataEngine:
    """
    Unified market data engine.
    Fetches data from broker adapters and calculates technical indicators.
    """

    def __init__(self):
        self._cache = {}       # {(symbol, timeframe): (timestamp, dataframe)}
        self._cache_ttl = 30   # Cache TTL in seconds

    def _is_cache_valid(self, symbol: str, timeframe: str) -> bool:
        """Check if cached data is still fresh."""
        key = (symbol, timeframe)
        if key not in self._cache:
            return False
        cached_time, _ = self._cache[key]
        return (datetime.utcnow() - cached_time).total_seconds() < self._cache_ttl

    def _get_cached(self, symbol: str, timeframe: str) -> Optional[pd.DataFrame]:
        """Get data from cache if valid."""
        if self._is_cache_valid(symbol, timeframe):
            return self._cache[(symbol, timeframe)][1].copy()
        return None

    def _set_cache(self, symbol: str, timeframe: str, df: pd.DataFrame):
        """Store data in cache."""
        self._cache[(symbol, timeframe)] = (datetime.utcnow(), df.copy())

    async def get_data_with_indicators(
        self,
        broker,
        symbol: str,
        timeframe: str = "5Min",
        limit: int = 200,
    ) -> pd.DataFrame:
        """
        Fetch market data and compute all technical indicators.
        
        Args:
            broker: Broker adapter instance (AlpacaBroker or CoinbaseBroker)
            symbol: Ticker symbol
            timeframe: Candle timeframe
            limit: Number of candles to fetch (more = better indicator accuracy)
        
        Returns:
            DataFrame with OHLCV + all technical indicators computed
        """
        # Check cache first
        cached = self._get_cached(symbol, timeframe)
        if cached is not None and len(cached) >= limit:
            return cached

        # Fetch from broker
        try:
            df = await broker.get_market_data(symbol, timeframe, limit)

            if df.empty:
                logger.warning(f"No market data received for {symbol} ({timeframe})")
                return df

            # Calculate all technical indicators
            df = self.compute_indicators(df)

            # Cache the result
            self._set_cache(symbol, timeframe, df)

            return df

        except Exception as e:
            logger.error(f"Failed to get data with indicators for {symbol}: {e}")
            return pd.DataFrame()

    def compute_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Compute all technical indicators on OHLCV DataFrame.
        
        Adds columns:
            - ema_9, ema_21, ema_50 (Exponential Moving Averages)
            - rsi (Relative Strength Index)
            - macd, macd_signal, macd_hist (MACD)
            - vwap (Volume Weighted Average Price)
            - atr (Average True Range)
            - bb_upper, bb_mid, bb_lower (Bollinger Bands)
            - volume_sma (Volume Simple Moving Average)
            - is_bullish_candle, is_bearish_candle
        """
        if df.empty or len(df) < 30:
            logger.warning("Insufficient data for indicator calculation")
            return df

        params = INDICATOR_PARAMS

        try:
            # ─── EMAs ─────────────────────────────────────────
            df["ema_9"] = ta.trend.EMAIndicator(df["close"], window=params["ema_fast"]).ema_indicator()
            df["ema_21"] = ta.trend.EMAIndicator(df["close"], window=params["ema_slow"]).ema_indicator()
            df["ema_50"] = ta.trend.EMAIndicator(df["close"], window=params["ema_trend"]).ema_indicator()

            # ─── RSI ──────────────────────────────────────────
            df["rsi"] = ta.momentum.RSIIndicator(df["close"], window=params["rsi_period"]).rsi()

            # ─── MACD ─────────────────────────────────────────
            macd_indicator = ta.trend.MACD(
                df["close"],
                window_fast=params["macd_fast"],
                window_slow=params["macd_slow"],
                window_sign=params["macd_signal"],
            )
            df["macd"] = macd_indicator.macd()
            df["macd_signal"] = macd_indicator.macd_signal()
            df["macd_hist"] = macd_indicator.macd_diff()

            # ─── VWAP ─────────────────────────────────────────
            # VWAP requires hlc3 * volume
            if "volume" in df.columns and df["volume"].sum() > 0:
                typical_price = (df["high"] + df["low"] + df["close"]) / 3
                cumulative_tp_vol = (typical_price * df["volume"]).cumsum()
                cumulative_vol = df["volume"].cumsum()
                df["vwap"] = cumulative_tp_vol / cumulative_vol
            else:
                df["vwap"] = df["close"]  # Fallback

            # ─── ATR ──────────────────────────────────────────
            df["atr"] = ta.volatility.AverageTrueRange(
                df["high"], df["low"], df["close"],
                window=params["atr_period"]
            ).average_true_range()

            # ─── Bollinger Bands ──────────────────────────────
            bb = ta.volatility.BollingerBands(
                df["close"],
                window=params["bb_period"],
                window_dev=params["bb_std"],
            )
            df["bb_lower"] = bb.bollinger_lband()
            df["bb_mid"] = bb.bollinger_mavg()
            df["bb_upper"] = bb.bollinger_hband()

            # ─── Volume Moving Average ────────────────────────
            df["volume_sma"] = ta.trend.SMAIndicator(
                df["volume"], window=params["volume_avg_period"]
            ).sma_indicator()

            # ─── Candle Patterns ──────────────────────────────
            df["is_bullish_candle"] = df["close"] > df["open"]
            df["is_bearish_candle"] = df["close"] < df["open"]
            df["candle_body"] = abs(df["close"] - df["open"])
            df["candle_range"] = df["high"] - df["low"]

            # ─── EMA Crossover Detection ──────────────────────
            df["ema_cross_up"] = (
                (df["ema_9"] > df["ema_21"]) & 
                (df["ema_9"].shift(1) <= df["ema_21"].shift(1))
            )
            df["ema_cross_down"] = (
                (df["ema_9"] < df["ema_21"]) & 
                (df["ema_9"].shift(1) >= df["ema_21"].shift(1))
            )

            # ─── MACD Crossover Detection ─────────────────────
            if "macd" in df.columns and "macd_signal" in df.columns:
                df["macd_cross_up"] = (
                    (df["macd"] > df["macd_signal"]) &
                    (df["macd"].shift(1) <= df["macd_signal"].shift(1))
                )
                df["macd_cross_down"] = (
                    (df["macd"] < df["macd_signal"]) &
                    (df["macd"].shift(1) >= df["macd_signal"].shift(1))
                )

            # ─── Volume Spike Detection ───────────────────────
            if "volume_sma" in df.columns:
                df["volume_spike"] = df["volume"] > (df["volume_sma"] * 1.5)

            # Drop NaN rows from indicator warm-up period
            # Keep enough data for strategy analysis
            indicators_warmup = max(
                params["ema_trend"], params["macd_slow"],
                params["bb_period"], params["atr_period"]
            )
            if len(df) > indicators_warmup + 10:
                df = df.iloc[indicators_warmup:]

            return df

        except Exception as e:
            logger.error(f"Error computing indicators: {e}")
            return df

    def get_latest_values(self, df: pd.DataFrame) -> dict:
        """
        Extract the latest indicator values from a DataFrame.
        Useful for quick strategy checks.
        """
        if df.empty:
            return {}

        latest = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else latest

        return {
            "close": latest.get("close", 0),
            "open": latest.get("open", 0),
            "high": latest.get("high", 0),
            "low": latest.get("low", 0),
            "volume": latest.get("volume", 0),
            "ema_9": latest.get("ema_9", 0),
            "ema_21": latest.get("ema_21", 0),
            "ema_50": latest.get("ema_50", 0),
            "rsi": latest.get("rsi", 50),
            "macd": latest.get("macd", 0),
            "macd_signal": latest.get("macd_signal", 0),
            "macd_hist": latest.get("macd_hist", 0),
            "vwap": latest.get("vwap", 0),
            "atr": latest.get("atr", 0),
            "bb_upper": latest.get("bb_upper", 0),
            "bb_mid": latest.get("bb_mid", 0),
            "bb_lower": latest.get("bb_lower", 0),
            "volume_sma": latest.get("volume_sma", 0),
            "ema_cross_up": latest.get("ema_cross_up", False),
            "ema_cross_down": latest.get("ema_cross_down", False),
            "macd_cross_up": latest.get("macd_cross_up", False),
            "macd_cross_down": latest.get("macd_cross_down", False),
            "volume_spike": latest.get("volume_spike", False),
            "is_bullish": latest.get("is_bullish_candle", False),
            "is_bearish": latest.get("is_bearish_candle", False),
            "prev_close": prev.get("close", 0),
            "prev_rsi": prev.get("rsi", 50),
            "prev_macd_hist": prev.get("macd_hist", 0),
        }

    def clear_cache(self):
        """Clear all cached data."""
        self._cache.clear()
        logger.debug("Market data cache cleared")
