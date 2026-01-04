#!/usr/bin/env python3
"""
Market Conditions Checker
==========================
Combines VIX analysis, market regime, and trend direction to recommend
whether now is a good time to trade.

DISCOVERED OPTIMAL CONDITIONS:
- VIX 25-35 (ELEVATED): 67.6% win rate vs 52.6% in NORMAL
- BEARISH trend: 56.1% win rate vs 41.9% in BULLISH
- CHOPPY_BEARISH: 70.1% win rate (BEST!)
- TRENDING_BEARISH: 63.7% win rate

Usage:
    python market_conditions.py              # Check current conditions
    python market_conditions.py --detailed   # Show all factors
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

try:
    import yfinance as yf
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: yfinance, pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher


def get_vix():
    """Fetch current VIX level."""
    try:
        vix = yf.Ticker("^VIX")
        data = vix.history(period="5d")
        if not data.empty:
            return data['Close'].iloc[-1]
    except:
        pass
    return None


def get_vix_regime(vix_value: float) -> tuple:
    """Classify VIX value and return regime with expected performance."""
    if vix_value >= 35:
        return 'PANIC', 'EXCELLENT', 1.3
    elif vix_value >= 25:
        return 'ELEVATED', 'BEST', 1.2  # 67.6% WR
    elif vix_value >= 15:
        return 'NORMAL', 'NEUTRAL', 1.0  # 52.6% WR
    elif vix_value >= 12:
        return 'LOW', 'POOR', 0.7  # 52.8% WR
    else:
        return 'COMPLACENT', 'CAUTION', 0.5


def calculate_adx(df, period: int = 14):
    """Calculate ADX indicator."""
    high_col = 'high' if 'high' in df.columns else 'High'
    low_col = 'low' if 'low' in df.columns else 'Low'
    close_col = 'close' if 'close' in df.columns else 'Close'

    high = df[high_col]
    low = df[low_col]
    close = df[close_col]

    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    up_move = high - high.shift(1)
    down_move = low.shift(1) - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)

    atr = tr.rolling(window=period).mean()
    plus_di = 100 * pd.Series(plus_dm).rolling(window=period).mean() / atr
    minus_di = 100 * pd.Series(minus_dm).rolling(window=period).mean() / atr

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()

    return adx.iloc[-1] if not adx.empty else 20


def get_trend_direction(df, lookback: int = 20) -> tuple:
    """Determine trend direction and strength."""
    close_col = 'close' if 'close' in df.columns else 'Close'
    close = df[close_col]

    if len(close) < lookback:
        return 'NEUTRAL', 'UNKNOWN', 1.0

    current = close.iloc[-1]
    past = close.iloc[-lookback]
    change_pct = (current - past) / past * 100

    if change_pct > 5:
        return 'BULLISH', 'AVOID', 0.5  # 41.9% WR - worst!
    elif change_pct < -5:
        return 'BEARISH', 'EXCELLENT', 1.2  # 56.1% WR
    else:
        return 'NEUTRAL', 'GOOD', 1.0  # 55.7% WR


def get_adx_regime(adx_value: float) -> tuple:
    """Classify ADX value into regime."""
    if adx_value >= 40:
        return 'STRONG_TREND', 'NEUTRAL', 1.0
    elif adx_value >= 25:
        return 'TRENDING', 'GOOD', 1.1  # 56.6% WR
    elif adx_value >= 15:
        return 'CHOPPY', 'BEST', 1.2  # 53.9% WR but BEST with BEARISH
    else:
        return 'RANGING', 'AVOID', 0.5  # 39.7% WR


def check_market_conditions(detailed: bool = False):
    """Check current market conditions for trading."""
    print(f"\n{'='*70}")
    print(f"MARKET CONDITIONS CHECK - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*70}\n")

    fetcher = LiveMarketFetcher()

    # Get VIX
    vix = get_vix()
    if vix:
        vix_regime, vix_quality, vix_mult = get_vix_regime(vix)
        print(f"VIX: {vix:.2f} ({vix_regime}) - {vix_quality}")
    else:
        vix_regime, vix_quality, vix_mult = 'UNKNOWN', 'NEUTRAL', 1.0
        print("VIX: Unable to fetch")

    # Get SPY data for market regime
    print("\nFetching SPY data for market regime...")
    spy_df = fetcher.get_intraday_data('SPY', interval='15m', days=10)

    if spy_df is not None and len(spy_df) > 30:
        adx = calculate_adx(spy_df)
        adx_regime, adx_quality, adx_mult = get_adx_regime(adx)
        trend, trend_quality, trend_mult = get_trend_direction(spy_df)

        print(f"ADX: {adx:.1f} ({adx_regime}) - {adx_quality}")
        print(f"Trend: {trend} - {trend_quality}")
    else:
        adx_regime, adx_quality, adx_mult = 'UNKNOWN', 'NEUTRAL', 1.0
        trend, trend_quality, trend_mult = 'UNKNOWN', 'NEUTRAL', 1.0
        print("SPY: Unable to fetch data")

    # Combined regime
    combined = f"{adx_regime}_{trend}"

    # Calculate overall score
    overall_mult = vix_mult * adx_mult * trend_mult

    print(f"\n{'='*70}")
    print("COMBINED ANALYSIS")
    print(f"{'='*70}")
    print(f"Combined Regime: {combined}")

    # Special handling for known optimal regimes
    if combined == 'CHOPPY_BEARISH':
        print("★ OPTIMAL CONDITIONS (70.1% win rate historically)")
        overall_mult = 1.5
    elif combined == 'TRENDING_BEARISH':
        print("★ EXCELLENT CONDITIONS (63.7% win rate historically)")
        overall_mult = 1.3
    elif trend == 'BULLISH':
        print("⚠ CAUTION: Bullish markets underperform (41.9% win rate)")
        overall_mult = 0.5
    elif adx_regime == 'RANGING':
        print("⚠ CAUTION: Ranging markets underperform (39.7% win rate)")
        overall_mult = 0.5

    # Also factor in VIX
    if vix_regime == 'ELEVATED':
        print("★ ELEVATED VIX boosts performance (67.6% vs 52.6% win rate)")
        overall_mult *= 1.2

    print(f"\n{'='*70}")
    print("RECOMMENDATION")
    print(f"{'='*70}")

    if overall_mult >= 1.3:
        recommendation = "AGGRESSIVE"
        print("🟢 TRADE AGGRESSIVELY - Optimal conditions!")
        print("   → Use full position sizes")
        print("   → Take all valid signals")
    elif overall_mult >= 1.0:
        recommendation = "NORMAL"
        print("🟡 TRADE NORMALLY - Average conditions")
        print("   → Use standard position sizes")
        print("   → Be selective with signals")
    elif overall_mult >= 0.7:
        recommendation = "CAUTIOUS"
        print("🟠 TRADE CAUTIOUSLY - Suboptimal conditions")
        print("   → Reduce position sizes by 30%")
        print("   → Only take strong signals (score > 45)")
    else:
        recommendation = "AVOID"
        print("🔴 CONSIDER SITTING OUT - Poor conditions")
        print("   → Reduce position sizes by 50% or more")
        print("   → Only take exceptional signals (score > 60)")

    print(f"\nPosition Size Multiplier: {overall_mult:.2f}x")

    if detailed:
        print(f"\n{'='*70}")
        print("DETAILED BREAKDOWN")
        print(f"{'='*70}")
        print(f"\nVIX Analysis:")
        print(f"  Current: {vix:.2f}" if vix else "  Current: N/A")
        print(f"  Regime: {vix_regime}")
        print(f"  Quality: {vix_quality}")
        print(f"  Multiplier: {vix_mult:.2f}x")

        print(f"\nADX Analysis:")
        print(f"  Current: {adx:.1f}" if spy_df is not None else "  Current: N/A")
        print(f"  Regime: {adx_regime}")
        print(f"  Quality: {adx_quality}")
        print(f"  Multiplier: {adx_mult:.2f}x")

        print(f"\nTrend Analysis:")
        print(f"  Direction: {trend}")
        print(f"  Quality: {trend_quality}")
        print(f"  Multiplier: {trend_mult:.2f}x")

        print(f"\nHistorical Performance Reference:")
        print(f"  CHOPPY_BEARISH: 70.1% win rate, 4.05% avg P&L (BEST)")
        print(f"  TRENDING_BEARISH: 63.7% win rate, 2.89% avg P&L")
        print(f"  VIX ELEVATED (25-35): 67.6% win rate vs 52.6% normal")
        print(f"  BULLISH markets: 41.9% win rate (AVOID)")
        print(f"  RANGING markets: 39.7% win rate (AVOID)")

    print(f"\n{'='*70}")

    return {
        'vix': vix,
        'vix_regime': vix_regime,
        'adx_regime': adx_regime,
        'trend': trend,
        'combined': combined,
        'recommendation': recommendation,
        'position_multiplier': overall_mult,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Check market conditions for optimal trading",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--detailed', '-d',
        action='store_true',
        help='Show detailed breakdown'
    )

    parser.add_argument(
        '--json', '-j',
        action='store_true',
        help='Output as JSON'
    )

    args = parser.parse_args()

    result = check_market_conditions(detailed=args.detailed)

    if args.json:
        import json
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
