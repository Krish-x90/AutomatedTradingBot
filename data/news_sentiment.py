"""
News Sentiment Analyzer.
Aggregates financial news from free APIs and Reddit,
then runs VADER sentiment analysis to generate a market mood score.
Used as a safety filter: blocks BUY signals during strongly negative sentiment.
"""

import re
from datetime import datetime, timedelta
from typing import Optional
import httpx
from loguru import logger

from config.settings import MARKETAUX_API_KEY, FINNHUB_API_KEY


class NewsSentimentAnalyzer:
    """
    Aggregates news from multiple free sources and scores sentiment.
    
    Sources:
        1. Marketaux (free: 100 req/day)
        2. Finnhub (free: 60 calls/min)
        3. Reddit (r/wallstreetbets, r/stocks, r/cryptocurrency)
    
    Output: Sentiment score per ticker (-1.0 to +1.0)
    """

    def __init__(self):
        self.sentiment_cache = {}   # {symbol: {"score": float, "updated": datetime}}
        self.cache_ttl = timedelta(minutes=30)
        self._init_vader()

    def _init_vader(self):
        """Initialize VADER sentiment analyzer."""
        try:
            from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
            self.vader = SentimentIntensityAnalyzer()
            logger.debug("VADER sentiment analyzer initialized")
        except ImportError:
            logger.warning("vaderSentiment not installed. Sentiment analysis disabled.")
            self.vader = None

    async def get_sentiment(self, symbol: str) -> dict:
        """
        Get aggregated sentiment score for a symbol.
        
        Returns:
            {
                "score": float (-1 to 1),
                "label": "bullish" | "bearish" | "neutral",
                "article_count": int,
                "sources": list[str],
            }
        """
        # Check cache
        if symbol in self.sentiment_cache:
            cached = self.sentiment_cache[symbol]
            if datetime.utcnow() - cached["updated"] < self.cache_ttl:
                return cached

        all_texts = []
        sources = []

        # Fetch from all sources
        marketaux_texts = await self._fetch_marketaux(symbol)
        if marketaux_texts:
            all_texts.extend(marketaux_texts)
            sources.append("marketaux")

        finnhub_texts = await self._fetch_finnhub(symbol)
        if finnhub_texts:
            all_texts.extend(finnhub_texts)
            sources.append("finnhub")

        # Strip the -USD suffix for Reddit searches on crypto
        search_symbol = symbol.replace("-USD", "") if "-USD" in symbol else symbol
        reddit_texts = await self._fetch_reddit(search_symbol)
        if reddit_texts:
            all_texts.extend(reddit_texts)
            sources.append("reddit")

        # Analyze sentiment
        if all_texts and self.vader:
            scores = [self.vader.polarity_scores(text)["compound"] for text in all_texts]
            avg_score = sum(scores) / len(scores)
        else:
            avg_score = 0.0

        # Determine label
        if avg_score >= 0.15:
            label = "bullish"
        elif avg_score <= -0.15:
            label = "bearish"
        else:
            label = "neutral"

        result = {
            "score": round(avg_score, 4),
            "label": label,
            "article_count": len(all_texts),
            "sources": sources,
            "updated": datetime.utcnow(),
        }

        # Cache the result
        self.sentiment_cache[symbol] = result

        logger.debug(
            f"📰 Sentiment for {symbol}: {label} ({avg_score:+.3f}) "
            f"from {len(all_texts)} articles [{', '.join(sources)}]"
        )

        return result

    async def _fetch_marketaux(self, symbol: str) -> list[str]:
        """Fetch news from Marketaux API (free tier)."""
        if not MARKETAUX_API_KEY:
            return []

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    "https://api.marketaux.com/v1/news/all",
                    params={
                        "symbols": symbol.replace("-USD", ""),
                        "filter_entities": "true",
                        "language": "en",
                        "api_token": MARKETAUX_API_KEY,
                        "limit": 10,
                    },
                )

                if response.status_code != 200:
                    return []

                data = response.json()
                texts = []
                for article in data.get("data", []):
                    title = article.get("title", "")
                    description = article.get("description", "")
                    if title:
                        texts.append(f"{title}. {description}")

                return texts

        except Exception as e:
            logger.debug(f"Marketaux fetch failed for {symbol}: {e}")
            return []

    async def _fetch_finnhub(self, symbol: str) -> list[str]:
        """Fetch news from Finnhub API (free tier)."""
        if not FINNHUB_API_KEY:
            return []

        try:
            # Finnhub uses stock symbols without -USD suffix
            clean_symbol = symbol.replace("-USD", "")

            now = datetime.utcnow()
            week_ago = now - timedelta(days=7)

            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    "https://finnhub.io/api/v1/company-news",
                    params={
                        "symbol": clean_symbol,
                        "from": week_ago.strftime("%Y-%m-%d"),
                        "to": now.strftime("%Y-%m-%d"),
                        "token": FINNHUB_API_KEY,
                    },
                )

                if response.status_code != 200:
                    return []

                data = response.json()
                texts = []
                for article in data[:15]:  # Latest 15 articles
                    headline = article.get("headline", "")
                    summary = article.get("summary", "")
                    if headline:
                        texts.append(f"{headline}. {summary[:200]}")

                return texts

        except Exception as e:
            logger.debug(f"Finnhub fetch failed for {symbol}: {e}")
            return []

    async def _fetch_reddit(self, symbol: str) -> list[str]:
        """Fetch recent Reddit posts mentioning the symbol."""
        texts = []

        subreddits = ["wallstreetbets", "stocks"]
        if symbol in ["BTC", "ETH", "SOL", "DOGE", "XRP", "ADA", "AVAX"]:
            subreddits.append("cryptocurrency")

        try:
            async with httpx.AsyncClient(
                timeout=15.0,
                headers={
                    "User-Agent": "TradingBot/1.0 (Educational Research)",
                },
            ) as client:
                for subreddit in subreddits:
                    try:
                        response = await client.get(
                            f"https://www.reddit.com/r/{subreddit}/search.json",
                            params={
                                "q": symbol,
                                "sort": "relevance",
                                "t": "week",
                                "limit": 10,
                            },
                        )

                        if response.status_code != 200:
                            continue

                        data = response.json()
                        for post in data.get("data", {}).get("children", []):
                            post_data = post.get("data", {})
                            title = post_data.get("title", "")
                            selftext = post_data.get("selftext", "")[:300]
                            if title and symbol.upper() in title.upper():
                                texts.append(f"{title}. {selftext}")

                        import asyncio
                        await asyncio.sleep(1)  # Rate limit for Reddit

                    except Exception:
                        continue

        except Exception as e:
            logger.debug(f"Reddit fetch failed for {symbol}: {e}")

        return texts

    def is_sentiment_negative(self, symbol: str, threshold: float = -0.3) -> bool:
        """
        Quick check: is the sentiment strongly negative?
        Used as a safety filter to block BUY orders.
        
        Args:
            symbol: Ticker symbol
            threshold: Score below which sentiment is considered negative
        
        Returns:
            True if sentiment is strongly negative (should block BUY)
        """
        cached = self.sentiment_cache.get(symbol)
        if cached and datetime.utcnow() - cached["updated"] < self.cache_ttl:
            return cached["score"] < threshold
        return False  # If no data, don't block

    def get_market_mood(self) -> dict:
        """
        Get overall market mood based on all cached sentiment data.
        """
        if not self.sentiment_cache:
            return {"mood": "neutral", "avg_score": 0, "symbols_analyzed": 0}

        scores = [v["score"] for v in self.sentiment_cache.values()
                  if datetime.utcnow() - v["updated"] < timedelta(hours=1)]

        if not scores:
            return {"mood": "neutral", "avg_score": 0, "symbols_analyzed": 0}

        avg = sum(scores) / len(scores)

        if avg >= 0.2:
            mood = "bullish"
        elif avg <= -0.2:
            mood = "bearish"
        else:
            mood = "neutral"

        return {
            "mood": mood,
            "avg_score": round(avg, 4),
            "symbols_analyzed": len(scores),
        }

    def clear_cache(self):
        """Clear the sentiment cache."""
        self.sentiment_cache.clear()
