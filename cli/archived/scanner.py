#!/usr/bin/env python3
"""
Unified Market Scanner
======================
Single scanner with multiple strategy modes.

Replaces: scan_market.py, scan_alpha.py, scan_validated.py, scan_legendary.py, scan_ultimate.py

Usage:
    python scanner.py                           # Default: validated watchlist
    python scanner.py --strategy market         # General market scan
    python scanner.py --strategy alpha          # High-alpha symbols
    python scanner.py --strategy validated      # Cost-validated symbols
    python scanner.py --strategy legendary      # LEGENDARY short-only
    python scanner.py --strategy ultimate       # ULTIMATE portfolios
    python scanner.py --list-strategies         # Show all strategies
    python scanner.py AAPL TSLA NVDA           # Scan specific symbols
"""

import argparse
import sys
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.signals.unified_scorer import UnifiedSignalScorer
from src.market_data.live_fetcher import LiveMarketFetcher

# =============================================================================
# STRATEGY CONFIGURATIONS
# =============================================================================

STRATEGIES: Dict[str, Dict[str, Any]] = {
    "market": {
        "description": "General market scan - core validated symbols",
        "symbols": [
            'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',  # Quantum
            'BITF', 'RIOT',  # BTC Miners
            'LAZR', 'FCEL',  # Lidar, Clean Energy
            'SPY', 'QQQ',  # Market reference
        ],
        "min_score": 15,
        "direction": "both",
        "filters": {},
    },
    "alpha": {
        "description": "High-alpha symbols from backtests",
        "groups": {
            "miners": ['CLSK', 'MARA', 'RIOT', 'COIN', 'BITF', 'HIVE'],
            "leveraged": ['SOXL', 'SOXS', 'TQQQ', 'SQQQ', 'TNA', 'LABU'],
            "tech": ['PLTR', 'TSLA', 'SHOP', 'NVDA', 'AMD'],
            "international": ['EWZ', 'EWJ', 'KWEB', 'FXI'],
        },
        "min_score": 25,
        "direction": "both",
        "filters": {},
    },
    "validated": {
        "description": "Cost-validated symbols (PF >= 1.0 after costs)",
        "symbols": {
            'IONQ': {"alpha": 53.72, "win_rate": 74.6, "pf": 1.76},
            'RGTI': {"alpha": 63.58, "win_rate": 76.6, "pf": 1.69},
            'QUBT': {"alpha": 63.22, "win_rate": 75.1, "pf": 1.70},
            'QBTS': {"alpha": 39.11, "win_rate": 67.1, "pf": 1.50},
            'ARQQ': {"alpha": 71.08, "win_rate": 68.2, "pf": 1.49},
            'BITF': {"alpha": 41.70, "win_rate": 74.2, "pf": 1.61},
            'RIOT': {"alpha": 43.87, "win_rate": 74.8, "pf": 1.59},
            'LAZR': {"alpha": 114.84, "win_rate": 66.2, "pf": 1.55},
            'FCEL': {"alpha": 27.50, "win_rate": 60.4, "pf": 1.28},
            'WKHS': {"alpha": 65.04, "win_rate": 61.6, "pf": 1.23},
            'LCID': {"alpha": 52.29, "win_rate": 59.4, "pf": 1.23},
            'OPEN': {"alpha": 39.38, "win_rate": 63.2, "pf": 1.19},
        },
        "min_score": 35,
        "direction": "both",
        "filters": {},
    },
    "legendary": {
        "description": "LEGENDARY short-only with timing filters",
        "symbols": ['QBTS', 'SOUN', 'RIOT', 'QUBT', 'BLNK'],
        "min_score": 75,
        "direction": "short",
        "filters": {
            "best_days": [0, 3],  # Monday, Thursday
            "best_hours": [9, 10, 14],
            "min_vix": 15.0,
            "avoid_regimes": ["BULLISH", "RANGING"],
        },
    },
    "ultimate": {
        "description": "ULTIMATE short-only - maximum diversification",
        "portfolios": {
            "elite": ['QBTS', 'SOUN', 'RIOT', 'QUBT'],
            "extended": ['QBTS', 'SOUN', 'RIOT', 'QUBT', 'BLNK'],
            "mega": ['QBTS', 'SOUN', 'RIOT', 'QUBT', 'BLNK', 'UPST', 'CHPT', 'LCID'],
        },
        "min_score": 75,
        "direction": "short",
        "filters": {
            "best_days": [0, 3],
            "best_hours": [9, 10, 14],
            "min_vix": 15.0,
            "avoid_regimes": ["BULLISH", "RANGING"],
        },
    },
}


def load_watchlist() -> List[str]:
    """Load validated watchlist from JSON file."""
    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"
    if watchlist_path.exists():
        with open(watchlist_path) as f:
            data = json.load(f)
            return data.get("validated", [])
    return STRATEGIES["market"]["symbols"]


