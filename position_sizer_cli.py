#!/usr/bin/env python3
"""
Position Sizer CLI
==================
Calculate optimal position size for any trade.

Usage:
    python position_sizer_cli.py AAPL 150 145 160    # Entry, stop, target
    python position_sizer_cli.py AAPL --auto         # Auto from signal
    python position_sizer_cli.py --risk-pct 1.5      # Custom risk %
    python position_sizer_cli.py --portfolio 50000   # Custom portfolio
"""

import argparse
import sys
from typing import Dict, Any, Optional

sys.path.insert(0, '.')


def calculate_position_size(
    entry_price: float,
    stop_loss: float,
    target_price: float,
    portfolio_value: float,
    risk_pct: float = 2.0,
    max_position_pct: float = 20.0
) -> Dict[str, Any]:
    """Calculate optimal position size."""

    # Calculate risk per share
    risk_per_share = abs(entry_price - stop_loss)
    reward_per_share = abs(target_price - entry_price)

    if risk_per_share <= 0:
        return {'error': 'Invalid stop loss - same as entry'}

    # Risk/reward ratio
    rr_ratio = reward_per_share / risk_per_share

    # Dollar risk allowed
    dollar_risk = portfolio_value * (risk_pct / 100)

    # Shares based on risk
    risk_based_shares = int(dollar_risk / risk_per_share)

    # Max shares based on position limit
    max_position_value = portfolio_value * (max_position_pct / 100)
    position_limited_shares = int(max_position_value / entry_price)

    # Use smaller of two
    optimal_shares = min(risk_based_shares, position_limited_shares)

    # Calculate values
    position_value = optimal_shares * entry_price
    actual_risk = optimal_shares * risk_per_share
    potential_profit = optimal_shares * reward_per_share

    # Break-even win rate for this R:R
    be_win_rate = 1 / (1 + rr_ratio) * 100

    return {
        'shares': optimal_shares,
        'entry_price': entry_price,
        'stop_loss': stop_loss,
        'target': target_price,
        'position_value': position_value,
        'position_pct': position_value / portfolio_value * 100,
        'risk_per_share': risk_per_share,
        'dollar_risk': actual_risk,
        'risk_pct_actual': actual_risk / portfolio_value * 100,
        'potential_profit': potential_profit,
        'risk_reward': rr_ratio,
        'break_even_win_rate': be_win_rate,
        'risk_based_shares': risk_based_shares,
        'position_limited_shares': position_limited_shares,
        'limiting_factor': 'risk' if risk_based_shares <= position_limited_shares else 'position_limit'
    }


def get_signal_prices(symbol: str) -> Optional[Dict[str, float]]:
    """Get entry/stop/target from recent signal."""
    try:
        from src.persistence.signal_store import SignalStore
        store = SignalStore()

        signals = store.get_signals(symbol=symbol, limit=1)
        if signals:
            s = signals[0]
            return {
                'entry': s.get('entry_price', 0),
                'stop': s.get('stop_loss', 0),
                'target': s.get('target', 0),
                'score': s.get('score', 0)
            }
    except (ImportError, FileNotFoundError, KeyError):
        pass

    return None


def print_sizing(result: Dict[str, Any], symbol: str) -> None:
    """Print formatted sizing results."""
    print("\n" + "=" * 50)
    print(f"POSITION SIZE CALCULATOR - {symbol}")
    print("=" * 50)

    if 'error' in result:
        print(f"Error: {result['error']}")
        return

    print(f"\nPRICES:")
    print(f"  Entry: ${result['entry_price']:.2f}")
    print(f"  Stop Loss: ${result['stop_loss']:.2f}")
    print(f"  Target: ${result['target']:.2f}")

    print(f"\nRISK ANALYSIS:")
    print(f"  Risk per Share: ${result['risk_per_share']:.2f}")
    print(f"  Risk/Reward: {result['risk_reward']:.2f}:1")
    print(f"  Break-even Win Rate: {result['break_even_win_rate']:.1f}%")

    print(f"\nPOSITION SIZING:")
    print(f"  Optimal Shares: {result['shares']}")
    print(f"  Position Value: ${result['position_value']:,.2f}")
    print(f"  Position %: {result['position_pct']:.1f}%")

    print(f"\nRISK/REWARD:")
    print(f"  Dollar at Risk: ${result['dollar_risk']:.2f}")
    print(f"  Actual Risk %: {result['risk_pct_actual']:.2f}%")
    print(f"  Potential Profit: ${result['potential_profit']:.2f}")

    print(f"\nLIMITING FACTOR: {result['limiting_factor'].upper()}")
    if result['limiting_factor'] == 'position_limit':
        print(f"  (Could buy {result['risk_based_shares']} shares based on risk,")
        print(f"   but limited to {result['position_limited_shares']} by position size)")

    print("\n" + "=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Position size calculator")
    parser.add_argument("symbol", help="Trading symbol")
    parser.add_argument("entry", type=float, nargs='?', default=0, help="Entry price")
    parser.add_argument("stop", type=float, nargs='?', default=0, help="Stop loss price")
    parser.add_argument("target", type=float, nargs='?', default=0, help="Target price")
    parser.add_argument("--auto", action="store_true", help="Get prices from signal")
    parser.add_argument("--portfolio", type=float, default=100000, help="Portfolio value")
    parser.add_argument("--risk-pct", type=float, default=2.0, help="Risk percent per trade")
    parser.add_argument("--max-position", type=float, default=20.0, help="Max position percent")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    symbol = args.symbol.upper()

    # Get prices
    if args.auto or (args.entry == 0):
        signal = get_signal_prices(symbol)
        if signal and signal['entry'] > 0:
            entry = signal['entry']
            stop = signal['stop']
            target = signal['target']
            print(f"Using prices from signal (score: {signal['score']})")
        else:
            print(f"No signal found for {symbol}. Please provide prices.")
            return
    else:
        entry = args.entry
        stop = args.stop
        target = args.target

    if entry <= 0:
        print("Error: Entry price is required")
        return

    if stop <= 0:
        # Default 5% stop
        stop = entry * 0.95 if target > entry else entry * 1.05

    if target <= 0:
        # Default 10% target
        target = entry * 1.10 if stop < entry else entry * 0.90

    result = calculate_position_size(
        entry_price=entry,
        stop_loss=stop,
        target_price=target,
        portfolio_value=args.portfolio,
        risk_pct=args.risk_pct,
        max_position_pct=args.max_position
    )

    if args.json:
        import json
        print(json.dumps(result, indent=2))
    else:
        print_sizing(result, symbol)


if __name__ == "__main__":
    main()
