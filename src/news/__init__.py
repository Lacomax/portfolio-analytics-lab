"""
News Intelligence Module
========================
AI-powered news aggregation and analysis.

Features:
- Multiple real news sources (Google, Yahoo, MarketWatch, Finviz)
- AI news cleaning with Gemini/Claude
- Semantic analysis for trading decisions
- Token-efficient summaries

Install dependencies for full functionality:
    pip install aiohttp feedparser beautifulsoup4 google-generativeai
"""

from .aggregator import NewsAggregator, NewsItem, NewsSource, NewsSentiment
from .analyzer import NewsAnalyzer, MarketIntelligence

# AI cleaner (optional, requires google-generativeai or anthropic)
try:
    from .ai_cleaner import AINewsCleaner, CleanedNews, clean_news, GEMINI_AVAILABLE, ANTHROPIC_AVAILABLE
    HAS_AI_CLEANER = True
except ImportError:
    HAS_AI_CLEANER = False
    GEMINI_AVAILABLE = False
    ANTHROPIC_AVAILABLE = False

# Real news sources (optional, requires aiohttp, feedparser, beautifulsoup4)
try:
    from .sources import (
        RealNewsAggregator,
        GoogleNewsRSS,
        YahooFinanceRSS,
        MarketWatchScraper,
        FinvizScraper,
        fetch_real_news,
        AIOHTTP_AVAILABLE,
        FEEDPARSER_AVAILABLE,
        BS4_AVAILABLE
    )
    HAS_REAL_SOURCES = AIOHTTP_AVAILABLE and (FEEDPARSER_AVAILABLE or BS4_AVAILABLE)
except ImportError:
    HAS_REAL_SOURCES = False
    AIOHTTP_AVAILABLE = False
    FEEDPARSER_AVAILABLE = False
    BS4_AVAILABLE = False

__all__ = [
    # Core
    'NewsAggregator',
    'NewsItem',
    'NewsSource',
    'NewsSentiment',
    'NewsAnalyzer',
    'MarketIntelligence',
    # AI Cleaner
    'AINewsCleaner',
    'CleanedNews',
    'clean_news',
    'HAS_AI_CLEANER',
    'GEMINI_AVAILABLE',
    'ANTHROPIC_AVAILABLE',
    # Real Sources
    'RealNewsAggregator',
    'GoogleNewsRSS',
    'YahooFinanceRSS',
    'MarketWatchScraper',
    'FinvizScraper',
    'fetch_real_news',
    'HAS_REAL_SOURCES',
    'AIOHTTP_AVAILABLE',
    'FEEDPARSER_AVAILABLE',
    'BS4_AVAILABLE'
]

__version__ = '2.0.0'
