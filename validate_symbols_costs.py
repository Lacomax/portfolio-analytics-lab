#!/usr/bin/env python3
"""
Validate all symbols with realistic transaction costs.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from backtest_signals import SignalBacktester

SYMBOLS = [
    # Quantum
    "IONQ", "RGTI", "QUBT", "ARQQ",
    # BTC Miners
    "MARA", "CLSK", "RIOT",
    # BTC Proxies
    "MSTR", "COIN",
    # Tech Volatile
    "TSLA", "PLTR", "ARM", "SMCI",
    # ETFs
    "SPY", "QQQ", "TQQQ", "SOXL", "SQQQ",
    # Crypto
    "BTC-USD", "ETH-USD", "SOL-USD",
]

def main():
    print("=" * 80)
    print("SYMBOL VALIDATION WITH REALISTIC COSTS (30-day backtest)")
    print("=" * 80)
    print(f"{'Symbol':<10} {'Trades':>6} {'WinRate':>8} {'PF':>6} {'Return':>8} {'B&H':>8} {'Alpha':>8} {'Verdict':<12}")
    print("-" * 80)

    profitable = []
    marginal = []
    unprofitable = []

    for symbol in SYMBOLS:
        try:
            bt = SignalBacktester(
                position_size_pct=0.15,
                adaptive_sizing=True,
                realistic_costs=True,
                trail_activation_pct=0.5
            )
            result = bt.run_backtest(symbol, days=30)

            alpha = result.total_return - result.buy_hold_return

            if alpha > 0 and result.profit_factor >= 1.0:
                verdict = "PROFITABLE"
                profitable.append((symbol, alpha, result.win_rate, result.profit_factor))
            elif alpha > 0:
                verdict = "MARGINAL"
                marginal.append((symbol, alpha, result.win_rate, result.profit_factor))
            else:
                verdict = "UNPROFITABLE"
                unprofitable.append((symbol, alpha, result.win_rate, result.profit_factor))

            print(f"{symbol:<10} {result.total_trades:>6} {result.win_rate:>7.1%} {result.profit_factor:>6.2f} {result.total_return:>+7.2%} {result.buy_hold_return:>+7.2%} {alpha:>+7.2%} {verdict:<12}")

        except Exception as e:
            print(f"{symbol:<10} ERROR: {e}")

    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)

    print(f"\nPROFITABLE ({len(profitable)}):")
    for s, a, wr, pf in sorted(profitable, key=lambda x: -x[1]):
        print(f"  {s}: +{a:.2%} alpha, {wr:.1%} win rate, {pf:.2f} PF")

    print(f"\nMARGINAL ({len(marginal)}):")
    for s, a, wr, pf in sorted(marginal, key=lambda x: -x[1]):
        print(f"  {s}: +{a:.2%} alpha, {wr:.1%} win rate, {pf:.2f} PF")

    print(f"\nUNPROFITABLE ({len(unprofitable)}):")
    for s, a, wr, pf in sorted(unprofitable, key=lambda x: x[1]):
        print(f"  {s}: {a:.2%} alpha, {wr:.1%} win rate, {pf:.2f} PF")

if __name__ == "__main__":
    main()
