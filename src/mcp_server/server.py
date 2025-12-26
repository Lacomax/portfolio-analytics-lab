#!/usr/bin/env python3
"""
Trading MCP Server
==================
Model Context Protocol server with 36 efficient trading tools.

Inspired by Claude_Prophet's architecture for autonomous trading.

Tools:
1. wait_and_check_time(seconds) - Token efficiency
2. get_market_snapshot(symbols) - Compact market data
3. find_similar_historical_setups(conditions, reasoning) - Memory queries
4. execute_trade(symbol, action, quantity, reasoning) - Trading with risk checks
5. get_portfolio_status() - Portfolio summary
6. save_decision_to_memory(trade_data) - Decision logging

Reference: https://github.com/JakeNesler/Claude_Prophet
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, asdict
import numpy as np
import pandas as pd

# Import our memory system
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.memory import (
    TradeMemoryManager,
    MarketConditions,
    TradeDecision,
    TradeOutcome
)

from src.ensemble import (
    StrategyEnsemble,
    EnsembleSignal,
    create_ensemble_mcp_tools,
    SignalScanner
)

from src.risk import RiskMonitor, Position as RiskPosition, RiskConfig
from src.regime.detector import RegimeDetector, TrendRegime, VolatilityRegime, MarketPhase
from src.sizing.sizer import PositionSizer, SizingMethod
from src.timeframe import MultiTimeframeAnalyzer, resample_to_timeframe
from src.levels import LevelDetector, get_level_summary
from src.stops import TrailingStopManager, StopMethod, calculate_optimal_initial_stop
from src.correlation.analyzer import CorrelationAnalyzer
from src.volatility import VolatilityEstimator, VolatilityType
from src.patterns import PatternDetector, PatternScanner, PatternType, PatternDirection
from src.breadth import MarketBreadthAnalyzer, MarketBreadthSignal, BreadthIndicatorType
from src.seasonality import SeasonalityAnalyzer, SeasonalityReport
from src.sector_rotation import SectorRotationAnalyzer, Sector
from src.momentum import MomentumAnalyzer, MomentumSignal, MomentumStrength
from src.order_flow import OrderFlowAnalyzer, FlowDirection, VolumeBar
from src.sentiment import SentimentAnalyzer, SentimentLevel
from src.liquidity import LiquidityAnalyzer, LiquidityLevel
from src.options import OptionsAnalyzer, OptionType, BlackScholes
from src.calendar import EventCalendar, EventType, EventImpact, CalendarConfig
from src.stress import StressTester, StressTestConfig, HistoricalScenario, HypotheticalScenario
from src.pairs import PairTrader, PairConfig, SignalType
from src.news import NewsAnalyzer, MarketIntelligence
from src.signals import UnifiedSignalScorer, TradingSignal
from src.market_data import LiveMarketFetcher

logger = logging.getLogger(__name__)


@dataclass
class PortfolioPosition:
    """A position in the portfolio"""
    symbol: str
    side: str  # LONG or SHORT
    quantity: int
    avg_cost: float
    current_price: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    trade_id: Optional[int] = None


@dataclass
class RiskLimits:
    """Risk management limits"""
    max_position_pct: float = 0.20  # 20% max per position
    max_positions: int = 3
    max_daily_loss_pct: float = 0.05  # 5% daily loss limit
    stop_loss_pct: float = 0.08  # 8% stop loss
    target_gain_pct: float = 0.12  # 12% target


class TradingMCPServer:
    """
    MCP Server with 6 trading tools for autonomous operation.

    Designed for token efficiency - all responses are compact JSON.
    """

    def __init__(
        self,
        broker_client: Any = None,
        memory_db_path: str = "data/trade_memory.db",
        risk_limits: Optional[RiskLimits] = None,
        paper_trading: bool = True
    ):
        """
        Initialize the trading MCP server.

        Args:
            broker_client: Broker client for order execution (None for simulation)
            memory_db_path: Path to trade memory database
            risk_limits: Risk management limits
            paper_trading: Whether in paper trading mode
        """
        self.broker_client = broker_client
        self.memory_manager = TradeMemoryManager(memory_db_path)
        self.risk_limits = risk_limits or RiskLimits()
        self.paper_trading = paper_trading

        # Trading state
        self.session_id: Optional[str] = None
        self.portfolio_value: float = 100000.0  # Default starting value
        self.cash: float = 100000.0
        self.positions: Dict[str, PortfolioPosition] = {}
        self.daily_pnl: float = 0.0
        self.trade_count: int = 0
        self.consecutive_losses: int = 0

        # Market data cache
        self._market_data_cache: Dict[str, Dict] = {}
        self._cache_timestamp: Optional[datetime] = None

        # Market hours (US Eastern)
        self.market_open = datetime.now().replace(hour=9, minute=30, second=0)
        self.market_close = datetime.now().replace(hour=16, minute=0, second=0)

        # Strategy Ensemble System - aggregates all 7 strategies
        self.ensemble = StrategyEnsemble(
            voting_mode="adaptive",
            min_confidence_threshold=0.4,
            min_consensus_for_signal=0.4,
            performance_file=str(Path(memory_db_path).parent / "ensemble_performance.json")
        )

        # Cache for market data used by ensemble
        self._ensemble_data_cache: Dict[str, pd.DataFrame] = {}

        # Signal Scanner for multi-symbol opportunity detection
        self.scanner = SignalScanner(
            min_confidence=0.3,
            min_consensus=0.2
        )

        # Market Regime Detector for trend/volatility/phase analysis
        self.regime_detector = RegimeDetector(
            fast_ma_period=20,
            slow_ma_period=50,
            trend_ma_period=200,
            adx_period=14,
            atr_period=14,
            volatility_lookback=100
        )

        # Position Sizer for optimal position sizing
        self.position_sizer = PositionSizer(
            portfolio_value=self.portfolio_value
        )

        # Multi-Timeframe Analyzer for trend confirmation
        self.mtf_analyzer = MultiTimeframeAnalyzer(
            fast_ma_period=20,
            slow_ma_period=50,
            min_alignment_score=0.6
        )

        # Level Detector for support/resistance analysis
        self.level_detector = LevelDetector(
            swing_lookback=5,
            level_tolerance_pct=0.5,
            min_touches=2,
            lookback_periods=100
        )

        # Trailing Stop Manager for dynamic stop management
        # VALIDATED SETTINGS: 0.05% activation, 50% lock-in beats buy-and-hold
        self.trailing_stop_manager = TrailingStopManager(
            default_method=StopMethod.ATR_BASED,
            breakeven_threshold_pct=0.05,  # Activate at 0.05% profit (validated)
            profit_lock_threshold_pct=0.05,  # Start locking at 0.05% (validated)
            profit_lock_amount_pct=50.0,  # Lock 50% of gains (validated)
            atr_multiplier=2.0
        )

        # Correlation Analyzer for portfolio diversification
        self.correlation_analyzer = CorrelationAnalyzer(default_period=60)

        # Volatility Estimator for volatility analysis and forecasting
        self.volatility_estimator = VolatilityEstimator(
            annualization_factor=252.0,
            ewma_lambda=0.94
        )

        # Pattern Detector for chart pattern recognition
        self.pattern_detector = PatternDetector(
            pivot_lookback=5,
            price_tolerance=0.02,
            min_pattern_bars=10
        )

        # Market Breadth Analyzer for market internals
        self.breadth_analyzer = MarketBreadthAnalyzer(
            mcclellan_fast=19,
            mcclellan_slow=39
        )

        # Seasonality Analyzer for calendar patterns
        self.seasonality_analyzer = SeasonalityAnalyzer(
            significance_level=0.05
        )

        # Sector Rotation Analyzer for sector performance
        self.sector_analyzer = SectorRotationAnalyzer(
            lookback_periods=[5, 20, 60]
        )

        # Momentum Analyzer for technical momentum
        self.momentum_analyzer = MomentumAnalyzer(
            rsi_period=14,
            macd_fast=12,
            macd_slow=26,
            macd_signal=9,
            stoch_k=14,
            stoch_d=3
        )

        # Order Flow Analyzer for volume and order flow analysis
        self.order_flow_analyzer = OrderFlowAnalyzer(
            obv_lookback=20,
            mfi_period=14,
            imbalance_lookback=20,
            volume_lookback=20
        )

        # Sentiment Analyzer for market sentiment analysis
        self.sentiment_analyzer = SentimentAnalyzer(
            put_call_fear=1.2,
            put_call_greed=0.7,
            vix_fear=25.0,
            vix_panic=35.0,
            vix_complacency=12.0
        )

        # Liquidity Analyzer for execution quality
        self.liquidity_analyzer = LiquidityAnalyzer(
            volatility=0.02,
            spread_window=100,
            adv_period=20
        )

        # Options Analyzer for options pricing and Greeks
        self.options_analyzer = OptionsAnalyzer(
            risk_free_rate=0.05
        )

        # Risk Dashboard config
        self.risk_config = RiskConfig(
            stop_warning_pct=2.0,
            stop_critical_pct=1.0,
            max_position_pct=20.0,
            max_positions=3,
            max_daily_loss_pct=5.0,
            daily_loss_warning_pct=3.0
        )

        # Event Calendar for economic events and blackout periods
        self.event_calendar = EventCalendar(
            config=CalendarConfig(
                blackout_hours_before_high_impact=0.5,
                blackout_hours_after_high_impact=0.25,
                alert_hours_before=1.0
            )
        )

        # Stress Tester for portfolio stress testing
        self.stress_tester = StressTester(
            config=StressTestConfig(
                confidence_level=0.99,
                var_horizon_days=10,
                include_historical=True,
                include_hypothetical=True
            )
        )

        # Pair Trader for statistical arbitrage
        self.pair_trader = PairTrader(
            config=PairConfig(
                entry_z_score=2.0,
                exit_z_score=0.5,
                stop_loss_z_score=4.0,
                cointegration_threshold=0.05,
                min_correlation=0.5,
                max_half_life=30.0
            )
        )

        # News Analyzer for market intelligence
        self.news_analyzer = NewsAnalyzer()

        logger.info(f"TradingMCPServer initialized with 34 tools (paper={paper_trading})")

    def get_tools(self) -> List[Dict]:
        """
        Get tool definitions in Anthropic format.

        Returns:
            List of tool definitions for Claude API
        """
        return [
            {
                "name": "wait_and_check_time",
                "description": "Pause execution for specified seconds and return current time/market status. Use this to conserve tokens between market checks.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "seconds": {
                            "type": "integer",
                            "description": "Seconds to wait (recommended: 300 for 5 min checks)",
                            "minimum": 1,
                            "maximum": 3600
                        }
                    },
                    "required": ["seconds"]
                }
            },
            {
                "name": "get_market_snapshot",
                "description": "Get compact market data for symbols including price, RSI, VWAP, volume, and trading signal.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of symbols to get data for (e.g., ['SPY', 'QQQ'])"
                        }
                    },
                    "required": ["symbols"]
                }
            },
            {
                "name": "find_similar_historical_setups",
                "description": "Query trade memory for similar historical setups. Returns success rate and recommendation.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "conditions": {
                            "type": "object",
                            "description": "Current market conditions",
                            "properties": {
                                "symbol": {"type": "string"},
                                "price": {"type": "number"},
                                "rsi": {"type": "number"},
                                "volume_ratio": {"type": "number"},
                                "price_vs_vwap": {"type": "number"},
                                "macd": {"type": "number"},
                                "bollinger_position": {"type": "number"},
                                "market_sentiment": {"type": "string"}
                            },
                            "required": ["symbol", "price", "rsi"]
                        },
                        "reasoning": {
                            "type": "string",
                            "description": "Your reasoning for the potential trade"
                        }
                    },
                    "required": ["conditions", "reasoning"]
                }
            },
            {
                "name": "execute_trade",
                "description": "Execute a trade with pre-flight risk checks. Automatically saves to memory.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to trade"
                        },
                        "action": {
                            "type": "string",
                            "enum": ["BUY", "SELL", "SHORT", "COVER"],
                            "description": "Trade action"
                        },
                        "quantity": {
                            "type": "integer",
                            "description": "Number of shares/contracts",
                            "minimum": 1
                        },
                        "reasoning": {
                            "type": "string",
                            "description": "Your reasoning for this trade (stored in memory)"
                        },
                        "stop_loss_pct": {
                            "type": "number",
                            "description": "Stop loss percentage (optional, default 8%)"
                        },
                        "target_pct": {
                            "type": "number",
                            "description": "Target gain percentage (optional, default 12%)"
                        }
                    },
                    "required": ["symbol", "action", "quantity", "reasoning"]
                }
            },
            {
                "name": "get_portfolio_status",
                "description": "Get compact portfolio summary including positions, P&L, and available cash.",
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            },
            {
                "name": "save_decision_to_memory",
                "description": "Save a trading decision to memory (including SKIPPED trades). Important for learning.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol analyzed"
                        },
                        "action": {
                            "type": "string",
                            "enum": ["BUY", "SELL", "SHORT", "COVER", "SKIP"],
                            "description": "Decision (SKIP if not taking the trade)"
                        },
                        "reasoning": {
                            "type": "string",
                            "description": "Full reasoning for the decision"
                        },
                        "conditions": {
                            "type": "object",
                            "description": "Market conditions at time of decision"
                        },
                        "confidence": {
                            "type": "number",
                            "description": "Confidence score 0-1"
                        }
                    },
                    "required": ["symbol", "action", "reasoning"]
                }
            },
            # =====================================================================
            # ENSEMBLE TOOLS (7 Strategies aggregated)
            # =====================================================================
            {
                "name": "get_ensemble_signal",
                "description": "Get aggregated signal from all 7 strategies (SuperTrend, MACD Triple, Ichimoku, ADX, RSI Bollinger, Linda Raschke MACD, Gap Trading). Returns consensus direction, confidence, and per-strategy breakdown.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze"
                        },
                        "include_details": {
                            "type": "boolean",
                            "description": "Include individual strategy signals (default: false for token efficiency)",
                            "default": False
                        }
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "get_strategy_rankings",
                "description": "Get strategies ranked by historical performance (win rate, average return). Use to understand which strategies are performing best.",
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            },
            {
                "name": "get_divergence_analysis",
                "description": "Analyze divergence between trend-following vs mean-reversion strategies. Divergence often signals potential reversals.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "update_strategy_outcome",
                "description": "Update strategy performance after trade outcome. Improves adaptive weighting over time.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "strategy_name": {
                            "type": "string",
                            "description": "Name of the strategy",
                            "enum": ["SuperTrend", "MACD_Triple", "Ichimoku", "ADX_Trend", "RSI_Bollinger", "Linda_Raschke_MACD", "Gap_Trading"]
                        },
                        "was_correct": {
                            "type": "boolean",
                            "description": "Whether the signal was correct (trade was profitable)"
                        },
                        "return_pct": {
                            "type": "number",
                            "description": "Actual return percentage of the trade"
                        }
                    },
                    "required": ["strategy_name", "was_correct", "return_pct"]
                }
            },
            {
                "name": "scan_for_opportunities",
                "description": "Scan multiple symbols for ensemble trading opportunities. Returns top signals ranked by strength.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of symbols to scan. Defaults to major ETFs and stocks if not provided."
                        },
                        "top_n": {
                            "type": "integer",
                            "description": "Number of top opportunities to return (default: 5)",
                            "default": 5
                        }
                    },
                    "required": []
                }
            },
            # =====================================================================
            # RISK MONITORING TOOL
            # =====================================================================
            {
                "name": "get_risk_status",
                "description": "Get risk status for all open positions. Alerts when approaching stops, targets, or limits.",
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            },
            # Market Regime Detection
            {
                "name": "get_market_regime",
                "description": "Detect current market regime: trend (bullish/bearish/sideways), volatility (low/normal/high/extreme), and Wyckoff phase (accumulation/markup/distribution/markdown). Use before trading to choose appropriate strategies.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze (e.g., 'SPY')"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Position Sizing
            {
                "name": "calculate_position_size",
                "description": "Calculate optimal position size using Kelly Criterion, fixed fractional, volatility targeting, or ATR-based methods. Returns shares to buy and rationale.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to size position for"
                        },
                        "price": {
                            "type": "number",
                            "description": "Entry price"
                        },
                        "stop_loss": {
                            "type": "number",
                            "description": "Stop loss price (optional, used for fixed fractional)"
                        },
                        "method": {
                            "type": "string",
                            "enum": ["kelly", "half_kelly", "fixed_fractional", "atr_based", "volatility_target"],
                            "description": "Sizing method (default: half_kelly)"
                        },
                        "win_rate": {
                            "type": "number",
                            "description": "Historical win rate 0-1 (for Kelly, default: 0.50)"
                        },
                        "avg_win_pct": {
                            "type": "number",
                            "description": "Average win % (for Kelly, default: 0.10)"
                        },
                        "avg_loss_pct": {
                            "type": "number",
                            "description": "Average loss % (for Kelly, default: 0.08)"
                        }
                    },
                    "required": ["symbol", "price"]
                }
            },
            # Multi-Timeframe Analysis
            {
                "name": "get_timeframe_alignment",
                "description": "Analyze trend alignment across multiple timeframes (5m, 15m, 1h, daily). Higher timeframes set the trend, lower timeframes provide entries. Returns alignment score and trade filter recommendation.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze"
                        },
                        "intended_direction": {
                            "type": "string",
                            "enum": ["LONG", "SHORT"],
                            "description": "Intended trade direction to check alignment for (optional)"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Support/Resistance Level Detection
            {
                "name": "get_key_levels",
                "description": "Identify support and resistance levels for a symbol. Returns nearest S/R levels, distance to each, position in trading range, and entry quality assessment. Use this to find optimal entry/exit prices and place stops/targets at key levels.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Stock symbol (e.g., 'SPY', 'AAPL')"
                        },
                        "intended_direction": {
                            "type": "string",
                            "enum": ["LONG", "SHORT"],
                            "description": "Intended trade direction for entry quality assessment (optional)"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Trailing Stop Management
            {
                "name": "manage_trailing_stop",
                "description": "Manage trailing stops for positions. Actions: 'register' (new position), 'update' (check/trail stop), 'query' (get current stop), 'remove' (position closed). Automatically moves to breakeven at 3% gain and locks 50% of profits at 5% gain.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["register", "update", "query", "remove", "summary"],
                            "description": "Action to perform"
                        },
                        "symbol": {
                            "type": "string",
                            "description": "Stock symbol"
                        },
                        "entry_price": {
                            "type": "number",
                            "description": "Entry price (for register)"
                        },
                        "initial_stop": {
                            "type": "number",
                            "description": "Initial stop loss (for register)"
                        },
                        "direction": {
                            "type": "string",
                            "enum": ["LONG", "SHORT"],
                            "description": "Trade direction (for register)"
                        },
                        "current_price": {
                            "type": "number",
                            "description": "Current price (for update)"
                        }
                    },
                    "required": ["action"]
                }
            },
            # Correlation Check
            {
                "name": "check_correlation",
                "description": "Check if a new position would be too correlated with existing positions. Returns correlation with each current position and diversification impact. AVOID adding positions that are >0.7 correlated with existing holdings.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to check correlation for"
                        },
                        "existing_symbols": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of symbols currently in portfolio"
                        }
                    },
                    "required": ["symbol", "existing_symbols"]
                }
            },
            # Volatility Forecast
            {
                "name": "get_volatility_forecast",
                "description": "Get comprehensive volatility analysis and forecast for a symbol. Returns current volatility from 7 estimators (Close-to-Close, Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang, EWMA, GARCH), volatility percentile rank, forecast with confidence intervals, and trading recommendations based on volatility regime.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze volatility for"
                        },
                        "horizon": {
                            "type": "integer",
                            "description": "Forecast horizon in days (default: 5)",
                            "minimum": 1,
                            "maximum": 30,
                            "default": 5
                        },
                        "include_cone": {
                            "type": "boolean",
                            "description": "Include volatility cone analysis (default: false for token efficiency)",
                            "default": False
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Chart Pattern Detection
            {
                "name": "detect_chart_patterns",
                "description": "Detect classic chart patterns in price data. Identifies reversal patterns (double top/bottom, head & shoulders, triple top/bottom) and continuation patterns (triangles, wedges, flags, channels). Returns pattern type, direction (bullish/bearish), confidence score, target price, and stop price. Use for timing entries and setting targets.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to scan for patterns"
                        },
                        "lookback_bars": {
                            "type": "integer",
                            "description": "Number of bars to analyze (default: 100)",
                            "minimum": 50,
                            "maximum": 500,
                            "default": 100
                        },
                        "pattern_types": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Specific patterns to look for (optional, default: all). Options: double_top, double_bottom, head_and_shoulders, inverse_head_and_shoulders, ascending_triangle, descending_triangle, symmetrical_triangle, rising_wedge, falling_wedge, bull_flag, bear_flag, channel_up, channel_down"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Trade Quality Score - Composite analysis
            {
                "name": "get_trade_quality_score",
                "description": "Get a comprehensive trade quality score (0-100) combining ALL analysis: ensemble signal, regime fit, volatility, timeframe alignment, support/resistance positioning, and chart patterns. Returns a single actionable score with recommendation (TRADE/REDUCE/SKIP), suggested entry/stop/target, and optimal position size. Use this ONE tool instead of calling 6+ individual tools for each trade decision.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze"
                        },
                        "direction": {
                            "type": "string",
                            "enum": ["LONG", "SHORT"],
                            "description": "Intended trade direction"
                        },
                        "existing_positions": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Symbols already in portfolio (for correlation check)",
                            "default": []
                        }
                    },
                    "required": ["symbol", "direction"]
                }
            },
            # Market Breadth Analysis
            {
                "name": "get_market_breadth",
                "description": "Analyze market breadth indicators for overall market health assessment. Returns McClellan Oscillator, Advance/Decline metrics, percentage of stocks above moving averages, and composite signal. Use to confirm market direction before individual trades and detect divergences that precede reversals.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of symbols to analyze for market breadth (default: uses session symbols)"
                        },
                        "lookback_days": {
                            "type": "integer",
                            "description": "Number of days to analyze (default: 20)",
                            "default": 20
                        }
                    },
                    "required": []
                }
            },
            # Seasonality Analysis
            {
                "name": "get_seasonality_analysis",
                "description": "Analyze seasonal calendar patterns for trading edges. Returns day-of-week effects (Monday effect), month-of-year effects (January effect, Sell in May), turn-of-month effects, holiday effects, and statistical significance. Use to time entries based on historically favorable patterns.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze for seasonality patterns"
                        },
                        "lookback_years": {
                            "type": "integer",
                            "description": "Number of years of history to analyze (default: 5)",
                            "default": 5
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Sector Rotation Analysis
            {
                "name": "get_sector_rotation",
                "description": "Analyze sector performance and rotation patterns for tactical allocation. Returns sector rankings, relative strength, rotation momentum, business cycle phase, and trade recommendations. Use to identify which sectors are leading/lagging and for sector-based trading.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "benchmark": {
                            "type": "string",
                            "description": "Benchmark symbol for relative strength (default: SPY)",
                            "default": "SPY"
                        },
                        "top_n": {
                            "type": "integer",
                            "description": "Number of top/bottom sectors to highlight (default: 3)",
                            "default": 3
                        }
                    },
                    "required": []
                }
            },
            # Momentum Dashboard
            {
                "name": "get_momentum_dashboard",
                "description": "Get comprehensive momentum analysis with RSI, MACD, and Stochastic indicators. Returns composite signal, momentum strength, divergences, and crossovers. Use to confirm trend strength and identify overbought/oversold conditions before entries.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze"
                        },
                        "benchmark": {
                            "type": "string",
                            "description": "Benchmark for relative strength (default: SPY)",
                            "default": "SPY"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Order Flow Analysis
            {
                "name": "get_order_flow_analysis",
                "description": "Get comprehensive order flow analysis with OBV, VWAP, MFI, A/D, and volume profile. Returns flow direction, institutional activity signals, and volume breakouts. Use to detect accumulation/distribution and smart money activity.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze"
                        },
                        "lookback_days": {
                            "type": "integer",
                            "description": "Number of days to analyze (default: 30)",
                            "default": 30
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Sentiment Analysis
            {
                "name": "get_sentiment_analysis",
                "description": "Get market sentiment analysis with VIX, put/call ratio, Fear & Greed index. Returns sentiment level (extreme_fear to extreme_greed) and contrarian/trend signals. Use for timing entries at sentiment extremes.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "vix_level": {
                            "type": "number",
                            "description": "Current VIX level (optional, simulated if not provided)"
                        },
                        "put_call_ratio": {
                            "type": "number",
                            "description": "Current put/call ratio (optional, simulated if not provided)"
                        },
                        "market_momentum": {
                            "type": "number",
                            "description": "Market momentum score 0-100 (optional)"
                        },
                        "breadth_score": {
                            "type": "number",
                            "description": "Market breadth score 0-100 (optional)"
                        }
                    },
                    "required": []
                }
            },
            # Liquidity Analysis
            {
                "name": "get_liquidity_analysis",
                "description": "Get liquidity analysis with spread, depth, ADV, and market impact estimates. Returns liquidity score, execution recommendations, and risk alerts. Use before large orders to optimize execution.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze"
                        },
                        "order_size": {
                            "type": "integer",
                            "description": "Order size for impact estimation (optional)",
                            "default": 1000
                        },
                        "urgency": {
                            "type": "string",
                            "description": "Order urgency: low, normal, high",
                            "default": "normal"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            # Options Analytics
            {
                "name": "get_options_analytics",
                "description": "Get options pricing and Greeks using Black-Scholes. Calculate theoretical prices, delta, gamma, theta, vega for calls/puts. Use for options trading decisions and hedging.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "underlying_price": {
                            "type": "number",
                            "description": "Current underlying asset price"
                        },
                        "strike": {
                            "type": "number",
                            "description": "Option strike price"
                        },
                        "days_to_expiry": {
                            "type": "integer",
                            "description": "Days until expiration"
                        },
                        "option_type": {
                            "type": "string",
                            "description": "Option type: call or put",
                            "default": "call"
                        },
                        "volatility": {
                            "type": "number",
                            "description": "Annual volatility (0.20 = 20%)",
                            "default": 0.25
                        }
                    },
                    "required": ["underlying_price", "strike", "days_to_expiry"]
                }
            },
            # Risk Dashboard
            {
                "name": "get_risk_dashboard",
                "description": "Get comprehensive portfolio risk dashboard. Shows position risks, circuit breaker status, exposure levels, drawdown, and risk alerts. Critical for capital preservation.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "portfolio_value": {
                            "type": "number",
                            "description": "Current portfolio value",
                            "default": 100000
                        },
                        "daily_pnl": {
                            "type": "number",
                            "description": "Realized P&L today",
                            "default": 0
                        }
                    },
                    "required": []
                }
            },
            # Event Calendar
            {
                "name": "get_event_calendar",
                "description": "Check upcoming economic events, earnings, FOMC meetings. Identifies blackout periods before high-impact events when trading should be avoided. Critical for avoiding volatility traps.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to check events for (optional - checks market-wide if not specified)"
                        },
                        "hours_ahead": {
                            "type": "number",
                            "description": "Hours to look ahead for events",
                            "default": 24
                        },
                        "include_low_impact": {
                            "type": "boolean",
                            "description": "Include low impact events",
                            "default": False
                        }
                    },
                    "required": []
                }
            },
            # Stress Testing
            {
                "name": "run_stress_test",
                "description": "Run portfolio stress test against historical (2008, COVID, dotcom) and hypothetical (rate shock, vol spike) scenarios. Essential for understanding tail risk and worst-case losses.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "portfolio": {
                            "type": "object",
                            "description": "Portfolio weights as {symbol: weight}, e.g. {'SPY': 0.6, 'QQQ': 0.4}"
                        },
                        "portfolio_value": {
                            "type": "number",
                            "description": "Total portfolio value",
                            "default": 100000
                        },
                        "scenarios": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Specific scenarios to run (default: all). Options: '2008_financial_crisis', 'covid_crash_2020', 'dotcom_crash', 'black_monday_1987', 'rate_shock_300bp', 'volatility_spike', 'tech_sector_crash', 'stagflation'"
                        }
                    },
                    "required": ["portfolio"]
                }
            },
            # Pair Trading Analysis
            {
                "name": "get_pair_analysis",
                "description": "Analyze a pair of assets for statistical arbitrage. Tests cointegration, calculates hedge ratio, z-score, and generates mean-reversion signals. Essential for market-neutral strategies.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol1": {
                            "type": "string",
                            "description": "First symbol (e.g., 'AAPL')"
                        },
                        "symbol2": {
                            "type": "string",
                            "description": "Second symbol (e.g., 'MSFT')"
                        },
                        "prices1": {
                            "type": "array",
                            "items": {"type": "number"},
                            "description": "Price history for symbol1 (at least 60 points)"
                        },
                        "prices2": {
                            "type": "array",
                            "items": {"type": "number"},
                            "description": "Price history for symbol2 (at least 60 points)"
                        }
                    },
                    "required": ["symbol1", "symbol2", "prices1", "prices2"]
                }
            },
            # News Intelligence
            {
                "name": "get_news_intelligence",
                "description": "Get AI-powered market intelligence from news analysis. Returns overall sentiment, sector breakdown, trading catalysts, themes, and actionable symbols. Use for understanding market mood before trading.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Specific symbols to analyze (optional - defaults to market-wide)"
                        }
                    },
                    "required": []
                }
            },
            # =====================================================================
            # TOOL 35: get_live_signal - Real-time unified signal from live data
            # =====================================================================
            {
                "name": "get_live_signal",
                "description": "Get real-time trading signal using live market data from Yahoo Finance. Returns a unified score (-100 to +100) combining trend, momentum, volatility, volume, and mean-reversion analysis. Includes entry, stop-loss, and target prices with risk/reward ratio. More reliable than the ensemble system.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Symbol to analyze (e.g., 'SPY', 'AAPL')"
                        },
                        "interval": {
                            "type": "string",
                            "enum": ["5m", "15m", "1h", "1d"],
                            "description": "Bar interval for analysis (default: 5m)",
                            "default": "5m"
                        }
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "scan_live_market",
                "description": "Scan multiple symbols for trading opportunities using real-time data. Returns ranked list of signals sorted by absolute score. Use this to find the best current opportunities.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Symbols to scan (default: SPY, QQQ, AAPL, MSFT, NVDA, TSLA, AMD, META)"
                        },
                        "min_score": {
                            "type": "number",
                            "description": "Minimum absolute score to include (default: 15)",
                            "default": 15
                        }
                    },
                    "required": []
                }
            }
        ]

    # =========================================================================
    # TOOL 1: wait_and_check_time
    # =========================================================================

    async def wait_and_check_time(self, seconds: int) -> Dict:
        """
        Wait for specified seconds and return current time/market status.

        Purpose: Token efficiency - Claude can pause without burning context.

        Args:
            seconds: Number of seconds to wait

        Returns:
            Dict with current_time, market_status, minutes_until_close
        """
        await asyncio.sleep(seconds)

        now = datetime.now()
        market_status = self._get_market_status(now)
        minutes_until_close = self._minutes_until_close(now)

        return {
            "current_time": now.strftime("%H:%M:%S"),
            "current_date": now.strftime("%Y-%m-%d"),
            "market_status": market_status,
            "minutes_until_close": minutes_until_close,
            "waited_seconds": seconds
        }

    def _get_market_status(self, now: datetime) -> str:
        """Determine market status"""
        hour = now.hour
        minute = now.minute
        weekday = now.weekday()

        # Weekend
        if weekday >= 5:
            return "CLOSED_WEEKEND"

        # Pre-market
        if hour < 9 or (hour == 9 and minute < 30):
            return "PRE_MARKET"

        # Post-market
        if hour >= 16:
            return "POST_MARKET"

        # First 15 minutes
        if hour == 9 and minute < 45:
            return "OPEN_CAUTION"

        # Last 15 minutes
        if hour == 15 and minute >= 45:
            return "CLOSE_CAUTION"

        return "OPEN"

    def _minutes_until_close(self, now: datetime) -> int:
        """Calculate minutes until market close"""
        close_time = now.replace(hour=16, minute=0, second=0)
        if now >= close_time:
            return 0
        delta = close_time - now
        return int(delta.total_seconds() / 60)

    # =========================================================================
    # TOOL 2: get_market_snapshot
    # =========================================================================

    async def get_market_snapshot(self, symbols: List[str]) -> Dict:
        """
        Get compact market data for symbols.

        Args:
            symbols: List of symbols to get data for

        Returns:
            Dict with price, change, RSI, VWAP, volume ratio, signal for each symbol
        """
        snapshots = {}

        for symbol in symbols:
            data = await self._get_symbol_data(symbol)
            snapshots[symbol] = data

        return {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "snapshots": snapshots
        }

    async def _get_symbol_data(self, symbol: str) -> Dict:
        """Get market data for a single symbol"""
        # In production, this would call the broker API
        # For now, generate simulated data or use cached data

        if self.broker_client:
            try:
                # Real broker integration
                data = await self._fetch_real_market_data(symbol)
                return data
            except Exception as e:
                logger.warning(f"Error fetching {symbol}: {e}")

        # Simulated data for testing
        return self._generate_simulated_data(symbol)

    async def _fetch_real_market_data(self, symbol: str) -> Dict:
        """Fetch real market data from broker"""
        # This would integrate with IBKR or other broker
        # Placeholder for actual implementation
        raise NotImplementedError("Real broker integration not configured")

    def _generate_simulated_data(self, symbol: str) -> Dict:
        """Generate simulated market data for testing"""
        np.random.seed(hash(symbol + datetime.now().strftime("%H%M")) % (2**32))

        base_prices = {
            "SPY": 480.0, "QQQ": 420.0, "IWM": 220.0,
            "AAPL": 190.0, "MSFT": 380.0, "GOOGL": 140.0,
            "NVDA": 500.0, "AMD": 140.0, "TSLA": 250.0
        }
        base_price = base_prices.get(symbol, 100.0)
        price = base_price * (1 + np.random.normal(0, 0.01))
        change_pct = np.random.normal(0, 0.5)

        rsi = np.random.uniform(30, 70)
        volume_ratio = np.random.uniform(0.5, 2.0)
        price_vs_vwap = np.random.uniform(-0.02, 0.02)
        macd = np.random.uniform(-2, 2)
        bb_position = np.random.uniform(0.2, 0.8)

        # Generate signal based on indicators
        signal = self._generate_signal(rsi, volume_ratio, price_vs_vwap, macd, bb_position)

        return {
            "price": round(price, 2),
            "change_pct": round(change_pct, 2),
            "rsi": round(rsi, 1),
            "volume_ratio": round(volume_ratio, 2),
            "price_vs_vwap": round(price_vs_vwap, 4),
            "macd": round(macd, 2),
            "bollinger_position": round(bb_position, 2),
            "signal": signal
        }

    def _generate_signal(
        self,
        rsi: float,
        volume_ratio: float,
        price_vs_vwap: float,
        macd: float,
        bb_position: float
    ) -> str:
        """Generate trading signal from indicators"""
        score = 0

        # RSI
        if rsi < 30:
            score += 2
        elif rsi < 40:
            score += 1
        elif rsi > 70:
            score -= 2
        elif rsi > 60:
            score -= 1

        # Volume
        if volume_ratio > 1.5:
            score += 1 if macd > 0 else -1

        # VWAP
        if price_vs_vwap < -0.01:
            score += 1
        elif price_vs_vwap > 0.01:
            score -= 1

        # Bollinger
        if bb_position < 0.2:
            score += 1
        elif bb_position > 0.8:
            score -= 1

        # MACD
        if macd > 1:
            score += 1
        elif macd < -1:
            score -= 1

        # Map score to signal
        if score >= 3:
            return "STRONG_BUY"
        elif score >= 1:
            return "BUY"
        elif score <= -3:
            return "STRONG_SELL"
        elif score <= -1:
            return "SELL"
        else:
            return "HOLD"

    async def _get_price_data(self, symbol: str, days: int = 60) -> Optional[pd.DataFrame]:
        """
        Get historical price data for a symbol.

        Returns DataFrame with columns: open, high, low, close, volume
        Indexed by datetime.
        """
        try:
            # In production, this would call the broker API for real data
            if self.broker_client:
                try:
                    # Real broker integration would go here
                    pass
                except Exception as e:
                    logger.warning(f"Error fetching historical data for {symbol}: {e}")

            # Generate simulated historical data for testing
            return self._generate_historical_data(symbol, days)

        except Exception as e:
            logger.error(f"Error getting price data for {symbol}: {e}")
            return None

    def _generate_historical_data(self, symbol: str, days: int = 60) -> pd.DataFrame:
        """Generate simulated historical price data for testing."""
        base_prices = {
            "SPY": 480.0, "QQQ": 420.0, "IWM": 220.0,
            "AAPL": 190.0, "MSFT": 380.0, "GOOGL": 140.0,
            "NVDA": 500.0, "AMD": 140.0, "TSLA": 250.0,
            "META": 350.0, "AMZN": 180.0, "NFLX": 500.0,
        }
        base_price = base_prices.get(symbol, 100.0)

        # Generate date index
        end_date = datetime.now()
        dates = pd.date_range(end=end_date, periods=days, freq='D')

        # Generate random walk prices
        np.random.seed(hash(symbol) % (2**32))
        returns = np.random.normal(0.0002, 0.015, days)  # Small positive drift
        prices = base_price * np.exp(np.cumsum(returns))

        # Generate OHLC
        daily_range = np.random.uniform(0.005, 0.02, days)
        opens = prices * (1 + np.random.uniform(-0.005, 0.005, days))
        highs = prices * (1 + daily_range)
        lows = prices * (1 - daily_range)
        closes = prices
        volumes = np.random.randint(1000000, 50000000, days)

        df = pd.DataFrame({
            'time': dates,
            'open': opens,
            'high': highs,
            'low': lows,
            'close': closes,
            'volume': volumes
        })
        # Strategies expect integer index, so don't set DateTimeIndex
        # Keep 'time' column for reference but use default integer index

        return df

    # =========================================================================
    # TOOL 3: find_similar_historical_setups
    # =========================================================================

    async def find_similar_historical_setups(
        self,
        conditions: Dict,
        reasoning: str
    ) -> Dict:
        """
        Query trade memory for similar historical setups.

        Args:
            conditions: Current market conditions
            reasoning: Trade reasoning

        Returns:
            Dict with count, success_rate, avg_return, recommendation
        """
        # Convert dict to MarketConditions
        market_conditions = MarketConditions(
            symbol=conditions.get("symbol", ""),
            price=conditions.get("price", 0),
            rsi=conditions.get("rsi", 50),
            volume_ratio=conditions.get("volume_ratio", 1),
            price_vs_vwap=conditions.get("price_vs_vwap", 0),
            macd=conditions.get("macd", 0),
            bollinger_position=conditions.get("bollinger_position", 0.5),
            market_sentiment=conditions.get("market_sentiment", "NEUTRAL")
        )

        # Get recommendation from memory
        result = self.memory_manager.get_similar_setup_recommendation(
            market_conditions,
            reasoning
        )

        # Format response for token efficiency
        response = {
            "recommendation": result["recommendation"],
            "message": result["message"],
            "similar_count": result["similar_count"],
            "success_rate": round(result["success_rate"], 2) if result["success_rate"] else None,
            "avg_return": round(result["avg_return"], 2) if result["avg_return"] else None
        }

        # Include most similar trade if available
        if result.get("most_similar"):
            most_similar = result["most_similar"]
            response["most_similar"] = {
                "symbol": most_similar.symbol,
                "action": most_similar.action,
                "similarity": round(most_similar.similarity_score, 2),
                "outcome": "WIN" if most_similar.success else "LOSS",
                "return_pct": round(most_similar.actual_return_pct, 2) if most_similar.actual_return_pct else None
            }

        return response

    # =========================================================================
    # TOOL 4: execute_trade
    # =========================================================================

    async def execute_trade(
        self,
        symbol: str,
        action: str,
        quantity: int,
        reasoning: str,
        stop_loss_pct: float = None,
        target_pct: float = None
    ) -> Dict:
        """
        Execute a trade with pre-flight risk checks.

        Args:
            symbol: Symbol to trade
            action: BUY, SELL, SHORT, COVER
            quantity: Number of shares
            reasoning: Trade reasoning
            stop_loss_pct: Stop loss percentage
            target_pct: Target gain percentage

        Returns:
            Dict with execution status, trade_id, fill_price
        """
        stop_loss_pct = stop_loss_pct or self.risk_limits.stop_loss_pct
        target_pct = target_pct or self.risk_limits.target_gain_pct

        # Pre-flight risk checks
        risk_check = self._check_risk_limits(symbol, action, quantity)
        if not risk_check["passed"]:
            return {
                "status": "REJECTED",
                "reason": risk_check["reason"],
                "trade_id": None
            }

        # Get current price
        market_data = self._generate_simulated_data(symbol)
        price = market_data["price"]

        # Calculate position value
        position_value = price * quantity
        position_pct = position_value / self.portfolio_value

        # Create market conditions for memory
        conditions = MarketConditions(
            symbol=symbol,
            price=price,
            rsi=market_data["rsi"],
            volume_ratio=market_data["volume_ratio"],
            price_vs_vwap=market_data.get("price_vs_vwap", 0),
            macd=market_data.get("macd", 0),
            bollinger_position=market_data.get("bollinger_position", 0.5)
        )

        # Execute trade (simulated or real)
        if self.paper_trading or not self.broker_client:
            fill_price = price * (1 + np.random.uniform(-0.001, 0.001))  # Simulated slippage
            order_id = f"SIM_{datetime.now().strftime('%Y%m%d%H%M%S')}_{symbol}"
        else:
            # Real broker execution
            try:
                result = await self._execute_real_trade(symbol, action, quantity, price)
                fill_price = result["fill_price"]
                order_id = result["order_id"]
            except Exception as e:
                return {
                    "status": "ERROR",
                    "reason": str(e),
                    "trade_id": None
                }

        # Save to memory
        decision = TradeDecision(
            symbol=symbol,
            action=action,
            reasoning=reasoning,
            conditions=conditions,
            quantity=quantity,
            price=fill_price,
            confidence_score=0.7,
            expected_outcome=f"Target: +{target_pct*100:.0f}%, Stop: -{stop_loss_pct*100:.0f}%",
            strategy_used="autonomous",
            session_id=self.session_id or "default",
            portfolio_value=self.portfolio_value,
            position_size_pct=position_pct
        )
        trade_id = self.memory_manager.store_trade_decision(decision)

        # Update portfolio state
        self._update_portfolio(symbol, action, quantity, fill_price, trade_id)
        self.trade_count += 1

        return {
            "status": "EXECUTED",
            "trade_id": trade_id,
            "order_id": order_id,
            "symbol": symbol,
            "action": action,
            "quantity": quantity,
            "fill_price": round(fill_price, 2),
            "position_value": round(position_value, 2),
            "position_pct": round(position_pct * 100, 1),
            "stop_loss": round(fill_price * (1 - stop_loss_pct), 2) if action in ["BUY", "COVER"] else round(fill_price * (1 + stop_loss_pct), 2),
            "target": round(fill_price * (1 + target_pct), 2) if action in ["BUY", "COVER"] else round(fill_price * (1 - target_pct), 2)
        }

    def _check_risk_limits(self, symbol: str, action: str, quantity: int) -> Dict:
        """Check if trade passes risk limits"""
        # Check max positions
        if len(self.positions) >= self.risk_limits.max_positions and action in ["BUY", "SHORT"]:
            return {"passed": False, "reason": f"Max positions ({self.risk_limits.max_positions}) reached"}

        # Get price for position sizing check
        data = self._generate_simulated_data(symbol)
        price = data["price"]
        position_value = price * quantity
        position_pct = position_value / self.portfolio_value

        # Check position size
        if position_pct > self.risk_limits.max_position_pct:
            return {
                "passed": False,
                "reason": f"Position size {position_pct*100:.1f}% exceeds max {self.risk_limits.max_position_pct*100:.0f}%"
            }

        # Check daily loss limit
        daily_loss_pct = abs(self.daily_pnl) / self.portfolio_value if self.daily_pnl < 0 else 0
        if daily_loss_pct >= self.risk_limits.max_daily_loss_pct:
            return {
                "passed": False,
                "reason": f"Daily loss limit reached: {daily_loss_pct*100:.1f}%"
            }

        # Check consecutive losses
        if self.consecutive_losses >= 3:
            return {
                "passed": False,
                "reason": f"3 consecutive losses - pause and analyze"
            }

        # Check market hours
        market_status = self._get_market_status(datetime.now())
        if market_status in ["CLOSED_WEEKEND", "PRE_MARKET", "POST_MARKET"]:
            return {"passed": False, "reason": f"Market is {market_status}"}

        if market_status in ["OPEN_CAUTION", "CLOSE_CAUTION"]:
            logger.warning(f"Trading in caution period: {market_status}")

        return {"passed": True, "reason": None}

    def _update_portfolio(
        self,
        symbol: str,
        action: str,
        quantity: int,
        price: float,
        trade_id: int
    ):
        """Update portfolio state after trade"""
        if action == "BUY":
            if symbol in self.positions:
                # Add to existing position
                pos = self.positions[symbol]
                total_qty = pos.quantity + quantity
                pos.avg_cost = (pos.avg_cost * pos.quantity + price * quantity) / total_qty
                pos.quantity = total_qty
            else:
                # New position
                self.positions[symbol] = PortfolioPosition(
                    symbol=symbol,
                    side="LONG",
                    quantity=quantity,
                    avg_cost=price,
                    current_price=price,
                    unrealized_pnl=0,
                    unrealized_pnl_pct=0,
                    trade_id=trade_id
                )
            self.cash -= price * quantity

        elif action == "SELL":
            if symbol in self.positions:
                pos = self.positions[symbol]
                pnl = (price - pos.avg_cost) * quantity
                self.daily_pnl += pnl
                self.cash += price * quantity

                if quantity >= pos.quantity:
                    del self.positions[symbol]
                    # Update outcome in memory
                    outcome = TradeOutcome(
                        trade_id=pos.trade_id,
                        exit_price=price,
                        actual_pnl=pnl,
                        actual_return_pct=(price - pos.avg_cost) / pos.avg_cost * 100,
                        exit_reason="SIGNAL",
                        success=pnl > 0
                    )
                    self.memory_manager.update_trade_outcome(pos.trade_id, outcome)

                    # Update consecutive losses
                    if pnl > 0:
                        self.consecutive_losses = 0
                    else:
                        self.consecutive_losses += 1
                else:
                    pos.quantity -= quantity

        elif action == "SHORT":
            self.positions[symbol] = PortfolioPosition(
                symbol=symbol,
                side="SHORT",
                quantity=quantity,
                avg_cost=price,
                current_price=price,
                unrealized_pnl=0,
                unrealized_pnl_pct=0,
                trade_id=trade_id
            )
            self.cash += price * quantity  # Short sale proceeds

        elif action == "COVER":
            if symbol in self.positions and self.positions[symbol].side == "SHORT":
                pos = self.positions[symbol]
                pnl = (pos.avg_cost - price) * quantity  # Profit if price went down
                self.daily_pnl += pnl
                self.cash -= price * quantity

                if quantity >= pos.quantity:
                    del self.positions[symbol]
                    outcome = TradeOutcome(
                        trade_id=pos.trade_id,
                        exit_price=price,
                        actual_pnl=pnl,
                        actual_return_pct=(pos.avg_cost - price) / pos.avg_cost * 100,
                        exit_reason="SIGNAL",
                        success=pnl > 0
                    )
                    self.memory_manager.update_trade_outcome(pos.trade_id, outcome)

                    if pnl > 0:
                        self.consecutive_losses = 0
                    else:
                        self.consecutive_losses += 1

    async def _execute_real_trade(
        self,
        symbol: str,
        action: str,
        quantity: int,
        price: float
    ) -> Dict:
        """Execute real trade via broker"""
        # This would integrate with IBKR or other broker
        raise NotImplementedError("Real broker integration required")

    # =========================================================================
    # TOOL 5: get_portfolio_status
    # =========================================================================

    async def get_portfolio_status(self) -> Dict:
        """
        Get compact portfolio summary.

        Returns:
            Dict with total_value, cash, day_pnl, positions
        """
        # Update position prices
        for symbol, pos in self.positions.items():
            data = self._generate_simulated_data(symbol)
            pos.current_price = data["price"]

            if pos.side == "LONG":
                pos.unrealized_pnl = (pos.current_price - pos.avg_cost) * pos.quantity
            else:  # SHORT
                pos.unrealized_pnl = (pos.avg_cost - pos.current_price) * pos.quantity

            pos.unrealized_pnl_pct = pos.unrealized_pnl / (pos.avg_cost * pos.quantity) * 100

        # Calculate totals
        total_unrealized = sum(p.unrealized_pnl for p in self.positions.values())
        positions_value = sum(p.current_price * p.quantity for p in self.positions.values())
        total_value = self.cash + positions_value

        return {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "total_value": round(total_value, 2),
            "cash": round(self.cash, 2),
            "positions_value": round(positions_value, 2),
            "unrealized_pnl": round(total_unrealized, 2),
            "realized_pnl": round(self.daily_pnl, 2),
            "day_pnl": round(self.daily_pnl + total_unrealized, 2),
            "day_pnl_pct": round((self.daily_pnl + total_unrealized) / self.portfolio_value * 100, 2),
            "positions_count": len(self.positions),
            "trade_count_today": self.trade_count,
            "consecutive_losses": self.consecutive_losses,
            "positions": [
                {
                    "symbol": p.symbol,
                    "side": p.side,
                    "qty": p.quantity,
                    "avg_cost": round(p.avg_cost, 2),
                    "current": round(p.current_price, 2),
                    "pnl": round(p.unrealized_pnl, 2),
                    "pnl_pct": round(p.unrealized_pnl_pct, 1)
                }
                for p in self.positions.values()
            ]
        }

    # =========================================================================
    # TOOL 6: save_decision_to_memory
    # =========================================================================

    async def save_decision_to_memory(
        self,
        symbol: str,
        action: str,
        reasoning: str,
        conditions: Optional[Dict] = None,
        confidence: float = 0.5
    ) -> Dict:
        """
        Save a trading decision to memory (including SKIPped trades).

        Args:
            symbol: Symbol analyzed
            action: Decision (BUY, SELL, SHORT, COVER, SKIP)
            reasoning: Full reasoning
            conditions: Market conditions
            confidence: Confidence score

        Returns:
            Dict with trade_id confirmation
        """
        # Get market data if conditions not provided
        if not conditions:
            data = self._generate_simulated_data(symbol)
            conditions = {
                "symbol": symbol,
                "price": data["price"],
                "rsi": data["rsi"],
                "volume_ratio": data["volume_ratio"],
                "price_vs_vwap": data.get("price_vs_vwap", 0),
                "macd": data.get("macd", 0),
                "bollinger_position": data.get("bollinger_position", 0.5)
            }

        market_conditions = MarketConditions(
            symbol=symbol,
            price=conditions.get("price", 0),
            rsi=conditions.get("rsi", 50),
            volume_ratio=conditions.get("volume_ratio", 1),
            price_vs_vwap=conditions.get("price_vs_vwap", 0),
            macd=conditions.get("macd", 0),
            bollinger_position=conditions.get("bollinger_position", 0.5),
            market_sentiment=conditions.get("market_sentiment", "NEUTRAL")
        )

        decision = TradeDecision(
            symbol=symbol,
            action=action,
            reasoning=reasoning,
            conditions=market_conditions,
            quantity=0,  # For SKIP decisions
            price=conditions.get("price", 0),
            confidence_score=confidence,
            expected_outcome="N/A" if action == "SKIP" else "",
            strategy_used="autonomous",
            session_id=self.session_id or "default",
            portfolio_value=self.portfolio_value
        )

        trade_id = self.memory_manager.store_trade_decision(decision)

        return {
            "status": "SAVED",
            "trade_id": trade_id,
            "symbol": symbol,
            "action": action,
            "message": f"Decision recorded: {action} {symbol}"
        }

    # =========================================================================
    # TOOL 7: get_ensemble_signal
    # =========================================================================

    async def get_ensemble_signal(
        self,
        symbol: str,
        include_details: bool = False
    ) -> Dict:
        """
        Get aggregated signal from all 7 strategies.

        Strategies analyzed:
        1. SuperTrend - Trend following with ATR
        2. MACD Triple - Momentum with RSI/Stochastic
        3. Ichimoku - Japanese trend system
        4. ADX Trend - Trend strength
        5. RSI Bollinger - Mean reversion
        6. Linda Raschke MACD - Intraday momentum
        7. Gap Trading - Fade the gap

        Args:
            symbol: Symbol to analyze
            include_details: Whether to include individual strategy breakdown

        Returns:
            Dict with consensus signal, confidence, and strategy breakdown
        """
        # Get or generate market data for the symbol
        df = await self._get_ensemble_data(symbol)

        if df is None or len(df) < 100:
            return {
                "error": "Insufficient data for ensemble analysis",
                "symbol": symbol,
                "min_required": 100,
                "actual": len(df) if df is not None else 0
            }

        # REGIME-AWARE: First detect market regime
        # Feed recent data to regime detector
        for i in range(max(0, len(df) - 50), len(df)):  # Last 50 bars for efficiency
            row = df.iloc[i]
            self.regime_detector.update(
                symbol=symbol,
                price=row['close'],
                high=row['high'] if 'high' in df.columns else row['close'],
                low=row['low'] if 'low' in df.columns else row['close'],
                volume=row.get('volume', 0) if 'volume' in df.columns else 0,
                timestamp=row.get('time', datetime.now())
            )

        # Get current trend regime
        trend_regime_enum = self.regime_detector.get_trend_regime(symbol)
        trend_regime = trend_regime_enum.value if trend_regime_enum else "sideways"

        # Get REGIME-ADJUSTED ensemble signal (prevents losses in downtrends)
        ensemble_signal, regime_info = self.ensemble.get_regime_adjusted_signal(
            df,
            trend_regime=trend_regime,
            include_details=include_details
        )

        # Format for compact MCP response
        result = ensemble_signal.to_compact_dict()
        result["symbol"] = symbol
        result["timestamp"] = datetime.now().strftime("%H:%M:%S")

        # Add regime info
        result["regime"] = {
            "trend": trend_regime,
            "position_multiplier": regime_info["position_multiplier"],
            "filtered_strategies": regime_info["filtered_strategies"]
        }

        # Add recommendation strength (adjusted for regime)
        if ensemble_signal.signal != 0:
            if ensemble_signal.confidence >= 0.7 and ensemble_signal.consensus_score >= 0.6:
                result["strength"] = "STRONG"
            elif ensemble_signal.confidence >= 0.5:
                result["strength"] = "MODERATE"
            else:
                result["strength"] = "WEAK"
        else:
            result["strength"] = "NONE"

        return result

    async def _get_ensemble_data(self, symbol: str) -> Optional[pd.DataFrame]:
        """
        Get market data DataFrame for ensemble analysis.

        In production, this would fetch real OHLC data.
        For now, generates simulated data.
        """
        # Check cache (5 minute freshness)
        cache_key = symbol
        if cache_key in self._ensemble_data_cache:
            cached = self._ensemble_data_cache[cache_key]
            last_time = cached['time'].iloc[-1]
            if isinstance(last_time, pd.Timestamp):
                if (datetime.now() - last_time.to_pydatetime()).seconds < 300:
                    return cached

        # Generate simulated OHLC data (500 bars = ~41 hours of 5min data)
        np.random.seed(hash(symbol + datetime.now().strftime("%Y%m%d%H")) % (2**32))

        n = 500
        base_prices = {
            "SPY": 480.0, "QQQ": 420.0, "IWM": 220.0,
            "AAPL": 190.0, "MSFT": 380.0, "GOOGL": 140.0,
            "NVDA": 500.0, "AMD": 140.0, "TSLA": 250.0
        }
        base = base_prices.get(symbol, 100.0)

        # Create realistic price movements with trends
        prices = [base]
        trend = np.random.choice([-0.0005, 0, 0.0005])  # Slight trend
        for i in range(1, n):
            change = np.random.normal(trend, 0.002) * prices[-1]
            prices.append(prices[-1] + change)

        prices = np.array(prices)

        df = pd.DataFrame({
            'time': pd.date_range(end=datetime.now(), periods=n, freq='5min'),
            'open': prices,
            'high': prices + np.abs(np.random.normal(0, 0.002, n) * prices),
            'low': prices - np.abs(np.random.normal(0, 0.002, n) * prices),
            'close': prices + np.random.normal(0, 0.001, n) * prices,
            'volume': np.random.randint(10000, 100000, n)
        })

        # Cache it
        self._ensemble_data_cache[cache_key] = df

        return df

    # =========================================================================
    # TOOL 8: get_strategy_rankings
    # =========================================================================

    async def get_strategy_rankings(self) -> Dict:
        """
        Get strategies ranked by historical performance.

        Returns:
            Dict with ranked strategies by win rate and returns
        """
        rankings = self.ensemble.get_strategy_rankings()

        return {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "total_strategies": len(self.ensemble.strategies),
            "rankings": rankings,
            "note": "Rankings based on historical performance. Min 5 signals required."
        }

    # =========================================================================
    # TOOL 9: get_divergence_analysis
    # =========================================================================

    async def get_divergence_analysis(self, symbol: str) -> Dict:
        """
        Analyze divergence between strategy categories.

        Divergence between trend-following and mean-reversion strategies
        often indicates potential reversals or market transitions.

        Args:
            symbol: Symbol to analyze

        Returns:
            Dict with divergence analysis and interpretation
        """
        df = await self._get_ensemble_data(symbol)

        if df is None or len(df) < 100:
            return {
                "error": "Insufficient data for divergence analysis",
                "symbol": symbol
            }

        divergence = self.ensemble.get_divergence_analysis(df)

        # Simplify for MCP response
        result = {
            "symbol": symbol,
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "has_divergence": divergence["trend_vs_reversion"] or divergence["trend_vs_momentum"],
            "interpretation": divergence["interpretation"]
        }

        # Add category summary
        categories = divergence.get("categories", {})
        result["categories"] = {
            cat: {
                "direction": data["direction"],
                "confidence": data["avg_confidence"]
            }
            for cat, data in categories.items()
        }

        return result

    # =========================================================================
    # TOOL 10: update_strategy_outcome
    # =========================================================================

    async def update_strategy_outcome(
        self,
        strategy_name: str,
        was_correct: bool,
        return_pct: float
    ) -> Dict:
        """
        Update strategy performance after trade outcome.

        This enables adaptive weighting - strategies with better
        historical performance get higher weight in ensemble voting.

        Args:
            strategy_name: Name of the strategy
            was_correct: Whether the signal led to profit
            return_pct: Actual return percentage

        Returns:
            Dict with updated performance stats
        """
        valid_strategies = list(self.ensemble.strategies.keys())

        if strategy_name not in valid_strategies:
            return {
                "error": f"Unknown strategy: {strategy_name}",
                "valid_strategies": valid_strategies
            }

        self.ensemble.update_strategy_performance(strategy_name, was_correct, return_pct)

        # Get updated stats
        perf = self.ensemble.performance[strategy_name]

        return {
            "status": "UPDATED",
            "strategy": strategy_name,
            "performance": {
                "total_signals": perf.total_signals,
                "win_rate": round(perf.win_rate * 100, 1),
                "avg_return": round(perf.avg_return, 2),
                "weight": round(perf.weight, 2)
            }
        }

    # =========================================================================
    # TOOL 11: scan_for_opportunities
    # =========================================================================

    async def scan_for_opportunities(
        self,
        symbols: Optional[List[str]] = None,
        top_n: int = 5
    ) -> Dict:
        """
        Scan multiple symbols for trading opportunities.

        Uses the ensemble system to identify the strongest signals
        across a watchlist of symbols.

        Args:
            symbols: List of symbols to scan (defaults to major ETFs/stocks)
            top_n: Number of top opportunities to return

        Returns:
            Dict with top opportunities and summary
        """
        # Get top opportunities
        opportunities = self.scanner.get_top_opportunities(symbols, top_n)

        # Format for compact MCP response
        result = {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "opportunities_found": len(opportunities),
            "top_opportunities": []
        }

        for opp in opportunities:
            result["top_opportunities"].append({
                "symbol": opp.symbol,
                "direction": opp.direction,
                "confidence": round(opp.confidence, 2),
                "consensus": f"{opp.agreeing_strategies}/{opp.total_strategies}",
                "strength": round(opp.strength_score, 2),
                "price": round(opp.current_price, 2),
                "recommendation": opp.recommendation
            })

        # Add summary
        if opportunities:
            best = opportunities[0]
            result["best_opportunity"] = {
                "symbol": best.symbol,
                "direction": best.direction,
                "strength": round(best.strength_score, 2)
            }
        else:
            result["message"] = "No strong opportunities found in scanned symbols"

        return result

    # =========================================================================
    # TOOL 12: get_risk_status
    # =========================================================================

    async def get_risk_status(self) -> Dict:
        """
        Get risk status for all open positions.

        Monitors:
        - Stop loss proximity (CRITICAL if within 1%, WARNING if within 2%)
        - Target proximity (INFO when approaching)
        - Position concentration (WARNING if > 20% of portfolio)
        - Daily loss limits (EMERGENCY if > 5%, CRITICAL if > 3%)
        - Portfolio exposure

        Returns:
            Dict with risk summary and any critical alerts
        """
        # Convert current positions to RiskPosition format
        risk_positions = {}
        for symbol, pos in self.positions.items():
            # Calculate stop/target prices (assume 8% stop, 12% target if not set)
            if pos.side == "LONG":
                stop_loss = pos.avg_cost * 0.92
                target = pos.avg_cost * 1.12
            else:
                stop_loss = pos.avg_cost * 1.08
                target = pos.avg_cost * 0.88

            risk_positions[symbol] = RiskPosition(
                symbol=symbol,
                direction=pos.side,
                entry_price=pos.avg_cost,
                current_price=pos.current_price,
                quantity=pos.quantity,
                stop_loss=stop_loss,
                target=target
            )

        # Create monitor and get summary
        monitor = RiskMonitor(
            positions=risk_positions,
            portfolio_value=self.portfolio_value,
            daily_pnl=self.daily_pnl
        )

        return monitor.get_risk_summary()

    # =========================================================================
    # TOOL 13: get_market_regime
    # =========================================================================

    async def get_market_regime(self, symbol: str) -> Dict:
        """
        Detect current market regime for a symbol.

        Returns:
        - Trend regime: STRONG_BULLISH, BULLISH, SIDEWAYS, BEARISH, STRONG_BEARISH
        - Volatility regime: LOW, NORMAL, HIGH, EXTREME
        - Market phase: ACCUMULATION, MARKUP, DISTRIBUTION, MARKDOWN (Wyckoff)
        - Strategy recommendations based on regime

        Args:
            symbol: Symbol to analyze

        Returns:
            Dict with regime analysis and trading recommendations
        """
        # Get market data to feed the detector (reuse ensemble data cache)
        df = await self._get_ensemble_data(symbol)

        # Feed data to regime detector
        for i in range(len(df)):
            row = df.iloc[i]
            self.regime_detector.update(
                symbol=symbol,
                price=row['close'],
                high=row['high'],
                low=row['low'],
                volume=row.get('volume', 0),
                timestamp=row['time'] if 'time' in row else datetime.now()
            )

        # Get current regimes
        trend_regime = self.regime_detector.get_trend_regime(symbol)
        vol_regime = self.regime_detector.get_volatility_regime(symbol)
        phase = self.regime_detector.get_market_phase(symbol)
        composite = self.regime_detector.get_composite_score(symbol)

        # Generate strategy recommendations based on regime
        recommendations = self._get_regime_recommendations(
            trend_regime, vol_regime, phase
        )

        # Get recent regime changes
        changes = self.regime_detector.get_change_history(symbol, limit=3)
        recent_changes = [c.to_dict() for c in changes] if changes else []

        return {
            "symbol": symbol,
            "regime": {
                "trend": trend_regime.value if trend_regime else "unknown",
                "volatility": vol_regime.value if vol_regime else "unknown",
                "phase": phase.value if phase else "unknown"
            },
            "scores": {
                "bullish": round(composite.get("bullish_score", 0), 2),
                "volatility": round(composite.get("volatility_score", 0), 2),
                "trend_strength": round(composite.get("trend_strength", 0), 2),
                "phase_favorability": round(composite.get("phase_score", 0), 2),
                "confidence": round(composite.get("overall_confidence", 0), 2)
            },
            "recommendations": recommendations,
            "recent_changes": recent_changes[-2:] if recent_changes else [],
            "strategies": self._get_optimal_strategies(trend_regime, vol_regime)
        }

    def _get_regime_recommendations(
        self,
        trend: Optional[TrendRegime],
        vol: Optional[VolatilityRegime],
        phase: Optional[MarketPhase]
    ) -> List[str]:
        """Generate trading recommendations based on regime."""
        recs = []

        if trend:
            if trend == TrendRegime.STRONG_BULLISH:
                recs.append("AGGRESSIVE LONG: Strong uptrend - trend-following strategies")
            elif trend == TrendRegime.BULLISH:
                recs.append("LONG BIAS: Uptrend in place - favor buying dips")
            elif trend == TrendRegime.SIDEWAYS:
                recs.append("RANGE TRADING: No trend - mean reversion strategies work best")
            elif trend == TrendRegime.BEARISH:
                recs.append("SHORT BIAS: Downtrend - favor selling rallies")
            elif trend == TrendRegime.STRONG_BEARISH:
                recs.append("AGGRESSIVE SHORT: Strong downtrend - short momentum strategies")

        if vol:
            if vol == VolatilityRegime.LOW:
                recs.append("LOW VOL: Wide stops, expect breakout - position for move")
            elif vol == VolatilityRegime.HIGH:
                recs.append("HIGH VOL: Tight stops, reduce position size")
            elif vol == VolatilityRegime.EXTREME:
                recs.append("EXTREME VOL: Consider sitting out or hedging only")

        if phase:
            if phase == MarketPhase.ACCUMULATION:
                recs.append("ACCUMULATION: Smart money buying - prepare for markup")
            elif phase == MarketPhase.MARKUP:
                recs.append("MARKUP: Best phase for longs - ride the trend")
            elif phase == MarketPhase.DISTRIBUTION:
                recs.append("DISTRIBUTION: Smart money selling - prepare for markdown")
            elif phase == MarketPhase.MARKDOWN:
                recs.append("MARKDOWN: Avoid longs - best for shorts/hedges")

        return recs

    def _get_optimal_strategies(
        self,
        trend: Optional[TrendRegime],
        vol: Optional[VolatilityRegime]
    ) -> Dict[str, str]:
        """Get optimal strategies for current regime."""
        strategies = {}

        # Trend-following strategies
        if trend in [TrendRegime.STRONG_BULLISH, TrendRegime.BULLISH]:
            strategies["SuperTrend"] = "OPTIMAL"
            strategies["Ichimoku"] = "GOOD"
            strategies["ADX_Trend"] = "OPTIMAL"
            strategies["RSI_Bollinger"] = "AVOID"  # Don't fade trends
        elif trend in [TrendRegime.STRONG_BEARISH, TrendRegime.BEARISH]:
            strategies["SuperTrend"] = "OPTIMAL"
            strategies["Ichimoku"] = "GOOD"
            strategies["ADX_Trend"] = "OPTIMAL"
            strategies["RSI_Bollinger"] = "AVOID"
        elif trend == TrendRegime.SIDEWAYS:
            strategies["SuperTrend"] = "AVOID"
            strategies["Ichimoku"] = "AVOID"
            strategies["ADX_Trend"] = "AVOID"
            strategies["RSI_Bollinger"] = "OPTIMAL"
            strategies["Gap_Trading"] = "GOOD"

        # Volatility adjustments
        if vol == VolatilityRegime.EXTREME:
            strategies["MACD_Triple"] = "CAUTION"
            strategies["Linda_Raschke_MACD"] = "CAUTION"
        elif vol == VolatilityRegime.HIGH:
            strategies["Linda_Raschke_MACD"] = "GOOD"  # Momentum works in vol

        return strategies

    # =========================================================================
    # TOOL 14: calculate_position_size
    # =========================================================================

    async def calculate_position_size(
        self,
        symbol: str,
        price: float,
        stop_loss: Optional[float] = None,
        method: str = "half_kelly",
        win_rate: float = 0.50,
        avg_win_pct: float = 0.10,
        avg_loss_pct: float = 0.08
    ) -> Dict:
        """
        Calculate optimal position size for a trade.

        Methods:
        - kelly: Full Kelly Criterion (aggressive)
        - half_kelly: Half Kelly (recommended - safer)
        - fixed_fractional: Risk fixed % per trade
        - atr_based: Size based on ATR volatility
        - volatility_target: Target specific volatility

        Args:
            symbol: Symbol to trade
            price: Entry price
            stop_loss: Stop loss price (for fixed fractional/ATR)
            method: Sizing method
            win_rate: Historical win rate (for Kelly)
            avg_win_pct: Average win percentage (for Kelly)
            avg_loss_pct: Average loss percentage (for Kelly)

        Returns:
            Position size with shares, value, and rationale
        """
        # Update sizer with current portfolio value
        self.position_sizer.update_portfolio_value(self.portfolio_value)

        # Get ATR from market data if needed
        atr = None
        volatility = None
        if method in ["atr_based", "volatility_target"]:
            df = await self._get_ensemble_data(symbol)
            if df is not None and len(df) >= 20:
                # Calculate ATR
                highs = df['high'].values[-14:]
                lows = df['low'].values[-14:]
                closes = df['close'].values[-15:-1]  # Previous closes
                true_ranges = np.maximum(
                    highs - lows,
                    np.maximum(np.abs(highs - closes), np.abs(lows - closes))
                )
                atr = np.mean(true_ranges)

                # Calculate volatility (annualized)
                returns = np.diff(np.log(df['close'].values[-20:]))
                volatility = np.std(returns) * np.sqrt(252)

        # Calculate position size based on method
        if method == "kelly":
            size = self.position_sizer.kelly(
                symbol=symbol,
                price=price,
                win_rate=win_rate,
                avg_win=avg_win_pct,
                avg_loss=avg_loss_pct,
                fraction=1.0
            )
        elif method == "half_kelly":
            size = self.position_sizer.kelly(
                symbol=symbol,
                price=price,
                win_rate=win_rate,
                avg_win=avg_win_pct,
                avg_loss=avg_loss_pct,
                fraction=0.5
            )
        elif method == "fixed_fractional":
            if stop_loss is None:
                stop_loss = price * 0.92  # Default 8% stop
            size = self.position_sizer.fixed_fractional(
                symbol=symbol,
                price=price,
                stop_loss=stop_loss,
                risk_pct=0.02  # Risk 2% per trade
            )
        elif method == "atr_based":
            if atr is None:
                atr = price * 0.02  # Default 2% ATR
            size = self.position_sizer.atr_based(
                symbol=symbol,
                price=price,
                atr=atr,
                atr_multiplier=2.0,
                risk_pct=0.02
            )
        elif method == "volatility_target":
            if volatility is None:
                volatility = 0.25  # Default 25% vol
            size = self.position_sizer.volatility_target(
                symbol=symbol,
                price=price,
                volatility=volatility,
                target_vol=0.15  # Target 15% portfolio vol
            )
        else:
            # Default to half kelly
            size = self.position_sizer.kelly(
                symbol=symbol,
                price=price,
                win_rate=win_rate,
                avg_win=avg_win_pct,
                avg_loss=avg_loss_pct,
                fraction=0.5
            )

        # Get remaining capacity
        capacity = self.position_sizer.get_remaining_capacity()

        return {
            "symbol": symbol,
            "method": method,
            "shares": size.shares_rounded,
            "shares_precise": round(size.shares, 2),
            "value": round(size.value, 2),
            "weight_pct": round(size.weight * 100, 1),
            "kelly_fraction": round(size.kelly_fraction * 100, 1) if size.kelly_fraction else None,
            "risk_amount": round(size.risk_amount, 2) if size.risk_amount else None,
            "risk_pct": round(size.risk_percent * 100, 1) if size.risk_percent else None,
            "rationale": size.rationale,
            "portfolio_value": round(self.portfolio_value, 2),
            "remaining_capacity": {
                "positions_available": capacity["positions_available"],
                "weight_available_pct": round(capacity["weight_available"] * 100, 1)
            }
        }

    # =========================================================================
    # TOOL 15: get_timeframe_alignment
    # =========================================================================

    async def get_timeframe_alignment(
        self,
        symbol: str,
        intended_direction: Optional[str] = None
    ) -> Dict:
        """
        Analyze trend alignment across multiple timeframes.

        Concept: Higher timeframes set the trend direction.
        - Trade LONG only when higher timeframes are also bullish
        - Trade SHORT only when higher timeframes are also bearish
        - Avoid when timeframes conflict

        Args:
            symbol: Symbol to analyze
            intended_direction: Optional "LONG" or "SHORT" to check alignment

        Returns:
            Dict with alignment analysis and trade filter
        """
        # Get 5-minute data (primary timeframe)
        df_5m = await self._get_ensemble_data(symbol)

        if df_5m is None or len(df_5m) < 100:
            return {
                "error": "Insufficient data for multi-timeframe analysis",
                "symbol": symbol
            }

        # Resample to higher timeframes
        try:
            df_15m = resample_to_timeframe(df_5m, "15m")
            df_1h = resample_to_timeframe(df_5m, "1h")

            # For daily, we'd ideally fetch actual daily data
            # For now, approximate from 5m data
            df_daily = resample_to_timeframe(df_5m, "daily")
        except Exception as e:
            logger.warning(f"Resampling error: {e}")
            df_15m = None
            df_1h = None
            df_daily = None

        # Run multi-timeframe analysis
        alignment = self.mtf_analyzer.analyze(
            symbol=symbol,
            data_5m=df_5m,
            data_15m=df_15m,
            data_1h=df_1h,
            data_daily=df_daily
        )

        result = {
            "symbol": symbol,
            "direction": alignment.direction,
            "alignment_score": round(alignment.score * 100, 0),
            "confidence": round(alignment.confidence * 100, 0),
            "aligned_timeframes": f"{alignment.aligned_count}/{alignment.total_count}",
            "recommendation": alignment.recommendation,
            "timeframes": {}
        }

        # Add timeframe details
        for tf_name, tf_trend in alignment.timeframes.items():
            result["timeframes"][tf_name] = {
                "trend": tf_trend.trend.value,
                "strength": round(tf_trend.strength * 100, 0),
                "momentum": tf_trend.momentum,
                "position": tf_trend.support_resistance
            }

        # Add warnings if any
        if alignment.warnings:
            result["warnings"] = alignment.warnings

        # If intended direction provided, add trade filter
        if intended_direction:
            filter_result = self.mtf_analyzer.get_trade_filter(
                intended_direction, alignment
            )
            result["trade_filter"] = {
                "action": filter_result["action"],
                "reason": filter_result["reason"],
                "size_adjustment": round(filter_result["size_adjustment"] * 100, 0)
            }

        return result

    # =========================================================================
    # TOOL 16: get_key_levels
    # =========================================================================

    async def get_key_levels(
        self,
        symbol: str,
        intended_direction: Optional[str] = None
    ) -> Dict:
        """
        Identify support and resistance levels for a symbol.

        Purpose: Find optimal entry/exit prices and key levels for stops/targets.

        Args:
            symbol: Stock symbol to analyze
            intended_direction: Optional LONG or SHORT for entry quality assessment

        Returns:
            Dict with nearest S/R levels, distances, position in range, entry quality
        """
        symbol = symbol.upper()

        # Get market data (reuse ensemble data cache)
        try:
            df = await self._get_ensemble_data(symbol)
        except Exception as e:
            return {
                "error": f"Failed to get data for {symbol}: {str(e)}",
                "symbol": symbol
            }

        if df is None or len(df) < 20:
            return {
                "error": "Insufficient data for level detection",
                "symbol": symbol
            }

        # Find levels
        levels = self.level_detector.find_levels(df, symbol=symbol)

        # Build response
        result = {
            "symbol": symbol,
            "current_price": round(levels.current_price, 2),
            "position_in_range": round(levels.position_in_range, 1),
            "support_distance_pct": round(levels.support_distance_pct, 2),
            "resistance_distance_pct": round(levels.resistance_distance_pct, 2)
        }

        # Nearest support
        if levels.nearest_support:
            s = levels.nearest_support
            result["nearest_support"] = {
                "price": round(s.price, 2),
                "strength": s.strength.value,
                "touches": s.touches,
                "distance_pct": round(abs(s.distance_pct), 2)
            }
        else:
            result["nearest_support"] = None

        # Nearest resistance
        if levels.nearest_resistance:
            r = levels.nearest_resistance
            result["nearest_resistance"] = {
                "price": round(r.price, 2),
                "strength": r.strength.value,
                "touches": r.touches,
                "distance_pct": round(abs(r.distance_pct), 2)
            }
        else:
            result["nearest_resistance"] = None

        # All significant levels (top 3 each)
        result["all_supports"] = [
            {"price": round(s.price, 2), "strength": s.strength.value}
            for s in levels.supports[:3]
        ]
        result["all_resistances"] = [
            {"price": round(r.price, 2), "strength": r.strength.value}
            for r in levels.resistances[:3]
        ]

        # Entry quality assessment if direction provided
        if intended_direction:
            # Calculate ATR for stop placement
            if len(df) >= 14:
                df_copy = df.copy()
                df_copy['tr'] = np.maximum(
                    df_copy['high'] - df_copy['low'],
                    np.maximum(
                        abs(df_copy['high'] - df_copy['close'].shift(1)),
                        abs(df_copy['low'] - df_copy['close'].shift(1))
                    )
                )
                atr = df_copy['tr'].tail(14).mean()
            else:
                atr = levels.current_price * 0.02

            entry = self.level_detector.evaluate_entry(
                price=levels.current_price,
                direction=intended_direction.upper(),
                levels=levels,
                atr=atr
            )

            result["entry_quality"] = {
                "direction": entry.direction,
                "quality": entry.quality,
                "score": entry.score,
                "risk_reward": round(entry.risk_reward, 2),
                "suggested_stop": round(entry.suggested_stop, 2),
                "suggested_target": round(entry.suggested_target, 2),
                "reasoning": entry.reasoning
            }

        # Trading guidance based on position in range
        position = levels.position_in_range
        if position < 25:
            result["guidance"] = "Near support - good for LONG entries, poor for SHORT"
        elif position < 40:
            result["guidance"] = "Lower half of range - slightly favors LONG"
        elif position > 75:
            result["guidance"] = "Near resistance - good for SHORT entries, poor for LONG"
        elif position > 60:
            result["guidance"] = "Upper half of range - slightly favors SHORT"
        else:
            result["guidance"] = "Middle of range - neutral zone"

        return result

    # =========================================================================
    # TOOL 17: manage_trailing_stop
    # =========================================================================

    async def manage_trailing_stop(
        self,
        action: str,
        symbol: Optional[str] = None,
        entry_price: Optional[float] = None,
        initial_stop: Optional[float] = None,
        direction: Optional[str] = None,
        current_price: Optional[float] = None
    ) -> Dict:
        """
        Manage trailing stops for open positions.

        Purpose: Protect profits with dynamic trailing stops.

        Args:
            action: register, update, query, remove, or summary
            symbol: Stock symbol
            entry_price: Entry price (for register)
            initial_stop: Initial stop loss (for register)
            direction: LONG or SHORT (for register)
            current_price: Current price (for update)

        Returns:
            Dict with action result and stop information
        """
        action = action.lower()

        if action == "summary":
            return self.trailing_stop_manager.get_summary()

        if action == "register":
            if not all([symbol, entry_price, initial_stop, direction]):
                return {"error": "register requires symbol, entry_price, initial_stop, direction"}

            symbol = symbol.upper()
            direction = direction.upper()

            # Get ATR for the symbol
            try:
                df = await self._get_ensemble_data(symbol)
                if df is not None and len(df) >= 14:
                    df_copy = df.copy()
                    df_copy['tr'] = np.maximum(
                        df_copy['high'] - df_copy['low'],
                        np.maximum(
                            abs(df_copy['high'] - df_copy['close'].shift(1)),
                            abs(df_copy['low'] - df_copy['close'].shift(1))
                        )
                    )
                    atr = df_copy['tr'].tail(14).mean()
                else:
                    atr = entry_price * 0.02
            except Exception:
                atr = entry_price * 0.02

            position = self.trailing_stop_manager.register_position(
                symbol=symbol,
                entry_price=entry_price,
                initial_stop=initial_stop,
                direction=direction,
                atr=atr
            )

            return {
                "status": "registered",
                "position": position.to_dict(),
                "breakeven_at": f"{self.trailing_stop_manager.breakeven_threshold_pct}% gain",
                "profit_lock_at": f"{self.trailing_stop_manager.profit_lock_threshold_pct}% gain"
            }

        if action == "update":
            if not symbol:
                return {"error": "update requires symbol"}
            if not current_price:
                return {"error": "update requires current_price"}

            symbol = symbol.upper()
            update = self.trailing_stop_manager.update_stop(symbol, current_price)

            return {
                "status": "updated",
                "update": update.to_dict()
            }

        if action == "query":
            if not symbol:
                return {"error": "query requires symbol"}

            symbol = symbol.upper()
            position = self.trailing_stop_manager.get_position(symbol)

            if position:
                return {
                    "status": "found",
                    "position": position.to_dict()
                }
            else:
                return {
                    "status": "not_found",
                    "symbol": symbol
                }

        if action == "remove":
            if not symbol:
                return {"error": "remove requires symbol"}

            symbol = symbol.upper()
            removed = self.trailing_stop_manager.remove_position(symbol)

            return {
                "status": "removed" if removed else "not_found",
                "symbol": symbol
            }

        return {"error": f"Unknown action: {action}"}

    # =========================================================================
    # TOOL 18: check_correlation
    # =========================================================================

    async def check_correlation(
        self,
        symbol: str,
        existing_symbols: List[str]
    ) -> Dict:
        """
        Check if a new position would be too correlated with existing positions.

        Purpose: Avoid concentration risk from correlated positions.

        Args:
            symbol: Symbol to check
            existing_symbols: List of symbols currently in portfolio

        Returns:
            Dict with correlation analysis and recommendation
        """
        symbol = symbol.upper()
        existing_symbols = [s.upper() for s in existing_symbols]

        if not existing_symbols:
            return {
                "symbol": symbol,
                "recommendation": "PROCEED",
                "reason": "No existing positions to check correlation against",
                "correlations": []
            }

        # Get price data for all symbols
        all_symbols = [symbol] + existing_symbols
        prices = {}

        for sym in all_symbols:
            try:
                df = await self._get_ensemble_data(sym)
                if df is not None and len(df) > 20:
                    prices[sym] = df['close']
            except Exception:
                pass

        if symbol not in prices:
            return {
                "error": f"Could not get data for {symbol}",
                "symbol": symbol
            }

        # Calculate correlations
        correlations = []
        max_correlation = 0.0
        highly_correlated_with = []

        for existing in existing_symbols:
            if existing in prices:
                # Calculate returns
                returns = pd.DataFrame({
                    symbol: np.log(prices[symbol] / prices[symbol].shift(1)),
                    existing: np.log(prices[existing] / prices[existing].shift(1))
                }).dropna()

                if len(returns) > 10:
                    corr = returns[symbol].corr(returns[existing])

                    correlations.append({
                        "symbol": existing,
                        "correlation": round(corr, 4),
                        "classification": self._classify_correlation(corr)
                    })

                    if abs(corr) > abs(max_correlation):
                        max_correlation = corr

                    if abs(corr) > 0.7:
                        highly_correlated_with.append(existing)

        # Make recommendation
        if abs(max_correlation) > 0.8:
            recommendation = "AVOID"
            reason = f"Very high correlation ({max_correlation:.2f}) with {highly_correlated_with}"
        elif abs(max_correlation) > 0.7:
            recommendation = "CAUTION"
            reason = f"High correlation ({max_correlation:.2f}) with {highly_correlated_with} - reduce position size"
        elif abs(max_correlation) > 0.5:
            recommendation = "PROCEED_REDUCED"
            reason = f"Moderate correlation ({max_correlation:.2f}) - consider smaller position"
        else:
            recommendation = "PROCEED"
            reason = f"Low correlation ({max_correlation:.2f}) - good diversification"

        return {
            "symbol": symbol,
            "recommendation": recommendation,
            "reason": reason,
            "max_correlation": round(max_correlation, 4),
            "highly_correlated_with": highly_correlated_with,
            "correlations": correlations,
            "diversification_impact": self._assess_diversification_impact(max_correlation)
        }

    def _classify_correlation(self, corr: float) -> str:
        """Classify correlation strength."""
        if corr > 0.7:
            return "strong_positive"
        elif corr > 0.3:
            return "moderate_positive"
        elif corr > -0.3:
            return "uncorrelated"
        elif corr > -0.7:
            return "moderate_negative"
        return "strong_negative"

    def _assess_diversification_impact(self, max_corr: float) -> str:
        """Assess impact on portfolio diversification."""
        if abs(max_corr) > 0.8:
            return "POOR - essentially adding to existing position"
        elif abs(max_corr) > 0.6:
            return "FAIR - limited diversification benefit"
        elif abs(max_corr) > 0.3:
            return "GOOD - provides some diversification"
        else:
            return "EXCELLENT - strong diversification benefit"

    # =========================================================================
    # TOOL 19: get_volatility_forecast
    # =========================================================================

    async def get_volatility_forecast(
        self,
        symbol: str,
        horizon: int = 5,
        include_cone: bool = False
    ) -> Dict:
        """
        Get comprehensive volatility analysis and forecast.

        Uses 7 volatility estimators:
        1. Close-to-Close: Standard historical volatility
        2. Parkinson: High-Low range (5x more efficient)
        3. Garman-Klass: OHLC (most efficient for no-drift)
        4. Rogers-Satchell: Works with trending markets
        5. Yang-Zhang: Handles overnight jumps (most robust)
        6. EWMA: Exponentially weighted (reactive)
        7. GARCH: Volatility clustering aware

        Args:
            symbol: Symbol to analyze
            horizon: Forecast horizon in days (1-30)
            include_cone: Include full volatility cone

        Returns:
            Dict with volatility metrics, forecast, and trading guidance
        """
        symbol = symbol.upper()

        # Get market data
        try:
            df = await self._get_ensemble_data(symbol)
        except Exception as e:
            return {
                "error": f"Failed to get data for {symbol}: {str(e)}",
                "symbol": symbol
            }

        if df is None or len(df) < 30:
            return {
                "error": "Insufficient data for volatility analysis (need 30+ bars)",
                "symbol": symbol
            }

        # Calculate all volatility estimators
        metrics = self.volatility_estimator.calculate_all(df, symbol, window=20)

        # Get forecast
        forecast = self.volatility_estimator.forecast(
            df, symbol, horizon=horizon, method="ewma"
        )

        # Calculate volatility ratio (short/long term)
        vol_ratio = self.volatility_estimator.volatility_ratio(
            df, short_window=5, long_window=20
        )

        # Calculate clustering (ARCH effects)
        clustering = self.volatility_estimator.volatility_clustering(df)

        # Build result
        result = {
            "symbol": symbol,
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "volatility": {
                "yang_zhang": round(metrics.yang_zhang * 100, 2),  # Most robust
                "ewma": round(metrics.ewma * 100, 2),  # Most reactive
                "average": round(metrics.average * 100, 2),
                "median": round(metrics.median * 100, 2),
                "range": [round(metrics.range[0] * 100, 2), round(metrics.range[1] * 100, 2)]
            },
            "forecast": {
                "horizon_days": forecast.horizon,
                "volatility_pct": round(forecast.forecast * 100, 2),
                "lower_bound_pct": round(forecast.lower_bound * 100, 2),
                "upper_bound_pct": round(forecast.upper_bound * 100, 2),
                "uncertainty": round(forecast.uncertainty_ratio * 100, 1)
            },
            "analysis": {
                "vol_ratio_5_20": round(vol_ratio, 2),
                "is_expanding": vol_ratio > 1.0,
                "is_contracting": vol_ratio < 1.0,
                "clustering_score": clustering["clustering_score"],
                "high_vol_days_pct": round(
                    clustering["high_vol_days"] / max(clustering["total_days"], 1) * 100, 1
                )
            }
        }

        # Determine volatility regime and recommendations
        avg_vol = metrics.average * 100  # Convert to percentage
        if avg_vol < 15:
            vol_regime = "LOW"
            position_adj = 1.2
            recommendations = [
                "LOW VOLATILITY: Consider larger position sizes",
                "Breakout may be imminent - watch for volume expansion",
                "Options are cheap - consider buying straddles/strangles"
            ]
        elif avg_vol < 25:
            vol_regime = "NORMAL"
            position_adj = 1.0
            recommendations = [
                "NORMAL VOLATILITY: Standard position sizing appropriate",
                "Regular stop distances work well"
            ]
        elif avg_vol < 40:
            vol_regime = "HIGH"
            position_adj = 0.7
            recommendations = [
                "HIGH VOLATILITY: Reduce position size by 30%",
                "Widen stops to avoid whipsaws",
                "Options are expensive - consider selling premium"
            ]
        else:
            vol_regime = "EXTREME"
            position_adj = 0.5
            recommendations = [
                "EXTREME VOLATILITY: Reduce position size by 50% or sit out",
                "Wide stops essential - expect large swings",
                "Consider hedging existing positions"
            ]

        result["regime"] = {
            "level": vol_regime,
            "position_size_adjustment": position_adj,
            "recommendations": recommendations
        }

        # Add volatility cone if requested
        if include_cone:
            cone = self.volatility_estimator.volatility_cone(
                df, symbol, windows=[5, 10, 20, 30, 60]
            )
            result["cone"] = {}
            for window in cone.windows:
                if window in cone.current:
                    percentile = cone.get_percentile_rank(window)
                    result["cone"][f"{window}d"] = {
                        "current": round(cone.current.get(window, 0) * 100, 2),
                        "percentile": round(percentile, 1) if percentile else None,
                        "is_elevated": cone.is_elevated(window),
                        "is_compressed": cone.is_compressed(window)
                    }

        # Add trading signal based on volatility
        if vol_ratio > 1.5 and vol_regime in ["LOW", "NORMAL"]:
            result["vol_signal"] = "EXPANSION - volatility breaking out, expect big move"
        elif vol_ratio < 0.7 and vol_regime in ["HIGH", "EXTREME"]:
            result["vol_signal"] = "CONTRACTION - volatility falling, expect trend continuation"
        else:
            result["vol_signal"] = "STABLE - no significant volatility change"

        return result

    # =========================================================================
    # TOOL 20: detect_chart_patterns
    # =========================================================================

    async def detect_chart_patterns(
        self,
        symbol: str,
        lookback_bars: int = 100,
        pattern_types: Optional[List[str]] = None
    ) -> Dict:
        """
        Detect chart patterns in price data.

        Identifies reversal and continuation patterns:
        - Reversal: double top/bottom, head & shoulders, triple top/bottom
        - Continuation: triangles, wedges, flags, channels

        Args:
            symbol: Symbol to scan
            lookback_bars: Number of bars to analyze
            pattern_types: Optional filter for specific patterns

        Returns:
            Dict with detected patterns, targets, and trading signals
        """
        symbol = symbol.upper()

        # Get market data
        try:
            df = await self._get_ensemble_data(symbol)
        except Exception as e:
            return {
                "error": f"Failed to get data for {symbol}: {str(e)}",
                "symbol": symbol
            }

        if df is None or len(df) < lookback_bars:
            return {
                "error": f"Insufficient data ({len(df) if df is not None else 0} bars, need {lookback_bars})",
                "symbol": symbol
            }

        # Use the last N bars
        df = df.tail(lookback_bars).copy()

        # Get price arrays
        highs = df['high'].values
        lows = df['low'].values
        closes = df['close'].values
        current_price = closes[-1]

        # Create scanner and scan for patterns
        from src.patterns import PatternScanner
        scanner = PatternScanner(pivot_lookback=5, price_tolerance=0.02)
        patterns = scanner.scan(highs, lows, closes)

        # Filter by pattern types if specified
        if pattern_types:
            pattern_types_lower = [pt.lower() for pt in pattern_types]
            patterns = [p for p in patterns if p.pattern_type.value in pattern_types_lower]

        result = {
            "symbol": symbol,
            "current_price": round(current_price, 2),
            "bars_analyzed": lookback_bars,
            "patterns_found": len(patterns),
            "bullish_patterns": [],
            "bearish_patterns": [],
            "trading_signal": "NEUTRAL"
        }

        best_bullish = None
        best_bearish = None

        for pattern in patterns:
            pattern_info = {
                "type": pattern.pattern_type.value,
                "status": pattern.status.value,
                "confidence": round(pattern.confidence * 100, 1),
                "neckline": round(pattern.neckline, 2) if pattern.neckline else None,
                "target": round(pattern.target_price, 2) if pattern.target_price else None,
                "stop": round(pattern.stop_price, 2) if pattern.stop_price else None
            }

            # Calculate risk/reward
            if pattern.target_price and pattern.stop_price:
                if pattern.direction.value == "bullish":
                    risk = current_price - pattern.stop_price
                    reward = pattern.target_price - current_price
                else:
                    risk = pattern.stop_price - current_price
                    reward = current_price - pattern.target_price

                if risk > 0:
                    pattern_info["risk_reward"] = round(reward / risk, 2)

            if pattern.direction.value == "bullish":
                result["bullish_patterns"].append(pattern_info)
                if not best_bullish or pattern.confidence > best_bullish.confidence:
                    best_bullish = pattern
            else:
                result["bearish_patterns"].append(pattern_info)
                if not best_bearish or pattern.confidence > best_bearish.confidence:
                    best_bearish = pattern

        # Generate trading signal
        if best_bullish and best_bullish.status.value == "confirmed":
            if best_bullish.confidence >= 0.7:
                result["trading_signal"] = "STRONG_BUY"
            else:
                result["trading_signal"] = "BUY"
        elif best_bearish and best_bearish.status.value == "confirmed":
            if best_bearish.confidence >= 0.7:
                result["trading_signal"] = "STRONG_SELL"
            else:
                result["trading_signal"] = "SELL"
        elif best_bullish and best_bullish.status.value == "forming":
            result["trading_signal"] = "WATCH_BULLISH"
        elif best_bearish and best_bearish.status.value == "forming":
            result["trading_signal"] = "WATCH_BEARISH"

        # Add best pattern details
        if best_bullish:
            result["best_bullish"] = {
                "type": best_bullish.pattern_type.value,
                "confidence": round(best_bullish.confidence * 100, 1),
                "target": round(best_bullish.target_price, 2) if best_bullish.target_price else None,
                "stop": round(best_bullish.stop_price, 2) if best_bullish.stop_price else None,
                "status": best_bullish.status.value
            }

        if best_bearish:
            result["best_bearish"] = {
                "type": best_bearish.pattern_type.value,
                "confidence": round(best_bearish.confidence * 100, 1),
                "target": round(best_bearish.target_price, 2) if best_bearish.target_price else None,
                "stop": round(best_bearish.stop_price, 2) if best_bearish.stop_price else None,
                "status": best_bearish.status.value
            }

        # Add trading guidance
        if result["trading_signal"] in ["STRONG_BUY", "BUY"]:
            result["guidance"] = f"Bullish pattern detected. Target: ${best_bullish.target_price:.2f}, Stop: ${best_bullish.stop_price:.2f}"
        elif result["trading_signal"] in ["STRONG_SELL", "SELL"]:
            result["guidance"] = f"Bearish pattern detected. Target: ${best_bearish.target_price:.2f}, Stop: ${best_bearish.stop_price:.2f}"
        elif result["trading_signal"] == "WATCH_BULLISH":
            result["guidance"] = f"Bullish pattern forming. Watch for breakout above ${best_bullish.neckline:.2f}" if best_bullish.neckline else "Bullish pattern forming"
        elif result["trading_signal"] == "WATCH_BEARISH":
            result["guidance"] = f"Bearish pattern forming. Watch for breakdown below ${best_bearish.neckline:.2f}" if best_bearish.neckline else "Bearish pattern forming"
        else:
            result["guidance"] = "No significant patterns detected"

        return result

    # =========================================================================
    # TOOL 21: get_trade_quality_score
    # =========================================================================

    async def get_trade_quality_score(
        self,
        symbol: str,
        direction: str,
        existing_positions: Optional[List[str]] = None
    ) -> Dict:
        """
        Get comprehensive trade quality score combining all analysis.

        This is the MASTER tool that runs all checks and returns:
        - Overall quality score (0-100)
        - Component scores for each factor
        - Final recommendation (TRADE/REDUCE/SKIP)
        - Suggested entry, stop, target
        - Optimal position size

        Args:
            symbol: Symbol to analyze
            direction: LONG or SHORT
            existing_positions: Current portfolio symbols

        Returns:
            Dict with score, recommendation, and trade parameters
        """
        symbol = symbol.upper()
        direction = direction.upper()
        existing_positions = existing_positions or []

        result = {
            "symbol": symbol,
            "direction": direction,
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "components": {},
            "quality_score": 0,
            "recommendation": "SKIP",
            "trade_params": {}
        }

        # Get market data
        try:
            df = await self._get_ensemble_data(symbol)
        except Exception as e:
            result["error"] = f"Failed to get data: {str(e)}"
            return result

        if df is None or len(df) < 50:
            result["error"] = "Insufficient data for analysis"
            return result

        current_price = df['close'].iloc[-1]
        result["current_price"] = round(current_price, 2)

        scores = {}
        weights = {
            "ensemble": 25,      # 25% weight
            "regime": 15,        # 15% weight
            "volatility": 10,    # 10% weight
            "timeframe": 20,     # 20% weight
            "levels": 15,        # 15% weight
            "patterns": 10,      # 10% weight
            "correlation": 5     # 5% weight
        }

        # 1. ENSEMBLE SIGNAL (25%)
        try:
            ensemble_result = await self.get_ensemble_signal(symbol)
            if "error" not in ensemble_result:
                ensemble_dir = ensemble_result.get("direction", "NEUTRAL")
                confidence = ensemble_result.get("confidence", 50)
                consensus = ensemble_result.get("consensus_score", 50)

                # Score: direction match + confidence + consensus
                if (direction == "LONG" and ensemble_dir == "LONG") or \
                   (direction == "SHORT" and ensemble_dir == "SHORT"):
                    dir_score = 40
                elif ensemble_dir == "NEUTRAL":
                    dir_score = 20
                else:
                    dir_score = 0

                scores["ensemble"] = min(100, dir_score + confidence * 0.3 + consensus * 0.3)
                result["components"]["ensemble"] = {
                    "score": round(scores["ensemble"], 1),
                    "signal": ensemble_dir,
                    "confidence": confidence,
                    "consensus": consensus
                }
            else:
                scores["ensemble"] = 50
        except Exception:
            scores["ensemble"] = 50

        # 2. MARKET REGIME (15%)
        try:
            regime_result = await self.get_market_regime(symbol)
            if "error" not in regime_result:
                trend = regime_result.get("trend", {}).get("regime", "SIDEWAYS")
                vol_regime = regime_result.get("volatility", {}).get("regime", "NORMAL")

                # Score trend alignment
                if direction == "LONG":
                    if trend in ["STRONG_BULLISH", "BULLISH"]:
                        trend_score = 100
                    elif trend == "SIDEWAYS":
                        trend_score = 50
                    else:
                        trend_score = 20
                else:  # SHORT
                    if trend in ["STRONG_BEARISH", "BEARISH"]:
                        trend_score = 100
                    elif trend == "SIDEWAYS":
                        trend_score = 50
                    else:
                        trend_score = 20

                # Penalize extreme volatility
                vol_penalty = {"LOW": 0, "NORMAL": 0, "HIGH": 15, "EXTREME": 30}.get(vol_regime, 0)
                scores["regime"] = max(0, trend_score - vol_penalty)
                result["components"]["regime"] = {
                    "score": round(scores["regime"], 1),
                    "trend": trend,
                    "volatility": vol_regime
                }
            else:
                scores["regime"] = 50
        except Exception:
            scores["regime"] = 50

        # 3. VOLATILITY (10%)
        try:
            vol_result = await self.get_volatility_forecast(symbol)
            if "error" not in vol_result:
                vol_regime = vol_result.get("regime", {}).get("level", "NORMAL")
                position_adj = vol_result.get("regime", {}).get("position_size_adjustment", 1.0)

                # Lower vol = higher score (easier to trade)
                vol_score = {"LOW": 90, "NORMAL": 80, "HIGH": 50, "EXTREME": 20}.get(vol_regime, 60)
                scores["volatility"] = vol_score
                result["components"]["volatility"] = {
                    "score": round(vol_score, 1),
                    "regime": vol_regime,
                    "size_adjustment": position_adj
                }
                result["trade_params"]["vol_size_adj"] = position_adj
            else:
                scores["volatility"] = 60
        except Exception:
            scores["volatility"] = 60

        # 4. TIMEFRAME ALIGNMENT (20%)
        try:
            tf_result = await self.get_timeframe_alignment(symbol, direction)
            if "error" not in tf_result:
                alignment_score = tf_result.get("alignment_score", 50)
                tf_action = tf_result.get("trade_filter", {}).get("action", "CAUTION")
                tf_size_adj = tf_result.get("trade_filter", {}).get("size_adjustment", 1.0)

                scores["timeframe"] = alignment_score
                result["components"]["timeframe"] = {
                    "score": round(alignment_score, 1),
                    "action": tf_action,
                    "size_adjustment": tf_size_adj
                }
                result["trade_params"]["tf_size_adj"] = tf_size_adj
            else:
                scores["timeframe"] = 50
        except Exception:
            scores["timeframe"] = 50

        # 5. SUPPORT/RESISTANCE LEVELS (15%)
        try:
            levels_result = await self.get_key_levels(symbol, direction)
            if "error" not in levels_result:
                entry_quality = levels_result.get("entry_quality", {})
                quality_score = entry_quality.get("score", 50)
                quality_rating = entry_quality.get("quality", "FAIR")

                scores["levels"] = quality_score
                result["components"]["levels"] = {
                    "score": round(quality_score, 1),
                    "quality": quality_rating,
                    "position_in_range": levels_result.get("position_in_range")
                }

                # Get suggested stop/target
                if entry_quality.get("suggested_stop"):
                    result["trade_params"]["stop"] = entry_quality["suggested_stop"]
                if entry_quality.get("suggested_target"):
                    result["trade_params"]["target"] = entry_quality["suggested_target"]
            else:
                scores["levels"] = 50
        except Exception:
            scores["levels"] = 50

        # 6. CHART PATTERNS (10%)
        try:
            pattern_result = await self.detect_chart_patterns(symbol)
            if "error" not in pattern_result:
                signal = pattern_result.get("trading_signal", "NEUTRAL")

                # Score based on pattern signal alignment
                if direction == "LONG":
                    if signal in ["STRONG_BUY", "BUY"]:
                        pattern_score = 100
                    elif signal == "WATCH_BULLISH":
                        pattern_score = 70
                    elif signal == "NEUTRAL":
                        pattern_score = 50
                    else:
                        pattern_score = 20
                else:  # SHORT
                    if signal in ["STRONG_SELL", "SELL"]:
                        pattern_score = 100
                    elif signal == "WATCH_BEARISH":
                        pattern_score = 70
                    elif signal == "NEUTRAL":
                        pattern_score = 50
                    else:
                        pattern_score = 20

                scores["patterns"] = pattern_score
                result["components"]["patterns"] = {
                    "score": round(pattern_score, 1),
                    "signal": signal,
                    "patterns_found": pattern_result.get("patterns_found", 0)
                }

                # Use pattern target/stop if available and better
                best_pattern = pattern_result.get("best_bullish" if direction == "LONG" else "best_bearish")
                if best_pattern:
                    if best_pattern.get("target") and "target" not in result["trade_params"]:
                        result["trade_params"]["target"] = best_pattern["target"]
                    if best_pattern.get("stop") and "stop" not in result["trade_params"]:
                        result["trade_params"]["stop"] = best_pattern["stop"]
            else:
                scores["patterns"] = 50
        except Exception:
            scores["patterns"] = 50

        # 7. CORRELATION (5%)
        if existing_positions:
            try:
                corr_result = await self.check_correlation(symbol, existing_positions)
                if "error" not in corr_result:
                    recommendation = corr_result.get("recommendation", "PROCEED")
                    corr_scores = {"PROCEED": 100, "PROCEED_REDUCED": 70, "CAUTION": 40, "AVOID": 10}
                    scores["correlation"] = corr_scores.get(recommendation, 50)
                    result["components"]["correlation"] = {
                        "score": scores["correlation"],
                        "recommendation": recommendation,
                        "max_correlation": corr_result.get("max_correlation")
                    }
                else:
                    scores["correlation"] = 80
            except Exception:
                scores["correlation"] = 80
        else:
            scores["correlation"] = 100  # No positions = no correlation risk
            result["components"]["correlation"] = {"score": 100, "note": "No existing positions"}

        # Calculate weighted total score
        total_score = sum(scores[k] * weights[k] / 100 for k in weights)
        result["quality_score"] = round(total_score, 1)

        # Determine recommendation
        if total_score >= 75:
            result["recommendation"] = "TRADE"
            result["recommendation_detail"] = "High quality setup - full position size"
        elif total_score >= 55:
            result["recommendation"] = "REDUCE"
            result["recommendation_detail"] = "Moderate quality - reduce position size 50%"
        else:
            result["recommendation"] = "SKIP"
            result["recommendation_detail"] = "Low quality setup - do not trade"

        # Calculate final position size adjustment
        vol_adj = result["trade_params"].get("vol_size_adj", 1.0)
        tf_adj = result["trade_params"].get("tf_size_adj", 1.0)
        quality_adj = 1.0 if result["recommendation"] == "TRADE" else (0.5 if result["recommendation"] == "REDUCE" else 0)

        result["trade_params"]["final_size_multiplier"] = round(vol_adj * tf_adj * quality_adj, 2)
        result["trade_params"]["entry"] = current_price

        # Set default stop if not calculated
        if "stop" not in result["trade_params"]:
            atr = df['close'].diff().abs().rolling(14).mean().iloc[-1]
            if direction == "LONG":
                result["trade_params"]["stop"] = round(current_price - 2 * atr, 2)
            else:
                result["trade_params"]["stop"] = round(current_price + 2 * atr, 2)

        # Set default target if not calculated
        if "target" not in result["trade_params"]:
            risk = abs(current_price - result["trade_params"]["stop"])
            if direction == "LONG":
                result["trade_params"]["target"] = round(current_price + 2 * risk, 2)
            else:
                result["trade_params"]["target"] = round(current_price - 2 * risk, 2)

        # Calculate risk/reward
        entry = result["trade_params"]["entry"]
        stop = result["trade_params"]["stop"]
        target = result["trade_params"]["target"]
        risk = abs(entry - stop)
        reward = abs(target - entry)
        result["trade_params"]["risk_reward"] = round(reward / risk, 2) if risk > 0 else 0

        return result

    # =========================================================================
    # TOOL 22: get_market_breadth
    # =========================================================================

    async def get_market_breadth(
        self,
        symbols: Optional[List[str]] = None,
        lookback_days: int = 20
    ) -> Dict:
        """
        Analyze market breadth indicators for overall market health.

        Uses advance/decline data, McClellan Oscillator, and percentage
        above moving averages to assess market internals.

        Args:
            symbols: List of symbols to analyze (default: session symbols)
            lookback_days: Number of days to analyze (default: 20)

        Returns:
            Dict with breadth indicators, composite signal, and recommendations
        """
        # Use session symbols if not provided
        if not symbols:
            symbols = list(self.positions.keys()) if self.positions else ["SPY", "QQQ", "IWM"]

        # Reset breadth analyzer for fresh calculation
        self.breadth_analyzer.reset()

        # Analyze each symbol and aggregate breadth data
        advances = 0
        declines = 0
        unchanged = 0
        above_ma50 = 0
        above_ma200 = 0
        total_symbols = 0

        symbol_details = []

        for symbol in symbols[:50]:  # Limit to 50 symbols for efficiency
            try:
                df = await self._get_price_data(symbol, days=lookback_days + 200)
                if df is None or len(df) < lookback_days:
                    continue

                total_symbols += 1
                current_price = df['close'].iloc[-1]
                prev_price = df['close'].iloc[-2] if len(df) > 1 else current_price

                # Track advances/declines
                change_pct = ((current_price - prev_price) / prev_price) * 100 if prev_price > 0 else 0

                if change_pct > 0.1:  # More than 0.1% up
                    advances += 1
                    status = "advancing"
                elif change_pct < -0.1:  # More than 0.1% down
                    declines += 1
                    status = "declining"
                else:
                    unchanged += 1
                    status = "unchanged"

                # Check above moving averages
                if len(df) >= 50:
                    ma50 = df['close'].rolling(50).mean().iloc[-1]
                    if current_price > ma50:
                        above_ma50 += 1
                    is_above_50 = current_price > ma50
                else:
                    is_above_50 = None

                if len(df) >= 200:
                    ma200 = df['close'].rolling(200).mean().iloc[-1]
                    if current_price > ma200:
                        above_ma200 += 1
                    is_above_200 = current_price > ma200
                else:
                    is_above_200 = None

                symbol_details.append({
                    "symbol": symbol,
                    "status": status,
                    "change_pct": round(change_pct, 2),
                    "above_ma50": is_above_50,
                    "above_ma200": is_above_200
                })

                # Add price for divergence detection
                self.breadth_analyzer.add_price(current_price)

            except Exception as e:
                logger.warning(f"Error analyzing {symbol} for breadth: {e}")
                continue

        if total_symbols == 0:
            return {
                "error": "No symbols could be analyzed",
                "symbols_requested": len(symbols)
            }

        # Update breadth analyzer with aggregated data
        self.breadth_analyzer.update_advance_decline(
            advances=advances,
            declines=declines,
            unchanged=unchanged
        )

        self.breadth_analyzer.update_percent_above_ma(
            total_stocks=total_symbols,
            above_ma50=above_ma50,
            above_ma200=above_ma200
        )

        # Get composite signal
        composite_signal = self.breadth_analyzer.get_composite_signal()

        # Calculate additional metrics
        ad_ratio = advances / (advances + declines) if (advances + declines) > 0 else 0.5
        pct_above_50 = (above_ma50 / total_symbols) * 100 if total_symbols > 0 else 50
        pct_above_200 = (above_ma200 / total_symbols) * 100 if total_symbols > 0 else 50

        # Get McClellan data
        mcclellan_osc = 0
        mcclellan_sum = 0
        if self.breadth_analyzer.mcclellan.history:
            latest = self.breadth_analyzer.mcclellan.history[-1]
            mcclellan_osc = latest["oscillator"]
            mcclellan_sum = latest["summation"]

        # Check for divergence
        divergence = self.breadth_analyzer.detect_divergence(lookback=min(lookback_days, len(self.breadth_analyzer.price_history)))

        # Generate recommendation
        signal_value = composite_signal.value
        if signal_value in ["strong_bullish", "bullish"]:
            breadth_recommendation = "BULLISH"
            trade_bias = "LONG"
            position_adj = 1.0 if signal_value == "strong_bullish" else 0.8
        elif signal_value in ["strong_bearish", "bearish"]:
            breadth_recommendation = "BEARISH"
            trade_bias = "SHORT"
            position_adj = 1.0 if signal_value == "strong_bearish" else 0.8
        else:
            breadth_recommendation = "NEUTRAL"
            trade_bias = "NEUTRAL"
            position_adj = 0.7

        # Adjust for divergence
        divergence_warning = None
        if divergence:
            divergence_warning = {
                "type": divergence.divergence_type.value,
                "strength": round(divergence.strength, 2),
                "price_trend": divergence.price_trend,
                "breadth_trend": divergence.breadth_trend
            }
            # Divergence suggests caution
            position_adj *= 0.7

        result = {
            "timestamp": datetime.now().isoformat(),
            "symbols_analyzed": total_symbols,

            # Core breadth metrics
            "advance_decline": {
                "advances": advances,
                "declines": declines,
                "unchanged": unchanged,
                "ad_ratio": round(ad_ratio, 4),
                "net_advances": advances - declines
            },

            # McClellan indicators
            "mcclellan": {
                "oscillator": round(mcclellan_osc, 2),
                "summation_index": round(mcclellan_sum, 2),
                "signal": self.breadth_analyzer.mcclellan.get_oscillator_signal().value,
                "is_overbought": self.breadth_analyzer.mcclellan.is_overbought(),
                "is_oversold": self.breadth_analyzer.mcclellan.is_oversold()
            },

            # Moving average percentages
            "percent_above_ma": {
                "above_ma50": round(pct_above_50, 1),
                "above_ma200": round(pct_above_200, 1)
            },

            # Breadth thrust
            "breadth_thrust": round(self.breadth_analyzer.ad_calculator.get_thrust(), 4),

            # Composite signal
            "composite_signal": signal_value,

            # Trading implications
            "recommendation": breadth_recommendation,
            "trade_bias": trade_bias,
            "position_size_adjustment": round(position_adj, 2),

            # Divergence warning
            "divergence": divergence_warning,

            # Top movers
            "top_advancers": sorted(
                [s for s in symbol_details if s["status"] == "advancing"],
                key=lambda x: x["change_pct"],
                reverse=True
            )[:5],
            "top_decliners": sorted(
                [s for s in symbol_details if s["status"] == "declining"],
                key=lambda x: x["change_pct"]
            )[:5]
        }

        return result

    # =========================================================================
    # TOOL 23: get_seasonality_analysis
    # =========================================================================

    async def get_seasonality_analysis(
        self,
        symbol: str,
        lookback_years: int = 5
    ) -> Dict:
        """
        Analyze seasonal calendar patterns for trading edges.

        Detects statistically significant patterns:
        - Day-of-week effects (Monday effect, Friday effect)
        - Month-of-year effects (January effect, Sell in May)
        - Turn-of-month effects
        - Holiday effects

        Args:
            symbol: Symbol to analyze
            lookback_years: Years of history to analyze (default: 5)

        Returns:
            Dict with seasonal patterns and trading strategies
        """
        # Get historical data
        lookback_days = lookback_years * 252  # Trading days per year
        df = await self._get_price_data(symbol, days=lookback_days)

        if df is None or len(df) < 252:
            return {
                "error": f"Insufficient data for {symbol}",
                "required_days": 252,
                "available_days": len(df) if df is not None else 0
            }

        # Create price series with DatetimeIndex
        prices = pd.Series(df['close'].values, index=pd.to_datetime(df.index))

        # Run full seasonality analysis
        report = self.seasonality_analyzer.full_analysis(prices, symbol=symbol)

        # Get current context
        now = datetime.now()
        current_day = now.strftime('%A').upper()
        current_month = now.strftime('%B').upper()
        day_of_month = now.day
        days_in_month = (datetime(now.year, now.month % 12 + 1, 1) - timedelta(days=1)).day if now.month < 12 else 31

        # Find current day pattern
        current_day_pattern = None
        for p in report.day_of_week_patterns:
            if p.day.name == current_day:
                current_day_pattern = p.to_dict()
                break

        # Find current month pattern
        current_month_pattern = None
        for p in report.month_of_year_patterns:
            if p.month.name == current_month:
                current_month_pattern = p.to_dict()
                break

        # Determine turn-of-month status
        is_turn_of_month = day_of_month <= 3 or day_of_month >= days_in_month - 2
        tom_active = False
        if report.turn_of_month and report.turn_of_month.is_significant:
            tom_active = is_turn_of_month

        # Calculate today's seasonal bias
        bias_score = 50  # Neutral baseline
        bias_factors = []

        if current_day_pattern and current_day_pattern.get('is_significant'):
            day_return = current_day_pattern['mean_return']
            if day_return > 0.05:
                bias_score += 15
                bias_factors.append(f"{current_day}: Strong bullish ({day_return:.2f}%)")
            elif day_return > 0:
                bias_score += 8
                bias_factors.append(f"{current_day}: Mild bullish ({day_return:.2f}%)")
            elif day_return < -0.05:
                bias_score -= 15
                bias_factors.append(f"{current_day}: Strong bearish ({day_return:.2f}%)")
            else:
                bias_score -= 8
                bias_factors.append(f"{current_day}: Mild bearish ({day_return:.2f}%)")

        if current_month_pattern and current_month_pattern.get('is_significant'):
            month_return = current_month_pattern['mean_return']
            if month_return > 0.5:
                bias_score += 20
                bias_factors.append(f"{current_month}: Strong bullish ({month_return:.2f}%)")
            elif month_return > 0:
                bias_score += 10
                bias_factors.append(f"{current_month}: Mild bullish ({month_return:.2f}%)")
            elif month_return < -0.5:
                bias_score -= 20
                bias_factors.append(f"{current_month}: Strong bearish ({month_return:.2f}%)")
            else:
                bias_score -= 10
                bias_factors.append(f"{current_month}: Mild bearish ({month_return:.2f}%)")

        if tom_active and report.turn_of_month:
            tom_return = report.turn_of_month.last_n_days_return + report.turn_of_month.first_n_days_return
            if tom_return > 0:
                bias_score += 10
                bias_factors.append(f"Turn of month: Bullish ({tom_return*100:.2f}%)")

        # Clamp bias score
        bias_score = max(0, min(100, bias_score))

        # Determine recommendation
        if bias_score >= 65:
            recommendation = "BULLISH"
            trade_bias = "LONG"
            position_adj = 1.1
        elif bias_score <= 35:
            recommendation = "BEARISH"
            trade_bias = "SHORT"
            position_adj = 1.1
        else:
            recommendation = "NEUTRAL"
            trade_bias = "NEUTRAL"
            position_adj = 1.0

        # Get best day and month for trading
        best_day = max(report.day_of_week_patterns, key=lambda p: p.mean_return) if report.day_of_week_patterns else None
        worst_day = min(report.day_of_week_patterns, key=lambda p: p.mean_return) if report.day_of_week_patterns else None
        best_month = max(report.month_of_year_patterns, key=lambda p: p.mean_return) if report.month_of_year_patterns else None
        worst_month = min(report.month_of_year_patterns, key=lambda p: p.mean_return) if report.month_of_year_patterns else None

        result = {
            "symbol": symbol,
            "analysis_period_years": lookback_years,
            "data_points": len(prices),

            # Current context
            "current_context": {
                "day": current_day,
                "month": current_month,
                "day_of_month": day_of_month,
                "is_turn_of_month": is_turn_of_month
            },

            # Today's seasonal bias
            "todays_bias": {
                "score": bias_score,
                "recommendation": recommendation,
                "trade_bias": trade_bias,
                "position_adjustment": round(position_adj, 2),
                "factors": bias_factors
            },

            # Day of week patterns
            "day_of_week": {
                "best_day": best_day.to_dict() if best_day else None,
                "worst_day": worst_day.to_dict() if worst_day else None,
                "current_day_pattern": current_day_pattern,
                "all_patterns": [p.to_dict() for p in report.day_of_week_patterns]
            },

            # Month of year patterns
            "month_of_year": {
                "best_month": best_month.to_dict() if best_month else None,
                "worst_month": worst_month.to_dict() if worst_month else None,
                "current_month_pattern": current_month_pattern,
                "significant_months": [p.to_dict() for p in report.month_of_year_patterns if p.is_significant]
            },

            # Turn of month
            "turn_of_month": {
                "is_active": tom_active,
                "effect": report.turn_of_month.to_dict() if report.turn_of_month else None
            },

            # Strongest patterns
            "strongest_patterns": report.strongest_patterns[:5],

            # Generated strategies
            "strategies": [s.to_dict() for s in report.strategies]
        }

        return result

    # =========================================================================
    # TOOL 24: get_sector_rotation
    # =========================================================================

    async def get_sector_rotation(
        self,
        benchmark: str = "SPY",
        top_n: int = 3
    ) -> Dict:
        """
        Analyze sector performance and rotation patterns.

        Tracks all 11 GICS sectors relative to benchmark for
        tactical allocation decisions.

        Args:
            benchmark: Benchmark symbol (default: SPY)
            top_n: Number of top/bottom sectors to highlight

        Returns:
            Dict with sector rankings, rotation momentum, and recommendations
        """
        # Define sector ETFs
        sectors = {
            "XLK": "Technology",
            "XLV": "Healthcare",
            "XLF": "Financials",
            "XLY": "Consumer Discretionary",
            "XLP": "Consumer Staples",
            "XLE": "Energy",
            "XLB": "Materials",
            "XLI": "Industrials",
            "XLU": "Utilities",
            "XLRE": "Real Estate",
            "XLC": "Communication"
        }

        # Get benchmark price
        benchmark_df = await self._get_price_data(benchmark, days=65)
        if benchmark_df is None or len(benchmark_df) < 60:
            return {"error": f"Insufficient benchmark data for {benchmark}"}

        benchmark_price = benchmark_df['close'].iloc[-1]
        benchmark_return_20d = (benchmark_df['close'].iloc[-1] / benchmark_df['close'].iloc[-20] - 1) * 100

        # Analyze each sector
        sector_data = []
        sector_prices = {}
        sector_returns = {}

        for symbol, name in sectors.items():
            try:
                df = await self._get_price_data(symbol, days=65)
                if df is None or len(df) < 60:
                    continue

                current_price = df['close'].iloc[-1]
                sector_prices[symbol] = current_price

                # Calculate returns for different periods
                returns_1d = (df['close'].iloc[-1] / df['close'].iloc[-2] - 1) * 100 if len(df) > 1 else 0
                returns_5d = (df['close'].iloc[-1] / df['close'].iloc[-5] - 1) * 100 if len(df) >= 5 else 0
                returns_20d = (df['close'].iloc[-1] / df['close'].iloc[-20] - 1) * 100 if len(df) >= 20 else 0
                returns_60d = (df['close'].iloc[-1] / df['close'].iloc[-60] - 1) * 100 if len(df) >= 60 else 0

                sector_returns[symbol] = returns_1d / 100  # For breadth calculation

                # Calculate relative strength vs benchmark
                bench_60d = (benchmark_df['close'].iloc[-1] / benchmark_df['close'].iloc[-60] - 1) * 100 if len(benchmark_df) >= 60 else 0
                relative_strength = returns_60d - bench_60d

                # Calculate volatility
                volatility = df['close'].pct_change().rolling(20).std().iloc[-1] * np.sqrt(252) * 100

                sector_data.append({
                    "symbol": symbol,
                    "name": name,
                    "price": round(current_price, 2),
                    "returns_1d": round(returns_1d, 2),
                    "returns_5d": round(returns_5d, 2),
                    "returns_20d": round(returns_20d, 2),
                    "returns_60d": round(returns_60d, 2),
                    "relative_strength": round(relative_strength, 2),
                    "volatility_20d": round(volatility, 1)
                })

            except Exception as e:
                logger.warning(f"Error analyzing sector {symbol}: {e}")
                continue

        if not sector_data:
            return {"error": "Could not analyze any sectors"}

        # Sort by relative strength
        sector_data.sort(key=lambda x: x["relative_strength"], reverse=True)

        # Assign ranks
        for i, s in enumerate(sector_data):
            s["rank"] = i + 1

        # Get top and bottom sectors
        top_sectors = sector_data[:top_n]
        bottom_sectors = sector_data[-top_n:]

        # Update sector analyzer
        self.sector_analyzer.ranker.update(sector_prices, benchmark_price)

        # Detect rotation momentum
        improving_sectors = []
        declining_sectors = []

        for s in sector_data:
            if s["returns_5d"] > s["returns_20d"] / 4:  # Improving momentum
                improving_sectors.append(s["symbol"])
            elif s["returns_5d"] < s["returns_20d"] / 4:  # Declining momentum
                declining_sectors.append(s["symbol"])

        # Calculate breadth metrics
        positive_count = sum(1 for s in sector_data if s["returns_1d"] > 0)
        negative_count = sum(1 for s in sector_data if s["returns_1d"] < 0)
        breadth_pct = (positive_count / len(sector_data)) * 100

        # Determine business cycle phase based on leading sectors
        top_symbols = [s["symbol"] for s in top_sectors]
        if "XLK" in top_symbols or "XLY" in top_symbols:
            if "XLF" in top_symbols:
                cycle_phase = "early_expansion"
            else:
                cycle_phase = "mid_expansion"
        elif "XLE" in top_symbols or "XLB" in top_symbols:
            cycle_phase = "late_expansion"
        elif "XLU" in top_symbols or "XLP" in top_symbols:
            if "XLV" in top_symbols:
                cycle_phase = "late_contraction"
            else:
                cycle_phase = "early_contraction"
        else:
            cycle_phase = "mid_expansion"

        # Cycle phase preferred sectors
        cycle_preferences = {
            "early_expansion": ["XLF", "XLY", "XLI", "XLK"],
            "mid_expansion": ["XLK", "XLI", "XLB", "XLE"],
            "late_expansion": ["XLE", "XLB", "XLI"],
            "early_contraction": ["XLP", "XLU", "XLV"],
            "late_contraction": ["XLU", "XLP", "XLV", "XLF"]
        }

        # Generate trade recommendations
        recommended_longs = []
        for s in top_sectors:
            if s["symbol"] in improving_sectors:
                recommended_longs.append({
                    "sector": s["symbol"],
                    "name": s["name"],
                    "reason": f"Top ranked (#{s['rank']}) with improving momentum",
                    "strength": "STRONG"
                })
            else:
                recommended_longs.append({
                    "sector": s["symbol"],
                    "name": s["name"],
                    "reason": f"Top ranked (#{s['rank']})",
                    "strength": "MODERATE"
                })

        recommended_shorts = []
        for s in bottom_sectors:
            if s["symbol"] in declining_sectors:
                recommended_shorts.append({
                    "sector": s["symbol"],
                    "name": s["name"],
                    "reason": f"Bottom ranked (#{s['rank']}) with declining momentum",
                    "strength": "STRONG"
                })

        result = {
            "timestamp": datetime.now().isoformat(),
            "benchmark": benchmark,
            "benchmark_return_20d": round(benchmark_return_20d, 2),

            # Full sector rankings
            "sector_rankings": sector_data,

            # Top and bottom sectors
            "top_sectors": top_sectors,
            "bottom_sectors": bottom_sectors,

            # Momentum analysis
            "improving_sectors": improving_sectors,
            "declining_sectors": declining_sectors,

            # Breadth
            "breadth": {
                "positive": positive_count,
                "negative": negative_count,
                "breadth_pct": round(breadth_pct, 1)
            },

            # Business cycle
            "cycle_phase": {
                "phase": cycle_phase,
                "preferred_sectors": cycle_preferences.get(cycle_phase, [])
            },

            # Trade recommendations
            "recommendations": {
                "longs": recommended_longs,
                "shorts": recommended_shorts
            }
        }

        return result

    # =========================================================================
    # TOOL 25: get_momentum_dashboard
    # =========================================================================

    async def get_momentum_dashboard(
        self,
        symbol: str,
        benchmark: str = "SPY"
    ) -> Dict:
        """
        Get comprehensive momentum analysis with multiple indicators.

        Combines RSI, MACD, and Stochastic for momentum assessment.

        Args:
            symbol: Symbol to analyze
            benchmark: Benchmark for relative strength comparison

        Returns:
            Dict with momentum indicators, composite signal, and trading implications
        """
        # Get price data
        df = await self._get_price_data(symbol, days=60)
        if df is None or len(df) < 30:
            return {"error": f"Insufficient data for {symbol}"}

        # Get benchmark data for relative strength
        bench_df = await self._get_price_data(benchmark, days=60)

        # Reset and populate momentum analyzer
        self.momentum_analyzer.rsi.reset()
        self.momentum_analyzer.macd.reset()
        self.momentum_analyzer.stochastic.reset()
        self.momentum_analyzer.relative_strength.reset()

        # Feed historical data
        for i in range(len(df)):
            close = df['close'].iloc[i]
            high = df['high'].iloc[i] if 'high' in df.columns else close
            low = df['low'].iloc[i] if 'low' in df.columns else close

            bench_price = None
            if bench_df is not None and i < len(bench_df):
                bench_price = bench_df['close'].iloc[i]

            self.momentum_analyzer.update(
                close=close,
                high=high,
                low=low,
                benchmark=bench_price
            )

        # Get current readings
        current_price = df['close'].iloc[-1]

        # RSI analysis
        rsi_data = None
        if self.momentum_analyzer.rsi.history:
            rsi_reading = self.momentum_analyzer.rsi.history[-1]
            rsi_data = {
                "value": round(rsi_reading.value, 2),
                "signal": rsi_reading.signal.value,
                "is_overbought": rsi_reading.is_overbought,
                "is_oversold": rsi_reading.is_oversold,
                "divergence": rsi_reading.divergence
            }

        # MACD analysis
        macd_data = None
        if self.momentum_analyzer.macd.history:
            macd_reading = self.momentum_analyzer.macd.history[-1]
            macd_data = {
                "macd_line": round(macd_reading.macd_line, 4),
                "signal_line": round(macd_reading.signal_line, 4),
                "histogram": round(macd_reading.histogram, 4),
                "signal": macd_reading.signal.value,
                "crossover": macd_reading.crossover,
                "is_bullish": macd_reading.macd_line > macd_reading.signal_line,
                "histogram_growing": self._is_histogram_growing()
            }

        # Stochastic analysis
        stoch_data = None
        if self.momentum_analyzer.stochastic.history:
            stoch_reading = self.momentum_analyzer.stochastic.history[-1]
            stoch_data = {
                "k": round(stoch_reading.k_value, 2),
                "d": round(stoch_reading.d_value, 2),
                "signal": stoch_reading.signal.value,
                "is_overbought": stoch_reading.is_overbought,
                "is_oversold": stoch_reading.is_oversold,
                "crossover": stoch_reading.crossover
            }

        # Relative strength
        rs_data = None
        if self.momentum_analyzer.relative_strength.rs_history:
            rs = self.momentum_analyzer.relative_strength.rs_history[-1]
            rs_data = {
                "rs_line": round(rs.get("rs_line", 1.0), 4),
                "is_outperforming": rs.get("is_outperforming", False),
                "rs_rating": self.momentum_analyzer.relative_strength.get_rs_rating(),
                "rs_momentum": round(rs.get("rs_momentum", 0), 2)
            }

        # Get composite signal and strength
        composite_signal = self.momentum_analyzer.get_composite_signal()
        momentum_strength = self.momentum_analyzer.get_momentum_strength()

        # Determine trading implications
        if composite_signal in [MomentumSignal.STRONG_BUY, MomentumSignal.BUY]:
            trade_bias = "LONG"
            if momentum_strength in [MomentumStrength.VERY_STRONG, MomentumStrength.STRONG]:
                position_adj = 1.1
                action = "TRADE" if composite_signal == MomentumSignal.STRONG_BUY else "CONSIDER"
            else:
                position_adj = 0.9
                action = "WAIT" if momentum_strength == MomentumStrength.WEAK else "CONSIDER"
        elif composite_signal in [MomentumSignal.STRONG_SELL, MomentumSignal.SELL]:
            trade_bias = "SHORT"
            if momentum_strength in [MomentumStrength.VERY_STRONG, MomentumStrength.STRONG]:
                position_adj = 1.1
                action = "TRADE" if composite_signal == MomentumSignal.STRONG_SELL else "CONSIDER"
            else:
                position_adj = 0.9
                action = "WAIT" if momentum_strength == MomentumStrength.WEAK else "CONSIDER"
        else:
            trade_bias = "NEUTRAL"
            position_adj = 0.7
            action = "WAIT"

        # Count bullish/bearish indicators
        bullish_count = 0
        bearish_count = 0

        if rsi_data:
            if rsi_data["signal"] in ["buy", "strong_buy"]:
                bullish_count += 1
            elif rsi_data["signal"] in ["sell", "strong_sell"]:
                bearish_count += 1

        if macd_data:
            if macd_data["is_bullish"]:
                bullish_count += 1
            else:
                bearish_count += 1

        if stoch_data:
            if stoch_data["signal"] in ["buy", "strong_buy"]:
                bullish_count += 1
            elif stoch_data["signal"] in ["sell", "strong_sell"]:
                bearish_count += 1

        result = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "price": round(current_price, 2),

            # Individual indicators
            "indicators": {
                "rsi": rsi_data,
                "macd": macd_data,
                "stochastic": stoch_data,
                "relative_strength": rs_data
            },

            # Indicator agreement
            "indicator_agreement": {
                "bullish_count": bullish_count,
                "bearish_count": bearish_count,
                "total_indicators": 3,
                "alignment_pct": round(max(bullish_count, bearish_count) / 3 * 100, 1)
            },

            # Composite analysis
            "composite_signal": composite_signal.value,
            "momentum_strength": momentum_strength.value,

            # Trading implications
            "trading": {
                "bias": trade_bias,
                "action": action,
                "position_adjustment": round(position_adj, 2)
            },

            # Key levels for context
            "overbought_oversold": {
                "any_overbought": (rsi_data and rsi_data["is_overbought"]) or (stoch_data and stoch_data["is_overbought"]),
                "any_oversold": (rsi_data and rsi_data["is_oversold"]) or (stoch_data and stoch_data["is_oversold"]),
                "both_overbought": (rsi_data and rsi_data["is_overbought"]) and (stoch_data and stoch_data["is_overbought"]),
                "both_oversold": (rsi_data and rsi_data["is_oversold"]) and (stoch_data and stoch_data["is_oversold"])
            }
        }

        return result

    def _is_histogram_growing(self) -> bool:
        """Check if MACD histogram is growing"""
        if len(self.momentum_analyzer.macd.history) < 2:
            return False
        current = self.momentum_analyzer.macd.history[-1].histogram
        prev = self.momentum_analyzer.macd.history[-2].histogram
        return current > prev

    # =========================================================================
    # TOOL 26: get_order_flow_analysis
    # =========================================================================

    async def get_order_flow_analysis(
        self,
        symbol: str,
        lookback_days: int = 30
    ) -> Dict:
        """
        Get comprehensive order flow analysis with volume-based indicators.

        Combines OBV, VWAP, MFI, A/D, and volume profile for flow direction.

        Args:
            symbol: Symbol to analyze
            lookback_days: Number of days to analyze

        Returns:
            Dict with order flow indicators, composite signal, and trading implications
        """
        # Get price data with volume
        df = await self._get_price_data(symbol, days=lookback_days)
        if df is None or len(df) < 20:
            return {"error": f"Insufficient data for {symbol}"}

        # Reset analyzer
        self.order_flow_analyzer.reset()

        # Feed historical data
        for i in range(len(df)):
            ts = df.index[i] if hasattr(df.index[i], 'isoformat') else datetime.now()
            bar = VolumeBar(
                timestamp=ts,
                open=df['open'].iloc[i] if 'open' in df.columns else df['close'].iloc[i],
                high=df['high'].iloc[i] if 'high' in df.columns else df['close'].iloc[i],
                low=df['low'].iloc[i] if 'low' in df.columns else df['close'].iloc[i],
                close=df['close'].iloc[i],
                volume=int(df['volume'].iloc[i]) if 'volume' in df.columns else 1000000
            )
            self.order_flow_analyzer.update(bar)

        # Get current readings
        current_price = df['close'].iloc[-1]

        # Get composite signal
        flow_direction, flow_confidence = self.order_flow_analyzer.get_composite_signal()

        # Get summary
        summary = self.order_flow_analyzer.get_summary()

        # Get volume profile
        vol_profile = self.order_flow_analyzer.get_volume_profile()

        # Get recent signals
        recent_signals = self.order_flow_analyzer.get_recent_signals(5)

        # Calculate trading implications
        if flow_direction == FlowDirection.STRONG_BUYING:
            trade_bias = "LONG"
            action = "TRADE"
            position_adj = 1.2
        elif flow_direction == FlowDirection.BUYING:
            trade_bias = "LONG"
            action = "CONSIDER"
            position_adj = 1.0
        elif flow_direction == FlowDirection.STRONG_SELLING:
            trade_bias = "SHORT"
            action = "TRADE"
            position_adj = 1.2
        elif flow_direction == FlowDirection.SELLING:
            trade_bias = "SHORT"
            action = "CONSIDER"
            position_adj = 1.0
        else:
            trade_bias = "NEUTRAL"
            action = "WAIT"
            position_adj = 0.8

        # Check for divergences
        divergences = []
        obv_div = self.order_flow_analyzer.obv.get_divergence(
            self.order_flow_analyzer.prices, 20
        ) if len(self.order_flow_analyzer.prices) >= 20 else None
        mfi_div = self.order_flow_analyzer.mfi.get_divergence(
            self.order_flow_analyzer.prices, 14
        ) if len(self.order_flow_analyzer.prices) >= 14 else None

        if obv_div:
            divergences.append({"indicator": "OBV", "type": obv_div})
        if mfi_div:
            divergences.append({"indicator": "MFI", "type": mfi_div})

        # Check for volume breakout
        volume_breakouts = self.order_flow_analyzer.volume_breakout.get_recent_breakouts(3)

        result = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "price": round(current_price, 2),

            # Core flow indicators
            "flow_direction": flow_direction.value,
            "flow_confidence": round(flow_confidence, 2),

            # Individual indicators
            "indicators": {
                "obv": {
                    "value": round(self.order_flow_analyzer.obv.obv, 0),
                    "trend": summary.get("obv_trend")
                },
                "vwap": {
                    "value": round(summary.get("vwap", 0), 2),
                    "deviation_pct": round(self.order_flow_analyzer.vwap.get_deviation(current_price), 2),
                    "price_vs_vwap": "above" if current_price > summary.get("vwap", 0) else "below"
                },
                "mfi": {
                    "value": round(summary.get("mfi", 50) or 50, 2),
                    "signal": summary.get("mfi_signal")
                },
                "ad_line": {
                    "value": round(self.order_flow_analyzer.ad.ad_line, 0),
                    "trend": summary.get("ad_trend")
                },
                "relative_volume": round(summary.get("relative_volume", 1.0), 2)
            },

            # Volume profile
            "volume_profile": {
                "poc": round(vol_profile.poc, 2) if vol_profile else None,
                "value_area_high": round(vol_profile.value_area_high, 2) if vol_profile else None,
                "value_area_low": round(vol_profile.value_area_low, 2) if vol_profile else None,
                "price_in_value_area": (vol_profile.value_area_low <= current_price <= vol_profile.value_area_high) if vol_profile else None
            },

            # Volume breakouts
            "volume_breakouts": [
                {
                    "type": b.get("type"),
                    "volume_ratio": round(b.get("volume_ratio", 0), 2),
                    "price": round(b.get("price", 0), 2)
                }
                for b in volume_breakouts
            ],

            # Divergences
            "divergences": divergences,

            # Institutional activity assessment
            "institutional_activity": {
                "accumulation": summary.get("ad_trend") == "accumulation",
                "distribution": summary.get("ad_trend") == "distribution",
                "volume_surge": summary.get("relative_volume", 1.0) > 2.0,
                "smart_money_signal": flow_direction in [FlowDirection.STRONG_BUYING, FlowDirection.STRONG_SELLING] and summary.get("relative_volume", 1.0) > 1.5
            },

            # Trading implications
            "trading": {
                "bias": trade_bias,
                "action": action,
                "position_adjustment": round(position_adj, 2),
                "reason": self._get_flow_trading_reason(
                    flow_direction, summary, divergences
                )
            }
        }

        return result

    def _get_flow_trading_reason(
        self,
        direction: FlowDirection,
        summary: Dict,
        divergences: List
    ) -> str:
        """Generate trading reason based on order flow"""
        reasons = []

        if direction == FlowDirection.STRONG_BUYING:
            reasons.append("Strong institutional buying detected")
        elif direction == FlowDirection.BUYING:
            reasons.append("Positive order flow")
        elif direction == FlowDirection.STRONG_SELLING:
            reasons.append("Strong institutional selling detected")
        elif direction == FlowDirection.SELLING:
            reasons.append("Negative order flow")
        else:
            reasons.append("Mixed order flow signals")

        if summary.get("ad_trend") == "accumulation":
            reasons.append("A/D shows accumulation")
        elif summary.get("ad_trend") == "distribution":
            reasons.append("A/D shows distribution")

        if summary.get("relative_volume", 1.0) > 2.0:
            reasons.append("Volume surge detected")

        for div in divergences:
            if "bullish" in div["type"]:
                reasons.append(f"{div['indicator']} bullish divergence")
            elif "bearish" in div["type"]:
                reasons.append(f"{div['indicator']} bearish divergence")

        return "; ".join(reasons)

    # =========================================================================
    # TOOL 27: get_sentiment_analysis
    # =========================================================================

    async def get_sentiment_analysis(
        self,
        vix_level: Optional[float] = None,
        put_call_ratio: Optional[float] = None,
        market_momentum: Optional[float] = None,
        breadth_score: Optional[float] = None
    ) -> Dict:
        """
        Get comprehensive market sentiment analysis.

        Combines VIX, put/call ratio, and Fear & Greed index for sentiment.

        Args:
            vix_level: Current VIX level (simulated if not provided)
            put_call_ratio: Current put/call ratio (simulated if not provided)
            market_momentum: Market momentum score 0-100
            breadth_score: Market breadth score 0-100

        Returns:
            Dict with sentiment levels, signals, and trading implications
        """
        # Reset analyzer for fresh analysis
        self.sentiment_analyzer.reset()

        # Use provided values or simulate reasonable ones
        vix = vix_level if vix_level is not None else 18.0  # Normal VIX
        pc_ratio = put_call_ratio if put_call_ratio is not None else 0.9  # Neutral

        # Update VIX analyzer
        vix_reading = self.sentiment_analyzer.update_vix(vix)

        # Update put/call (simulate volumes from ratio)
        put_vol = int(1000000 * pc_ratio)
        call_vol = 1000000
        pc_reading = self.sentiment_analyzer.update_put_call(put_vol, call_vol)

        # Convert to 0-100 scale for Fear & Greed
        vix_score = max(0, min(100, 100 - (vix - 10) * 2))
        pc_score = max(0, min(100, 100 - (pc_ratio - 0.5) * 100))

        # Update composite with provided or derived values
        composite = self.sentiment_analyzer.update_composite(
            put_call_value=pc_score,
            vix_value=vix_score,
            market_momentum=market_momentum,
            breadth=breadth_score
        )

        # Get summary
        summary = self.sentiment_analyzer.get_summary()

        # Determine trading implications
        sentiment_level = summary.get("composite_level", "neutral")
        trading_bias = summary.get("trading_bias", "neutral")

        if sentiment_level in ["extreme_fear"]:
            action = "TRADE"
            position_adj = 1.3  # Contrarian buy opportunity
            reason = "Extreme fear indicates contrarian buying opportunity"
        elif sentiment_level == "fear":
            action = "CONSIDER"
            position_adj = 1.1
            reason = "Elevated fear, potential opportunity forming"
        elif sentiment_level == "extreme_greed":
            action = "REDUCE"
            position_adj = 0.5  # Contrarian caution
            reason = "Extreme greed indicates contrarian selling opportunity"
        elif sentiment_level == "greed":
            action = "CAUTION"
            position_adj = 0.8
            reason = "Elevated greed, reduce risk exposure"
        else:
            action = "NEUTRAL"
            position_adj = 1.0
            reason = "Sentiment neutral, no strong contrarian signal"

        result = {
            "timestamp": datetime.now().isoformat(),

            # Core sentiment indicators
            "fear_greed_score": round(summary.get("composite_score") or 50, 1),
            "sentiment_level": sentiment_level,

            # VIX analysis
            "vix": {
                "value": vix,
                "regime": summary.get("vix", {}).get("regime", "unknown"),
                "percentile": summary.get("vix", {}).get("percentile"),
                "mean_reverting": summary.get("vix", {}).get("mean_reverting"),
                "is_elevated": vix >= 25,
                "is_panic": vix >= 35,
                "is_complacent": vix <= 12
            },

            # Put/Call analysis
            "put_call": {
                "ratio": round(pc_ratio, 3),
                "percentile": summary.get("put_call", {}).get("percentile"),
                "is_extreme": summary.get("put_call", {}).get("is_extreme", False),
                "signal": pc_reading.signal
            },

            # Sentiment signals
            "signals": {
                "contrarian": summary.get("fear_greed", {}).get("contrarian_signal", "neutral"),
                "trend_following": self.sentiment_analyzer.fear_greed.get_trend_signal(),
                "is_at_extreme": summary.get("fear_greed", {}).get("is_extreme", False)
            },

            # Recent divergences
            "divergences": summary.get("recent_divergences", []),

            # Trading implications
            "trading": {
                "bias": trading_bias.upper(),
                "action": action,
                "position_adjustment": round(position_adj, 2),
                "reason": reason,
                "strategy_recommendation": self._get_sentiment_strategy(sentiment_level, vix)
            }
        }

        return result

    def _get_sentiment_strategy(self, sentiment_level: str, vix: float) -> str:
        """Get strategy recommendation based on sentiment"""
        if sentiment_level == "extreme_fear":
            return "Buy quality on fear. Focus on high-conviction setups. Contrarian opportunity."
        elif sentiment_level == "fear":
            return "Start accumulating positions. Scale in gradually. Watch for capitulation."
        elif sentiment_level == "extreme_greed":
            return "Take profits. Tighten stops. Consider hedging. Reduce new positions."
        elif sentiment_level == "greed":
            return "Be selective. Only take high-quality setups. Prepare for pullback."
        elif vix >= 35:
            return "VIX panic - consider selling puts or buying calls for mean reversion."
        elif vix <= 12:
            return "VIX complacent - consider buying puts for protection."
        else:
            return "Normal sentiment. Trade technically. Follow individual stock signals."

    # =========================================================================
    # TOOL 28: get_liquidity_analysis
    # =========================================================================

    async def get_liquidity_analysis(
        self,
        symbol: str,
        order_size: int = 1000,
        urgency: str = "normal"
    ) -> Dict:
        """
        Get comprehensive liquidity analysis for a symbol.

        Combines spread, depth, ADV, and market impact for execution optimization.

        Args:
            symbol: Symbol to analyze
            order_size: Order size for impact estimation
            urgency: Order urgency (low/normal/high)

        Returns:
            Dict with liquidity score, execution recommendations, and risk alerts
        """
        # Get price data
        df = await self._get_price_data(symbol, days=30)
        if df is None or len(df) < 10:
            return {"error": f"Insufficient data for {symbol}"}

        # Reset analyzer
        self.liquidity_analyzer.reset()

        # Simulate bid-ask spread based on price and volume
        for i in range(len(df)):
            price = df['close'].iloc[i]
            volume = int(df['volume'].iloc[i]) if 'volume' in df.columns else 1000000

            # Estimate spread based on price level and volatility
            base_spread_pct = 0.05  # 5 bps base
            if price < 5:
                spread_pct = 0.2  # Penny stocks have wider spreads
            elif price < 20:
                spread_pct = 0.1
            elif price > 100:
                spread_pct = 0.03
            else:
                spread_pct = base_spread_pct

            spread = price * spread_pct / 100
            bid = price - spread / 2
            ask = price + spread / 2

            self.liquidity_analyzer.update(bid, ask, price, volume)

        # Get current readings
        current_price = df['close'].iloc[-1]
        summary = self.liquidity_analyzer.get_summary()

        # Estimate market impact for the order
        impact = self.liquidity_analyzer.estimate_impact(
            order_size=order_size,
            price=current_price,
            is_buy=True,
            urgency=urgency
        )

        # Get optimal trading horizon
        adv = summary.get("adv", 1000000)
        optimal_horizon = self.liquidity_analyzer.impact_model.estimate_optimal_horizon(
            order_size, adv
        )

        # Determine trading recommendations
        liquidity_score = summary.get("current_score", {}).get("score", 50) if summary.get("current_score") else 50
        liquidity_level = summary.get("liquidity_level", "normal")

        if liquidity_score >= 80:
            trade_action = "TRADE"
            position_adj = 1.1
            execution_tip = "High liquidity. Can execute quickly with minimal impact."
        elif liquidity_score >= 60:
            trade_action = "TRADE"
            position_adj = 1.0
            execution_tip = "Normal liquidity. Use VWAP or limit orders."
        elif liquidity_score >= 40:
            trade_action = "CAUTION"
            position_adj = 0.8
            execution_tip = "Moderate liquidity. Consider breaking up order."
        elif liquidity_score >= 20:
            trade_action = "REDUCE"
            position_adj = 0.6
            execution_tip = "Low liquidity. Use TWAP, work the order carefully."
        else:
            trade_action = "AVOID"
            position_adj = 0.3
            execution_tip = "Very low liquidity. Consider avoiding or tiny size."

        result = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "price": round(current_price, 2),

            # Liquidity metrics
            "liquidity_score": round(liquidity_score, 1),
            "liquidity_level": liquidity_level,

            # Spread analysis
            "spread": {
                "average_bps": round(summary.get("average_spread_bps", 0), 2),
                "volatility": round(summary.get("spread_volatility", 0), 2),
                "is_widening": summary.get("is_spread_widening", False)
            },

            # Volume and depth
            "volume": {
                "adv": round(adv, 0),
                "depth_estimate": round(summary.get("depth_estimate", 0), 0),
                "is_stressed": summary.get("is_stressed", False)
            },

            # Market impact estimation
            "impact": {
                "order_size": order_size,
                "expected_impact_pct": round(impact.expected_impact_pct, 4),
                "expected_slippage": round(impact.expected_slippage, 4),
                "recommended_algo": impact.recommended_algo,
                "optimal_horizon_minutes": optimal_horizon
            },

            # Execution recommendations
            "execution": {
                "action": trade_action,
                "position_adjustment": round(position_adj, 2),
                "tip": execution_tip,
                "algo_recommendation": self._get_algo_recommendation(
                    order_size, adv, liquidity_score, urgency
                )
            },

            # Risk assessment
            "risk": {
                "liquidity_var_bps": round(summary.get("liquidity_var_bps", 0), 2),
                "is_stressed": summary.get("is_stressed", False),
                "alerts": self.liquidity_analyzer.risk_analyzer.get_recent_alerts(3)
            }
        }

        return result

    def _get_algo_recommendation(
        self,
        order_size: int,
        adv: float,
        liquidity_score: float,
        urgency: str
    ) -> str:
        """Get detailed algorithm recommendation"""
        participation = order_size / adv if adv > 0 else 1

        if urgency == "high":
            if participation > 0.1:
                return "Aggressive TWAP with liquidity seek. Accept some impact for speed."
            else:
                return "Aggressive IS or IOC. Quick execution acceptable."
        elif urgency == "low":
            if participation > 0.2:
                return "Patient TWAP over full day. Minimize impact at all costs."
            else:
                return "Passive limit orders. Capture spread when possible."
        else:
            if participation > 0.3:
                return "TWAP with 50% participation rate. Balance speed and impact."
            elif participation > 0.1:
                return "VWAP targeting 20% of volume. Standard execution."
            elif participation > 0.02:
                return "IS algorithm. Optimal balance of urgency and impact."
            else:
                return "DMA limit order. Small enough for direct execution."

    # =========================================================================
    # TOOL 29: get_options_analytics
    # =========================================================================

    async def get_options_analytics(
        self,
        underlying_price: float,
        strike: float,
        days_to_expiry: int,
        option_type: str = "call",
        volatility: float = 0.25
    ) -> Dict:
        """
        Get options pricing and Greeks using Black-Scholes.

        Args:
            underlying_price: Current underlying price
            strike: Option strike price
            days_to_expiry: Days until expiration
            option_type: "call" or "put"
            volatility: Annual volatility (e.g., 0.25 = 25%)

        Returns:
            Dict with theoretical price, Greeks, and trading insights
        """
        # Convert option type
        opt_type = OptionType.CALL if option_type.lower() == "call" else OptionType.PUT

        # Calculate time to expiry in years
        T = days_to_expiry / 365.0

        # Calculate theoretical price
        theo_price = BlackScholes.price(
            opt_type, underlying_price, strike, T,
            self.options_analyzer.risk_free_rate, volatility
        )

        # Calculate Greeks
        greeks = BlackScholes.greeks(
            opt_type, underlying_price, strike, T,
            self.options_analyzer.risk_free_rate, volatility
        )

        # Calculate some useful metrics
        intrinsic = max(0, underlying_price - strike) if opt_type == OptionType.CALL else max(0, strike - underlying_price)
        extrinsic = max(0, theo_price - intrinsic)
        moneyness = underlying_price / strike

        # Probability of profit (using delta as approximation)
        prob_itm = abs(greeks.delta) * 100

        # Determine if ITM, ATM, or OTM
        if opt_type == OptionType.CALL:
            if moneyness > 1.02:
                money_status = "ITM"
            elif moneyness < 0.98:
                money_status = "OTM"
            else:
                money_status = "ATM"
        else:
            if moneyness < 0.98:
                money_status = "ITM"
            elif moneyness > 1.02:
                money_status = "OTM"
            else:
                money_status = "ATM"

        # Trading recommendations
        if opt_type == OptionType.CALL:
            if money_status == "OTM" and greeks.delta > 0.3:
                strategy_tip = "Moderate OTM call. Good risk/reward for bullish plays."
            elif money_status == "ITM":
                strategy_tip = "ITM call. High delta, moves like stock. Good for directional."
            elif greeks.delta < 0.2:
                strategy_tip = "Low delta. High risk lottery ticket. Consider spreads."
            else:
                strategy_tip = "ATM call. Highest gamma, good for momentum plays."
        else:
            if money_status == "OTM" and abs(greeks.delta) > 0.3:
                strategy_tip = "Moderate OTM put. Good for bearish hedging or plays."
            elif money_status == "ITM":
                strategy_tip = "ITM put. High delta. Good for downside protection."
            elif abs(greeks.delta) < 0.2:
                strategy_tip = "Low delta put. Cheap protection but low probability."
            else:
                strategy_tip = "ATM put. Highest gamma. Good for volatility plays."

        result = {
            "timestamp": datetime.now().isoformat(),

            # Input parameters
            "inputs": {
                "underlying_price": round(underlying_price, 2),
                "strike": round(strike, 2),
                "days_to_expiry": days_to_expiry,
                "option_type": option_type,
                "volatility_pct": round(volatility * 100, 1),
                "risk_free_rate_pct": round(self.options_analyzer.risk_free_rate * 100, 2)
            },

            # Pricing
            "pricing": {
                "theoretical_price": round(theo_price, 4),
                "intrinsic_value": round(intrinsic, 4),
                "extrinsic_value": round(extrinsic, 4),
                "time_value_pct": round((extrinsic / theo_price * 100) if theo_price > 0 else 0, 1)
            },

            # Greeks
            "greeks": {
                "delta": round(greeks.delta, 4),
                "gamma": round(greeks.gamma, 6),
                "theta": round(greeks.theta, 4),
                "vega": round(greeks.vega, 4),
                "rho": round(greeks.rho, 4)
            },

            # Greeks interpretation
            "greeks_interpretation": {
                "delta_shares": round(greeks.delta * 100, 1),  # Equivalent shares per contract
                "daily_decay": round(greeks.theta, 4),  # Daily theta decay
                "vol_sensitivity": round(greeks.vega, 4)  # P&L per 1% vol change
            },

            # Status
            "status": {
                "moneyness": round(moneyness, 4),
                "money_status": money_status,
                "prob_itm_pct": round(prob_itm, 1),
                "days_to_expiry": days_to_expiry
            },

            # Trading insights
            "trading": {
                "strategy_tip": strategy_tip,
                "breakeven": round(strike + theo_price, 2) if opt_type == OptionType.CALL else round(strike - theo_price, 2),
                "max_loss": round(theo_price * 100, 2),  # Per contract
                "leverage_ratio": round(underlying_price / theo_price, 1) if theo_price > 0 else 0
            }
        }

        return result

    # =========================================================================
    # TOOL 30: get_risk_dashboard
    # =========================================================================

    async def get_risk_dashboard(
        self,
        portfolio_value: float = 100000.0,
        daily_pnl: float = 0.0
    ) -> Dict:
        """
        Get comprehensive portfolio risk dashboard.

        Provides complete risk overview including position risks, circuit breaker
        status, exposure levels, and actionable alerts.

        Args:
            portfolio_value: Current portfolio value
            daily_pnl: Realized P&L today

        Returns:
            Dict with risk metrics, alerts, and recommendations
        """
        # Convert current positions to RiskPosition format
        positions = {}
        for symbol, pos in self.positions.items():
            positions[symbol] = RiskPosition(
                symbol=symbol,
                direction=pos.side,
                entry_price=pos.avg_cost,
                current_price=pos.current_price,
                quantity=pos.quantity,
                stop_loss=pos.avg_cost * 0.92,  # 8% stop
                target=pos.avg_cost * 1.12  # 12% target
            )

        # Create risk monitor
        monitor = RiskMonitor(
            positions=positions,
            config=self.risk_config,
            portfolio_value=portfolio_value,
            daily_pnl=daily_pnl
        )

        # Get all risk alerts
        alerts = monitor.check_all_risks()

        # Calculate portfolio metrics
        total_exposure = sum(p.position_value for p in positions.values()) if positions else 0
        exposure_pct = (total_exposure / portfolio_value * 100) if portfolio_value > 0 else 0
        cash_available = portfolio_value - total_exposure

        # Unrealized P&L
        total_unrealized = sum(p.pnl for p in positions.values()) if positions else 0
        unrealized_pct = (total_unrealized / portfolio_value * 100) if portfolio_value > 0 else 0

        # Total daily P&L (realized + unrealized)
        total_daily_pnl = daily_pnl + total_unrealized
        daily_pnl_pct = (total_daily_pnl / portfolio_value * 100) if portfolio_value > 0 else 0

        # Circuit breaker status
        circuit_breaker_triggered = daily_pnl_pct <= -self.risk_config.max_daily_loss_pct
        daily_loss_warning = daily_pnl_pct <= -self.risk_config.daily_loss_warning_pct

        # Position breakdown
        position_breakdown = []
        for symbol, pos in positions.items():
            position_breakdown.append({
                "symbol": symbol,
                "direction": pos.direction,
                "pnl": round(pos.pnl, 2),
                "pnl_pct": round(pos.pnl_pct, 2),
                "value": round(pos.position_value, 2),
                "weight_pct": round((pos.position_value / portfolio_value * 100) if portfolio_value > 0 else 0, 1),
                "distance_to_stop_pct": round(pos.distance_to_stop, 2) if pos.distance_to_stop else None,
                "distance_to_target_pct": round(pos.distance_to_target, 2) if pos.distance_to_target else None
            })

        # Determine overall risk level
        emergency_alerts = [a for a in alerts if a.severity.value == "EMERGENCY"]
        critical_alerts = [a for a in alerts if a.severity.value == "CRITICAL"]
        warning_alerts = [a for a in alerts if a.severity.value == "WARNING"]

        if circuit_breaker_triggered or emergency_alerts:
            risk_level = "CRITICAL"
            action = "STOP_TRADING"
            message = "Circuit breaker triggered! Close all positions and stop trading."
        elif critical_alerts:
            risk_level = "HIGH"
            action = "REDUCE_EXPOSURE"
            message = f"{len(critical_alerts)} critical alerts. Consider reducing positions."
        elif warning_alerts:
            risk_level = "ELEVATED"
            action = "MONITOR_CLOSELY"
            message = f"{len(warning_alerts)} warnings. Monitor positions closely."
        else:
            risk_level = "NORMAL"
            action = "CONTINUE"
            message = "All risk metrics within normal parameters."

        # Calculate drawdown from session high (simplified)
        session_high = portfolio_value  # In real scenario, track actual high
        drawdown_pct = min(0, daily_pnl_pct)

        result = {
            "timestamp": datetime.now().isoformat(),

            # Overall status
            "risk_level": risk_level,
            "action": action,
            "message": message,

            # Circuit breaker
            "circuit_breaker": {
                "triggered": circuit_breaker_triggered,
                "daily_loss_warning": daily_loss_warning,
                "daily_pnl_pct": round(daily_pnl_pct, 2),
                "max_daily_loss_pct": self.risk_config.max_daily_loss_pct,
                "remaining_loss_budget_pct": round(self.risk_config.max_daily_loss_pct + daily_pnl_pct, 2)
            },

            # Portfolio metrics
            "portfolio": {
                "value": round(portfolio_value, 2),
                "exposure": round(total_exposure, 2),
                "exposure_pct": round(exposure_pct, 1),
                "cash_available": round(cash_available, 2),
                "positions_count": len(positions),
                "max_positions": self.risk_config.max_positions,
                "can_add_position": len(positions) < self.risk_config.max_positions
            },

            # P&L summary
            "pnl": {
                "realized_today": round(daily_pnl, 2),
                "unrealized": round(total_unrealized, 2),
                "total_daily": round(total_daily_pnl, 2),
                "total_daily_pct": round(daily_pnl_pct, 2),
                "drawdown_pct": round(drawdown_pct, 2)
            },

            # Position breakdown
            "positions": position_breakdown,

            # Risk alerts
            "alerts": {
                "emergency": len(emergency_alerts),
                "critical": len(critical_alerts),
                "warning": len(warning_alerts),
                "total": len(alerts),
                "details": [a.to_dict() for a in alerts[:5]]  # Top 5 alerts
            },

            # Recommendations
            "recommendations": self._get_risk_recommendations(
                risk_level, exposure_pct, daily_pnl_pct, len(positions)
            )
        }

        return result

    def _get_risk_recommendations(
        self,
        risk_level: str,
        exposure_pct: float,
        daily_pnl_pct: float,
        num_positions: int
    ) -> List[str]:
        """Generate risk recommendations based on current state"""
        recommendations = []

        if risk_level == "CRITICAL":
            recommendations.append("IMMEDIATE: Close all positions and stop trading")
            recommendations.append("Review what went wrong before resuming")

        if risk_level == "HIGH":
            recommendations.append("Close weakest position immediately")
            recommendations.append("Tighten stops on remaining positions")

        if exposure_pct > 80:
            recommendations.append("High exposure - avoid new positions")
        elif exposure_pct < 30 and risk_level == "NORMAL":
            recommendations.append("Low exposure - can look for setups")

        if daily_pnl_pct < -2 and daily_pnl_pct > -5:
            recommendations.append("Down on day - be more selective on new trades")

        if num_positions >= 3:
            recommendations.append("At max positions - must close one before new trade")
        elif num_positions == 0 and risk_level == "NORMAL":
            recommendations.append("No positions - actively scan for opportunities")

        if not recommendations:
            recommendations.append("Risk parameters normal - trade as planned")

        return recommendations

    # =========================================================================
    # TOOL 31: get_event_calendar
    # =========================================================================

    async def get_event_calendar(
        self,
        symbol: Optional[str] = None,
        hours_ahead: float = 24,
        include_low_impact: bool = False
    ) -> Dict:
        """
        Check upcoming economic events and trading blackout periods.

        Monitors FOMC meetings, earnings, NFP, GDP releases that can cause
        volatility spikes. Identifies blackout periods when trading should
        be avoided.

        Args:
            symbol: Specific symbol to check (optional)
            hours_ahead: Hours to look ahead
            include_low_impact: Include low impact events

        Returns:
            Dict with upcoming events, blackout status, and recommendations
        """
        # Check if in blackout period
        is_blackout, blackout_event = self.event_calendar.is_blackout_period(
            symbol=symbol
        )

        # Get upcoming high impact events
        high_impact = self.event_calendar.get_high_impact_events(hours=hours_ahead)

        # Filter by symbol if specified
        if symbol:
            high_impact = [
                e for e in high_impact
                if not e.symbols or symbol in e.symbols
            ]

        # Get all events if including low impact
        if include_low_impact:
            all_events = self.event_calendar.get_upcoming_events(hours=hours_ahead)
            if symbol:
                all_events = [
                    e for e in all_events
                    if not e.symbols or symbol in e.symbols
                ]
        else:
            all_events = high_impact

        # Check if exposure should be reduced
        should_reduce, reduce_events = self.event_calendar.should_reduce_exposure(
            symbol=symbol,
            hours_ahead=2.0  # Check 2 hours ahead for exposure reduction
        )

        # Get market session
        session = self.event_calendar.get_trading_session()
        is_market_open = self.event_calendar.is_market_open()

        # Format events for output
        formatted_events = []
        for event in all_events[:10]:  # Limit to 10 events
            formatted_events.append({
                "name": event.name,
                "type": event.event_type.value,
                "impact": event.impact.value,
                "time": event.timestamp.strftime("%Y-%m-%d %H:%M"),
                "hours_until": round(event.hours_until(), 1),
                "symbols": event.symbols[:3] if event.symbols else [],
                "forecast": event.forecast,
                "previous": event.previous
            })

        # Determine trading action
        if is_blackout:
            action = "AVOID_TRADING"
            message = f"Blackout period: {blackout_event.name} imminent"
        elif should_reduce:
            action = "REDUCE_EXPOSURE"
            event_names = [e.name for e in reduce_events[:2]]
            message = f"High impact events approaching: {', '.join(event_names)}"
        elif len(high_impact) > 0:
            next_event = high_impact[0]
            if next_event.hours_until() < 1:
                action = "CAUTION"
                message = f"{next_event.name} in {round(next_event.hours_until() * 60)} minutes"
            else:
                action = "NORMAL"
                message = f"Next high impact: {next_event.name} in {round(next_event.hours_until(), 1)}h"
        else:
            action = "NORMAL"
            message = "No high impact events in the next 24 hours"

        return {
            "timestamp": datetime.now().isoformat(),

            # Blackout status
            "blackout": {
                "is_blackout": is_blackout,
                "event": blackout_event.name if blackout_event else None,
                "event_time": blackout_event.timestamp.strftime("%H:%M") if blackout_event else None
            },

            # Market status
            "market": {
                "session": session,
                "is_open": is_market_open,
                "next_open": self.event_calendar.next_market_open().strftime("%Y-%m-%d %H:%M")
                if not is_market_open else None
            },

            # Action recommendation
            "action": action,
            "message": message,
            "should_reduce_exposure": should_reduce,

            # Upcoming events
            "events": {
                "high_impact_count": len(high_impact),
                "total_count": len(all_events),
                "list": formatted_events
            },

            # Summary
            "summary": self.event_calendar.get_calendar_summary(days=7)
        }

    # =========================================================================
    # TOOL 32: run_stress_test
    # =========================================================================

    async def run_stress_test(
        self,
        portfolio: Dict[str, float],
        portfolio_value: float = 100000,
        scenarios: Optional[List[str]] = None
    ) -> Dict:
        """
        Run portfolio stress test against historical and hypothetical scenarios.

        Tests portfolio against market crashes (2008, COVID, dotcom, black monday)
        and hypothetical scenarios (rate shocks, vol spikes, tech crash).

        Args:
            portfolio: Portfolio weights {symbol: weight}
            portfolio_value: Total portfolio value
            scenarios: Specific scenarios to run (default: all)

        Returns:
            Dict with stress test results, worst case, VaR, and recommendations
        """
        # Normalize portfolio weights
        total_weight = sum(portfolio.values())
        if total_weight > 0:
            portfolio = {k: v / total_weight for k, v in portfolio.items()}

        # Build scenario list if specific ones requested
        scenario_objects = None
        if scenarios:
            scenario_objects = []
            for name in scenarios:
                hist = HistoricalScenario.get(name)
                hypo = HypotheticalScenario.get(name)
                if hist:
                    scenario_objects.append(hist)
                elif hypo:
                    scenario_objects.append(hypo)

        # Run stress test
        report = self.stress_tester.run_stress_test(
            portfolio=portfolio,
            scenarios=scenario_objects,
            portfolio_value=portfolio_value
        )

        # Format results
        scenario_results = []
        for result in sorted(report.results, key=lambda r: r.portfolio_loss_pct)[:10]:
            scenario_results.append({
                "scenario": result.scenario.name,
                "type": result.scenario.scenario_type.value,
                "severity": result.scenario.severity,
                "loss_pct": round(result.portfolio_loss_pct, 2),
                "loss_amount": round(result.portfolio_loss, 2),
                "var_breach": result.var_breach,
                "regime": result.regime.value
            })

        # Get worst performers by scenario
        worst_case = report.worst_case
        worst_assets = sorted(
            worst_case.asset_losses.items(),
            key=lambda x: x[1]
        )[:5]

        # Run reverse stress test
        reverse_test = self.stress_tester.reverse_stress_test(
            portfolio=portfolio,
            target_loss_pct=20.0,
            portfolio_value=portfolio_value
        )

        # Determine risk level
        if abs(report.var_99) > 30:
            risk_level = "EXTREME"
            action = "REDUCE_SIZE"
            message = "Portfolio has extreme tail risk. Consider reducing position sizes."
        elif abs(report.var_99) > 20:
            risk_level = "HIGH"
            action = "HEDGING_RECOMMENDED"
            message = "Significant tail risk. Consider hedging strategies."
        elif abs(report.var_99) > 10:
            risk_level = "MODERATE"
            action = "MONITOR"
            message = "Moderate risk profile. Continue with current strategy."
        else:
            risk_level = "LOW"
            action = "NORMAL"
            message = "Portfolio shows resilience to stress scenarios."

        return {
            "timestamp": datetime.now().isoformat(),

            # Overall assessment
            "risk_level": risk_level,
            "action": action,
            "message": message,

            # Summary statistics
            "summary": {
                "portfolio_value": portfolio_value,
                "scenarios_tested": len(report.results),
                "var_99_pct": round(report.var_99, 2),
                "expected_shortfall_pct": round(report.expected_shortfall, 2),
                "expected_loss_pct": round(report.expected_loss, 2),
                "scenarios_breaching_var": report.scenarios_breaching_var
            },

            # Worst case scenario
            "worst_case": {
                "scenario": worst_case.scenario.name,
                "description": worst_case.scenario.description,
                "loss_pct": round(worst_case.portfolio_loss_pct, 2),
                "loss_amount": round(worst_case.portfolio_loss, 2),
                "worst_assets": [
                    {"symbol": s, "loss_pct": round(l, 2)}
                    for s, l in worst_assets
                ]
            },

            # All scenario results
            "scenarios": scenario_results,

            # Reverse stress test
            "reverse_stress": {
                "target_loss_pct": reverse_test.target_loss_pct,
                "scenarios_causing_target": len(reverse_test.found_scenarios),
                "scenario_names": [s.name for s in reverse_test.found_scenarios[:5]]
            },

            # Recommendations
            "recommendations": self._get_stress_recommendations(
                report, portfolio
            )
        }

    def _get_stress_recommendations(
        self,
        report,
        portfolio: Dict[str, float]
    ) -> List[str]:
        """Generate recommendations based on stress test results"""
        recommendations = []

        # Check for extreme losses
        if abs(report.var_99) > 30:
            recommendations.append("CRITICAL: 99% VaR exceeds 30%. Reduce overall exposure.")

        if report.worst_case.portfolio_loss_pct < -40:
            recommendations.append(f"Worst case ({report.worst_case.scenario.name}) shows {abs(report.worst_case.portfolio_loss_pct):.0f}% loss. Consider tail hedges.")

        # Check concentration
        max_weight = max(portfolio.values()) if portfolio else 0
        if max_weight > 0.4:
            recommendations.append(f"Concentration risk: largest position is {max_weight*100:.0f}% of portfolio.")

        # Check for specific vulnerabilities
        for result in report.results:
            if result.is_critical and "tech" in result.scenario.name.lower():
                recommendations.append("High tech exposure vulnerability. Consider sector diversification.")
                break

        # Suggest hedges
        if abs(report.var_99) > 15:
            recommendations.append("Consider buying put protection or VIX calls for tail risk.")

        if not recommendations:
            recommendations.append("Portfolio shows reasonable stress resilience.")

        return recommendations

    # =========================================================================
    # TOOL 33: get_pair_analysis
    # =========================================================================

    async def get_pair_analysis(
        self,
        symbol1: str,
        symbol2: str,
        prices1: Optional[List[float]] = None,
        prices2: Optional[List[float]] = None
    ) -> Dict:
        """
        Analyze a pair of assets for statistical arbitrage trading.

        Tests cointegration between two price series, calculates hedge ratio,
        spread z-score, half-life, and generates mean-reversion trading signals.

        Args:
            symbol1: First symbol
            symbol2: Second symbol
            prices1: Price history for symbol1 (optional - fetched if not provided)
            prices2: Price history for symbol2 (optional - fetched if not provided)

        Returns:
            Dict with cointegration test, spread stats, and trading signal
        """
        import numpy as np

        # Fetch prices if not provided
        if prices1 is None:
            df1 = await self._get_price_data(symbol1, days=60)
            prices1 = df1['close'].tolist() if df1 is not None else []
        if prices2 is None:
            df2 = await self._get_price_data(symbol2, days=60)
            prices2 = df2['close'].tolist() if df2 is not None else []

        if len(prices1) < 20 or len(prices2) < 20:
            return {
                "error": "Insufficient price data",
                "symbol1": symbol1,
                "symbol2": symbol2,
                "prices1_count": len(prices1),
                "prices2_count": len(prices2),
                "minimum_required": 20
            }

        # Update prices in pair trader
        for price in prices1:
            self.pair_trader.update_price(symbol1, price)
        for price in prices2:
            self.pair_trader.update_price(symbol2, price)

        # Test cointegration
        coint_result = self.pair_trader.test_cointegration(symbol1, symbol2)

        # Calculate spread statistics
        spread_stats = self.pair_trader.calculate_spread(
            symbol1, symbol2, coint_result.hedge_ratio
        )

        # Add the pair and generate signal
        pair = self.pair_trader.add_pair(symbol1, symbol2, run_cointegration=False)
        pair.cointegration = coint_result
        signal = self.pair_trader.generate_signal(symbol1, symbol2, coint_result.hedge_ratio)

        # Calculate correlation
        min_len = min(len(prices1), len(prices2))
        if min_len >= 20:
            p1 = np.array(prices1[-min_len:])
            p2 = np.array(prices2[-min_len:])
            correlation = float(np.corrcoef(p1, p2)[0, 1])
        else:
            correlation = 0.0

        # Determine trading action
        if signal.signal_type == SignalType.LONG_SPREAD:
            action = "LONG_SPREAD"
            trade_instruction = f"BUY {symbol1}, SHORT {symbol2}"
            trade_rationale = "Spread is too low, expect mean reversion upward"
        elif signal.signal_type == SignalType.SHORT_SPREAD:
            action = "SHORT_SPREAD"
            trade_instruction = f"SHORT {symbol1}, BUY {symbol2}"
            trade_rationale = "Spread is too high, expect mean reversion downward"
        elif signal.signal_type in [SignalType.EXIT_LONG, SignalType.EXIT_SHORT]:
            action = "EXIT"
            trade_instruction = "Close pair position"
            trade_rationale = signal.reason
        else:
            action = "NO_SIGNAL"
            trade_instruction = "Wait for entry opportunity"
            trade_rationale = "Z-score within normal range"

        # Generate recommendations
        recommendations = []
        if coint_result.is_cointegrated:
            if coint_result.confidence == "high":
                recommendations.append("Strong cointegration - ideal for pair trading")
            else:
                recommendations.append("Moderate cointegration - proceed with caution")

            if coint_result.half_life and coint_result.half_life < 10:
                recommendations.append(f"Fast mean reversion (half-life {coint_result.half_life:.1f} days)")
            elif coint_result.half_life and coint_result.half_life > 30:
                recommendations.append(f"Slow mean reversion (half-life {coint_result.half_life:.1f} days) - may tie up capital")
        else:
            recommendations.append("NOT cointegrated - avoid pair trading")
            recommendations.append("Consider looking for alternative pairs")

        if abs(spread_stats.z_score) > 3:
            recommendations.append(f"Extreme z-score ({spread_stats.z_score:.2f}) - high conviction entry")
        elif abs(spread_stats.z_score) > 2:
            recommendations.append(f"Good entry opportunity (z-score {spread_stats.z_score:.2f})")

        return {
            "timestamp": datetime.now().isoformat(),

            # Pair summary
            "pair": {
                "symbol1": symbol1,
                "symbol2": symbol2,
                "correlation": round(correlation, 4),
                "hedge_ratio": round(coint_result.hedge_ratio, 4),
                "data_points": min_len
            },

            # Cointegration test
            "cointegration": {
                "is_cointegrated": coint_result.is_cointegrated,
                "p_value": round(coint_result.p_value, 6),
                "test_statistic": round(coint_result.test_statistic, 4),
                "confidence": coint_result.confidence,
                "half_life_days": round(coint_result.half_life, 2) if coint_result.half_life else None,
                "critical_values": coint_result.critical_values
            },

            # Current spread status
            "spread": {
                "current": round(spread_stats.current_spread, 4),
                "mean": round(spread_stats.mean, 4),
                "std": round(spread_stats.std, 4),
                "z_score": round(spread_stats.z_score, 4),
                "percentile": round(spread_stats.percentile, 2)
            },

            # Trading signal
            "signal": {
                "action": action,
                "signal_type": signal.signal_type.value,
                "strength": round(signal.strength, 2),
                "trade_instruction": trade_instruction,
                "rationale": trade_rationale,
                "entry_z_threshold": 2.0,
                "exit_z_threshold": 0.5,
                "stop_z_threshold": 4.0
            },

            # Position sizing suggestion
            "position_sizing": {
                "ratio": f"1:{round(coint_result.hedge_ratio, 2)}",
                "example": f"100 shares {symbol1} : {round(100 * coint_result.hedge_ratio)} shares {symbol2}"
            },

            # Recommendations
            "recommendations": recommendations
        }

    # =========================================================================
    # TOOL 34: get_news_intelligence
    # =========================================================================

    async def get_news_intelligence(
        self,
        symbols: Optional[List[str]] = None
    ) -> Dict:
        """
        Get AI-powered market intelligence from news analysis.

        Analyzes recent news to determine overall market sentiment,
        sector-specific sentiment, trading catalysts, key themes,
        and actionable symbols.

        Args:
            symbols: Specific symbols to focus on (optional)

        Returns:
            Dict with overall sentiment, sectors, catalysts, themes, and risks
        """
        try:
            # Get market intelligence from news analyzer
            intel = await self.news_analyzer.get_quick_intelligence(symbols=symbols)

            # Map direction to trading action
            direction_to_action = {
                "strongly_bullish": "AGGRESSIVE_LONG",
                "bullish": "FAVOR_LONG",
                "neutral": "NEUTRAL",
                "bearish": "FAVOR_SHORT",
                "strongly_bearish": "AGGRESSIVE_SHORT"
            }

            action = direction_to_action.get(intel.overall_sentiment.value, "NEUTRAL")

            # Generate trading recommendations based on sentiment
            recommendations = []

            if intel.overall_sentiment.value in ["strongly_bullish", "bullish"]:
                recommendations.append("Market sentiment is positive - favor long positions")
                if intel.actionable_symbols:
                    recommendations.append(f"Focus on: {', '.join(intel.actionable_symbols[:5])}")
            elif intel.overall_sentiment.value in ["strongly_bearish", "bearish"]:
                recommendations.append("Market sentiment is negative - reduce exposure or short")
                if intel.risk_factors:
                    recommendations.append(f"Key risks: {', '.join(intel.risk_factors[:2])}")
            else:
                recommendations.append("Mixed sentiment - be selective and use tight stops")

            if intel.catalysts:
                catalyst_symbols = list(set(c.symbol for c in intel.catalysts[:3]))
                if catalyst_symbols:
                    recommendations.append(f"Watch catalysts for: {', '.join(catalyst_symbols)}")

            return {
                "timestamp": datetime.now().isoformat(),

                # Overall market mood
                "overall": {
                    "sentiment": intel.overall_sentiment.value,
                    "action": action,
                    "confidence": "high" if intel.overall_sentiment.value in ["strongly_bullish", "strongly_bearish"] else "moderate"
                },

                # Sector breakdown (top 5)
                "sectors": [
                    {
                        "name": s.sector,
                        "sentiment": s.sentiment.value,
                        "confidence": round(s.confidence, 2),
                        "drivers": s.key_drivers[:3]
                    }
                    for s in intel.sector_breakdown[:5]
                ],

                # Trading catalysts
                "catalysts": [
                    {
                        "symbol": c.symbol,
                        "type": c.catalyst_type,
                        "impact": c.expected_impact.value,
                        "timeframe": c.timeframe,
                        "description": c.description[:100]
                    }
                    for c in intel.catalysts[:5]
                ],

                # Key themes
                "themes": intel.key_themes[:5],

                # Risk factors
                "risks": intel.risk_factors[:3],

                # Actionable symbols
                "actionable_symbols": intel.actionable_symbols[:10],

                # Recommendations
                "recommendations": recommendations
            }
        except Exception as e:
            logger.error(f"Error in get_news_intelligence: {e}")
            return {
                "timestamp": datetime.now().isoformat(),
                "overall": {"sentiment": "neutral", "action": "NEUTRAL", "confidence": "low"},
                "sectors": [],
                "catalysts": [],
                "themes": [],
                "risks": [],
                "actionable_symbols": [],
                "recommendations": ["Unable to fetch news - proceed with caution"],
                "error": str(e)
            }

    # =========================================================================
    # TOOL 35: get_live_signal - Real-time unified signal from live data
    # =========================================================================

    async def get_live_signal(
        self,
        symbol: str,
        interval: str = "5m"
    ) -> Dict:
        """
        Get real-time trading signal using live market data.

        Uses Yahoo Finance for real-time data and UnifiedSignalScorer
        for comprehensive technical analysis.

        Args:
            symbol: Stock symbol (e.g., 'SPY', 'AAPL')
            interval: Bar interval ('5m', '15m', '1h', '1d')

        Returns:
            Dict with score, direction, entry, stop, target, risk/reward
        """
        try:
            # Initialize fetcher and scorer (lazy initialization)
            if not hasattr(self, '_live_fetcher'):
                self._live_fetcher = LiveMarketFetcher(cache_seconds=60)
            if not hasattr(self, '_unified_scorer'):
                self._unified_scorer = UnifiedSignalScorer()

            # Fetch real-time data
            df = self._live_fetcher.get_intraday_data(
                symbol.upper(),
                interval=interval,
                days=5
            )

            if df.empty or len(df) < 100:
                return {
                    "symbol": symbol.upper(),
                    "error": "Insufficient data",
                    "recommendation": "Unable to analyze - try a different symbol"
                }

            # Generate signal
            signal = self._unified_scorer.generate_signal(df, symbol.upper())

            return {
                "symbol": signal.symbol,
                "score": round(signal.score, 1),
                "direction": signal.direction,
                "confidence": round(signal.confidence * 100, 1),
                "entry_quality": signal.entry_quality,
                "price": round(signal.price, 2),
                "stop_loss": round(signal.stop_loss, 2),
                "target": round(signal.target, 2),
                "risk_reward": round(signal.risk_reward, 2),
                "components": {k: round(v, 1) for k, v in signal.components.items()},
                "recommendation": signal.recommendation,
                "timestamp": datetime.now().isoformat(),
                "interval": interval
            }

        except Exception as e:
            logger.error(f"Error in get_live_signal: {e}")
            return {
                "symbol": symbol.upper(),
                "error": str(e),
                "recommendation": "Error fetching data - check symbol and try again"
            }

    # =========================================================================
    # TOOL 36: scan_live_market - Scan multiple symbols for opportunities
    # =========================================================================

    async def scan_live_market(
        self,
        symbols: List[str] = None,
        min_score: float = 15.0
    ) -> Dict:
        """
        Scan multiple symbols for trading opportunities using live data.

        Args:
            symbols: List of symbols to scan (default: major stocks/ETFs)
            min_score: Minimum absolute score to include

        Returns:
            Dict with ranked signals and summary
        """
        try:
            # Initialize fetcher and scorer (lazy initialization)
            if not hasattr(self, '_live_fetcher'):
                self._live_fetcher = LiveMarketFetcher(cache_seconds=60)
            if not hasattr(self, '_unified_scorer'):
                self._unified_scorer = UnifiedSignalScorer()

            # Default symbols
            if symbols is None or len(symbols) == 0:
                symbols = ['SPY', 'QQQ', 'AAPL', 'MSFT', 'NVDA', 'TSLA', 'AMD', 'META']

            signals = []
            for symbol in symbols:
                try:
                    df = self._live_fetcher.get_intraday_data(
                        symbol.upper(),
                        interval='5m',
                        days=5
                    )
                    if len(df) >= 100:
                        signal = self._unified_scorer.generate_signal(df, symbol.upper())
                        if abs(signal.score) >= min_score:
                            signals.append({
                                "symbol": signal.symbol,
                                "score": round(signal.score, 1),
                                "direction": signal.direction,
                                "confidence": round(signal.confidence * 100, 1),
                                "entry_quality": signal.entry_quality,
                                "price": round(signal.price, 2),
                                "stop": round(signal.stop_loss, 2),
                                "target": round(signal.target, 2),
                                "risk_reward": round(signal.risk_reward, 2),
                                "recommendation": signal.recommendation
                            })
                except Exception as e:
                    logger.warning(f"Error scanning {symbol}: {e}")

            # Sort by absolute score
            signals.sort(key=lambda x: abs(x["score"]), reverse=True)

            # Separate by direction
            longs = [s for s in signals if 'LONG' in s['direction']]
            shorts = [s for s in signals if 'SHORT' in s['direction']]

            return {
                "timestamp": datetime.now().isoformat(),
                "symbols_scanned": len(symbols),
                "signals_found": len(signals),
                "signals": signals[:10],  # Top 10
                "summary": {
                    "bullish_count": len(longs),
                    "bearish_count": len(shorts),
                    "best_long": longs[0] if longs else None,
                    "best_short": shorts[0] if shorts else None
                },
                "min_score_used": min_score
            }

        except Exception as e:
            logger.error(f"Error in scan_live_market: {e}")
            return {
                "timestamp": datetime.now().isoformat(),
                "error": str(e),
                "signals": []
            }

    # =========================================================================
    # Session Management
    # =========================================================================

    def start_session(
        self,
        session_id: str,
        strategy: str,
        symbols: List[str],
        initial_capital: float = 100000.0
    ):
        """Start a new trading session"""
        self.session_id = session_id
        self.portfolio_value = initial_capital
        self.cash = initial_capital
        self.positions = {}
        self.daily_pnl = 0.0
        self.trade_count = 0
        self.consecutive_losses = 0

        self.memory_manager.start_session(
            session_id=session_id,
            strategy=strategy,
            symbols=symbols,
            portfolio_value=initial_capital
        )

        logger.info(f"Started session {session_id} with ${initial_capital:,.2f}")

    def end_session(self, status: str = "COMPLETED", reason: str = None):
        """End the current trading session"""
        if not self.session_id:
            return

        # Close all positions first
        final_value = self.cash + sum(
            p.current_price * p.quantity for p in self.positions.values()
        )

        self.memory_manager.end_session(
            session_id=self.session_id,
            final_value=final_value,
            status=status,
            stop_reason=reason
        )

        logger.info(f"Ended session {self.session_id}: ${final_value:,.2f} ({status})")
        self.session_id = None

    # =========================================================================
    # Tool Execution
    # =========================================================================

    async def execute_tool(self, tool_name: str, tool_input: Dict) -> Dict:
        """
        Execute a tool by name.

        Args:
            tool_name: Name of the tool to execute
            tool_input: Input parameters for the tool

        Returns:
            Tool result as dict
        """
        tool_map = {
            # Core trading tools
            "wait_and_check_time": self.wait_and_check_time,
            "get_market_snapshot": self.get_market_snapshot,
            "find_similar_historical_setups": self.find_similar_historical_setups,
            "execute_trade": self.execute_trade,
            "get_portfolio_status": self.get_portfolio_status,
            "save_decision_to_memory": self.save_decision_to_memory,
            # Ensemble strategy tools (7 strategies aggregated)
            "get_ensemble_signal": self.get_ensemble_signal,
            "get_strategy_rankings": self.get_strategy_rankings,
            "get_divergence_analysis": self.get_divergence_analysis,
            "update_strategy_outcome": self.update_strategy_outcome,
            "scan_for_opportunities": self.scan_for_opportunities,
            # Risk monitoring
            "get_risk_status": self.get_risk_status,
            # Market regime detection
            "get_market_regime": self.get_market_regime,
            # Position sizing
            "calculate_position_size": self.calculate_position_size,
            # Multi-timeframe analysis
            "get_timeframe_alignment": self.get_timeframe_alignment,
            # Support/resistance levels
            "get_key_levels": self.get_key_levels,
            # Trailing stop management
            "manage_trailing_stop": self.manage_trailing_stop,
            # Correlation check
            "check_correlation": self.check_correlation,
            # Volatility forecast
            "get_volatility_forecast": self.get_volatility_forecast,
            # Chart pattern detection
            "detect_chart_patterns": self.detect_chart_patterns,
            # Trade quality score (composite)
            "get_trade_quality_score": self.get_trade_quality_score,
            # Market breadth analysis
            "get_market_breadth": self.get_market_breadth,
            # Seasonality analysis
            "get_seasonality_analysis": self.get_seasonality_analysis,
            # Sector rotation analysis
            "get_sector_rotation": self.get_sector_rotation,
            # Momentum dashboard
            "get_momentum_dashboard": self.get_momentum_dashboard,
            # Order flow analysis
            "get_order_flow_analysis": self.get_order_flow_analysis,
            # Sentiment analysis
            "get_sentiment_analysis": self.get_sentiment_analysis,
            # Liquidity analysis
            "get_liquidity_analysis": self.get_liquidity_analysis,
            # Options analytics
            "get_options_analytics": self.get_options_analytics,
            # Risk dashboard
            "get_risk_dashboard": self.get_risk_dashboard,
            # Event calendar
            "get_event_calendar": self.get_event_calendar,
            # Stress testing
            "run_stress_test": self.run_stress_test,
            # Pair trading
            "get_pair_analysis": self.get_pair_analysis,
            # News intelligence
            "get_news_intelligence": self.get_news_intelligence,
            # Live data tools (real-time from Yahoo Finance)
            "get_live_signal": self.get_live_signal,
            "scan_live_market": self.scan_live_market
        }

        if tool_name not in tool_map:
            return {"error": f"Unknown tool: {tool_name}"}

        try:
            result = await tool_map[tool_name](**tool_input)
            return result
        except Exception as e:
            logger.error(f"Error executing {tool_name}: {e}")
            return {"error": str(e)}


if __name__ == "__main__":
    # Example usage
    import asyncio
    logging.basicConfig(level=logging.INFO)

    async def test_mcp_server():
        print("=" * 70)
        print("Trading MCP Server - Test")
        print("=" * 70)

        server = TradingMCPServer(
            memory_db_path="test_mcp_memory.db",
            paper_trading=True
        )

        # Start session
        server.start_session(
            session_id="test_session_001",
            strategy="mean_reversion",
            symbols=["SPY", "QQQ", "IWM"],
            initial_capital=100000.0
        )

        print("\n1. Testing wait_and_check_time...")
        result = await server.wait_and_check_time(1)
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n2. Testing get_market_snapshot...")
        result = await server.get_market_snapshot(["SPY", "QQQ"])
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n3. Testing execute_trade...")
        result = await server.execute_trade(
            symbol="SPY",
            action="BUY",
            quantity=50,
            reasoning="RSI oversold at 35, expecting mean reversion bounce"
        )
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n4. Testing get_portfolio_status...")
        result = await server.get_portfolio_status()
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n5. Testing find_similar_historical_setups...")
        result = await server.find_similar_historical_setups(
            conditions={
                "symbol": "QQQ",
                "price": 420.0,
                "rsi": 32.0,
                "volume_ratio": 1.8
            },
            reasoning="RSI extremely oversold, volume spike, expecting bounce"
        )
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n6. Testing save_decision_to_memory (SKIP)...")
        result = await server.save_decision_to_memory(
            symbol="IWM",
            action="SKIP",
            reasoning="RSI at 50, no clear signal, waiting for better setup",
            confidence=0.3
        )
        print(f"   Result: {json.dumps(result, indent=2)}")

        # =====================================================================
        # ENSEMBLE TOOLS TESTS
        # =====================================================================
        print("\n" + "=" * 70)
        print("ENSEMBLE TOOLS (7 Strategies)")
        print("=" * 70)

        print("\n7. Testing get_ensemble_signal...")
        result = await server.get_ensemble_signal(symbol="SPY", include_details=True)
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n8. Testing get_strategy_rankings...")
        result = await server.get_strategy_rankings()
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n9. Testing get_divergence_analysis...")
        result = await server.get_divergence_analysis(symbol="QQQ")
        print(f"   Result: {json.dumps(result, indent=2)}")

        print("\n10. Testing update_strategy_outcome...")
        result = await server.update_strategy_outcome(
            strategy_name="SuperTrend",
            was_correct=True,
            return_pct=2.5
        )
        print(f"   Result: {json.dumps(result, indent=2)}")

        # End session
        server.end_session(status="COMPLETED")

        print("\n" + "=" * 70)
        print(f"Tools available ({len(server.get_tools())} total):")
        for tool in server.get_tools():
            print(f"  - {tool['name']}: {tool['description'][:60]}...")

    asyncio.run(test_mcp_server())
