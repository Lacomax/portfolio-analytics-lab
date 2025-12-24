"""
AI News Cleaner
================
Use AI (Gemini or Claude) to clean and summarize news for trading.

Based on Claude_Prophet's approach:
- Transform noisy RSS feeds into structured summaries
- Extract key themes, sentiment, and trading catalysts
- Reduce token usage by 80-90% compared to raw news
"""

import logging
import os
from typing import List, Dict, Optional, Any
from dataclasses import dataclass
from enum import Enum
import asyncio
import json

logger = logging.getLogger(__name__)

# Check for available AI providers
GEMINI_AVAILABLE = False
ANTHROPIC_AVAILABLE = False

try:
    import google.generativeai as genai
    GEMINI_AVAILABLE = True
except ImportError:
    pass

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    pass


class AIProvider(Enum):
    GEMINI = "gemini"
    ANTHROPIC = "anthropic"
    NONE = "none"


@dataclass
class CleanedNews:
    """AI-cleaned news summary"""
    summary: str
    sentiment: str  # bullish, bearish, neutral
    key_themes: List[str]
    affected_symbols: List[str]
    trading_catalysts: List[str]
    risk_factors: List[str]
    confidence: float
    token_reduction_pct: float


class AINewsCleaner:
    """
    Clean and summarize news using AI.

    Supports:
    - Google Gemini (recommended, cost-effective)
    - Anthropic Claude (alternative)
    - Fallback to rule-based extraction
    """

    def __init__(
        self,
        provider: str = "auto",
        gemini_api_key: Optional[str] = None,
        anthropic_api_key: Optional[str] = None
    ):
        """
        Initialize AI news cleaner.

        Args:
            provider: "gemini", "anthropic", "auto", or "none"
            gemini_api_key: Gemini API key (or use GEMINI_API_KEY env var)
            anthropic_api_key: Anthropic API key (or use ANTHROPIC_API_KEY env var)
        """
        self.provider = self._select_provider(provider, gemini_api_key, anthropic_api_key)
        self._gemini_model = None
        self._anthropic_client = None

        if self.provider == AIProvider.GEMINI:
            api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
            if api_key:
                genai.configure(api_key=api_key)
                self._gemini_model = genai.GenerativeModel('gemini-1.5-flash')
                logger.info("AI News Cleaner initialized with Gemini")
            else:
                logger.warning("Gemini selected but no API key provided")
                self.provider = AIProvider.NONE

        elif self.provider == AIProvider.ANTHROPIC:
            api_key = anthropic_api_key or os.getenv("ANTHROPIC_API_KEY")
            if api_key:
                self._anthropic_client = anthropic.Anthropic(api_key=api_key)
                logger.info("AI News Cleaner initialized with Anthropic")
            else:
                logger.warning("Anthropic selected but no API key provided")
                self.provider = AIProvider.NONE

        if self.provider == AIProvider.NONE:
            logger.info("AI News Cleaner using fallback rule-based extraction")

    def _select_provider(
        self,
        provider: str,
        gemini_key: Optional[str],
        anthropic_key: Optional[str]
    ) -> AIProvider:
        """Select AI provider based on availability"""
        if provider == "gemini" and GEMINI_AVAILABLE:
            return AIProvider.GEMINI
        elif provider == "anthropic" and ANTHROPIC_AVAILABLE:
            return AIProvider.ANTHROPIC
        elif provider == "auto":
            # Prefer Gemini (cheaper), fallback to Anthropic
            if GEMINI_AVAILABLE and (gemini_key or os.getenv("GEMINI_API_KEY")):
                return AIProvider.GEMINI
            elif ANTHROPIC_AVAILABLE and (anthropic_key or os.getenv("ANTHROPIC_API_KEY")):
                return AIProvider.ANTHROPIC
        elif provider == "none":
            return AIProvider.NONE

        return AIProvider.NONE

    async def clean_news(self, news_items: List[Dict]) -> CleanedNews:
        """
        Clean and summarize news items.

        Args:
            news_items: List of news items with title, source, age, etc.

        Returns:
            CleanedNews object with structured summary
        """
        if not news_items:
            return CleanedNews(
                summary="No news available",
                sentiment="neutral",
                key_themes=[],
                affected_symbols=[],
                trading_catalysts=[],
                risk_factors=[],
                confidence=0.0,
                token_reduction_pct=0.0
            )

        # Calculate original token count (rough estimate)
        original_text = "\n".join(
            f"{n.get('title', '')} - {n.get('source', '')}"
            for n in news_items
        )
        original_tokens = len(original_text.split()) * 1.3  # Rough token estimate

        if self.provider == AIProvider.GEMINI:
            result = await self._clean_with_gemini(news_items)
        elif self.provider == AIProvider.ANTHROPIC:
            result = await self._clean_with_anthropic(news_items)
        else:
            result = self._clean_with_rules(news_items)

        # Calculate token reduction
        result_text = result.summary + " ".join(result.key_themes)
        result_tokens = len(result_text.split()) * 1.3
        result.token_reduction_pct = round(
            (1 - result_tokens / original_tokens) * 100, 1
        ) if original_tokens > 0 else 0

        return result

    async def _clean_with_gemini(self, news_items: List[Dict]) -> CleanedNews:
        """Use Gemini to clean news"""
        prompt = self._build_cleaning_prompt(news_items)

        try:
            response = self._gemini_model.generate_content(prompt)
            return self._parse_ai_response(response.text)
        except Exception as e:
            logger.error(f"Gemini error: {e}")
            return self._clean_with_rules(news_items)

    async def _clean_with_anthropic(self, news_items: List[Dict]) -> CleanedNews:
        """Use Anthropic to clean news"""
        prompt = self._build_cleaning_prompt(news_items)

        try:
            response = self._anthropic_client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=1000,
                messages=[{"role": "user", "content": prompt}]
            )
            return self._parse_ai_response(response.content[0].text)
        except Exception as e:
            logger.error(f"Anthropic error: {e}")
            return self._clean_with_rules(news_items)

    def _build_cleaning_prompt(self, news_items: List[Dict]) -> str:
        """Build prompt for AI news cleaning"""
        news_text = "\n".join(
            f"- {n.get('title', '')} ({n.get('source', '')}, {n.get('age_min', 0)}min ago)"
            for n in news_items[:20]  # Limit to 20 items
        )

        return f"""Analyze these financial news headlines for trading:

{news_text}

Respond in this exact JSON format:
{{
    "summary": "2-3 sentence market summary",
    "sentiment": "bullish|bearish|neutral",
    "key_themes": ["theme1", "theme2", "theme3"],
    "affected_symbols": ["AAPL", "MSFT"],
    "trading_catalysts": ["catalyst1", "catalyst2"],
    "risk_factors": ["risk1", "risk2"],
    "confidence": 0.8
}}

Be concise. Focus on actionable trading intelligence."""

    def _parse_ai_response(self, response: str) -> CleanedNews:
        """Parse AI response into CleanedNews"""
        try:
            # Extract JSON from response
            json_start = response.find("{")
            json_end = response.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                data = json.loads(response[json_start:json_end])
                return CleanedNews(
                    summary=data.get("summary", ""),
                    sentiment=data.get("sentiment", "neutral"),
                    key_themes=data.get("key_themes", []),
                    affected_symbols=data.get("affected_symbols", []),
                    trading_catalysts=data.get("trading_catalysts", []),
                    risk_factors=data.get("risk_factors", []),
                    confidence=data.get("confidence", 0.5),
                    token_reduction_pct=0.0
                )
        except json.JSONDecodeError:
            logger.warning("Failed to parse AI response as JSON")

        # Fallback: extract what we can
        return CleanedNews(
            summary=response[:500],
            sentiment="neutral",
            key_themes=[],
            affected_symbols=[],
            trading_catalysts=[],
            risk_factors=[],
            confidence=0.3,
            token_reduction_pct=0.0
        )

    def _clean_with_rules(self, news_items: List[Dict]) -> CleanedNews:
        """Rule-based news cleaning (fallback)"""
        # Extract symbols mentioned
        symbols = set()
        for item in news_items:
            for sym in item.get("symbols", []):
                symbols.add(sym)

        # Count sentiment
        bullish_count = 0
        bearish_count = 0
        for item in news_items:
            sentiment = item.get("sentiment", "neutral")
            if "bullish" in sentiment:
                bullish_count += 1
            elif "bearish" in sentiment:
                bearish_count += 1

        if bullish_count > bearish_count * 1.5:
            overall_sentiment = "bullish"
        elif bearish_count > bullish_count * 1.5:
            overall_sentiment = "bearish"
        else:
            overall_sentiment = "neutral"

        # Extract themes from titles
        themes = self._extract_themes(news_items)

        # Build summary
        top_headlines = [n.get("title", "")[:80] for n in news_items[:3]]
        summary = ". ".join(top_headlines)

        return CleanedNews(
            summary=summary[:300],
            sentiment=overall_sentiment,
            key_themes=themes[:5],
            affected_symbols=list(symbols)[:10],
            trading_catalysts=[],
            risk_factors=[],
            confidence=0.5,
            token_reduction_pct=0.0
        )

    def _extract_themes(self, news_items: List[Dict]) -> List[str]:
        """Extract themes from news titles using keywords"""
        theme_keywords = {
            "AI/Tech": ["ai", "artificial intelligence", "tech", "nvidia", "microsoft"],
            "Fed/Rates": ["fed", "rate", "interest", "powell", "fomc"],
            "Earnings": ["earnings", "revenue", "profit", "quarterly"],
            "Energy": ["oil", "energy", "crude", "gas"],
            "Crypto": ["bitcoin", "crypto", "ethereum"],
            "China": ["china", "chinese", "asia"],
            "Banks": ["bank", "financial", "jpmorgan", "goldman"]
        }

        theme_counts = {theme: 0 for theme in theme_keywords}

        for item in news_items:
            title = item.get("title", "").lower()
            for theme, keywords in theme_keywords.items():
                if any(kw in title for kw in keywords):
                    theme_counts[theme] += 1

        # Return themes with at least 1 mention
        return [theme for theme, count in sorted(
            theme_counts.items(), key=lambda x: x[1], reverse=True
        ) if count > 0]


# Convenience function
async def clean_news(news_items: List[Dict]) -> CleanedNews:
    """Clean news using default AI provider"""
    cleaner = AINewsCleaner(provider="auto")
    return await cleaner.clean_news(news_items)
