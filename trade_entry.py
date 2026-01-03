#!/usr/bin/env python3
"""
Trade Entry
===========
Unified trade entry command with full validation.

Usage:
    python trade_entry.py AAPL long 100         # Enter trade
    python trade_entry.py TSLA short --auto     # Auto from signal
    python trade_entry.py NVDA long --dry-run   # Simulate only
"""

import argparse
import sys
from datetime import datetime
from typing import Dict, Any, Optional

sys.path.insert(0, '.')


def get_signal_for_symbol(symbol: str) -> Optional[Dict[str, Any]]:
    """Get the latest signal for a symbol."""
    try:
        from src.persistence.signal_store import SignalStore
        store = SignalStore()

        signals = store.get_signals(symbol=symbol, limit=1)
        return signals[0] if signals else None
    except (ImportError, FileNotFoundError, KeyError):
        return None


def run_pretrade_checks(
    symbol: str,
    direction: str,
    shares: int,
    entry_price: float,
    stop_loss: float,
    target: float,
    portfolio_value: float
) -> Dict[str, Any]:
    """Run all pre-trade validations."""
    from src.utils.market_hours import MarketHours, MarketType
    from src.risk.position_validator import PositionRiskValidator

    checks = {
        'passed': True,
        'errors': [],
        'warnings': [],
        'size_multiplier': 1.0
    }

    # Market hours check
    hours = MarketHours()
    is_crypto = symbol.endswith('-USD') or symbol in ['BTC', 'ETH', 'SOL']
    market_type = MarketType.CRYPTO if is_crypto else MarketType.US_EQUITY
    status = hours.get_market_status(market_type)

    if not status.trading_allowed:
        checks['errors'].append(f"Market: {status.reason}")
        checks['passed'] = False

    # Risk validation
    validator = PositionRiskValidator()
    result = validator.validate_position(
        symbol=symbol,
        shares=shares,
        entry_price=entry_price,
        stop_loss=stop_loss,
        target=target,
        direction=direction,
        portfolio_value=portfolio_value
    )

    if result.overall_action.value == 'reject':
        checks['passed'] = False
        checks['errors'].extend(result.warnings)
    elif result.overall_action.value == 'reduce':
        checks['warnings'].extend(result.warnings)
        checks['size_multiplier'] = result.size_multiplier

    return checks


