#!/usr/bin/env python3
"""
Crash Screener - Find High-Volatility Declining Stocks
=======================================================
Identifies stocks with characteristics that work well for our strategy:
- High volatility (>50% annualized)
- Significant recent decline (>20% from 90-day high)
- Active trading volume

These characteristics correlate with high alpha in our backtests because:
- Bidirectional trading captures profits from both long and short
- High volatility generates frequent trading signals
- Declining stocks provide SHORT opportunities

Usage:
    python crash_screener.py                    # Screen default candidates
    python crash_screener.py --symbols PLUG BE  # Custom symbols
    python crash_screener.py --test             # Test top candidates
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

try:
    import yfinance as yf
    import pandas as pd
except ImportError:
    print("Error: yfinance required. Run: pip install yfinance")
    sys.exit(1)

# Default candidates to screen
DEFAULT_CANDIDATES = [
    # Clean energy
    'PLUG', 'FCEL', 'BE', 'ENPH', 'SEDG', 'RUN', 'NOVA',
    # EV/Auto
    'LCID', 'RIVN', 'NKLA', 'GOEV', 'FSR', 'WKHS',
    # Tech/Software
    'UPST', 'AFRM', 'HOOD', 'SOFI', 'OPEN', 'WISH',
    # Space
    'SPCE', 'RKLB', 'RDW', 'ASTS', 'LUNR',
    # Biotech
    'MRNA', 'BNTX', 'NVAX', 'CLOV', 'CLVR',
    # Crypto-adjacent
    'COIN', 'MSTR', 'SI', 'MARA', 'CLSK',
    # Other high-vol
    'GME', 'AMC', 'BBBY', 'SNDL', 'TLRY',
]


def screen_symbol(symbol: str, days: int = 90) -> dict:
    """Screen a single symbol for crash characteristics."""
    try:
        end = datetime.now()
        start = end - timedelta(days=days)

        ticker = yf.Ticker(symbol)
        df = ticker.history(start=start, end=end)

        if len(df) < 30:
            return None

        # Calculate metrics
        current = df['Close'].iloc[-1]
        high = df['Close'].max()
        low = df['Close'].min()
        first = df['Close'].iloc[0]

        volatility = df['Close'].pct_change().std() * 100 * (252**0.5)  # Annualized
        decline_from_high = ((current - high) / high) * 100
        change_from_start = ((current - first) / first) * 100
        range_pct = ((high - low) / low) * 100
        avg_volume = df['Volume'].mean()

        # Score based on desirable characteristics
        score = 0

        # High volatility is good
        if volatility > 100:
            score += 30
        elif volatility > 75:
            score += 20
        elif volatility > 50:
            score += 10

        # Large decline from high is good (more short opportunities)
        if decline_from_high < -50:
            score += 30
        elif decline_from_high < -30:
            score += 20
        elif decline_from_high < -20:
            score += 10

        # Large range is good (more trading opportunities)
        if range_pct > 100:
            score += 20
        elif range_pct > 50:
            score += 10

        # Negative period return is good
        if change_from_start < -30:
            score += 20
        elif change_from_start < -15:
            score += 10

        return {
            'symbol': symbol,
            'price': current,
            'volatility': volatility,
            'decline_from_high': decline_from_high,
            'change_90d': change_from_start,
            'range': range_pct,
            'avg_volume': avg_volume,
            'score': score,
        }

    except Exception as e:
        return None


def run_backtest(symbol: str) -> dict:
    """Run quick backtest on a symbol."""
    import subprocess

    try:
        result = subprocess.run(
            ['python', 'backtest_signals.py', '--symbol', symbol, '--days', '60'],
            capture_output=True,
            text=True,
            timeout=120
        )

        output = result.stdout

        # Parse results
        pf = 0.0
        wr = 0.0
        alpha = 0.0

        for line in output.split('\n'):
            if 'Profit Factor:' in line:
                try:
                    pf = float(line.split(':')[1].strip())
                except:
                    pass
            elif 'Win Rate:' in line:
                try:
                    wr = float(line.split(':')[1].split('%')[0].strip())
                except:
                    pass
            elif 'Alpha:' in line:
                try:
                    val = line.split(':')[1].strip().replace('%', '').replace('+', '')
                    alpha = float(val.split()[0])
                except:
                    pass

        return {
            'symbol': symbol,
            'profit_factor': pf,
            'win_rate': wr,
            'alpha': alpha,
            'valid': pf >= 1.10 and wr >= 55 and alpha >= 0,
        }

    except Exception as e:
        return {'symbol': symbol, 'error': str(e)}


def main():
    parser = argparse.ArgumentParser(
        description="Screen for high-volatility declining stocks",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python crash_screener.py                    # Screen defaults
  python crash_screener.py --symbols PLUG BE  # Custom symbols
  python crash_screener.py --test             # Backtest top candidates
        """
    )

    parser.add_argument(
        '--symbols', '-s',
        nargs='+',
        default=DEFAULT_CANDIDATES,
        help='Symbols to screen'
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=90,
        help='Lookback period (default: 90)'
    )

    parser.add_argument(
        '--test', '-t',
        action='store_true',
        help='Run backtests on top candidates'
    )

    parser.add_argument(
        '--top', '-n',
        type=int,
        default=10,
        help='Number of top candidates (default: 10)'
    )

    args = parser.parse_args()

    print(f"\n{'='*70}")
    print(f"CRASH SCREENER - Finding High-Alpha Candidates")
    print(f"{'='*70}")
    print(f"Screening {len(args.symbols)} symbols for {args.days}-day window")
    print(f"{'='*70}\n")

    # Screen all symbols
    results = []
    for i, symbol in enumerate(args.symbols, 1):
        print(f"[{i}/{len(args.symbols)}] Screening {symbol}...", end=" ", flush=True)
        data = screen_symbol(symbol, args.days)
        if data:
            print(f"Score: {data['score']}, Vol: {data['volatility']:.0f}%, Δ: {data['change_90d']:+.1f}%")
            results.append(data)
        else:
            print("Skip (no data)")

    # Sort by score
    results.sort(key=lambda x: x['score'], reverse=True)

    print(f"\n{'='*70}")
    print(f"TOP {args.top} CANDIDATES")
    print(f"{'='*70}")
    print(f"{'Symbol':<8} {'Score':>6} {'Vol':>8} {'Δ High':>10} {'Δ 90d':>10}")
    print("-" * 70)

    for r in results[:args.top]:
        print(f"{r['symbol']:<8} {r['score']:>6} {r['volatility']:>7.0f}% {r['decline_from_high']:>+9.1f}% {r['change_90d']:>+9.1f}%")

    # Run backtests if requested
    if args.test:
        print(f"\n{'='*70}")
        print(f"BACKTEST RESULTS")
        print(f"{'='*70}")

        for r in results[:args.top]:
            print(f"Testing {r['symbol']}...", end=" ", flush=True)
            bt = run_backtest(r['symbol'])
            if 'error' not in bt:
                status = "✓ VALID" if bt['valid'] else "✗ INVALID"
                print(f"{status} (PF={bt['profit_factor']:.2f}, WR={bt['win_rate']:.1f}%, α={bt['alpha']:+.1f}%)")
            else:
                print(f"Error: {bt['error']}")

    print(f"\n{'='*70}")


if __name__ == "__main__":
    main()
