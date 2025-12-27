#!/usr/bin/env python3
"""
Pre-Trade Checklist
===================
Run before any trade to ensure all conditions are favorable.

Usage:
    python pretrade_check.py AAPL long
    python pretrade_check.py TSLA short --shares 50
    python pretrade_check.py BTC-USD long --quick
"""

import argparse
import sys
from datetime import datetime
from typing import Dict, Any, List, Tuple

# Add project root to path
sys.path.insert(0, '.')

from src.utils.market_hours import MarketHours, MarketType, get_market_status
from src.utils.validation import validate_signal, ValidationResult
from src.risk.position_validator import PositionRiskValidator, validate_trade_risk
from src.risk.drawdown_protector import DrawdownProtector, TradingState
from src.signals.confirmation import SignalConfirmation, ConfirmationStrength


class PreTradeChecker:
    """
    Pre-trade checklist to validate all conditions before entering a trade.
    """

    def __init__(self, portfolio_value: float = 100000.0):
        self.portfolio_value = portfolio_value
        self.market_hours = MarketHours()
        self.risk_validator = PositionRiskValidator()
        self.drawdown_protector = DrawdownProtector(initial_capital=portfolio_value)
        self.signal_confirmation = SignalConfirmation()

    def check_market_hours(self, symbol: str) -> Tuple[bool, str]:
        """Check if market is open and tradeable."""
        can_trade, reason = self.market_hours.should_trade(symbol)
        return can_trade, reason

    def check_drawdown(self, current_value: float) -> Tuple[bool, str, float]:
        """Check drawdown protection status."""
        self.drawdown_protector.update(current_value)
        can_trade, reason, multiplier = self.drawdown_protector.can_trade()
        return can_trade, reason, multiplier

    def check_position_risk(
        self,
        symbol: str,
        shares: int,
        entry_price: float,
        stop_loss: float,
        target: float,
        direction: str
    ) -> Tuple[bool, str, float]:
        """Validate position risk."""
        is_valid, reason, size_mult = validate_trade_risk(
            symbol=symbol,
            shares=shares,
            entry_price=entry_price,
            stop_loss=stop_loss,
            target=target,
            direction=direction,
            portfolio_value=self.portfolio_value
        )
        return is_valid, reason, size_mult

    def run_full_check(
        self,
        symbol: str,
        direction: str,
        shares: int = 100,
        entry_price: float = 0,
        stop_loss: float = 0,
        target: float = 0,
        current_portfolio_value: float = None
    ) -> Dict[str, Any]:
        """
        Run full pre-trade checklist.

        Returns dict with all check results.
        """
        if current_portfolio_value:
            self.portfolio_value = current_portfolio_value

        results = {
            'symbol': symbol,
            'direction': direction,
            'shares': shares,
            'timestamp': datetime.now().isoformat(),
            'checks': [],
            'all_passed': True,
            'can_trade': True,
            'recommended_size_multiplier': 1.0,
            'warnings': [],
            'blockers': []
        }

        # Calculate default prices if not provided
        if entry_price <= 0:
            entry_price = 100.0  # Placeholder
        if stop_loss <= 0:
            if direction.lower() in ['long', 'buy']:
                stop_loss = entry_price * 0.95  # 5% stop
            else:
                stop_loss = entry_price * 1.05
        if target <= 0:
            if direction.lower() in ['long', 'buy']:
                target = entry_price * 1.10  # 10% target
            else:
                target = entry_price * 0.90

        # 1. Market Hours Check
        market_ok, market_reason = self.check_market_hours(symbol)
        results['checks'].append({
            'name': 'Market Hours',
            'passed': market_ok,
            'details': market_reason
        })
        if not market_ok:
            results['blockers'].append(f"Market: {market_reason}")
            results['can_trade'] = False

        # 2. Drawdown Check
        dd_ok, dd_reason, dd_mult = self.check_drawdown(self.portfolio_value)
        results['checks'].append({
            'name': 'Drawdown Protection',
            'passed': dd_ok,
            'details': dd_reason,
            'size_multiplier': dd_mult
        })
        if not dd_ok:
            results['blockers'].append(f"Drawdown: {dd_reason}")
            results['can_trade'] = False
        if dd_mult < 1.0:
            results['recommended_size_multiplier'] = min(
                results['recommended_size_multiplier'],
                dd_mult
            )
            results['warnings'].append(f"Reduce size to {dd_mult*100:.0f}% due to drawdown")

        # 3. Position Risk Check
        risk_ok, risk_reason, risk_mult = self.check_position_risk(
            symbol, shares, entry_price, stop_loss, target, direction
        )
        results['checks'].append({
            'name': 'Position Risk',
            'passed': risk_ok,
            'details': risk_reason,
            'size_multiplier': risk_mult
        })
        if not risk_ok:
            results['blockers'].append(f"Risk: {risk_reason}")
            results['can_trade'] = False
        if risk_mult < 1.0:
            results['recommended_size_multiplier'] = min(
                results['recommended_size_multiplier'],
                risk_mult
            )
            results['warnings'].append(f"Reduce size to {risk_mult*100:.0f}% due to risk limits")

        # 4. Risk/Reward Check
        if direction.lower() in ['long', 'buy']:
            risk = entry_price - stop_loss
            reward = target - entry_price
        else:
            risk = stop_loss - entry_price
            reward = entry_price - target

        if risk > 0:
            rr_ratio = reward / risk
            rr_ok = rr_ratio >= 1.5
            results['checks'].append({
                'name': 'Risk/Reward Ratio',
                'passed': rr_ok,
                'details': f"R:R = {rr_ratio:.2f}:1 (min 1.5:1)",
                'ratio': rr_ratio
            })
            if not rr_ok:
                results['warnings'].append(f"Poor R:R ratio: {rr_ratio:.2f}:1")
        else:
            results['checks'].append({
                'name': 'Risk/Reward Ratio',
                'passed': False,
                'details': "Invalid stop loss placement"
            })
            results['blockers'].append("Invalid stop loss")

        # 5. Position Size Check
        trade_value = shares * entry_price
        position_pct = trade_value / self.portfolio_value * 100
        size_ok = position_pct <= 20
        results['checks'].append({
            'name': 'Position Size',
            'passed': size_ok,
            'details': f"{position_pct:.1f}% of portfolio (max 20%)",
            'position_pct': position_pct
        })
        if not size_ok:
            results['warnings'].append(f"Position too large: {position_pct:.1f}%")

        # 6. Time of Day Check
        now = datetime.now()
        hour = now.hour
        minute = now.minute

        # Avoid first and last 15 minutes
        if (hour == 9 and minute < 45) or (hour == 15 and minute >= 45):
            results['checks'].append({
                'name': 'Time of Day',
                'passed': False,
                'details': "Avoid trading in first/last 15 minutes"
            })
            results['warnings'].append("High volatility period - consider waiting")
        else:
            results['checks'].append({
                'name': 'Time of Day',
                'passed': True,
                'details': "Good trading time"
            })

        # Calculate final recommendation
        results['all_passed'] = all(c['passed'] for c in results['checks'])

        if results['can_trade']:
            if results['all_passed']:
                results['recommendation'] = "PROCEED - All checks passed"
            elif not results['blockers']:
                results['recommendation'] = "PROCEED WITH CAUTION - Some warnings"
            else:
                results['recommendation'] = "WAIT - Address warnings first"
        else:
            results['recommendation'] = "DO NOT TRADE - Blockers present"

        return results


