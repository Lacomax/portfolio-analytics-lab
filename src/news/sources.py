"""
Real News Sources
==================
Fetch real news from multiple sources.

Sources:
- MarketWatch (scraping)
- Google News RSS
- Yahoo Finance RSS
- Finviz (scraping)
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import List, Optional, TYPE_CHECKING
import re

logger = logging.getLogger(__name__)

# Check for optional dependencies
AIOHTTP_AVAILABLE = False
FEEDPARSER_AVAILABLE = False
BS4_AVAILABLE = False

try:
    import aiohttp
    AIOHTTP_AVAILABLE = True
except ImportError:
    aiohttp = None
    logger.warning("aiohttp not installed. Install with: pip install aiohttp")

try:
    import feedparser
    FEEDPARSER_AVAILABLE = True
except ImportError:
    feedparser = None
    logger.warning("feedparser not installed. Install with: pip install feedparser")

try:
    from bs4 import BeautifulSoup
    BS4_AVAILABLE = True
except ImportError:
    BeautifulSoup = None
    logger.warning("beautifulsoup4 not installed. Install with: pip install beautifulsoup4")

from .aggregator import NewsItem, NewsSource, NewsSentiment


# Only define classes if aiohttp is available
if AIOHTTP_AVAILABLE:

    class RealNewsSource:
        """Base class for real news sources"""

        def __init__(self, timeout: int = 10):
            self.timeout = timeout
            self._session = None

        async def _get_session(self):
            """Get or create aiohttp session"""
            if self._session is None or self._session.closed:
                self._session = aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=self.timeout),
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    }
                )
            return self._session

        async def close(self):
            """Close session"""
            if self._session and not self._session.closed:
                await self._session.close()

        async def fetch(self) -> List[NewsItem]:
            """Fetch news from source"""
            raise NotImplementedError


    class GoogleNewsRSS(RealNewsSource):
        """Fetch news from Google News RSS feeds"""

        RSS_BASE = "https://news.google.com/rss/search"

        def __init__(self, queries: Optional[List[str]] = None):
            super().__init__()
            self.queries = queries or [
                "stock market",
                "S&P 500",
                "Federal Reserve",
                "NASDAQ"
            ]

        async def fetch(self) -> List[NewsItem]:
            """Fetch from Google News RSS"""
            if not FEEDPARSER_AVAILABLE:
                logger.warning("feedparser not available, skipping Google News")
                return []

            all_news = []

            for query in self.queries[:4]:
                try:
                    url = f"{self.RSS_BASE}?q={query.replace(' ', '+')}&hl=en-US&gl=US&ceid=US:en"

                    session = await self._get_session()
                    async with session.get(url) as response:
                        if response.status == 200:
                            content = await response.text()
                            feed = feedparser.parse(content)

                            for entry in feed.entries[:10]:
                                try:
                                    pub_date = datetime.now()
                                    if hasattr(entry, 'published_parsed') and entry.published_parsed:
                                        pub_date = datetime(*entry.published_parsed[:6])

                                    symbols = self._extract_symbols(entry.title)

                                    news_item = NewsItem(
                                        title=entry.title,
                                        source=NewsSource.GOOGLE_NEWS,
                                        url=entry.link,
                                        published=pub_date,
                                        symbols=symbols,
                                        sentiment=self._guess_sentiment(entry.title),
                                        relevance_score=0.7
                                    )
                                    all_news.append(news_item)
                                except Exception as e:
                                    logger.debug(f"Error parsing entry: {e}")

                except Exception as e:
                    logger.warning(f"Error fetching Google News for '{query}': {e}")

            return all_news

        def _extract_symbols(self, text: str) -> List[str]:
            """Extract stock symbols from text"""
            known_symbols = {
                "AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "TSLA",
                "AMD", "INTC", "NFLX", "SPY", "QQQ", "DIA", "IWM",
                "JPM", "BAC", "GS", "WFC", "C", "XOM", "CVX"
            }
            potential = re.findall(r'\b[A-Z]{2,5}\b', text)
            return [s for s in potential if s in known_symbols]

        def _guess_sentiment(self, title: str) -> NewsSentiment:
            """Guess sentiment from title"""
            title_lower = title.lower()

            bullish_words = ["surge", "rally", "gain", "rise", "jump", "soar", "beat", "strong"]
            bearish_words = ["drop", "fall", "plunge", "crash", "sink", "miss", "weak", "fear"]

            bullish_count = sum(1 for w in bullish_words if w in title_lower)
            bearish_count = sum(1 for w in bearish_words if w in title_lower)

            if bullish_count > bearish_count:
                return NewsSentiment.BULLISH if bullish_count == 1 else NewsSentiment.VERY_BULLISH
            elif bearish_count > bullish_count:
                return NewsSentiment.BEARISH if bearish_count == 1 else NewsSentiment.VERY_BEARISH
            return NewsSentiment.NEUTRAL


    class YahooFinanceRSS(RealNewsSource):
        """Fetch news from Yahoo Finance RSS"""

        RSS_URL = "https://feeds.finance.yahoo.com/rss/2.0/headline"

        def __init__(self, symbols: Optional[List[str]] = None):
            super().__init__()
            self.symbols = symbols or ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]

        async def fetch(self) -> List[NewsItem]:
            """Fetch from Yahoo Finance RSS"""
            if not FEEDPARSER_AVAILABLE:
                logger.warning("feedparser not available, skipping Yahoo Finance")
                return []

            all_news = []

            for symbol in self.symbols[:5]:
                try:
                    url = f"{self.RSS_URL}?s={symbol}&region=US&lang=en-US"

                    session = await self._get_session()
                    async with session.get(url) as response:
                        if response.status == 200:
                            content = await response.text()
                            feed = feedparser.parse(content)

                            for entry in feed.entries[:5]:
                                try:
                                    pub_date = datetime.now()
                                    if hasattr(entry, 'published_parsed') and entry.published_parsed:
                                        pub_date = datetime(*entry.published_parsed[:6])

                                    news_item = NewsItem(
                                        title=entry.title,
                                        source=NewsSource.YAHOO_FINANCE,
                                        url=entry.link,
                                        published=pub_date,
                                        summary=entry.get('summary', '')[:200],
                                        symbols=[symbol],
                                        sentiment=NewsSentiment.NEUTRAL,
                                        relevance_score=0.8
                                    )
                                    all_news.append(news_item)
                                except Exception as e:
                                    logger.debug(f"Error parsing Yahoo entry: {e}")

                except Exception as e:
                    logger.warning(f"Error fetching Yahoo Finance for '{symbol}': {e}")

            return all_news


    class MarketWatchScraper(RealNewsSource):
        """Scrape news from MarketWatch"""

        BASE_URL = "https://www.marketwatch.com"
        TOP_STORIES_URL = f"{BASE_URL}/latest-news"

        async def fetch(self) -> List[NewsItem]:
            """Fetch from MarketWatch"""
            if not BS4_AVAILABLE:
                logger.warning("beautifulsoup4 not available, skipping MarketWatch")
                return []

            try:
                session = await self._get_session()
                async with session.get(self.TOP_STORIES_URL) as response:
                    if response.status != 200:
                        return []

                    html = await response.text()
                    soup = BeautifulSoup(html, 'html.parser')

                    news = []
                    articles = soup.find_all('div', class_='article__content')[:15]

                    for article in articles:
                        try:
                            title_elem = article.find('a', class_='link')
                            if not title_elem:
                                continue

                            title = title_elem.get_text(strip=True)
                            url = title_elem.get('href', '')

                            if not url.startswith('http'):
                                url = self.BASE_URL + url

                            time_elem = article.find('span', class_='article__timestamp')
                            pub_date = datetime.now()
                            if time_elem:
                                pub_date = self._parse_relative_time(time_elem.get_text())

                            news_item = NewsItem(
                                title=title,
                                source=NewsSource.MARKETWATCH,
                                url=url,
                                published=pub_date,
                                symbols=self._extract_symbols(title),
                                sentiment=self._guess_sentiment(title),
                                relevance_score=0.85
                            )
                            news.append(news_item)
                        except Exception as e:
                            logger.debug(f"Error parsing MarketWatch article: {e}")

                    return news

            except Exception as e:
                logger.warning(f"Error fetching MarketWatch: {e}")
                return []

        def _parse_relative_time(self, time_str: str) -> datetime:
            """Parse relative time string"""
            now = datetime.now()
            time_str = time_str.lower()

            if 'minute' in time_str:
                match = re.search(r'(\d+)', time_str)
                if match:
                    return now - timedelta(minutes=int(match.group(1)))
            elif 'hour' in time_str:
                match = re.search(r'(\d+)', time_str)
                if match:
                    return now - timedelta(hours=int(match.group(1)))
            elif 'day' in time_str:
                match = re.search(r'(\d+)', time_str)
                if match:
                    return now - timedelta(days=int(match.group(1)))

            return now

        def _extract_symbols(self, text: str) -> List[str]:
            known = {"AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "TSLA", "AMD", "SPY", "QQQ"}
            found = re.findall(r'\b[A-Z]{2,5}\b', text)
            return [s for s in found if s in known]

        def _guess_sentiment(self, title: str) -> NewsSentiment:
            title_lower = title.lower()
            if any(w in title_lower for w in ["surge", "rally", "gain", "rise", "beat"]):
                return NewsSentiment.BULLISH
            if any(w in title_lower for w in ["drop", "fall", "plunge", "miss", "fear"]):
                return NewsSentiment.BEARISH
            return NewsSentiment.NEUTRAL


    class FinvizScraper(RealNewsSource):
        """Scrape news from Finviz"""

        NEWS_URL = "https://finviz.com/news.ashx"

        async def fetch(self) -> List[NewsItem]:
            """Fetch from Finviz"""
            if not BS4_AVAILABLE:
                return []

            try:
                session = await self._get_session()
                async with session.get(self.NEWS_URL) as response:
                    if response.status != 200:
                        return []

                    html = await response.text()
                    soup = BeautifulSoup(html, 'html.parser')

                    news = []
                    rows = soup.find_all('tr', class_='nn')[:20]

                    for row in rows:
                        try:
                            link = row.find('a', class_='nn-tab-link')
                            if not link:
                                continue

                            title = link.get_text(strip=True)
                            url = link.get('href', '')

                            news_item = NewsItem(
                                title=title,
                                source=NewsSource.FINVIZ,
                                url=url,
                                published=datetime.now(),
                                symbols=[],
                                sentiment=NewsSentiment.NEUTRAL,
                                relevance_score=0.75
                            )
                            news.append(news_item)
                        except Exception as e:
                            logger.debug(f"Error parsing Finviz row: {e}")

                    return news

            except Exception as e:
                logger.warning(f"Error fetching Finviz: {e}")
                return []


    class RealNewsAggregator:
        """Aggregate news from all real sources"""

        def __init__(
            self,
            enable_google: bool = True,
            enable_yahoo: bool = True,
            enable_marketwatch: bool = True,
            enable_finviz: bool = True,
            symbols: Optional[List[str]] = None
        ):
            self.sources = []

            if enable_google and FEEDPARSER_AVAILABLE:
                self.sources.append(GoogleNewsRSS())

            if enable_yahoo and FEEDPARSER_AVAILABLE:
                self.sources.append(YahooFinanceRSS(symbols))

            if enable_marketwatch and BS4_AVAILABLE:
                self.sources.append(MarketWatchScraper())

            if enable_finviz and BS4_AVAILABLE:
                self.sources.append(FinvizScraper())

        async def fetch_all(self, limit: int = 50) -> List[NewsItem]:
            """Fetch from all sources and deduplicate"""
            if not self.sources:
                return []

            tasks = [source.fetch() for source in self.sources]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            all_news = []
            for result in results:
                if isinstance(result, list):
                    all_news.extend(result)
                elif isinstance(result, Exception):
                    logger.warning(f"Source error: {result}")

            # Deduplicate
            seen_titles = set()
            unique_news = []
            for item in all_news:
                title_key = item.title.lower()[:50]
                if title_key not in seen_titles:
                    seen_titles.add(title_key)
                    unique_news.append(item)

            unique_news.sort(key=lambda x: (x.relevance_score, -x.age_minutes), reverse=True)
            return unique_news[:limit]

        async def close(self):
            """Close all source sessions"""
            for source in self.sources:
                await source.close()


    async def fetch_real_news(symbols: Optional[List[str]] = None, limit: int = 50) -> List[NewsItem]:
        """Fetch real news from all available sources"""
        aggregator = RealNewsAggregator(symbols=symbols)
        try:
            return await aggregator.fetch_all(limit)
        finally:
            await aggregator.close()

else:
    # Stubs when aiohttp is not available
    RealNewsSource = None
    GoogleNewsRSS = None
    YahooFinanceRSS = None
    MarketWatchScraper = None
    FinvizScraper = None
    RealNewsAggregator = None

    async def fetch_real_news(symbols=None, limit=50):
        logger.warning("aiohttp not installed. Cannot fetch real news.")
        return []