def get_vix() -> float:
    """Get current VIX level."""
    try:
        import yfinance as yf
        ticker = yf.Ticker('^VIX')
        df = ticker.history(period='1d', interval='1m')
        if not df.empty:
            return df['Close'].iloc[-1]
    except Exception:
        pass
    return 20.0


def check_filters(filters: Dict, regime: str = None) -> tuple[bool, str]:
    """Check if current conditions pass strategy filters."""
    if not filters:
        return True, "No filters"

    now = datetime.now()

    # Day filter
    if "best_days" in filters:
        if now.weekday() not in filters["best_days"]:
            return False, f"Not best day ({now.strftime('%A')})"

    # Hour filter
    if "best_hours" in filters:
        if now.hour not in filters["best_hours"]:
            return False, f"Not best hour ({now.hour}:00)"

    # VIX filter
    if "min_vix" in filters:
        vix = get_vix()
        if vix < filters["min_vix"]:
            return False, f"VIX too low ({vix:.1f})"

    # Regime filter
    if regime and "avoid_regimes" in filters:
        for avoid in filters["avoid_regimes"]:
            if avoid in regime:
                return False, f"Regime filter ({regime})"

    return True, "Filters passed"


def scan_symbols(
    symbols: List[str],
    min_score: float = 25,
    direction: str = "both",
    filters: Dict = None,
    interval: str = "5m",
    show_stats: bool = False,
    symbol_stats: Dict = None,
) -> List[Dict]:
    """
    Scan symbols for trading signals.

    Args:
        symbols: List of symbols to scan
        min_score: Minimum absolute score
        direction: 'both', 'long', or 'short'
        filters: Strategy filters (timing, VIX, regime)
        interval: Bar interval
        show_stats: Show alpha/win_rate stats
        symbol_stats: Dict of symbol -> {alpha, win_rate, pf}

    Returns:
        List of signal dictionaries
    """
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()
    results = []

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval=interval, days=5)
            if df is None or len(df) < 100:
                continue

            signal = scorer.generate_signal(df, symbol)

            # Score filter
            if abs(signal.score) < min_score:
                continue

            # Direction filter
            if direction == "long" and signal.score < 0:
                continue
            if direction == "short" and signal.score > 0:
                continue

            # Strategy filters (timing, VIX, regime)
            if filters:
                passed, reason = check_filters(filters, regime=None)
                if not passed:
                    continue

            result = {
                "symbol": symbol,
                "score": signal.score,
                "direction": "LONG" if signal.score > 0 else "SHORT",
                "quality": signal.entry_quality,
                "price": signal.price,
                "stop": signal.stop_loss,
                "target": signal.target,
                "rr": signal.risk_reward,
            }

            # Add stats if available
            if symbol_stats and symbol in symbol_stats:
                stats = symbol_stats[symbol]
                result["alpha"] = stats.get("alpha", 0)
                result["win_rate"] = stats.get("win_rate", 0)
                result["pf"] = stats.get("pf", 0)

            results.append(result)

        except Exception:
            continue

    # Sort by absolute score
    results.sort(key=lambda x: abs(x["score"]), reverse=True)
    return results


def print_results(results: List[Dict], strategy_name: str, show_stats: bool = False):
    """Print scan results."""
    print(f"\n{'='*70}")
    print(f"SCANNER: {strategy_name.upper()}")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*70}")

    if not results:
        print("\nNo signals found above threshold.")
        return

    # Header
    if show_stats:
        print(f"\n{'Symbol':<8} {'Dir':<6} {'Score':>6} {'Quality':<10} "
              f"{'Price':>10} {'R:R':>5} {'Alpha':>7} {'WR':>5}")
    else:
        print(f"\n{'Symbol':<8} {'Dir':<6} {'Score':>6} {'Quality':<10} "
              f"{'Price':>10} {'Stop':>10} {'Target':>10} {'R:R':>5}")
    print("-" * 70)

    for r in results:
        if show_stats and "alpha" in r:
            print(f"{r['symbol']:<8} {r['direction']:<6} {r['score']:>+6.0f} "
                  f"{r['quality']:<10} ${r['price']:>9.2f} {r['rr']:>4.1f}x "
                  f"{r.get('alpha', 0):>+6.1f}% {r.get('win_rate', 0):>4.0f}%")
        else:
            print(f"{r['symbol']:<8} {r['direction']:<6} {r['score']:>+6.0f} "
                  f"{r['quality']:<10} ${r['price']:>9.2f} ${r['stop']:>9.2f} "
                  f"${r['target']:>9.2f} {r['rr']:>4.1f}x")

    # Summary
    longs = [r for r in results if r["score"] > 0]
    shorts = [r for r in results if r["score"] < 0]

    print(f"\n{'='*70}")
    print(f"Total: {len(results)} signals ({len(longs)} long, {len(shorts)} short)")

    if longs:
        best = max(longs, key=lambda x: x["score"])
        print(f"Best LONG:  {best['symbol']} (Score: {best['score']:+.0f})")
    if shorts:
        best = min(shorts, key=lambda x: x["score"])
        print(f"Best SHORT: {best['symbol']} (Score: {best['score']:+.0f})")

    print(f"{'='*70}\n")


