"""
News Intelligence Module
========================
AI-powered news aggregation and analysis.
"""

from .aggregator import NewsAggregator, NewsItem
from .analyzer import NewsAnalyzer, MarketIntelligence

__all__ = [
    'NewsAggregator',
    'NewsItem',
    'NewsAnalyzer',
    'MarketIntelligence'
]
