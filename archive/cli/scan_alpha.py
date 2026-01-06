#!/usr/bin/env python3
"""
High-Alpha Symbol Scanner
=========================
Scans the validated high-alpha symbols for trading opportunities.

Based on 62-symbol mass backtest (2026-01-03):
- BTC miners: avg +18% alpha, 76% win rate
- Leveraged ETFs: avg 77% win rate
- Tech volatile: avg +6% alpha, 73% win rate

Usage:
    python scan_alpha.py                # Scan all high-alpha symbols
    python scan_alpha.py --miners       # BTC miners only
    python scan_alpha.py --leveraged    # Leveraged ETFs only
    python scan_alpha.py --min-score 40 # Higher threshold
"""
import argparse
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# Validated high-alpha symbols (from 62-symbol mass backtest)
SYMBOL_GROUPS = {
    "miners": {
        "symbols": ["CLSK", "MARA", "RIOT", "COIN", "BITF", "HIVE"],
        "description": "BTC Miners - Avg +18% alpha, 76% win rate",
        "expected_alpha": "+15-25%"
    },
    "leveraged": {
        "symbols": ["SOXL", "SOXS", "TQQQ", "SQQQ", "TNA", "LABU"],
        "description": "Leveraged ETFs - Avg 77% win rate",
        "expected_win_rate": "70-82%"
    },
    "tech": {
        "symbols": ["PLTR", "TSLA", "SHOP", "NVDA", "AMD"],
        "description": "Tech Volatile - Avg +6% alpha, 73% win rate",
        "expected_alpha": "+4-11%"
    },
    "international": {
        "symbols": ["EWZ", "EWJ", "KWEB", "FXI"],
        "description": "International - Selected alpha generators",
        "expected_alpha": "+3-5%"
    }
}

def scan_symbols(symbols: list, min_score: int = 25, interval: str = "5m"):
    """Scan symbols and return signals."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = []

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval=interval, days=5)
            if df is None or len(df) < 100:
                continue

            signal = scorer.generate_signal(df, symbol)
            
            if abs(signal.score) >= min_score:
                results.append({
                    "symbol": symbol,
                    "score": signal.score,
                    "direction": signal.direction,
                    "quality": signal.entry_quality,
                    "price": signal.price,
                    "stop": signal.stop_loss,
                    "target": signal.target,
                    "rr": signal.risk_reward
                })
        except Exception as e:
            pass
    
    # Sort by absolute score
    results.sort(key=lambda x: abs(x["score"]), reverse=True)
    return results

def main():
    parser = argparse.ArgumentParser(description="Scan high-alpha symbols")
    parser.add_argument("--miners", action="store_true", help="BTC miners only")
    parser.add_argument("--leveraged", action="store_true", help="Leveraged ETFs only")
    parser.add_argument("--tech", action="store_true", help="Tech stocks only")
    parser.add_argument("--all", action="store_true", help="All groups (default)")
    parser.add_argument("--min-score", type=int, default=25, help="Min score threshold")
    parser.add_argument("--interval", default="5m", help="Bar interval")
    
    args = parser.parse_args()
    
    # Determine which groups to scan
    groups_to_scan = []
    if args.miners:
        groups_to_scan.append("miners")
    if args.leveraged:
        groups_to_scan.append("leveraged")
    if args.tech:
        groups_to_scan.append("tech")
    if not groups_to_scan or args.all:
        groups_to_scan = list(SYMBOL_GROUPS.keys())
    
    print("=" * 70)
    print(f"HIGH-ALPHA SCANNER - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)
    print(f"Min Score: {args.min_score} | Interval: {args.interval}")
    print("=" * 70)
    
    all_results = []
    
    for group_name in groups_to_scan:
        group = SYMBOL_GROUPS[group_name]
        print(f"\n{group_name.upper()}: {group['description']}")
        print("-" * 50)
        
        results = scan_symbols(group["symbols"], args.min_score, args.interval)
        
        if results:
            for r in results:
                direction_str = "LONG " if r["score"] > 0 else "SHORT"
                print(f"  {r['symbol']:<6} {direction_str} Score:{r['score']:>+5.0f} "
                      f"Quality:{r['quality']:<9} Price:${r['price']:.2f} R:R:{r['rr']:.1f}x")
                all_results.append({**r, "group": group_name})
        else:
            print("  No signals above threshold")
    
    # Summary
    if all_results:
        print("\n" + "=" * 70)
        print("TOP OPPORTUNITIES")
        print("=" * 70)
        
        all_results.sort(key=lambda x: abs(x["score"]), reverse=True)
        
        longs = [r for r in all_results if r["score"] > 0]
        shorts = [r for r in all_results if r["score"] < 0]
        
        if longs:
            best = longs[0]
            print(f"\nBest LONG:  {best['symbol']} (Score: {best['score']:+.0f}, {best['quality']})")
            print(f"  Entry: ${best['price']:.2f} | Stop: ${best['stop']:.2f} | Target: ${best['target']:.2f}")
        
        if shorts:
            best = shorts[0]
            print(f"\nBest SHORT: {best['symbol']} (Score: {best['score']:+.0f}, {best['quality']})")
            print(f"  Entry: ${best['price']:.2f} | Stop: ${best['stop']:.2f} | Target: ${best['target']:.2f}")
        
        print("\n" + "=" * 70)
        print(f"Total signals: {len(all_results)} ({len(longs)} long, {len(shorts)} short)")
        print("=" * 70)
    else:
        print("\n" + "=" * 70)
        print("No signals above threshold. Market may be ranging.")
        print("=" * 70)

if __name__ == "__main__":
    main()
