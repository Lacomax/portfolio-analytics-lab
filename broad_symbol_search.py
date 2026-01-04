#!/usr/bin/env python3
"""
Broad Symbol Search
====================
Searches across multiple sectors for high-PF SHORT_ONLY candidates.

Sectors:
- SPACs (post-merger decline)
- Cannabis
- Biotech (speculative)
- China ADRs
- EV/Clean Energy
- Tech/Fintech
- Retail/Consumer

Usage:
    python broad_symbol_search.py
"""

import sys
from datetime import datetime
from pathlib import Path

try:
    import pandas as pd
    import numpy as np
    import yfinance as yf
except ImportError:
    print("Error: pandas, numpy, yfinance required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.signals.unified_scorer import UnifiedSignalScorer

# Broader candidate list by sector
CANDIDATES = {
    'SPAC_DECLINERS': ['LCID', 'RIVN', 'PSFE', 'BARK', 'PTRA', 'SNPR', 'VIEW', 'MAPS'],
    'CANNABIS': ['SNDL', 'TLRY', 'CGC', 'ACB', 'HEXO', 'OGI', 'CRON'],
    'BIOTECH_SPEC': ['NVAX', 'SRNE', 'OCGN', 'ATOS', 'VXRT', 'INO', 'NKTR'],
    'CHINA_ADR': ['NIO', 'XPEV', 'LI', 'BABA', 'JD', 'PDD', 'BIDU', 'BILI'],
    'EV_CLEAN': ['CHPT', 'BLNK', 'BEEM', 'PLUG', 'FCEL', 'BE', 'CLNE'],
    'TECH_FINTECH': ['UPST', 'AFRM', 'SOFI', 'HOOD', 'COIN', 'SQ', 'PYPL'],
    'RETAIL_CONSUMER': ['BBBY', 'WISH', 'CLOV', 'PTON', 'CHWY', 'DTC'],
    'QUANTUM_AI': ['IONQ', 'RGTI', 'QBTS', 'QUBT', 'ARQQ', 'SOUN', 'AI', 'PLTR'],
    'CRYPTO_MINERS': ['RIOT', 'MARA', 'BITF', 'HUT', 'CLSK', 'HIVE'],
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

PARAMS = {
    'min_score': 65,
    'stop_loss': 4.0,
    'trail_pct': 1.5,
    'max_bars': 15,
}


def get_data(symbol, interval, days):
    """Fetch data."""
    try:
        ticker = yf.Ticker(symbol)
        period = f"{min(days, 60)}d"
        df = ticker.history(period=period, interval=interval)
        if df.empty or len(df) < 100:
            return None
        df = df.rename(columns={
            'Open': 'open', 'High': 'high', 'Low': 'low',
            'Close': 'close', 'Volume': 'volume'
        })
        return df[['open', 'high', 'low', 'close', 'volume']].copy()
    except:
        return None


def get_vix_data(days):
    """Fetch VIX data."""
    try:
        ticker = yf.Ticker('^VIX')
        period = f"{min(days, 60)}d"
        df = ticker.history(period=period, interval='15m')
        if df.empty:
            return None
        df = df.rename(columns={'Close': 'vix'})
        return df[['vix']].copy()
    except:
        return None


def calculate_adx(df, period=14):
    """Calculate ADX."""
    high = df['high']
    low = df['low']
    close = df['close']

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

    return adx


def get_regime(adx_value, prices, lookback=20):
    """Get regime."""
    if pd.isna(adx_value):
        adx_regime = 'CHOPPY'
    elif adx_value >= 40:
        adx_regime = 'STRONG_TREND'
    elif adx_value >= 25:
        adx_regime = 'TRENDING'
    elif adx_value >= 15:
        adx_regime = 'CHOPPY'
    else:
        adx_regime = 'RANGING'

    if len(prices) >= lookback:
        change = (prices.iloc[-1] - prices.iloc[-lookback]) / prices.iloc[-lookback] * 100
        if change > 5:
            trend = 'BULLISH'
        elif change < -5:
            trend = 'BEARISH'
        else:
            trend = 'NEUTRAL'
    else:
        trend = 'NEUTRAL'

    return f"{adx_regime}_{trend}"


def should_trade_short(regime, entry_time, vix_value):
    """Check filters for short trade."""
    if 'BULLISH' in regime:
        return False
    if 'RANGING' in regime:
        return False

    try:
        if entry_time.dayofweek not in BEST_DAYS:
            return False
        if entry_time.hour not in BEST_HOURS:
            return False
    except:
        pass

    if vix_value < 15:
        return False

    return True


def test_symbol_short(symbol, vix_df, days=60):
    """Test a symbol as SHORT_ONLY."""
    scorer = UnifiedSignalScorer()
    all_trades = []

    df = get_data(symbol, "15m", days)
    if df is None or len(df) < 150:
        return None

    adx = calculate_adx(df)

    for i in range(100, len(df) - 20):
        subset = df.iloc[:i+1]
        try:
            signal = scorer.generate_signal(subset, symbol)
        except:
            continue

        # Only take SHORT signals
        if signal.score >= 0:
            continue
        if abs(signal.score) < PARAMS['min_score']:
            continue

        current_adx = adx.iloc[i] if i < len(adx) else 20
        prices = df['close'].iloc[:i+1]
        regime = get_regime(current_adx, prices)

        entry_time = df.index[i]

        vix_value = 20
        if vix_df is not None:
            try:
                vix_idx = vix_df.index.get_indexer([entry_time], method='nearest')[0]
                if vix_idx >= 0 and vix_idx < len(vix_df):
                    vix_value = vix_df['vix'].iloc[vix_idx]
            except:
                pass

        if not should_trade_short(regime, entry_time, vix_value):
            continue

        entry_price = df['close'].iloc[i]
        future_prices = df['close'].iloc[i+1:i+PARAMS['max_bars']+5]

        if len(future_prices) < PARAMS['max_bars']:
            continue

        low_since = entry_price
        exit_price = entry_price

        for j, price in enumerate(future_prices):
            if j >= PARAMS['max_bars']:
                exit_price = price
                break

            if price < low_since:
                low_since = price

            pnl = (entry_price - price) / entry_price * 100

            if pnl <= -PARAMS['stop_loss']:
                exit_price = price
                break

            if pnl >= PARAMS['trail_pct']:
                trail_level = low_since * (1 + PARAMS['trail_pct'] / 100)
                if price >= trail_level:
                    exit_price = price
                    break

        pnl = (entry_price - exit_price) / entry_price * 100
        pnl -= 0.12

        all_trades.append({'pnl': pnl, 'is_win': pnl > 0})

    if not all_trades or len(all_trades) < 3:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total * 100
    total_pnl = sum(t['pnl'] for t in all_trades)

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'symbol': symbol,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"BROAD SYMBOL SEARCH - Finding PF 5.0+ Candidates")
    print(f"{'='*80}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Params: Score {PARAMS['min_score']}, SL {PARAMS['stop_loss']}%, Trail {PARAMS['trail_pct']}%")
    print(f"{'='*80}\n")

    vix_df = get_vix_data(60)

    all_results = []
    for sector, symbols in CANDIDATES.items():
        print(f"\n--- {sector} ---")
        for symbol in symbols:
            print(f"  {symbol}...", end=" ", flush=True)
            result = test_symbol_short(symbol, vix_df, days=60)
            if result:
                all_results.append({**result, 'sector': sector})
                indicator = "***" if result['profit_factor'] >= 5.0 else "**" if result['profit_factor'] >= 3.0 else "*" if result['profit_factor'] >= 2.0 else ""
                print(f"{result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f} {indicator}")
            else:
                print("No trades")

    # Sort by PF
    all_results.sort(key=lambda x: -x['profit_factor'])

    print(f"\n{'='*80}")
    print(f"TOP 20 CANDIDATES (sorted by PF)")
    print(f"{'='*80}")
    print(f"{'Symbol':<8} {'Sector':<18} {'Trades':>8} {'WR':>8} {'PF':>8} {'P&L':>10}")
    print("-" * 65)

    elite_candidates = []
    for r in all_results[:20]:
        indicator = " ***" if r['profit_factor'] >= 5.0 else " **" if r['profit_factor'] >= 3.0 else " *" if r['profit_factor'] >= 2.0 else ""
        print(f"{r['symbol']:<8} {r['sector']:<18} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>9.1f}%{indicator}")
        if r['profit_factor'] >= 5.0:
            elite_candidates.append(r['symbol'])

    print(f"\n{'='*80}")
    print(f"ELITE CANDIDATES (PF >= 5.0)")
    print(f"{'='*80}")
    if elite_candidates:
        print(f"Add to ELITE portfolio: {elite_candidates}")
    else:
        # Get top 5 anyway
        top5 = [r['symbol'] for r in all_results[:5]]
        print(f"Top 5 candidates: {top5}")

    # Show sector summary
    print(f"\n{'='*80}")
    print(f"SECTOR SUMMARY")
    print(f"{'='*80}")
    sector_stats = {}
    for r in all_results:
        sector = r['sector']
        if sector not in sector_stats:
            sector_stats[sector] = {'count': 0, 'pf_sum': 0, 'trades': 0}
        sector_stats[sector]['count'] += 1
        sector_stats[sector]['pf_sum'] += r['profit_factor']
        sector_stats[sector]['trades'] += r['trades']

    for sector, stats in sorted(sector_stats.items(), key=lambda x: -x[1]['pf_sum']/max(x[1]['count'],1)):
        avg_pf = stats['pf_sum'] / stats['count'] if stats['count'] > 0 else 0
        print(f"  {sector}: {stats['count']} symbols, avg PF {avg_pf:.2f}, {stats['trades']} trades")

    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