def execute_paper_trade(
    symbol: str,
    direction: str,
    shares: int,
    entry_price: float,
    stop_loss: float,
    target: float
) -> Dict[str, Any]:
    """Execute trade in paper trading system."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio
        portfolio = PaperPortfolio()

        result = portfolio.open_position(
            symbol=symbol,
            direction=direction,
            shares=shares,
            entry_price=entry_price,
            stop_loss=stop_loss,
            target=target
        )

        return {
            'success': True,
            'position': result,
            'message': f"Opened {direction} position: {shares} {symbol} @ ${entry_price:.2f}"
        }
    except Exception as e:
        return {
            'success': False,
            'error': str(e)
        }


def print_trade_summary(
    symbol: str,
    direction: str,
    shares: int,
    entry: float,
    stop: float,
    target: float,
    checks: Dict,
    executed: bool = False
) -> None:
    """Print trade summary."""
    print("\n" + "=" * 50)
    print("TRADE ENTRY" + (" - EXECUTED" if executed else " - DRY RUN"))
    print("=" * 50)

    print(f"\nSymbol: {symbol}")
    print(f"Direction: {direction.upper()}")
    print(f"Shares: {shares}")

    print(f"\nPrices:")
    print(f"  Entry: ${entry:.2f}")
    print(f"  Stop: ${stop:.2f}")
    print(f"  Target: ${target:.2f}")

    # Risk/reward
    if direction.lower() == 'long':
        risk = entry - stop
        reward = target - entry
    else:
        risk = stop - entry
        reward = entry - target

    if risk > 0:
        rr = reward / risk
        print(f"\nRisk/Reward: {rr:.2f}:1")
        print(f"Risk: ${risk * shares:.2f}")
        print(f"Potential Profit: ${reward * shares:.2f}")

    if checks.get('errors'):
        print("\nERRORS:")
        for e in checks['errors']:
            print(f"  ! {e}")

    if checks.get('warnings'):
        print("\nWARNINGS:")
        for w in checks['warnings']:
            print(f"  - {w}")

    if checks['passed']:
        if executed:
            print("\nSTATUS: TRADE EXECUTED")
        else:
            print("\nSTATUS: CHECKS PASSED (dry run)")
    else:
        print("\nSTATUS: BLOCKED - Fix errors above")

    print("=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Trade entry with validation")
    parser.add_argument("symbol", help="Trading symbol")
    parser.add_argument("direction", nargs='?', choices=['long', 'short', 'buy', 'sell'],
                        help="Trade direction")
    parser.add_argument("shares", nargs='?', type=int, default=0, help="Number of shares")
    parser.add_argument("--auto", action="store_true", help="Use signal for parameters")
    parser.add_argument("--entry", type=float, default=0, help="Entry price")
    parser.add_argument("--stop", type=float, default=0, help="Stop loss")
    parser.add_argument("--target", type=float, default=0, help="Target price")
    parser.add_argument("--portfolio", type=float, default=100000, help="Portfolio value")
    parser.add_argument("--dry-run", action="store_true", help="Validate only, don't execute")
    parser.add_argument("--force", action="store_true", help="Execute despite warnings")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    symbol = args.symbol.upper()

    # Get signal if auto mode or missing params
    signal = None
    if args.auto or not args.direction:
        signal = get_signal_for_symbol(symbol)
        if signal:
            print(f"Using signal: score {signal.get('score', 0)}")

    # Determine direction
    if args.direction:
        direction = 'long' if args.direction in ['long', 'buy'] else 'short'
    elif signal:
        direction = 'long' if signal.get('score', 0) > 0 else 'short'
    else:
        print("Error: Direction required (or use --auto with a signal)")
        return

    # Determine prices
    entry = args.entry or (signal.get('entry_price', 0) if signal else 0)
    stop = args.stop or (signal.get('stop_loss', 0) if signal else 0)
    target = args.target or (signal.get('target', 0) if signal else 0)

    if entry <= 0:
        print("Error: Entry price required")
        return

    # Default stop/target if not provided
    if stop <= 0:
        stop = entry * 0.95 if direction == 'long' else entry * 1.05
    if target <= 0:
        target = entry * 1.10 if direction == 'long' else entry * 0.90

    # Determine shares
    shares = args.shares
    if shares <= 0:
        # Default: 2% risk
        risk_per_share = abs(entry - stop)
        if risk_per_share > 0:
            risk_amount = args.portfolio * 0.02
            shares = int(risk_amount / risk_per_share)
        else:
            shares = 10

    # Run checks
    checks = run_pretrade_checks(
        symbol, direction, shares, entry, stop, target, args.portfolio
    )

    # Adjust shares if needed
    if checks['size_multiplier'] < 1.0:
        original_shares = shares
        shares = int(shares * checks['size_multiplier'])
        checks['warnings'].append(f"Reduced from {original_shares} to {shares} shares")

    # Execute or simulate
    executed = False
    if not args.dry_run and (checks['passed'] or args.force):
        result = execute_paper_trade(symbol, direction, shares, entry, stop, target)
        executed = result.get('success', False)
        if not executed:
            checks['errors'].append(result.get('error', 'Execution failed'))

    if args.json:
        import json
        output = {
            'symbol': symbol,
            'direction': direction,
            'shares': shares,
            'entry': entry,
            'stop': stop,
            'target': target,
            'checks': checks,
            'executed': executed
        }
        print(json.dumps(output, indent=2))
    else:
        print_trade_summary(symbol, direction, shares, entry, stop, target, checks, executed)


if __name__ == "__main__":
    main()
