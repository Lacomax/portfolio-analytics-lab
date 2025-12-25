"""
Tests for News Intelligence Module
===================================
Comprehensive tests for news aggregation, analysis, and market intelligence.
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from typing import List

from src.news import (
    NewsAggregator,
    NewsItem,
    NewsSource,
    NewsSentiment,
    NewsAnalyzer,
    MarketIntelligence,
)
from src.news.analyzer import (
    MarketDirection,
    SectorSentiment,
    TradingCatalyst,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def news_aggregator() -> NewsAggregator:
    """Create a news aggregator instance."""
    return NewsAggregator()


@pytest.fixture
def news_analyzer() -> NewsAnalyzer:
    """Create a news analyzer instance."""
    return NewsAnalyzer()


@pytest.fixture
def sample_news_item() -> NewsItem:
    """Create a sample news item."""
    return NewsItem(
        title="Apple reports record iPhone sales in China",
        source=NewsSource.MARKETWATCH,
        url="https://marketwatch.com/article/1",
        published=datetime.now() - timedelta(hours=1),
        summary="Apple Inc. reported record iPhone sales...",
        symbols=["AAPL"],
        sentiment=NewsSentiment.BULLISH,
        relevance_score=0.85,
    )


@pytest.fixture
def sample_news_list() -> List[NewsItem]:
    """Create a list of sample news items."""
    now = datetime.now()
    return [
        NewsItem(
            title="Fed signals potential rate cut in upcoming meeting",
            source=NewsSource.YAHOO_FINANCE,
            url="https://yahoo.com/article/1",
            published=now - timedelta(minutes=30),
            symbols=["SPY", "QQQ"],
            sentiment=NewsSentiment.BULLISH,
            relevance_score=0.9,
        ),
        NewsItem(
            title="Tech stocks rally on AI optimism",
            source=NewsSource.GOOGLE_NEWS,
            url="https://google.com/article/2",
            published=now - timedelta(hours=2),
            symbols=["NVDA", "AMD", "MSFT"],
            sentiment=NewsSentiment.VERY_BULLISH,
            relevance_score=0.95,
        ),
        NewsItem(
            title="Market volatility increases ahead of earnings",
            source=NewsSource.MARKETWATCH,
            url="https://marketwatch.com/article/3",
            published=now - timedelta(hours=1),
            symbols=["SPY", "VIX"],
            sentiment=NewsSentiment.BEARISH,
            relevance_score=0.7,
        ),
        NewsItem(
            title="Oil prices surge amid Middle East tensions",
            source=NewsSource.FINVIZ,
            url="https://finviz.com/article/4",
            published=now - timedelta(hours=3),
            symbols=["XOM", "CVX"],
            sentiment=NewsSentiment.NEUTRAL,
            relevance_score=0.6,
        ),
        NewsItem(
            title="Tesla announces new factory expansion",
            source=NewsSource.BENZINGA,
            url="https://benzinga.com/article/5",
            published=now - timedelta(minutes=45),
            symbols=["TSLA"],
            sentiment=NewsSentiment.BULLISH,
            relevance_score=0.8,
        ),
    ]


# =============================================================================
# NewsSource Tests
# =============================================================================

class TestNewsSource:
    """Tests for NewsSource enum."""

    def test_all_sources_defined(self):
        """Test all news sources are defined."""
        sources = list(NewsSource)
        assert len(sources) >= 4
        assert NewsSource.MARKETWATCH in sources
        assert NewsSource.YAHOO_FINANCE in sources
        assert NewsSource.GOOGLE_NEWS in sources
        assert NewsSource.FINVIZ in sources

    def test_source_values(self):
        """Test source value strings."""
        assert NewsSource.MARKETWATCH.value == "marketwatch"
        assert NewsSource.YAHOO_FINANCE.value == "yahoo"
        assert NewsSource.GOOGLE_NEWS.value == "google"


# =============================================================================
# NewsSentiment Tests
# =============================================================================

class TestNewsSentiment:
    """Tests for NewsSentiment enum."""

    def test_all_sentiments_defined(self):
        """Test all sentiment levels are defined."""
        sentiments = list(NewsSentiment)
        assert len(sentiments) == 5
        assert NewsSentiment.VERY_BULLISH in sentiments
        assert NewsSentiment.BULLISH in sentiments
        assert NewsSentiment.NEUTRAL in sentiments
        assert NewsSentiment.BEARISH in sentiments
        assert NewsSentiment.VERY_BEARISH in sentiments

    def test_sentiment_values(self):
        """Test sentiment value strings."""
        assert NewsSentiment.VERY_BULLISH.value == "very_bullish"
        assert NewsSentiment.NEUTRAL.value == "neutral"
        assert NewsSentiment.VERY_BEARISH.value == "very_bearish"


# =============================================================================
# NewsItem Tests
# =============================================================================

class TestNewsItem:
    """Tests for NewsItem dataclass."""

    def test_news_item_creation(self, sample_news_item):
        """Test basic news item creation."""
        assert sample_news_item.title == "Apple reports record iPhone sales in China"
        assert sample_news_item.source == NewsSource.MARKETWATCH
        assert "AAPL" in sample_news_item.symbols
        assert sample_news_item.sentiment == NewsSentiment.BULLISH

    def test_news_item_id_generation(self, sample_news_item):
        """Test unique ID generation."""
        id1 = sample_news_item.id
        assert isinstance(id1, str)
        assert len(id1) == 12  # MD5 hash truncated to 12 chars

    def test_news_item_id_consistency(self, sample_news_item):
        """Test ID is consistent for same item."""
        id1 = sample_news_item.id
        id2 = sample_news_item.id
        assert id1 == id2

    def test_news_item_id_uniqueness(self):
        """Test different items have different IDs."""
        item1 = NewsItem(
            title="Title 1",
            source=NewsSource.MARKETWATCH,
            url="https://example.com/1",
            published=datetime.now(),
        )
        item2 = NewsItem(
            title="Title 2",
            source=NewsSource.MARKETWATCH,
            url="https://example.com/2",
            published=datetime.now(),
        )
        assert item1.id != item2.id

    def test_age_minutes(self, sample_news_item):
        """Test age calculation in minutes."""
        # Created 1 hour ago
        age = sample_news_item.age_minutes
        assert 55 <= age <= 65  # Allow some tolerance

    def test_to_dict(self, sample_news_item):
        """Test conversion to dictionary."""
        d = sample_news_item.to_dict()
        assert "id" in d
        assert "title" in d
        assert "source" in d
        assert "age_min" in d
        assert "symbols" in d
        assert "sentiment" in d
        assert "relevance" in d

    def test_to_dict_title_truncation(self):
        """Test title is truncated in to_dict."""
        long_title = "A" * 200
        item = NewsItem(
            title=long_title,
            source=NewsSource.MARKETWATCH,
            url="https://example.com",
            published=datetime.now(),
        )
        d = item.to_dict()
        assert len(d["title"]) <= 100

    def test_to_dict_symbols_limited(self):
        """Test symbols are limited in to_dict."""
        item = NewsItem(
            title="Test",
            source=NewsSource.MARKETWATCH,
            url="https://example.com",
            published=datetime.now(),
            symbols=["AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "TSLA"],
        )
        d = item.to_dict()
        assert len(d["symbols"]) <= 5

    def test_default_values(self):
        """Test default values are set correctly."""
        item = NewsItem(
            title="Test",
            source=NewsSource.MARKETWATCH,
            url="https://example.com",
            published=datetime.now(),
        )
        assert item.summary is None
        assert item.symbols == []
        assert item.sentiment == NewsSentiment.NEUTRAL
        assert item.relevance_score == 0.0


# =============================================================================
# NewsAggregator Tests
# =============================================================================

class TestNewsAggregator:
    """Tests for NewsAggregator."""

    def test_aggregator_creation(self, news_aggregator):
        """Test aggregator creation."""
        assert news_aggregator is not None
        assert hasattr(news_aggregator, '_cache')
        assert hasattr(news_aggregator, '_known_symbols')

    def test_known_symbols(self, news_aggregator):
        """Test known symbols are populated."""
        assert "AAPL" in news_aggregator._known_symbols
        assert "MSFT" in news_aggregator._known_symbols
        assert "SPY" in news_aggregator._known_symbols
        assert "NVDA" in news_aggregator._known_symbols

    @pytest.mark.asyncio
    async def test_fetch_all(self, news_aggregator):
        """Test fetching all news."""
        news = await news_aggregator.fetch_all(limit=20)
        assert isinstance(news, list)
        assert len(news) > 0
        for item in news:
            assert isinstance(item, NewsItem)

    @pytest.mark.asyncio
    async def test_fetch_all_with_symbol_filter(self, news_aggregator):
        """Test fetching news filtered by symbol."""
        news = await news_aggregator.fetch_all(symbols=["NVDA"], limit=20)
        # May be empty if no NVDA news
        assert isinstance(news, list)

    @pytest.mark.asyncio
    async def test_fetch_all_limit(self, news_aggregator):
        """Test fetch respects limit."""
        news = await news_aggregator.fetch_all(limit=5)
        assert len(news) <= 5

    @pytest.mark.asyncio
    async def test_fetch_all_max_age(self, news_aggregator):
        """Test fetch respects max age."""
        news = await news_aggregator.fetch_all(max_age_hours=1, limit=50)
        for item in news:
            assert item.age_minutes <= 60 + 5  # Allow some tolerance

    @pytest.mark.asyncio
    async def test_cache_functionality(self, news_aggregator):
        """Test caching works."""
        # First fetch
        news1 = await news_aggregator.fetch_all(limit=10)

        # Second fetch should use cache
        news2 = await news_aggregator.fetch_all(limit=10)

        assert news_aggregator._cache_timestamp is not None
        # Cache should have items
        assert len(news_aggregator._cache) > 0

    def test_extract_symbols(self, news_aggregator):
        """Test symbol extraction from text."""
        text = "AAPL and MSFT are rallying today while NVDA consolidates"
        symbols = news_aggregator.extract_symbols(text)
        assert "AAPL" in symbols
        assert "MSFT" in symbols
        assert "NVDA" in symbols

    def test_extract_symbols_filters_unknown(self, news_aggregator):
        """Test unknown symbols are filtered out."""
        text = "XYZ and ABC are not real tickers"
        symbols = news_aggregator.extract_symbols(text)
        assert "XYZ" not in symbols
        assert "ABC" not in symbols

    def test_extract_symbols_empty_text(self, news_aggregator):
        """Test extraction from empty text."""
        symbols = news_aggregator.extract_symbols("")
        assert symbols == []

    @pytest.mark.asyncio
    async def test_search(self, news_aggregator):
        """Test news search."""
        results = await news_aggregator.search("tech", limit=10)
        assert isinstance(results, list)

    @pytest.mark.asyncio
    async def test_get_top_stories(self, news_aggregator):
        """Test getting top stories."""
        stories = await news_aggregator.get_top_stories(limit=5)
        assert isinstance(stories, list)
        assert len(stories) <= 5

    @pytest.mark.asyncio
    async def test_get_symbol_news(self, news_aggregator):
        """Test getting news for specific symbol."""
        news = await news_aggregator.get_symbol_news("AAPL", limit=5)
        assert isinstance(news, list)

    def test_simulated_news_generation(self, news_aggregator):
        """Test simulated news generation."""
        news = news_aggregator._generate_simulated_news(NewsSource.MARKETWATCH, 5)
        assert len(news) == 5
        for item in news:
            assert item.source == NewsSource.MARKETWATCH
            assert item.symbols
            assert item.sentiment in list(NewsSentiment)


# =============================================================================
# MarketDirection Tests
# =============================================================================

class TestMarketDirection:
    """Tests for MarketDirection enum."""

    def test_all_directions_defined(self):
        """Test all market directions are defined."""
        directions = list(MarketDirection)
        assert len(directions) == 5
        assert MarketDirection.STRONGLY_BULLISH in directions
        assert MarketDirection.NEUTRAL in directions
        assert MarketDirection.STRONGLY_BEARISH in directions


# =============================================================================
# SectorSentiment Tests
# =============================================================================

class TestSectorSentiment:
    """Tests for SectorSentiment dataclass."""

    def test_sector_sentiment_creation(self):
        """Test sector sentiment creation."""
        sector = SectorSentiment(
            sector="Technology",
            sentiment=MarketDirection.BULLISH,
            confidence=0.8,
            key_drivers=["AAPL", "MSFT"],
        )
        assert sector.sector == "Technology"
        assert sector.sentiment == MarketDirection.BULLISH
        assert sector.confidence == 0.8
        assert "AAPL" in sector.key_drivers


# =============================================================================
# TradingCatalyst Tests
# =============================================================================

class TestTradingCatalyst:
    """Tests for TradingCatalyst dataclass."""

    def test_catalyst_creation(self):
        """Test trading catalyst creation."""
        catalyst = TradingCatalyst(
            symbol="AAPL",
            catalyst_type="earnings",
            description="Apple beats Q4 earnings estimates",
            expected_impact=MarketDirection.BULLISH,
            timeframe="immediate",
            confidence=0.9,
        )
        assert catalyst.symbol == "AAPL"
        assert catalyst.catalyst_type == "earnings"
        assert catalyst.expected_impact == MarketDirection.BULLISH


# =============================================================================
# MarketIntelligence Tests
# =============================================================================

class TestMarketIntelligence:
    """Tests for MarketIntelligence dataclass."""

    def test_market_intelligence_creation(self):
        """Test market intelligence creation."""
        mi = MarketIntelligence(
            timestamp=datetime.now(),
            overall_sentiment=MarketDirection.BULLISH,
            sector_breakdown=[],
            catalysts=[],
            key_themes=["AI Rally", "Rate Sensitivity"],
            risk_factors=["Volatility spike expected"],
            actionable_symbols=["NVDA", "AAPL"],
        )
        assert mi.overall_sentiment == MarketDirection.BULLISH
        assert "AI Rally" in mi.key_themes
        assert "NVDA" in mi.actionable_symbols

    def test_to_dict(self):
        """Test conversion to dict."""
        mi = MarketIntelligence(
            timestamp=datetime.now(),
            overall_sentiment=MarketDirection.BULLISH,
            sector_breakdown=[
                SectorSentiment(
                    sector="Technology",
                    sentiment=MarketDirection.STRONGLY_BULLISH,
                    confidence=0.9,
                    key_drivers=["NVDA", "AMD"],
                )
            ],
            catalysts=[
                TradingCatalyst(
                    symbol="NVDA",
                    catalyst_type="product_launch",
                    description="New AI chip unveiled",
                    expected_impact=MarketDirection.STRONGLY_BULLISH,
                    timeframe="immediate",
                    confidence=0.95,
                )
            ],
            key_themes=["AI Rally"],
            risk_factors=["Volatility"],
            actionable_symbols=["NVDA"],
        )
        d = mi.to_dict()

        assert "ts" in d
        assert "overall" in d
        assert d["overall"] == "bullish"
        assert "sectors" in d
        assert len(d["sectors"]) == 1
        assert "catalysts" in d
        assert "themes" in d
        assert "risks" in d
        assert "actionable" in d

    def test_to_dict_limits(self):
        """Test to_dict respects limits."""
        mi = MarketIntelligence(
            timestamp=datetime.now(),
            overall_sentiment=MarketDirection.NEUTRAL,
            sector_breakdown=[
                SectorSentiment("Tech", MarketDirection.BULLISH, 0.9, ["A", "B", "C", "D"])
                for _ in range(10)
            ],
            catalysts=[
                TradingCatalyst("SYM", "earnings", "desc", MarketDirection.BULLISH, "immediate", 0.8)
                for _ in range(10)
            ],
            key_themes=[f"Theme{i}" for i in range(10)],
            risk_factors=[f"Risk{i}" for i in range(10)],
            actionable_symbols=[f"SYM{i}" for i in range(20)],
        )
        d = mi.to_dict()

        assert len(d["sectors"]) <= 5
        assert len(d["catalysts"]) <= 5
        assert len(d["themes"]) <= 5
        assert len(d["risks"]) <= 3
        assert len(d["actionable"]) <= 10


# =============================================================================
# NewsAnalyzer Tests
# =============================================================================

class TestNewsAnalyzer:
    """Tests for NewsAnalyzer."""

    def test_analyzer_creation(self, news_analyzer):
        """Test analyzer creation."""
        assert news_analyzer is not None
        assert news_analyzer.aggregator is not None
        assert hasattr(news_analyzer, '_sector_symbols')

    def test_sector_mappings(self, news_analyzer):
        """Test sector symbol mappings."""
        sectors = news_analyzer._sector_symbols
        assert "Technology" in sectors
        assert "Finance" in sectors
        assert "Healthcare" in sectors
        assert "AAPL" in sectors["Technology"]
        assert "JPM" in sectors["Finance"]

    @pytest.mark.asyncio
    async def test_get_quick_intelligence(self, news_analyzer):
        """Test getting quick market intelligence."""
        intel = await news_analyzer.get_quick_intelligence()
        assert isinstance(intel, MarketIntelligence)
        assert intel.timestamp is not None
        assert intel.overall_sentiment in list(MarketDirection)

    @pytest.mark.asyncio
    async def test_get_quick_intelligence_with_symbols(self, news_analyzer):
        """Test intelligence filtered by symbols."""
        intel = await news_analyzer.get_quick_intelligence(symbols=["AAPL", "MSFT"])
        assert isinstance(intel, MarketIntelligence)

    def test_calculate_overall_sentiment_bullish(self, news_analyzer, sample_news_list):
        """Test overall sentiment calculation - bullish."""
        # Filter to mostly bullish news
        bullish_news = [n for n in sample_news_list if n.sentiment in [NewsSentiment.BULLISH, NewsSentiment.VERY_BULLISH]]
        sentiment = news_analyzer._calculate_overall_sentiment(bullish_news)
        assert sentiment in [MarketDirection.BULLISH, MarketDirection.STRONGLY_BULLISH]

    def test_calculate_overall_sentiment_bearish(self, news_analyzer):
        """Test overall sentiment calculation - bearish."""
        bearish_news = [
            NewsItem(
                title="Market crash",
                source=NewsSource.MARKETWATCH,
                url="https://example.com",
                published=datetime.now(),
                sentiment=NewsSentiment.VERY_BEARISH,
                relevance_score=0.9,
            ),
            NewsItem(
                title="Recession fears",
                source=NewsSource.MARKETWATCH,
                url="https://example.com/2",
                published=datetime.now(),
                sentiment=NewsSentiment.BEARISH,
                relevance_score=0.8,
            ),
        ]
        sentiment = news_analyzer._calculate_overall_sentiment(bearish_news)
        assert sentiment in [MarketDirection.BEARISH, MarketDirection.STRONGLY_BEARISH]

    def test_calculate_overall_sentiment_empty(self, news_analyzer):
        """Test sentiment with empty news list."""
        sentiment = news_analyzer._calculate_overall_sentiment([])
        assert sentiment == MarketDirection.NEUTRAL

    def test_analyze_sectors(self, news_analyzer, sample_news_list):
        """Test sector analysis."""
        sectors = news_analyzer._analyze_sectors(sample_news_list)
        assert isinstance(sectors, list)
        # All should be SectorSentiment objects
        for sector in sectors:
            assert isinstance(sector, SectorSentiment)

    def test_extract_catalysts(self, news_analyzer, sample_news_list):
        """Test catalyst extraction."""
        catalysts = news_analyzer._extract_catalysts(sample_news_list)
        assert isinstance(catalysts, list)
        for catalyst in catalysts:
            assert isinstance(catalyst, TradingCatalyst)

    def test_extract_catalysts_earnings(self, news_analyzer):
        """Test extracting earnings catalysts."""
        news = [
            NewsItem(
                title="Apple beats earnings expectations",
                source=NewsSource.MARKETWATCH,
                url="https://example.com",
                published=datetime.now() - timedelta(minutes=30),
                symbols=["AAPL"],
                sentiment=NewsSentiment.BULLISH,
                relevance_score=0.9,
            )
        ]
        catalysts = news_analyzer._extract_catalysts(news)
        earnings_catalysts = [c for c in catalysts if c.catalyst_type == "earnings"]
        assert len(earnings_catalysts) > 0

    def test_extract_themes(self, news_analyzer, sample_news_list):
        """Test theme extraction."""
        themes = news_analyzer._extract_themes(sample_news_list)
        assert isinstance(themes, list)
        # All themes should be strings
        for theme in themes:
            assert isinstance(theme, str)

    def test_extract_themes_ai(self, news_analyzer):
        """Test AI theme extraction."""
        ai_news = [
            NewsItem(
                title="AI stocks rally on optimism",
                source=NewsSource.MARKETWATCH,
                url="https://example.com",
                published=datetime.now(),
                symbols=["NVDA"],
                sentiment=NewsSentiment.BULLISH,
                relevance_score=1.0,
            ),
            NewsItem(
                title="Artificial intelligence boom continues",
                source=NewsSource.YAHOO_FINANCE,
                url="https://example.com/2",
                published=datetime.now(),
                symbols=["MSFT"],
                sentiment=NewsSentiment.BULLISH,
                relevance_score=1.0,
            ),
        ]
        themes = news_analyzer._extract_themes(ai_news)
        assert "AI Rally" in themes

    def test_identify_risks(self, news_analyzer, sample_news_list):
        """Test risk identification."""
        risks = news_analyzer._identify_risks(sample_news_list)
        assert isinstance(risks, list)
        for risk in risks:
            assert isinstance(risk, str)

    def test_identify_risks_volatility(self, news_analyzer):
        """Test volatility risk identification."""
        volatile_news = [
            NewsItem(
                title="VIX spikes amid uncertainty",
                source=NewsSource.MARKETWATCH,
                url="https://example.com",
                published=datetime.now(),
                symbols=["VIX"],
                sentiment=NewsSentiment.BEARISH,
                relevance_score=0.9,
            )
        ]
        risks = news_analyzer._identify_risks(volatile_news)
        volatility_risks = [r for r in risks if "volatility" in r.lower()]
        assert len(volatility_risks) > 0

    def test_find_actionable_symbols(self, news_analyzer, sample_news_list):
        """Test finding actionable symbols."""
        catalysts = news_analyzer._extract_catalysts(sample_news_list)
        actionable = news_analyzer._find_actionable_symbols(sample_news_list, catalysts)
        assert isinstance(actionable, list)
        assert len(actionable) <= 10

    @pytest.mark.asyncio
    async def test_analyze_symbol(self, news_analyzer):
        """Test single symbol analysis."""
        analysis = await news_analyzer.analyze_symbol("AAPL")
        assert "symbol" in analysis
        assert analysis["symbol"] == "AAPL"
        assert "news_count" in analysis
        assert "sentiment" in analysis
        assert "recommendation" in analysis

    @pytest.mark.asyncio
    async def test_analyze_symbol_no_news(self, news_analyzer):
        """Test analysis when no news available."""
        # Use a symbol unlikely to have simulated news
        analysis = await news_analyzer.analyze_symbol("XYZABC123")
        assert analysis["news_count"] == 0
        assert "SKIP" in analysis["recommendation"]


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for news module."""

    @pytest.mark.asyncio
    async def test_full_workflow(self):
        """Test complete news analysis workflow."""
        # Create aggregator and analyzer
        aggregator = NewsAggregator()
        analyzer = NewsAnalyzer(aggregator)

        # Fetch news
        news = await aggregator.fetch_all(limit=20)
        assert len(news) > 0

        # Get intelligence
        intel = await analyzer.get_quick_intelligence()
        assert intel is not None

        # Convert to dict
        intel_dict = intel.to_dict()
        assert "overall" in intel_dict
        assert "sectors" in intel_dict

    @pytest.mark.asyncio
    async def test_symbol_focused_workflow(self):
        """Test symbol-focused analysis workflow."""
        analyzer = NewsAnalyzer()

        # Get symbol-specific news
        news = await analyzer.aggregator.get_symbol_news("NVDA", limit=10)

        # Analyze specific symbol
        analysis = await analyzer.analyze_symbol("NVDA")
        assert analysis is not None

    @pytest.mark.asyncio
    async def test_deduplication(self):
        """Test news deduplication works."""
        aggregator = NewsAggregator()

        # Fetch twice
        news1 = await aggregator.fetch_all(limit=50)
        news2 = await aggregator.fetch_all(limit=50)

        # Check for duplicates in combined list
        ids = [n.id for n in news1]
        assert len(ids) == len(set(ids))  # All unique

    @pytest.mark.asyncio
    async def test_concurrent_fetches(self):
        """Test concurrent news fetches work correctly."""
        aggregator = NewsAggregator()

        # Run multiple fetches concurrently
        results = await asyncio.gather(
            aggregator.fetch_all(limit=10),
            aggregator.fetch_all(symbols=["AAPL"], limit=10),
            aggregator.get_top_stories(limit=5),
        )

        assert len(results) == 3
        for result in results:
            assert isinstance(result, list)


