#!/usr/bin/env python3
"""
Strategy Ensemble System
========================
Aggregates signals from all 7 trading strategies to provide:
- Consensus-based trading signals
- Confidence-weighted voting
- Per-strategy performance tracking
- Adaptive strategy weighting

The ensemble approach dramatically improves signal quality by:
1. Reducing false signals through consensus
2. Increasing confidence when strategies agree
3. Identifying best-performing strategies over time
4. Providing diversified signal generation

Available Strategies:
1. SuperTrend - Trend following with ATR
2. MACD Triple - Momentum with RSI/Stochastic
3. Ichimoku - Japanese trend system
4. ADX Trend - Trend strength identification
5. RSI Bollinger - Mean reversion
6. Linda Raschke MACD - Intraday momentum
7. Gap Trading - Fade the gap

Usage:
    ensemble = StrategyEnsemble()
    signal = ensemble.get_ensemble_signal(df)
    print(f"Consensus: {signal['direction']} ({signal['confidence']:.0%})")
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field, asdict
from datetime import datetime
import logging
import json
from pathlib import Path

# Import all strategies
import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from strategies.supertrend import SuperTrendStrategy
from strategies.macd_triple import MACDTripleStrategy
from strategies.ichimoku import IchimokuStrategy
from strategies.adx_trend import ADXTrendStrategy
from strategies.rsi_bollinger import RSIBollingerStrategy
from strategies.linda_raschke_macd import LindaRaschkeMACDStrategy
from strategies.gap_trading import GapTradingStrategy

logger = logging.getLogger(__name__)


@dataclass
class StrategySignal:
    """Individual strategy signal"""
    strategy_name: str
    signal: int  # -1, 0, 1
    confidence: float  # 0.0 to 1.0
    reason: str
    raw_data: Dict = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class EnsembleSignal:
    """Aggregated ensemble signal"""
    direction: str  # LONG, SHORT, NEUTRAL
    signal: int  # -1, 0, 1
    confidence: float  # 0.0 to 1.0
    consensus_score: float  # How many strategies agree (0.0 to 1.0)
    total_strategies: int
    agreeing_strategies: int
    strategy_signals: List[StrategySignal] = field(default_factory=list)
    recommendation: str = ""
    timestamp: datetime = field(default_factory=datetime.now)

    def to_compact_dict(self) -> Dict:
        """Return compact representation for MCP tools"""
        return {
            "direction": self.direction,
            "signal": self.signal,
            "confidence": round(self.confidence, 3),
            "consensus": f"{self.agreeing_strategies}/{self.total_strategies}",
            "recommendation": self.recommendation,
            "strategies": {
                s.strategy_name: {
                    "signal": s.signal,
                    "confidence": round(s.confidence, 2)
                }
                for s in self.strategy_signals
                if s.signal != 0  # Only show non-neutral signals
            }
        }


@dataclass
class StrategyPerformance:
    """Track performance per strategy"""
    strategy_name: str
    total_signals: int = 0
    correct_signals: int = 0
    win_rate: float = 0.0
    avg_return: float = 0.0
    total_return: float = 0.0
    weight: float = 1.0  # Adaptive weight based on performance

    def update(self, was_correct: bool, return_pct: float):
        """Update performance stats"""
        self.total_signals += 1
        if was_correct:
            self.correct_signals += 1
        self.total_return += return_pct
        self.avg_return = self.total_return / self.total_signals
        self.win_rate = self.correct_signals / self.total_signals if self.total_signals > 0 else 0

        # Adaptive weight based on win rate
        # Strategies with >60% win rate get boosted, <40% get reduced
        if self.total_signals >= 10:  # Minimum sample size
            self.weight = 0.5 + (self.win_rate * 1.0)  # 0.5 to 1.5 range


class StrategyEnsemble:
    """
    Ensemble system that aggregates signals from all 7 strategies.

    Features:
    - Consensus voting with confidence weighting
    - Per-strategy performance tracking
    - Adaptive strategy weighting
    - Multiple voting modes (majority, weighted, unanimous)
    - REGIME-AWARE strategy selection (prevents losses in downtrends)
    """

    # Strategy categories for diversification analysis
    STRATEGY_CATEGORIES = {
        "trend_following": ["SuperTrend", "Ichimoku", "ADX_Trend"],
        "momentum": ["MACD_Triple", "Linda_Raschke_MACD"],
        "mean_reversion": ["RSI_Bollinger"],
        "event_driven": ["Gap_Trading"]
    }

    # Regime-based strategy multipliers (0.0 = disabled, 1.0 = full weight, 2.0 = double weight)
    # Based on backtest results: trend strategies lose in downtrends, mean-reversion loses in trends
    REGIME_STRATEGY_WEIGHTS = {
        # Uptrend: boost trend-following, reduce mean-reversion
        "strong_bullish": {
            "SuperTrend": 1.5, "Ichimoku": 1.3, "ADX_Trend": 1.3,
            "MACD_Triple": 1.2, "Linda_Raschke_MACD": 1.0,
            "RSI_Bollinger": 0.3, "Gap_Trading": 0.8
        },
        "bullish": {
            "SuperTrend": 1.3, "Ichimoku": 1.2, "ADX_Trend": 1.2,
            "MACD_Triple": 1.1, "Linda_Raschke_MACD": 1.0,
            "RSI_Bollinger": 0.5, "Gap_Trading": 0.9
        },
        # Sideways: boost mean-reversion, reduce trend-following
        "sideways": {
            "SuperTrend": 0.5, "Ichimoku": 0.5, "ADX_Trend": 0.3,
            "MACD_Triple": 0.8, "Linda_Raschke_MACD": 1.0,
            "RSI_Bollinger": 1.5, "Gap_Trading": 1.2
        },
        # Downtrend: DISABLE long strategies, only allow short signals
        "bearish": {
            "SuperTrend": 0.0, "Ichimoku": 0.0, "ADX_Trend": 0.0,
            "MACD_Triple": 0.0, "Linda_Raschke_MACD": 0.5,
            "RSI_Bollinger": 0.0, "Gap_Trading": 0.3
        },
        "strong_bearish": {
            "SuperTrend": 0.0, "Ichimoku": 0.0, "ADX_Trend": 0.0,
            "MACD_Triple": 0.0, "Linda_Raschke_MACD": 0.3,
            "RSI_Bollinger": 0.0, "Gap_Trading": 0.0
        },
    }

    # Position size multiplier based on regime (preserve capital in bad conditions)
    REGIME_POSITION_MULTIPLIER = {
        "strong_bullish": 1.0,
        "bullish": 0.9,
        "sideways": 0.2,  # Very small in ranging (only high-confidence mean-reversion)
        "bearish": 0.3,  # Minimal size in downtrends
        "strong_bearish": 0.0,  # NO LONGS in strong downtrends
    }

    def __init__(
        self,
        voting_mode: str = "weighted",
        min_confidence_threshold: float = 0.2,  # Lower threshold to include more signals
        min_consensus_for_signal: float = 0.4,
        performance_file: str = None
    ):
        """
        Initialize the strategy ensemble.

        Args:
            voting_mode: How to aggregate signals
                - "majority": Simple majority vote
                - "weighted": Weight by confidence scores
                - "unanimous": Require all strategies to agree
                - "adaptive": Weight by historical performance
            min_confidence_threshold: Minimum confidence to include signal
            min_consensus_for_signal: Minimum consensus ratio to generate signal
            performance_file: Optional file to persist performance data
        """
        self.voting_mode = voting_mode
        self.min_confidence_threshold = min_confidence_threshold
        self.min_consensus_for_signal = min_consensus_for_signal
        self.performance_file = performance_file

        # Initialize all strategies
        self.strategies: Dict[str, Any] = {}
        self._init_strategies()

        # Performance tracking
        self.performance: Dict[str, StrategyPerformance] = {}
        self._init_performance()

        # Signal history for analysis
        self.signal_history: List[Dict] = []

        logger.info(f"StrategyEnsemble initialized with {len(self.strategies)} strategies")

    def _init_strategies(self):
        """Initialize all trading strategies"""
        self.strategies = {
            "SuperTrend": SuperTrendStrategy(
                atr_period=10,
                atr_multiplier=3.0,
                use_ema_filter=True
            ),
            "MACD_Triple": MACDTripleStrategy(
                macd_fast=3,
                macd_slow=10,
                macd_signal=16
            ),
            "Ichimoku": IchimokuStrategy(
                tenkan_period=9,
                kijun_period=26
            ),
            "ADX_Trend": ADXTrendStrategy(
                adx_period=14,
                adx_threshold=25
            ),
            "RSI_Bollinger": RSIBollingerStrategy(
                rsi_period=14,
                bb_period=20,
                bb_std=2.0
            ),
            "Linda_Raschke_MACD": LindaRaschkeMACDStrategy(
                macd_fast=3,
                macd_slow=10,
                macd_signal=16
            ),
            "Gap_Trading": GapTradingStrategy(
                min_gap_points=50,
                max_gap_points=200
            )
        }

    def _init_performance(self):
        """Initialize performance tracking for all strategies"""
        for name in self.strategies.keys():
            self.performance[name] = StrategyPerformance(strategy_name=name)

        # Load historical performance if available
        if self.performance_file and Path(self.performance_file).exists():
            self._load_performance()

    def get_all_signals(self, df: pd.DataFrame) -> List[StrategySignal]:
        """
        Get signals from all strategies.

        Args:
            df: DataFrame with OHLC data

        Returns:
            List of StrategySignal objects
        """
        signals = []

        for name, strategy in self.strategies.items():
            try:
                result = strategy.get_current_signal(df)

                signal = StrategySignal(
                    strategy_name=name,
                    signal=result.get("signal", 0),
                    confidence=result.get("confidence", 0.0),
                    reason=result.get("reason", ""),
                    raw_data=result
                )
                signals.append(signal)

            except Exception as e:
                logger.warning(f"Error getting signal from {name}: {e}")
                # Add neutral signal on error
                signals.append(StrategySignal(
                    strategy_name=name,
                    signal=0,
                    confidence=0.0,
                    reason=f"Error: {str(e)}"
                ))

        return signals

    def get_ensemble_signal(
        self,
        df: pd.DataFrame,
        include_details: bool = True
    ) -> EnsembleSignal:
        """
        Get aggregated ensemble signal from all strategies.

        Args:
            df: DataFrame with OHLC data
            include_details: Whether to include full strategy details

        Returns:
            EnsembleSignal with consensus direction and confidence
        """
        # Get all individual signals
        strategy_signals = self.get_all_signals(df)

        # Filter by minimum confidence
        valid_signals = [
            s for s in strategy_signals
            if s.confidence >= self.min_confidence_threshold
        ]

        # Count votes
        long_votes = sum(1 for s in valid_signals if s.signal == 1)
        short_votes = sum(1 for s in valid_signals if s.signal == -1)
        neutral_votes = len(strategy_signals) - long_votes - short_votes

        # Calculate weighted scores based on voting mode
        if self.voting_mode == "weighted":
            long_score = sum(s.confidence for s in valid_signals if s.signal == 1)
            short_score = sum(s.confidence for s in valid_signals if s.signal == -1)
        elif self.voting_mode == "adaptive":
            long_score = sum(
                s.confidence * self.performance[s.strategy_name].weight
                for s in valid_signals if s.signal == 1
            )
            short_score = sum(
                s.confidence * self.performance[s.strategy_name].weight
                for s in valid_signals if s.signal == -1
            )
        else:  # majority or unanimous
            long_score = float(long_votes)
            short_score = float(short_votes)

        # Determine direction
        total_active = long_votes + short_votes
        total_strategies = len(strategy_signals)

        if total_active == 0:
            direction = "NEUTRAL"
            final_signal = 0
            confidence = 0.0
            consensus_score = 0.0
        else:
            # Determine direction based on higher score
            if long_score > short_score:
                direction = "LONG"
                final_signal = 1
                agreeing = long_votes
                confidence = long_score / (long_score + short_score) if (long_score + short_score) > 0 else 0
            elif short_score > long_score:
                direction = "SHORT"
                final_signal = -1
                agreeing = short_votes
                confidence = short_score / (long_score + short_score) if (long_score + short_score) > 0 else 0
            else:
                direction = "NEUTRAL"
                final_signal = 0
                agreeing = 0
                confidence = 0.0

            consensus_score = agreeing / total_strategies

            # Check minimum consensus requirement
            if consensus_score < self.min_consensus_for_signal:
                direction = "NEUTRAL"
                final_signal = 0
                confidence = confidence * 0.5  # Reduce confidence

        # Handle unanimous voting mode
        if self.voting_mode == "unanimous":
            if long_votes != total_strategies and short_votes != total_strategies:
                direction = "NEUTRAL"
                final_signal = 0

        # Calculate average confidence of agreeing strategies
        if final_signal != 0:
            agreeing_strategies = [s for s in valid_signals if s.signal == final_signal]
            if agreeing_strategies:
                confidence = sum(s.confidence for s in agreeing_strategies) / len(agreeing_strategies)

        # Generate recommendation
        recommendation = self._generate_recommendation(
            direction, confidence, consensus_score,
            long_votes, short_votes, total_strategies
        )

        ensemble = EnsembleSignal(
            direction=direction,
            signal=final_signal,
            confidence=confidence,
            consensus_score=consensus_score,
            total_strategies=total_strategies,
            agreeing_strategies=long_votes if final_signal == 1 else (short_votes if final_signal == -1 else 0),
            strategy_signals=strategy_signals if include_details else [],
            recommendation=recommendation
        )

        # Store in history
        self._record_signal(ensemble)

        return ensemble

    def get_regime_adjusted_signal(
        self,
        df: pd.DataFrame,
        trend_regime: str = "sideways",
        include_details: bool = True
    ) -> Tuple[EnsembleSignal, Dict]:
        """
        Get ensemble signal with regime-based strategy filtering.

        This is the RECOMMENDED method for production trading as it:
        1. Disables trend strategies in downtrends (prevents major losses)
        2. Boosts appropriate strategies for current conditions
        3. Adjusts position sizing based on regime confidence

        Args:
            df: DataFrame with OHLC data
            trend_regime: Current market regime from RegimeDetector
                ("strong_bullish", "bullish", "sideways", "bearish", "strong_bearish")
            include_details: Whether to include full strategy details

        Returns:
            Tuple of (EnsembleSignal, regime_info dict with position_multiplier)
        """
        # Get regime weights (default to neutral if unknown)
        regime_key = trend_regime.lower().replace("_", "_")
        regime_weights = self.REGIME_STRATEGY_WEIGHTS.get(regime_key, {
            s: 1.0 for s in self.strategies.keys()
        })
        position_multiplier = self.REGIME_POSITION_MULTIPLIER.get(regime_key, 0.5)

        # Get all individual signals
        strategy_signals = self.get_all_signals(df)

        # Apply regime weights to filter/boost strategies
        valid_signals = []
        filtered_strategies = []
        for s in strategy_signals:
            weight = regime_weights.get(s.strategy_name, 1.0)
            if weight > 0 and s.confidence >= self.min_confidence_threshold:
                # Adjust confidence by regime weight
                adjusted_confidence = min(1.0, s.confidence * weight)
                valid_signals.append(StrategySignal(
                    strategy_name=s.strategy_name,
                    signal=s.signal,
                    confidence=adjusted_confidence,
                    reason=s.reason,
                    raw_data=s.raw_data,
                    timestamp=s.timestamp
                ))
            elif weight == 0:
                filtered_strategies.append(s.strategy_name)

        # Count votes from regime-filtered signals
        long_votes = sum(1 for s in valid_signals if s.signal == 1)
        short_votes = sum(1 for s in valid_signals if s.signal == -1)

        # Calculate weighted scores
        long_score = sum(s.confidence for s in valid_signals if s.signal == 1)
        short_score = sum(s.confidence for s in valid_signals if s.signal == -1)

        # Determine direction
        total_active = long_votes + short_votes
        total_strategies = len(valid_signals)

        if total_active == 0 or position_multiplier == 0:
            direction = "NEUTRAL"
            final_signal = 0
            confidence = 0.0
            consensus_score = 0.0
            if position_multiplier == 0:
                recommendation = f"REGIME BLOCK: {trend_regime} regime - NO LONGS allowed. Cash is king."
            else:
                recommendation = "No valid signals after regime filtering."
        else:
            if long_score > short_score:
                direction = "LONG"
                final_signal = 1
                agreeing = long_votes
                confidence = long_score / (long_score + short_score) if (long_score + short_score) > 0 else 0
            elif short_score > long_score:
                direction = "SHORT"
                final_signal = -1
                agreeing = short_votes
                confidence = short_score / (long_score + short_score) if (long_score + short_score) > 0 else 0
            else:
                direction = "NEUTRAL"
                final_signal = 0
                agreeing = 0
                confidence = 0.0

            consensus_score = agreeing / max(1, total_strategies)

            # Generate regime-aware recommendation
            if final_signal == 1 and trend_regime in ["bearish", "strong_bearish"]:
                direction = "NEUTRAL"
                final_signal = 0
                recommendation = f"BLOCKED: Long signal rejected in {trend_regime} regime. Preserve capital."
            elif consensus_score < self.min_consensus_for_signal:
                direction = "NEUTRAL"
                final_signal = 0
                confidence = confidence * 0.5
                recommendation = "Weak consensus - stay in cash."
            else:
                filtered_note = f" (filtered: {', '.join(filtered_strategies)})" if filtered_strategies else ""
                recommendation = f"REGIME-ADJUSTED: {direction} in {trend_regime} market{filtered_note}"

        # Build regime info
        regime_info = {
            "trend_regime": trend_regime,
            "position_multiplier": position_multiplier,
            "filtered_strategies": filtered_strategies,
            "active_strategies": [s.strategy_name for s in valid_signals if s.signal != 0],
            "regime_weights_applied": True
        }

        ensemble = EnsembleSignal(
            direction=direction,
            signal=final_signal,
            confidence=confidence * position_multiplier,  # Scale by regime
            consensus_score=consensus_score,
            total_strategies=total_strategies,
            agreeing_strategies=long_votes if final_signal == 1 else (short_votes if final_signal == -1 else 0),
            strategy_signals=valid_signals if include_details else [],
            recommendation=recommendation
        )

        self._record_signal(ensemble)

        return ensemble, regime_info

    def _generate_recommendation(
        self,
        direction: str,
        confidence: float,
        consensus: float,
        long_votes: int,
        short_votes: int,
        total: int
    ) -> str:
        """Generate human-readable recommendation"""
        if direction == "NEUTRAL":
            if long_votes > 0 and short_votes > 0:
                return f"HOLD: Mixed signals ({long_votes} long, {short_votes} short). Wait for clarity."
            else:
                return "WAIT: No actionable signals. Strategies neutral or below threshold."

        strength = "STRONG" if confidence >= 0.7 else ("MODERATE" if confidence >= 0.5 else "WEAK")
        consensus_desc = f"{long_votes if direction == 'LONG' else short_votes}/{total} strategies"

        if strength == "STRONG":
            return f"{strength} {direction}: High confidence ({confidence:.0%}), {consensus_desc} agree. Good entry."
        elif strength == "MODERATE":
            return f"{strength} {direction}: Moderate confidence ({confidence:.0%}), {consensus_desc} agree. Consider entry with caution."
        else:
            return f"{strength} {direction}: Low confidence ({confidence:.0%}), only {consensus_desc} agree. Wait for better setup."

    def _record_signal(self, signal: EnsembleSignal):
        """Record signal in history for analysis"""
        record = {
            "timestamp": signal.timestamp.isoformat(),
            "direction": signal.direction,
            "signal": signal.signal,
            "confidence": signal.confidence,
            "consensus": signal.consensus_score,
            "strategies": {
                s.strategy_name: s.signal
                for s in signal.strategy_signals
            }
        }
        self.signal_history.append(record)

        # Keep only last 1000 signals
        if len(self.signal_history) > 1000:
            self.signal_history = self.signal_history[-1000:]

    def update_strategy_performance(
        self,
        strategy_name: str,
        was_correct: bool,
        return_pct: float
    ):
        """
        Update performance stats for a strategy after trade outcome.

        Args:
            strategy_name: Name of the strategy
            was_correct: Whether the signal was correct
            return_pct: Actual return percentage
        """
        if strategy_name in self.performance:
            self.performance[strategy_name].update(was_correct, return_pct)

            # Persist if configured
            if self.performance_file:
                self._save_performance()

    def get_strategy_rankings(self) -> List[Dict]:
        """
        Get strategies ranked by performance.

        Returns:
            List of dicts with strategy name and performance metrics
        """
        rankings = []

        for name, perf in self.performance.items():
            if perf.total_signals >= 5:  # Minimum sample size
                rankings.append({
                    "strategy": name,
                    "win_rate": round(perf.win_rate * 100, 1),
                    "avg_return": round(perf.avg_return, 2),
                    "total_signals": perf.total_signals,
                    "weight": round(perf.weight, 2)
                })

        # Sort by win rate descending
        rankings.sort(key=lambda x: x["win_rate"], reverse=True)

        return rankings

    def get_category_analysis(self, df: pd.DataFrame) -> Dict:
        """
        Analyze signals by strategy category.

        This helps identify if trend-following, momentum, or
        mean-reversion strategies are currently favored.

        Returns:
            Dict with category-level signal analysis
        """
        signals = self.get_all_signals(df)
        signal_map = {s.strategy_name: s for s in signals}

        category_analysis = {}

        for category, strategy_names in self.STRATEGY_CATEGORIES.items():
            category_signals = [
                signal_map[name]
                for name in strategy_names
                if name in signal_map
            ]

            if not category_signals:
                continue

            long_count = sum(1 for s in category_signals if s.signal == 1)
            short_count = sum(1 for s in category_signals if s.signal == -1)
            avg_confidence = sum(s.confidence for s in category_signals) / len(category_signals)

            if long_count > short_count:
                direction = "LONG"
            elif short_count > long_count:
                direction = "SHORT"
            else:
                direction = "NEUTRAL"

            category_analysis[category] = {
                "direction": direction,
                "long_count": long_count,
                "short_count": short_count,
                "avg_confidence": round(avg_confidence, 2),
                "strategies": [s.strategy_name for s in category_signals]
            }

        return category_analysis

    def get_divergence_analysis(self, df: pd.DataFrame) -> Dict:
        """
        Analyze divergence between strategy categories.

        When trend-following and mean-reversion strategies disagree,
        it often indicates a potential reversal or consolidation.

        Returns:
            Dict with divergence analysis
        """
        category_analysis = self.get_category_analysis(df)

        trend_direction = category_analysis.get("trend_following", {}).get("direction", "NEUTRAL")
        reversion_direction = category_analysis.get("mean_reversion", {}).get("direction", "NEUTRAL")
        momentum_direction = category_analysis.get("momentum", {}).get("direction", "NEUTRAL")

        divergence = {
            "trend_vs_reversion": trend_direction != reversion_direction and
                                   trend_direction != "NEUTRAL" and
                                   reversion_direction != "NEUTRAL",
            "trend_vs_momentum": trend_direction != momentum_direction and
                                  trend_direction != "NEUTRAL" and
                                  momentum_direction != "NEUTRAL",
            "categories": category_analysis
        }

        if divergence["trend_vs_reversion"]:
            divergence["interpretation"] = (
                f"Divergence: Trend strategies favor {trend_direction} while "
                f"mean-reversion favors {reversion_direction}. "
                "Possible transition or choppy market."
            )
        elif divergence["trend_vs_momentum"]:
            divergence["interpretation"] = (
                f"Divergence: Trend strategies favor {trend_direction} while "
                f"momentum favors {momentum_direction}. "
                "Possible trend exhaustion."
            )
        else:
            divergence["interpretation"] = "No significant divergence. Strategies aligned."

        return divergence

    def _save_performance(self):
        """Save performance data to file"""
        if not self.performance_file:
            return

        data = {
            name: asdict(perf)
            for name, perf in self.performance.items()
        }

        with open(self.performance_file, 'w') as f:
            json.dump(data, f, indent=2)

    def _load_performance(self):
        """Load performance data from file"""
        if not self.performance_file or not Path(self.performance_file).exists():
            return

        try:
            with open(self.performance_file, 'r') as f:
                data = json.load(f)

            for name, perf_data in data.items():
                if name in self.performance:
                    self.performance[name] = StrategyPerformance(**perf_data)

            logger.info(f"Loaded performance data from {self.performance_file}")
        except Exception as e:
            logger.warning(f"Could not load performance file: {e}")

    def get_ensemble_summary(self, df: pd.DataFrame) -> Dict:
        """
        Get comprehensive ensemble summary for display.

        Returns:
            Dict with complete ensemble analysis
        """
        ensemble_signal = self.get_ensemble_signal(df, include_details=True)
        divergence = self.get_divergence_analysis(df)
        rankings = self.get_strategy_rankings()

        summary = {
            "signal": ensemble_signal.to_compact_dict(),
            "divergence": divergence,
            "top_strategies": rankings[:3] if rankings else [],
            "signal_history_count": len(self.signal_history),
            "voting_mode": self.voting_mode
        }

        return summary

    def __repr__(self):
        strategy_names = ", ".join(self.strategies.keys())
        return f"StrategyEnsemble(strategies=[{strategy_names}], mode={self.voting_mode})"


# ==============================================================================
# MCP Tool Interface
# ==============================================================================

def create_ensemble_mcp_tools(ensemble: StrategyEnsemble) -> List[Dict]:
    """
    Create MCP tool definitions for the ensemble system.

    Args:
        ensemble: StrategyEnsemble instance

    Returns:
        List of MCP tool definitions
    """
    return [
        {
            "name": "get_ensemble_signal",
            "description": "Get aggregated trading signal from all 7 strategies with consensus analysis.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "include_details": {
                        "type": "boolean",
                        "description": "Include individual strategy signals (default: false for token efficiency)",
                        "default": False
                    }
                },
                "required": []
            }
        },
        {
            "name": "get_strategy_rankings",
            "description": "Get strategies ranked by historical performance (win rate, returns).",
            "input_schema": {
                "type": "object",
                "properties": {},
                "required": []
            }
        },
        {
            "name": "get_divergence_analysis",
            "description": "Analyze divergence between trend-following and mean-reversion strategies.",
            "input_schema": {
                "type": "object",
                "properties": {},
                "required": []
            }
        },
        {
            "name": "update_strategy_performance",
            "description": "Update strategy performance after trade outcome for adaptive weighting.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "strategy_name": {
                        "type": "string",
                        "description": "Name of the strategy"
                    },
                    "was_correct": {
                        "type": "boolean",
                        "description": "Whether the signal was correct"
                    },
                    "return_pct": {
                        "type": "number",
                        "description": "Actual return percentage"
                    }
                },
                "required": ["strategy_name", "was_correct", "return_pct"]
            }
        }
    ]


# ==============================================================================
# Test/Demo
# ==============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("STRATEGY ENSEMBLE SYSTEM - Test")
    print("=" * 70)

    # Generate test data
    np.random.seed(42)
    n = 500

    # Create trending data
    trend = np.linspace(18000, 18300, n)
    noise = np.random.normal(0, 30, n)
    prices = trend + noise

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='5min'),
        'open': prices,
        'high': prices + np.abs(np.random.normal(0, 15, n)),
        'low': prices - np.abs(np.random.normal(0, 15, n)),
        'close': prices + np.random.normal(0, 10, n),
        'volume': np.random.randint(100, 1000, n)
    })

    # Create ensemble
    ensemble = StrategyEnsemble(voting_mode="weighted")

    print(f"\n{ensemble}")

    # Get individual signals
    print("\n" + "-" * 50)
    print("Individual Strategy Signals:")
    print("-" * 50)

    signals = ensemble.get_all_signals(df)
    for s in signals:
        signal_str = "LONG" if s.signal == 1 else ("SHORT" if s.signal == -1 else "NEUTRAL")
        print(f"  {s.strategy_name:20} | {signal_str:8} | Confidence: {s.confidence:.0%}")

    # Get ensemble signal
    print("\n" + "-" * 50)
    print("Ensemble Signal:")
    print("-" * 50)

    ensemble_signal = ensemble.get_ensemble_signal(df)
    print(f"  Direction: {ensemble_signal.direction}")
    print(f"  Signal: {ensemble_signal.signal}")
    print(f"  Confidence: {ensemble_signal.confidence:.0%}")
    print(f"  Consensus: {ensemble_signal.agreeing_strategies}/{ensemble_signal.total_strategies}")
    print(f"  Recommendation: {ensemble_signal.recommendation}")

    # Get compact format for MCP
    print("\n" + "-" * 50)
    print("Compact Format (for MCP):")
    print("-" * 50)
    compact = ensemble_signal.to_compact_dict()
    print(f"  {json.dumps(compact, indent=2)}")

    # Category analysis
    print("\n" + "-" * 50)
    print("Category Analysis:")
    print("-" * 50)
    categories = ensemble.get_category_analysis(df)
    for cat, data in categories.items():
        print(f"  {cat:18} | {data['direction']:8} | Confidence: {data['avg_confidence']:.0%}")

    # Divergence analysis
    print("\n" + "-" * 50)
    print("Divergence Analysis:")
    print("-" * 50)
    divergence = ensemble.get_divergence_analysis(df)
    print(f"  {divergence['interpretation']}")

    print("\n" + "=" * 70)
    print("Test completed successfully!")
    print("=" * 70)
