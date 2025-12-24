"""
News Aggregator
===============
Aggregate news from multiple sources.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Set
from enum import Enum
import hashlib
import re

logger = logging.getLogger(__name__)


class NewsSource(Enum):
    MARKETWATCH = "marketwatch"
    YAHOO_FINANCE = "yahoo"
    GOOGLE_NEWS = "google"
    FINVIZ = "finviz"
    BENZINGA = "benzinga"
    REUTERS = "reuters"


class NewsSentiment(Enum):
    VERY_BULLISH = "very_bullish"
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"
    VERY_BEARISH = "very_bearish"


@dataclass
class NewsItem:
    """A single news item"""
    title: str
    source: NewsSource
    url: str
    published: datetime
    summary: Optional[str] = None
    symbols: List[str] = field(default_factory=list)
    sentiment: NewsSentiment = NewsSentiment.NEUTRAL
    relevance_score: float = 0.0

    @property
    def id(self) -> str:
        """Generate unique ID for deduplication"""
        return hashlib.md5(f"{self.title}{self.url}".encode()).hexdigest()[:12]

    @property
    def age_minutes(self) -> int:
        """Age of news in minutes"""
        return int((datetime.now() - self.published).total_seconds() / 60)

    def to_dict(self) -> Dict:
        """Convert to compact dict"""
        return {
            "id": self.id,
            "title": self.title[:100],  # Truncate for token efficiency
            "source": self.source.value,
            "age_min": self.age_minutes,
            "symbols": self.symbols[:5],  # Limit symbols
            "sentiment": self.sentiment.value,
            "relevance": round(self.relevance_score, 2)
        }


class NewsAggregator:
    """
    Aggregate news from multiple sources.

    Features:
    - Multiple source support
    - Deduplication
    - Relevance scoring
    - Symbol extraction
    """

    def __init__(self):
        self._cache: Dict[str, NewsItem] = {}
        self._cache_timestamp: Optional[datetime] = None
        self._cache_duration = timedelta(minutes=5)

        # Common stock symbols for extraction
        self._known_symbols: Set[str] = {
            "SPY", "QQQ", "IWM", "DIA", "VTI",
            "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "META", "NVDA",
            "TSLA", "AMD", "INTC", "NFLX", "PYPL", "SQ", "SHOP",
            "JPM", "BAC", "GS", "MS", "C", "WFC",
            "XOM", "CVX", "COP", "OXY",
            "UNH", "JNJ", "PFE", "MRNA", "LLY",
            "V", "MA", "AXP",
            "DIS", "CMCSA", "T", "VZ"
        }

    async def fetch_all(
        self,
        symbols: Optional[List[str]] = None,
        max_age_hours: int = 24,
        limit: int = 50
    ) -> List[NewsItem]:
        """
        Fetch news from all sources.

        Args:
            symbols: Filter by symbols (None for all)
            max_age_hours: Maximum age of news
            limit: Maximum number of items

        Returns:
            List of NewsItem sorted by relevance
        """
        # Check cache
        if self._cache_timestamp and datetime.now() - self._cache_timestamp < self._cache_duration:
            news = list(self._cache.values())
        else:
            # Fetch from all sources
            news = await self._fetch_from_sources()
            self._cache = {item.id: item for item in news}
            self._cache_timestamp = datetime.now()

        # Filter by age
        cutoff = datetime.now() - timedelta(hours=max_age_hours)
        news = [n for n in news if n.published >= cutoff]

        # Filter by symbols if provided
        if symbols:
            symbols_set = set(symbols)
            news = [n for n in news if any(s in symbols_set for s in n.symbols)]

        # Sort by relevance and recency
        news.sort(key=lambda x: (x.relevance_score, -x.age_minutes), reverse=True)

        return news[:limit]

    async def _fetch_from_sources(self) -> List[NewsItem]:
        """Fetch from all configured sources"""
        all_news = []

        # In production, these would be real API calls
        # For now, generate simulated news
        tasks = [
            self._fetch_marketwatch(),
            self._fetch_yahoo(),
            self._fetch_google_news()
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, list):
                all_news.extend(result)
            elif isinstance(result, Exception):
                logger.warning(f"Error fetching news: {result}")

        # Deduplicate
        seen = set()
        unique_news = []
        for item in all_news:
            if item.id not in seen:
                seen.add(item.id)
                unique_news.append(item)

        return unique_news

    async def _fetch_marketwatch(self) -> List[NewsItem]:
        """Fetch from MarketWatch (simulated)"""
        # In production: scrape marketwatch.com or use their API
        return self._generate_simulated_news(NewsSource.MARKETWATCH, 10)

    async def _fetch_yahoo(self) -> List[NewsItem]:
        """Fetch from Yahoo Finance (simulated)"""
        return self._generate_simulated_news(NewsSource.YAHOO_FINANCE, 10)

    async def _fetch_google_news(self) -> List[NewsItem]:
        """Fetch from Google News (simulated)"""
        return self._generate_simulated_news(NewsSource.GOOGLE_NEWS, 10)

    def _generate_simulated_news(self, source: NewsSource, count: int) -> List[NewsItem]:
        """Generate simulated news for testing"""
        import random

        headlines = [
            ("Fed signals potential rate cut in upcoming meeting", ["SPY", "QQQ"], NewsSentiment.BULLISH),
            ("Tech stocks rally on AI optimism", ["NVDA", "AMD", "MSFT"], NewsSentiment.VERY_BULLISH),
            ("Oil prices surge amid Middle East tensions", ["XOM", "CVX", "USO"], NewsSentiment.NEUTRAL),
            ("Apple reports record iPhone sales in China", ["AAPL"], NewsSentiment.BULLISH),
            ("Tesla announces new factory expansion", ["TSLA"], NewsSentiment.BULLISH),
            ("Market volatility increases ahead of earnings", ["SPY", "VIX"], NewsSentiment.BEARISH),
            ("Amazon Web Services sees slowdown", ["AMZN"], NewsSentiment.BEARISH),
            ("NVIDIA unveils next-gen AI chips", ["NVDA"], NewsSentiment.VERY_BULLISH),
            ("Bank earnings exceed expectations", ["JPM", "BAC", "GS"], NewsSentiment.BULLISH),
            ("Retail sales data disappoints", ["XRT", "WMT", "TGT"], NewsSentiment.BEARISH),
            ("Crypto rally lifts fintech stocks", ["SQ", "PYPL", "COIN"], NewsSentiment.BULLISH),
            ("Healthcare sector faces regulatory pressure", ["UNH", "JNJ"], NewsSentiment.BEARISH),
            ("Microsoft AI partnership expands", ["MSFT"], NewsSentiment.BULLISH),
            ("Meta launches new VR headset", ["META"], NewsSentiment.NEUTRAL),
            ("Semiconductor shortage eases", ["AMD", "INTC", "TSM"], NewsSentiment.BULLISH),
        ]

        news = []
        for i in range(min(count, len(headlines))):
            title, symbols, sentiment = headlines[i]
            age_minutes = random.randint(5, 480)

            news.append(NewsItem(
                title=title,
                source=source,
                url=f"https://{source.value}.com/article/{i}",
                published=datetime.now() - timedelta(minutes=age_minutes),
                symbols=symbols,
                sentiment=sentiment,
                relevance_score=random.uniform(0.5, 1.0)
            ))

        return news

    def extract_symbols(self, text: str) -> List[str]:
        """Extract stock symbols from text"""
        # Match potential tickers (1-5 uppercase letters)
        potential = re.findall(r'\b[A-Z]{1,5}\b', text)

        # Filter to known symbols
        return [s for s in potential if s in self._known_symbols]

    async def search(self, query: str, limit: int = 20) -> List[NewsItem]:
        """
        Search news by keyword.

        Args:
            query: Search query
            limit: Maximum results

        Returns:
            Matching news items
        """
        all_news = await self.fetch_all(limit=100)

        # Simple keyword matching
        query_lower = query.lower()
        matching = [
            n for n in all_news
            if query_lower in n.title.lower() or
               any(query_lower in s.lower() for s in n.symbols)
        ]

        return matching[:limit]

    async def get_top_stories(self, limit: int = 10) -> List[NewsItem]:
        """Get top market-moving stories"""
        news = await self.fetch_all(limit=50)

        # Prioritize by sentiment strength and relevance
        for item in news:
            sentiment_weight = {
                NewsSentiment.VERY_BULLISH: 1.0,
                NewsSentiment.VERY_BEARISH: 1.0,
                NewsSentiment.BULLISH: 0.7,
                NewsSentiment.BEARISH: 0.7,
                NewsSentiment.NEUTRAL: 0.3
            }
            item.relevance_score *= sentiment_weight.get(item.sentiment, 0.5)

        news.sort(key=lambda x: x.relevance_score, reverse=True)
        return news[:limit]

    async def get_symbol_news(self, symbol: str, limit: int = 10) -> List[NewsItem]:
        """Get news for a specific symbol"""
        return await self.fetch_all(symbols=[symbol], limit=limit)
