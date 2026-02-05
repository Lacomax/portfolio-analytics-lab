"""
Technical Indicators Module
===========================
Efficient implementations of common trading indicators.

Includes:
- Core indicators (SMA, EMA, RSI, MACD, etc.)
- Opening Range Breakout (ORB) - r/Daytrading strategy
- Market Structure (HH/HL/LH/LL) - Price action analysis
"""

from .core import (
    adx,
    atr,
    bollinger_bands,
    cci,
    efficiency_ratio,
    ema,
    macd,
    momentum,
    obv,
    roc,
    rsi,
    sma,
    stochastic,
    vwap,
    williams_r,
)
from .market_structure import (
    MarketBias,
    MarketStructureResult,
    StructureType,
    SwingPoint,
    SwingType,
    calculate_market_structure,
    classify_structure,
    detect_swing_points,
    get_structure_multiplier,
    structure_confirms_trade,
)
from .opening_range import (
    OpeningRangeResult,
    calculate_opening_range,
    get_orb_risk_reward,
    is_within_orb_window,
)

__all__ = [
    # Core indicators
    "sma",
    "ema",
    "rsi",
    "macd",
    "bollinger_bands",
    "atr",
    "adx",
    "stochastic",
    "obv",
    "vwap",
    "momentum",
    "roc",
    "cci",
    "williams_r",
    "efficiency_ratio",
    # Opening Range Breakout (ORB)
    "OpeningRangeResult",
    "calculate_opening_range",
    "is_within_orb_window",
    "get_orb_risk_reward",
    # Market Structure (HH/HL/LH/LL)
    "SwingType",
    "StructureType",
    "MarketBias",
    "SwingPoint",
    "MarketStructureResult",
    "detect_swing_points",
    "classify_structure",
    "calculate_market_structure",
    "structure_confirms_trade",
    "get_structure_multiplier",
]