def list_strategies():
    """Print available strategies."""
    print("\nAvailable strategies:")
    print("-" * 50)
    for name, config in STRATEGIES.items():
        desc = config.get("description", "No description")
        print(f"  {name:<15} {desc}")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Unified market scanner with multiple strategies",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scanner.py                         # Scan validated watchlist
  python scanner.py --strategy alpha        # High-alpha symbols
  python scanner.py --strategy validated    # Cost-validated only
  python scanner.py --strategy legendary    # Short-only with filters
  python scanner.py AAPL TSLA NVDA          # Scan specific symbols
  python scanner.py --list-strategies       # Show all strategies
        """
    )

    parser.add_argument(
        'symbols', nargs='*',
        help='Specific symbols to scan (overrides strategy)'
    )
    parser.add_argument(
        '--strategy', '-s',
        choices=list(STRATEGIES.keys()),
        default='market',
        help='Strategy to use (default: market)'
    )
    parser.add_argument(
        '--portfolio', '-p',
        help='Portfolio within strategy (for ultimate: elite/extended/mega)'
    )
    parser.add_argument(
        '--min-score', '-m',
        type=float,
        help='Minimum score (overrides strategy default)'
    )
    parser.add_argument(
        '--interval', '-i',
        default='5m',
        help='Bar interval (default: 5m)'
    )
    parser.add_argument(
        '--watchlist', '-w',
        action='store_true',
        help='Use validated_watchlist.json'
    )
    parser.add_argument(
        '--list-strategies',
        action='store_true',
        help='List available strategies'
    )
    parser.add_argument(
        '--no-filters',
        action='store_true',
        help='Disable strategy filters (timing, VIX)'
    )

    args = parser.parse_args()

    if args.list_strategies:
        list_strategies()
        return

    # Get strategy config
    strategy = STRATEGIES[args.strategy]
    strategy_name = args.strategy

    # Determine symbols to scan
    if args.symbols:
        symbols = [s.upper() for s in args.symbols]
        strategy_name = f"custom ({len(symbols)} symbols)"
    elif args.watchlist:
        symbols = load_watchlist()
        strategy_name = f"watchlist ({len(symbols)} symbols)"
    elif "portfolios" in strategy and args.portfolio:
        portfolio_name = args.portfolio.lower()
        if portfolio_name in strategy["portfolios"]:
            symbols = strategy["portfolios"][portfolio_name]
            strategy_name = f"{args.strategy}/{portfolio_name}"
        else:
            print(f"Unknown portfolio: {args.portfolio}")
            print(f"Available: {list(strategy['portfolios'].keys())}")
            return
    elif "groups" in strategy:
        # Flatten all groups
        symbols = []
        for group_symbols in strategy["groups"].values():
            symbols.extend(group_symbols)
        symbols = list(set(symbols))
    elif "symbols" in strategy:
        if isinstance(strategy["symbols"], dict):
            symbols = list(strategy["symbols"].keys())
        else:
            symbols = strategy["symbols"]
    else:
        symbols = load_watchlist()

    # Get parameters
    min_score = args.min_score or strategy.get("min_score", 25)
    direction = strategy.get("direction", "both")
    filters = {} if args.no_filters else strategy.get("filters", {})

    # Get symbol stats if available
    symbol_stats = None
    show_stats = False
    if isinstance(strategy.get("symbols"), dict):
        symbol_stats = strategy["symbols"]
        show_stats = True

    print(f"\nScanning {len(symbols)} symbols...")
    print(f"Strategy: {strategy_name}")
    print(f"Min Score: {min_score} | Direction: {direction} | Interval: {args.interval}")

    # Check filters first
    if filters:
        passed, reason = check_filters(filters)
        if not passed:
            print(f"\nFilter check failed: {reason}")
            print("Use --no-filters to override")
            return

    # Run scan
    try:
        results = scan_symbols(
            symbols=symbols,
            min_score=min_score,
            direction=direction,
            filters=filters,
            interval=args.interval,
            show_stats=show_stats,
            symbol_stats=symbol_stats,
        )
        print_results(results, strategy_name, show_stats)

    except KeyboardInterrupt:
        print("\nScan interrupted.")
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
