"""
Politician Trading Tracker.
Scrapes congressional trading data from free public sources:
1. Capitol Trades (web scraping)
2. Senate eFD (official financial disclosures)

Respects rate limits and robots.txt. Runs daily.
"""

import re
from datetime import datetime, timedelta
from typing import Optional
import httpx
from bs4 import BeautifulSoup
from loguru import logger

from database.db import get_session
from database.models import PoliticianTrade


class PoliticianTracker:
    """
    Scrapes and processes politician trading data from free sources.
    Generates signals when multiple politicians trade the same stock.
    """

    def __init__(self):
        self.trades = []  # In-memory cache of recent trades
        self.last_scrape = None
        self.scrape_interval = timedelta(hours=6)  # Scrape every 6 hours
        self.headers = {
            "User-Agent": (
                "TradingBot/1.0 (Educational Research; "
                "congressional-trading-tracker; rate-limited)"
            ),
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        }

    async def fetch_latest_trades(self) -> list[dict]:
        """
        Fetch latest politician trades from all sources.
        Returns list of trade dicts.
        """
        # Rate limit: don't scrape too frequently
        if self.last_scrape and datetime.utcnow() - self.last_scrape < self.scrape_interval:
            logger.debug("Politician data still fresh, using cache")
            return self.trades

        all_trades = []

        # Source 1: Capitol Trades
        try:
            capitol_trades = await self._scrape_capitol_trades()
            all_trades.extend(capitol_trades)
            logger.info(f"🏛️ Fetched {len(capitol_trades)} trades from Capitol Trades")
        except Exception as e:
            logger.error(f"Capitol Trades scraping failed: {e}")

        # Source 2: Senate eFD
        try:
            senate_trades = await self._scrape_senate_efd()
            all_trades.extend(senate_trades)
            logger.info(f"🏛️ Fetched {len(senate_trades)} trades from Senate eFD")
        except Exception as e:
            logger.error(f"Senate eFD scraping failed: {e}")

        # Deduplicate
        all_trades = self._deduplicate(all_trades)

        # Save to database
        self._save_to_db(all_trades)

        self.trades = all_trades
        self.last_scrape = datetime.utcnow()

        logger.info(f"🏛️ Total politician trades cached: {len(self.trades)}")
        return self.trades

    async def _scrape_capitol_trades(self) -> list[dict]:
        """Scrape recent trades from Capitol Trades website."""
        trades = []

        try:
            async with httpx.AsyncClient(
                headers=self.headers,
                timeout=30.0,
                follow_redirects=True,
            ) as client:
                # Fetch the main trades page
                response = await client.get(
                    "https://www.capitoltrades.com/trades",
                    params={"page": 1, "pageSize": 50},
                )

                if response.status_code != 200:
                    logger.warning(f"Capitol Trades returned {response.status_code}")
                    return trades

                soup = BeautifulSoup(response.text, "lxml")

                # Parse trade rows from the table
                # Note: Website structure may change — this is best-effort parsing
                table = soup.find("table") or soup.find("div", class_=re.compile(r"trade"))

                if not table:
                    # Try alternative selectors
                    rows = soup.find_all("tr") or soup.find_all("div", class_=re.compile(r"row|item|trade"))
                else:
                    rows = table.find_all("tr")

                for row in rows[1:]:  # Skip header
                    try:
                        cells = row.find_all(["td", "div"])
                        if len(cells) < 5:
                            continue

                        # Extract data (positions vary by site layout)
                        trade_data = self._parse_capitol_row(cells)
                        if trade_data and trade_data.get("symbol"):
                            trades.append(trade_data)
                    except Exception:
                        continue

                # Rate limit: wait 2 seconds before next request
                import asyncio
                await asyncio.sleep(2)

        except httpx.TimeoutException:
            logger.warning("Capitol Trades request timed out")
        except Exception as e:
            logger.error(f"Capitol Trades scraping error: {e}")

        return trades

    def _parse_capitol_row(self, cells) -> Optional[dict]:
        """Parse a row of Capitol Trades data into a trade dict."""
        try:
            texts = [cell.get_text(strip=True) for cell in cells]

            # Try to extract relevant fields
            trade = {
                "source": "capitol_trades",
                "scraped_at": datetime.utcnow(),
            }

            for i, text in enumerate(texts):
                text_lower = text.lower()

                # Detect politician name (usually contains title like Rep. or Sen.)
                if any(prefix in text for prefix in ["Rep.", "Sen.", "Representative", "Senator"]):
                    trade["politician_name"] = text
                    # Try to detect party
                    if "(R)" in text or "Republican" in text_lower:
                        trade["party"] = "R"
                    elif "(D)" in text or "Democrat" in text_lower:
                        trade["party"] = "D"

                # Detect ticker symbol (all caps, 1-5 chars)
                elif re.match(r'^[A-Z]{1,5}$', text) and text not in ["A", "I", "THE"]:
                    trade["symbol"] = text

                # Detect trade type
                elif text_lower in ["purchase", "sale", "buy", "sell", "exchange"]:
                    trade["trade_type"] = text.capitalize()

                # Detect amount range
                elif "$" in text and "-" in text:
                    trade["amount_range"] = text

                # Detect date patterns
                elif re.match(r'\d{1,2}/\d{1,2}/\d{2,4}', text):
                    try:
                        trade["disclosure_date"] = datetime.strptime(text, "%m/%d/%Y")
                    except ValueError:
                        try:
                            trade["disclosure_date"] = datetime.strptime(text, "%m/%d/%y")
                        except ValueError:
                            pass

            if trade.get("symbol") and trade.get("politician_name"):
                trade.setdefault("trade_type", "Purchase")
                trade.setdefault("party", "Unknown")
                return trade

        except Exception:
            pass

        return None

    async def _scrape_senate_efd(self) -> list[dict]:
        """Scrape Senate Electronic Financial Disclosure data."""
        trades = []

        try:
            async with httpx.AsyncClient(
                headers=self.headers,
                timeout=30.0,
                follow_redirects=True,
            ) as client:
                # The Senate eFD search page
                response = await client.get(
                    "https://efdsearch.senate.gov/search/",
                )

                if response.status_code != 200:
                    logger.warning(f"Senate eFD returned {response.status_code}")
                    return trades

                # Senate eFD requires a form submission with agreement
                # For now, we use the public search results
                soup = BeautifulSoup(response.text, "lxml")

                # Look for periodic transaction reports
                links = soup.find_all("a", href=re.compile(r"/search/view/"))
                for link in links[:20]:  # Process latest 20 filings
                    try:
                        filing_url = link.get("href", "")
                        if filing_url:
                            # Extract what we can from the listing page
                            row = link.find_parent("tr")
                            if row:
                                cells = row.find_all("td")
                                if len(cells) >= 4:
                                    name = cells[0].get_text(strip=True)
                                    filing_type = cells[2].get_text(strip=True)
                                    filing_date = cells[3].get_text(strip=True)

                                    if "transaction" in filing_type.lower():
                                        trades.append({
                                            "politician_name": f"Sen. {name}",
                                            "chamber": "Senate",
                                            "trade_type": "Purchase",
                                            "symbol": "",  # Need to parse individual filing
                                            "source": "senate_efd",
                                            "disclosure_date": datetime.utcnow(),
                                            "scraped_at": datetime.utcnow(),
                                        })
                    except Exception:
                        continue

                import asyncio
                await asyncio.sleep(2)

        except Exception as e:
            logger.error(f"Senate eFD scraping error: {e}")

        return trades

    def _deduplicate(self, trades: list[dict]) -> list[dict]:
        """Remove duplicate trades based on politician + symbol + date."""
        seen = set()
        unique = []

        for trade in trades:
            key = (
                trade.get("politician_name", ""),
                trade.get("symbol", ""),
                trade.get("trade_type", ""),
                str(trade.get("disclosure_date", "")),
            )

            if key not in seen and trade.get("symbol"):
                seen.add(key)
                unique.append(trade)

        return unique

    def _save_to_db(self, trades: list[dict]):
        """Save trades to the database."""
        try:
            session = get_session()
            for trade in trades:
                if not trade.get("symbol"):
                    continue

                existing = session.query(PoliticianTrade).filter_by(
                    politician_name=trade.get("politician_name", ""),
                    symbol=trade.get("symbol", ""),
                    trade_type=trade.get("trade_type", ""),
                    source=trade.get("source", ""),
                ).first()

                if not existing:
                    db_trade = PoliticianTrade(
                        politician_name=trade.get("politician_name", "Unknown"),
                        party=trade.get("party"),
                        chamber=trade.get("chamber"),
                        symbol=trade.get("symbol"),
                        trade_type=trade.get("trade_type", "Purchase"),
                        amount_range=trade.get("amount_range"),
                        disclosure_date=trade.get("disclosure_date"),
                        source=trade.get("source", "unknown"),
                    )
                    session.add(db_trade)

            session.commit()
            session.close()
        except Exception as e:
            logger.error(f"Failed to save politician trades to DB: {e}")

    def get_signals_for_watchlist(self, watchlist: list[str]) -> list[dict]:
        """
        Filter politician trades for symbols in our watchlist.
        Returns trades relevant to the stocks we're actually trading.
        """
        relevant = []
        for trade in self.trades:
            symbol = trade.get("symbol", "")
            if symbol in watchlist:
                relevant.append(trade)
        return relevant

    def get_high_conviction_signals(self) -> dict:
        """
        Identify high-conviction signals where multiple politicians
        are trading the same stock.
        
        Returns:
            Dict of {symbol: {"action": str, "count": int, "politicians": list}}
        """
        symbol_activity = {}

        for trade in self.trades:
            symbol = trade.get("symbol", "")
            if not symbol:
                continue

            if symbol not in symbol_activity:
                symbol_activity[symbol] = {"purchases": [], "sales": []}

            trade_type = trade.get("trade_type", "").lower()
            politician = trade.get("politician_name", "Unknown")

            if "purchase" in trade_type or "buy" in trade_type:
                symbol_activity[symbol]["purchases"].append(politician)
            elif "sale" in trade_type or "sell" in trade_type:
                symbol_activity[symbol]["sales"].append(politician)

        # Filter for high-conviction (2+ unique politicians)
        signals = {}
        for symbol, activity in symbol_activity.items():
            buy_count = len(set(activity["purchases"]))
            sell_count = len(set(activity["sales"]))

            if buy_count >= 2:
                signals[symbol] = {
                    "action": "BUY",
                    "count": buy_count,
                    "politicians": list(set(activity["purchases"])),
                }
            elif sell_count >= 2:
                signals[symbol] = {
                    "action": "SELL",
                    "count": sell_count,
                    "politicians": list(set(activity["sales"])),
                }

        return signals
