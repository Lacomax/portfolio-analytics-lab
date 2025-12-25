"""
News Analyzer
=============
AI-powered news analysis for trading intelligence.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Dict, Optional
from enum import Enum

from .aggregator import NewsAggregator, NewsItem, NewsSentiment

logger = logging.getLogger(__name__)


class MarketDirection(Enum):
    STRONGLY_BULLISH = "strongly_bullish"
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"
    STRONGLY_BEARISH = "strongly_bearish"


@dataclass
class SectorSentiment:
    """Sentiment for a market sector"""
    sector: str
    sentiment: MarketDirection
    confidence: float
    key_drivers: List[str] = field(default_factory=list)


@dataclass
class TradingCatalyst:
    """A potential trading catalyst from news"""
    symbol: str
    catalyst_type: str  # earnings, product_launch, regulatory, macro
    description: str
    expected_impact: MarketDirection
    timeframe: str  # immediate, near_term, long_term
    confidence: float


@dataclass
class MarketIntelligence:
    """
    Aggregated market intelligence from news analysis.

    Token-efficient format for Claude consumption.
    """
    timestamp: datetime
    overall_sentiment: MarketDirection
    sector_breakdown: List[SectorSentiment]
    catalysts: List[TradingCatalyst]
    key_themes: List[str]
    risk_factors: List[str]
    actionable_symbols: List[str]

    def to_dict(self) -> Dict:
        """Convert to compact dict for API response"""
        return {
            "ts": self.timestamp.strftime("%H:%M:%S"),
            "overall": self.overall_sentiment.value,
            "sectors": [
                {
                    "name": s.sector,
                    "sentiment": s.sentiment.value,
                    "drivers": s.key_drivers[:2]
                }
                for s in self.sector_breakdown[:5]
            ],
            "catalysts": [
                {
                    "symbol": c.symbol,
                    "type": c.catalyst_type,
                    "impact": c.expected_impact.value,
                    "timeframe": c.timeframe
                }
                for c in self.catalysts[:5]
            ],
            "themes": self.key_themes[:5],
            "risks": self.risk_factors[:3],
            "actionable": self.actionable_symbols[:10]
        }


class NewsAnalyzer:
    """
    Analyze news to generate trading intelligence.

    In production, this would use an AI model (Claude/Gemini)
    to process raw news into actionable insights.
    """

    def __init__(self, aggregator: Optional[NewsAggregator] = None):
        self.aggregator = aggregator or NewsAggregator()

        # Sector mappings
        self._sector_symbols = {
            "Technology": ["AAPL", "MSFT", "GOOGL", "META", "NVDA", "AMD", "INTC"],
            "Finance": ["JPM", "BAC", "GS", "MS", "C", "WFC"],
            "Healthcare": ["UNH", "JNJ", "PFE", "MRNA", "LLY"],
            "Energy": ["XOM", "CVX", "COP", "OXY"],
            "Consumer": ["AMZN", "WMT", "TGT", "HD", "NKE"],
            "Industrials": ["CAT", "DE", "BA", "UPS", "FDX"],
            "ETFs": ["SPY", "QQQ", "IWM", "DIA", "VTI"]
        }

    async def get_quick_intelligence(
        self,
        symbols: Optional[List[str]] = None
    ) -> MarketIntelligence:
        """
        Get quick market intelligence (token-efficient).

        Args:
            symbols: Focus on specific symbols (None for market-wide)

        Returns:
            MarketIntelligence object
        """
        # Fetch recent news
        news = await self.aggregator.fetch_all(symbols=symbols, max_age_hours=4, limit=30)

        # Analyze overall sentiment
        overall = self._calculate_overall_sentiment(news)

        # Sector breakdown
        sectors = self._analyze_sectors(news)

        # Extract catalysts
        catalysts = self._extract_catalysts(news)

        # Key themes
        themes = self._extract_themes(news)

        # Risk factors
        risks = self._identify_risks(news)

        # Actionable symbols
        actionable = self._find_actionable_symbols(news, catalysts)

        return MarketIntelligence(
            timestamp=datetime.now(),
            overall_sentiment=overall,
            sector_breakdown=sectors,
            catalysts=catalysts,
            key_themes=themes,
            risk_factors=risks,
            actionable_symbols=actionable
        )

    def _calculate_overall_sentiment(self, news: List[NewsItem]) -> MarketDirection:
        """Calculate overall market sentiment from news"""
        if not news:
            return MarketDirection.NEUTRAL

        sentiment_scores = {
            NewsSentiment.VERY_BULLISH: 2,
            NewsSentiment.BULLISH: 1,
            NewsSentiment.NEUTRAL: 0,
            NewsSentiment.BEARISH: -1,
            NewsSentiment.VERY_BEARISH: -2
        }

        total_score = sum(
            sentiment_scores.get(n.sentiment, 0) * n.relevance_score
            for n in news
        )
        avg_score = total_score / len(news)

        if avg_score >= 1.0:
            return MarketDirection.STRONGLY_BULLISH
        elif avg_score >= 0.3:
            return MarketDirection.BULLISH
        elif avg_score <= -1.0:
            return MarketDirection.STRONGLY_BEARISH
        elif avg_score <= -0.3:
            return MarketDirection.BEARISH
        else:
            return MarketDirection.NEUTRAL

    def _analyze_sectors(self, news: List[NewsItem]) -> List[SectorSentiment]:
        """Analyze sentiment by sector"""
        sector_news: Dict[str, List[NewsItem]] = {sector: [] for sector in self._sector_symbols}

        for item in news:
            for sector, symbols in self._sector_symbols.items():
                if any(s in symbols for s in item.symbols):
                    sector_news[sector].append(item)

        results = []
        for sector, items in sector_news.items():
            if items:
                sentiment = self._calculate_overall_sentiment(items)
                drivers = list(set(s for n in items for s in n.symbols if s in self._sector_symbols[sector]))[:3]

                results.append(SectorSentiment(
                    sector=sector,
                    sentiment=sentiment,
                    confidence=min(1.0, len(items) / 5),
                    key_drivers=drivers
                ))

        # Sort by confidence
        results.sort(key=lambda x: x.confidence, reverse=True)
        return results

    def _extract_catalysts(self, news: List[NewsItem]) -> List[TradingCatalyst]:
        """Extract trading catalysts from news"""
        catalysts = []

        catalyst_keywords = {
            "earnings": ["earnings", "revenue", "profit", "beat", "miss", "guidance"],
            "product_launch": ["launch", "announce", "unveil", "release", "new product"],
            "regulatory": ["fda", "regulatory", "approval", "lawsuit", "antitrust"],
            "macro": ["fed", "rate", "inflation", "gdp", "employment", "economy"]
        }

        for item in news:
            title_lower = item.title.lower()

            for catalyst_type, keywords in catalyst_keywords.items():
                if any(kw in title_lower for kw in keywords):
                    for symbol in item.symbols[:2]:  # Limit to 2 symbols per catalyst
                        catalysts.append(TradingCatalyst(
                            symbol=symbol,
                            catalyst_type=catalyst_type,
                            description=item.title[:80],
                            expected_impact=MarketDirection(item.sentiment.value.replace("very_", "strongly_"))
                                if item.sentiment != NewsSentiment.NEUTRAL
                                else MarketDirection.NEUTRAL,
                            timeframe="immediate" if item.age_minutes < 60 else "near_term",
                            confidence=item.relevance_score
                        ))

        # Dedupe by symbol + type
        seen = set()
        unique = []
        for c in catalysts:
            key = (c.symbol, c.catalyst_type)
            if key not in seen:
                seen.add(key)
                unique.append(c)

        return sorted(unique, key=lambda x: x.confidence, reverse=True)[:10]

    def _extract_themes(self, news: List[NewsItem]) -> List[str]:
        """Extract key market themes"""
        theme_keywords = {
            "AI Rally": ["ai", "artificial intelligence", "machine learning", "chatgpt"],
            "Rate Sensitivity": ["fed", "rate", "interest", "monetary policy"],
            "Tech Momentum": ["tech", "technology", "software", "cloud"],
            "Energy Volatility": ["oil", "energy", "crude", "natural gas"],
            "Crypto Moves": ["bitcoin", "crypto", "ethereum", "blockchain"],
            "China Exposure": ["china", "chinese", "asia", "emerging markets"],
            "Earnings Season": ["earnings", "quarterly", "guidance", "outlook"],
            "Geopolitical Risk": ["war", "conflict", "sanctions", "geopolitical"]
        }

        theme_counts = {theme: 0 for theme in theme_keywords}

        for item in news:
            title_lower = item.title.lower()
            for theme, keywords in theme_keywords.items():
                if any(kw in title_lower for kw in keywords):
                    theme_counts[theme] += item.relevance_score

        # Return themes with significant presence
        active_themes = [
            theme for theme, count in sorted(theme_counts.items(), key=lambda x: x[1], reverse=True)
            if count >= 1.0
        ]

        return active_themes[:5]

    def _identify_risks(self, news: List[NewsItem]) -> List[str]:
        """Identify risk factors from news"""
        risks = []

        risk_keywords = {
            "Volatility spike expected": ["volatility", "vix", "uncertain"],
            "Regulatory headwinds": ["regulatory", "antitrust", "lawsuit", "investigation"],
            "Macro uncertainty": ["recession", "slowdown", "weak data", "disappointing"],
            "Geopolitical tensions": ["war", "conflict", "tensions", "sanctions"],
            "Sector rotation risk": ["rotation", "shift", "selling"]
        }

        for item in news:
            if item.sentiment in [NewsSentiment.BEARISH, NewsSentiment.VERY_BEARISH]:
                title_lower = item.title.lower()
                for risk, keywords in risk_keywords.items():
                    if any(kw in title_lower for kw in keywords):
                        if risk not in risks:
                            risks.append(risk)

        return risks[:5]

    def _find_actionable_symbols(
        self,
        news: List[NewsItem],
        catalysts: List[TradingCatalyst]
    ) -> List[str]:
        """Find symbols with actionable setups"""
        symbol_scores: Dict[str, float] = {}

        # Score from news sentiment
        for item in news:
            sentiment_score = {
                NewsSentiment.VERY_BULLISH: 2.0,
                NewsSentiment.BULLISH: 1.0,
                NewsSentiment.VERY_BEARISH: 2.0,  # Bearish can be actionable too
                NewsSentiment.BEARISH: 1.0,
                NewsSentiment.NEUTRAL: 0.0
            }

            for symbol in item.symbols:
                if symbol not in symbol_scores:
                    symbol_scores[symbol] = 0
                symbol_scores[symbol] += sentiment_score.get(item.sentiment, 0) * item.relevance_score

        # Boost from catalysts
        for catalyst in catalysts:
            if catalyst.symbol in symbol_scores:
                symbol_scores[catalyst.symbol] *= 1.5
            else:
                symbol_scores[catalyst.symbol] = catalyst.confidence

        # Sort by score
        sorted_symbols = sorted(symbol_scores.items(), key=lambda x: x[1], reverse=True)
        return [s[0] for s in sorted_symbols[:10]]

    async def analyze_symbol(self, symbol: str) -> Dict:
        """
        Deep analysis of a specific symbol.

        Args:
            symbol: Stock symbol

        Returns:
            Detailed analysis dict
        """
        news = await self.aggregator.get_symbol_news(symbol, limit=20)

        if not news:
            return {
                "symbol": symbol,
                "news_count": 0,
                "sentiment": "no_data",
                "recommendation": "SKIP - No recent news"
            }

        sentiment = self._calculate_overall_sentiment(news)
        catalysts = self._extract_catalysts(news)
        symbol_catalysts = [c for c in catalysts if c.symbol == symbol]

        # Generate recommendation
        if sentiment == MarketDirection.STRONGLY_BULLISH:
            rec = "CONSIDER LONG - Strong bullish sentiment"
        elif sentiment == MarketDirection.STRONGLY_BEARISH:
            rec = "CONSIDER SHORT - Strong bearish sentiment"
        elif sentiment == MarketDirection.BULLISH:
            rec = "WATCH FOR ENTRY - Bullish bias"
        elif sentiment == MarketDirection.BEARISH:
            rec = "WATCH FOR SHORT - Bearish bias"
        else:
            rec = "HOLD - No clear direction"

        return {
            "symbol": symbol,
            "news_count": len(news),
            "sentiment": sentiment.value,
            "catalysts": [c.catalyst_type for c in symbol_catalysts],
            "latest_headline": news[0].title if news else None,
            "recommendation": rec
        }