# =============================================================================
# Edge Cases
# =============================================================================

class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_news_item_very_old(self):
        """Test with very old news."""
        old_news = NewsItem(
            title="Old news",
            source=NewsSource.MARKETWATCH,
            url="https://example.com",
            published=datetime.now() - timedelta(days=30),
        )
        assert old_news.age_minutes > 40000  # More than 30 days in minutes

    def test_news_item_future_published(self):
        """Test with future published date (edge case)."""
        future_news = NewsItem(
            title="Future news",
            source=NewsSource.MARKETWATCH,
            url="https://example.com",
            published=datetime.now() + timedelta(hours=1),
        )
        assert future_news.age_minutes < 0  # Negative age

    def test_empty_symbols_list(self, news_analyzer):
        """Test analysis with empty symbols list."""
        sentiment = news_analyzer._calculate_overall_sentiment([])
        assert sentiment == MarketDirection.NEUTRAL

    @pytest.mark.asyncio
    async def test_search_empty_query(self, news_aggregator):
        """Test search with empty query."""
        results = await news_aggregator.search("", limit=10)
        assert isinstance(results, list)

    @pytest.mark.asyncio
    async def test_fetch_with_zero_limit(self, news_aggregator):
        """Test fetch with zero limit."""
        news = await news_aggregator.fetch_all(limit=0)
        assert len(news) == 0

    def test_extract_symbols_special_chars(self, news_aggregator):
        """Test symbol extraction with special characters."""
        text = "Check out $AAPL and @MSFT today!"
        symbols = news_aggregator.extract_symbols(text)
        assert "AAPL" in symbols
        assert "MSFT" in symbols

    def test_catalyst_extraction_no_keywords(self, news_analyzer):
        """Test catalyst extraction when no keywords match."""
        news = [
            NewsItem(
                title="Random news with no catalyst keywords",
                source=NewsSource.MARKETWATCH,
                url="https://example.com",
                published=datetime.now(),
                symbols=["AAPL"],
                sentiment=NewsSentiment.NEUTRAL,
                relevance_score=0.5,
            )
        ]
        catalysts = news_analyzer._extract_catalysts(news)
        assert isinstance(catalysts, list)

    @pytest.mark.asyncio
    async def test_intelligence_cache_expiry(self):
        """Test that cache respects expiry."""
        aggregator = NewsAggregator()
        aggregator._cache_duration = timedelta(seconds=0)  # Immediate expiry

        # First fetch
        await aggregator.fetch_all(limit=10)
        ts1 = aggregator._cache_timestamp

        # Wait briefly
        await asyncio.sleep(0.1)

        # Second fetch should refresh cache
        await aggregator.fetch_all(limit=10)
        ts2 = aggregator._cache_timestamp

        # Timestamps should be different due to cache expiry
        assert ts1 != ts2