def print_checklist(results: Dict[str, Any]) -> None:
    """Print formatted checklist results."""
    print("\n" + "=" * 60)
    print("PRE-TRADE CHECKLIST")
    print("=" * 60)
    print(f"Symbol: {results['symbol']}")
    print(f"Direction: {results['direction'].upper()}")
    print(f"Shares: {results['shares']}")
    print(f"Time: {results['timestamp']}")
    print("-" * 60)

    print("\nCHECKS:")
    for check in results['checks']:
        status = "[OK]" if check['passed'] else "[X]"
        print(f"  {status} {check['name']}: {check['details']}")

    if results['warnings']:
        print("\nWARNINGS:")
        for w in results['warnings']:
            print(f"  - {w}")

    if results['blockers']:
        print("\nBLOCKERS:")
        for b in results['blockers']:
            print(f"  ! {b}")

    print("\n" + "-" * 60)
    print(f"SIZE MULTIPLIER: {results['recommended_size_multiplier']:.0%}")
    print(f"RECOMMENDATION: {results['recommendation']}")
    print("=" * 60 + "\n")

    # Exit with appropriate code
    if results['can_trade']:
        return 0
    return 1


def main():
    parser = argparse.ArgumentParser(description="Pre-trade checklist")
    parser.add_argument("symbol", help="Trading symbol (e.g., AAPL, BTC-USD)")
    parser.add_argument("direction", choices=['long', 'short', 'buy', 'sell'],
                        help="Trade direction")
    parser.add_argument("--shares", type=int, default=100, help="Number of shares")
    parser.add_argument("--entry", type=float, default=0, help="Entry price")
    parser.add_argument("--stop", type=float, default=0, help="Stop loss price")
    parser.add_argument("--target", type=float, default=0, help="Target price")
    parser.add_argument("--portfolio", type=float, default=100000, help="Portfolio value")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    checker = PreTradeChecker(portfolio_value=args.portfolio)

    results = checker.run_full_check(
        symbol=args.symbol.upper(),
        direction=args.direction,
        shares=args.shares,
        entry_price=args.entry,
        stop_loss=args.stop,
        target=args.target
    )

    if args.json:
        import json
        print(json.dumps(results, indent=2))
    else:
        exit_code = print_checklist(results)
        sys.exit(exit_code)


if __name__ == "__main__":
    main()
