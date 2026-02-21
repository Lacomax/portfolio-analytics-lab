"""
Technical Indicators Module
===========================
Efficient implementations of common trading indicators.

Includes:
- Core indicators (SMA, EMA, RSI, MACD, etc.)

Note: market_structure.py, opening_range.py, multi_timeframe.py archived to
  archive/src_unused_2026-02-11/indicators/ (zero production callers)
"""

from .core import (
    adx,
    atr,
    atr_scalar,
    bollinger_bands,
    cci,
    efficiency_ratio,
    efficiency_ratio_from_df,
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

__all__ = [
    "adx",
    "atr",
    "atr_scalar",
    "bollinger_bands",
    "cci",
    "efficiency_ratio",
    "efficiency_ratio_from_df",
    "ema",
    "macd",
    "momentum",
    "obv",
    "roc",
    "rsi",
    # Core indicators
    "sma",
    "stochastic",
    "vwap",
    "williams_r",
]
