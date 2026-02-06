#!/usr/bin/env python3
"""
ER (Efficiency Ratio) Impact Backtest
=====================================
Tests different ER thresholds to find optimal value.

Hypothesis: Current ER threshold (0.20 stocks, 0.10 crypto) may be filtering
too many good signals or not enough bad signals.

Usage:
    python backtests/backtest_er_impact.py                    # Full test
    python backtests/backtest_er_impact.py --months 6         # 6 months
    python backtests/backtest_er_impact.py --asset crypto     # Crypto only

Created: 2026-01-30
"""

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# CONFIGURATION
# =============================================================================

INITIAL_CAPITAL = 10000.0
MAX_POSITIONS = 5
MAX_POSITION_PCT = 0.20
COMMISSION_CRYPTO = 0.0014
COMMISSION_STOCK = 0.0008

ATR_PERIOD = 14
ATR_MULTIPLIER_STOP = 2.0
ATR_MULTIPLIER_TARGET = 3.0
BREAKEVEN_PCT = 0.75  # C8 FIX: 0.75% matches config.yaml exit.breakeven_pct

# Fixed parameters (isolate ER impact)
FIXED_RR = 1.2  # Minimum R:R (permissive)
FIXED_SCORE = 40  # Minimum score

# ER values to test
ER_VALUES = [0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40]

# Symbol lists
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "DOT-USD",
    "ADA-USD",
    "ATOM-USD",
    "NEAR-USD",
    "AVAX-USD",
    "LINK-USD",
    "BNB-USD",
    "LTC-USD",
    "MANA-USD",
    "SAND-USD",
    "FET-USD",
]

STOCK_SYMBOLS = [
    "NVDA",
    "AAPL",
    "MRNA",
    "UPST",
    "QBTS",
    "GE",
    "HOOD",
    "PLTR",
    "BA.L",
    "TEF.MC",
    "RIO.L",
    "RR.L",
    "HSBA.L",
    "SAN.MC",
]


@dataclass
class ERTrade:
    """Trade record with Efficiency Ratio (ER) tracking for ER impact analysis."""

    symbol: str
    direction: str
    entry_price: float
    entry_time: datetime
    entry_er: float  # ER at entry (specific to ER impact backtest)
    exit_price: float = 0.0
    exit_time: datetime | None = None
    pnl: float = 0.0
    exit_reason: str = ""
    shares: float = 0.0
    stop_loss: float = 0.0
    target: float = 0.0
    commission: float = 0.0


@dataclass
class ERResult:
    er_threshold: float
    asset_type: str
    total_signals: int = 0
    signals_passed_er: int = 0
    signals_filtered_er: int = 0
    filter_rate: float = 0.0
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0.0
    net_pnl: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    avg_er_winners: float = 0.0  # Average ER of winning trades
    avg_er_losers: float = 0.0  # Average ER of losing trades
    sharpe: float = 0.0

    # ER distribution analysis
    er_below_10: int = 0  # Signals with ER < 0.10
    er_10_20: int = 0  # Signals with ER 0.10-0.20
    er_20_30: int = 0  # Signals with ER 0.20-0.30
    er_above_30: int = 0  # Signals with ER > 0.30


def run_er_backtest(
    symbols: list[str],
    interval: str,
    months: int,
    er_threshold: float,
    asset_type: str,
    verbose: bool = False,
) -> ERResult:
    """Run backtest with specific ER threshold."""

    result = ERResult(er_threshold=er_threshold, asset_type=asset_type)

    scorer = UnifiedSignalScorer()
    trades: list[ERTrade] = []
    equity_curve = [INITIAL_CAPITAL]

    # Download data
    end_date = datetime.now()
    start_date = end_date - timedelta(days=months * 30)

    all_data = {}
    for symbol in symbols:
        try:
            df = yf.download(
                symbol,
                start=start_date,
                end=end_date,
                interval=interval,
                progress=False,
            )

            # Flatten MultiIndex
            if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                df.columns = df.columns.get_level_values(0)

            if len(df) > 50:
                df["tr"] = np.maximum(
                    df["High"] - df["Low"],
                    np.maximum(
                        abs(df["High"] - df["Close"].shift(1)),
                        abs(df["Low"] - df["Close"].shift(1)),
                    ),
                )
                df["atr"] = df["tr"].rolling(ATR_PERIOD).mean()
                all_data[symbol] = df
        except Exception as e:
            if verbose:
                print(f"  Error: {symbol}: {e}")

    if not all_data:
        return result

    # Get common dates
    common_dates = None
    for df in all_data.values():
        dates = set(df.index)
        common_dates = (
            dates if common_dates is None else common_dates.intersection(dates)
        )

    if not common_dates:
        return result

    common_dates = sorted(common_dates)

    # Simulate
    positions = {}
    equity = INITIAL_CAPITAL
    peak_equity = INITIAL_CAPITAL

    commission_rate = COMMISSION_CRYPTO if asset_type == "crypto" else COMMISSION_STOCK
    trail_mult = 1.5 if asset_type == "crypto" else 2.5

    for _i, date in enumerate(common_dates[50:], 50):
        # Update positions
        for symbol in list(positions.keys()):
            if symbol not in all_data or date not in all_data[symbol].index:
                continue

            pos = positions[symbol]
            bar = all_data[symbol].loc[date]
            current_price = bar["Close"]
            atr = bar["atr"] if not pd.isna(bar["atr"]) else pos.entry_price * 0.02

            exit_reason = None
            exit_price = current_price

            if pos.direction == "long":
                if current_price <= pos.stop_loss:
                    exit_reason = "stop_loss"
                    exit_price = pos.stop_loss
                elif current_price >= pos.target:
                    exit_reason = "target"
                    exit_price = pos.target
                else:
                    pct_gain = (current_price - pos.entry_price) / pos.entry_price * 100
                    if pct_gain >= BREAKEVEN_PCT:
                        pos.stop_loss = max(pos.stop_loss, pos.entry_price)
                    new_trail = current_price - atr * trail_mult
                    if new_trail > pos.stop_loss:
                        pos.stop_loss = new_trail
            else:
                if current_price >= pos.stop_loss:
                    exit_reason = "stop_loss"
                    exit_price = pos.stop_loss
                elif current_price <= pos.target:
                    exit_reason = "target"
                    exit_price = pos.target
                else:
                    pct_gain = (pos.entry_price - current_price) / pos.entry_price * 100
                    if pct_gain >= BREAKEVEN_PCT:
                        pos.stop_loss = min(pos.stop_loss, pos.entry_price)
                    new_trail = current_price + atr * trail_mult
                    if new_trail < pos.stop_loss:
                        pos.stop_loss = new_trail

            if exit_reason:
                if pos.direction == "long":
                    raw_pnl = (exit_price - pos.entry_price) * pos.shares
                else:
                    raw_pnl = (pos.entry_price - exit_price) * pos.shares

                exit_commission = exit_price * pos.shares * commission_rate
                net_pnl = raw_pnl - pos.commission - exit_commission

                pos.exit_price = exit_price
                pos.exit_time = date
                pos.exit_reason = exit_reason
                pos.pnl = net_pnl
                pos.commission += exit_commission

                trades.append(pos)
                equity += net_pnl
                del positions[symbol]

        peak_equity = max(peak_equity, equity)
        equity_curve.append(equity)

        if len(positions) >= MAX_POSITIONS:
            continue

        # Check for new entries
        for symbol in all_data:
            if symbol in positions or len(positions) >= MAX_POSITIONS:
                continue

            df = all_data[symbol]
            if date not in df.index:
                continue

            idx = df.index.get_loc(date)
            if idx < 50:
                continue

            lookback_df = df.iloc[idx - 50 : idx + 1].copy()

            try:
                signal = scorer.generate_signal(lookback_df, symbol)
            except Exception:
                continue

            if not signal or signal.entry_quality not in ("EXCELLENT", "GOOD"):
                continue

            score = abs(signal.score)
            if score < FIXED_SCORE:
                continue

            raw_direction = signal.direction
            if raw_direction in ("STRONG_LONG", "LONG"):
                direction = "long"
            elif raw_direction in ("STRONG_SHORT", "SHORT"):
                direction = "short"
            else:
                continue

            # Get signal's ER
            signal_er = (
                signal.efficiency_ratio
                if hasattr(signal, "efficiency_ratio") and signal.efficiency_ratio
                else 0
            )

            result.total_signals += 1

            # ER distribution tracking
            if signal_er < 0.10:
                result.er_below_10 += 1
            elif signal_er < 0.20:
                result.er_10_20 += 1
            elif signal_er < 0.30:
                result.er_20_30 += 1
            else:
                result.er_above_30 += 1

            # ER FILTER
            if signal_er < er_threshold:
                result.signals_filtered_er += 1
                continue

            result.signals_passed_er += 1

            # R:R check
            signal_rr = (
                signal.risk_reward
                if hasattr(signal, "risk_reward") and signal.risk_reward
                else 0
            )
            if signal_rr < FIXED_RR:
                continue

            bar = df.loc[date]
            current_price = bar["Close"]
            atr = bar["atr"] if not pd.isna(bar["atr"]) else current_price * 0.02

            if hasattr(signal, "stop_loss") and signal.stop_loss:
                stop_loss = signal.stop_loss
                target = signal.target
            else:
                if direction == "long":
                    stop_loss = current_price - atr * ATR_MULTIPLIER_STOP
                    target = current_price + atr * ATR_MULTIPLIER_TARGET
                else:
                    stop_loss = current_price + atr * ATR_MULTIPLIER_STOP
                    target = current_price - atr * ATR_MULTIPLIER_TARGET

            position_value = equity * MAX_POSITION_PCT
            shares = position_value / current_price
            entry_commission = current_price * shares * commission_rate

            pos = ERTrade(
                symbol=symbol,
                direction=direction,
                entry_price=current_price,
                entry_time=date,
                entry_er=signal_er,
                shares=shares,
                stop_loss=stop_loss,
                target=target,
                commission=entry_commission,
            )
            positions[symbol] = pos

    # Close remaining positions
    for symbol, pos in positions.items():
        if symbol in all_data:
            exit_price = all_data[symbol]["Close"].iloc[-1]
            if pos.direction == "long":
                raw_pnl = (exit_price - pos.entry_price) * pos.shares
            else:
                raw_pnl = (pos.entry_price - exit_price) * pos.shares

            exit_commission = exit_price * pos.shares * commission_rate
            pos.pnl = raw_pnl - pos.commission - exit_commission
            pos.commission += exit_commission
            pos.exit_reason = "end"
            trades.append(pos)

    # Calculate metrics
    result.total_trades = len(trades)
    result.filter_rate = (
        result.signals_filtered_er / result.total_signals * 100
        if result.total_signals > 0
        else 0
    )

    if trades:
        winners = [t for t in trades if t.pnl > 0]
        losers = [t for t in trades if t.pnl <= 0]

        result.wins = len(winners)
        result.losses = len(losers)
        result.net_pnl = sum(t.pnl for t in trades)
        result.win_rate = len(winners) / len(trades) if trades else 0

        if winners:
            result.avg_win = sum(t.pnl for t in winners) / len(winners)
            result.avg_er_winners = sum(t.entry_er for t in winners) / len(winners)
        if losers:
            result.avg_loss = abs(sum(t.pnl for t in losers) / len(losers))
            result.avg_er_losers = sum(t.entry_er for t in losers) / len(losers)

        gross_wins = sum(t.pnl for t in winners) if winners else 0
        gross_losses = abs(sum(t.pnl for t in losers)) if losers else 0
        result.profit_factor = gross_wins / gross_losses if gross_losses > 0 else 0

        if len(equity_curve) > 1:
            returns = pd.Series(equity_curve).pct_change().dropna()
            if returns.std() > 0:
                result.sharpe = (returns.mean() / returns.std()) * np.sqrt(252 * 6)

    return result


def run_er_sweep(asset_type: str, months: int, verbose: bool = True) -> list[ERResult]:
    """Run ER sweep for an asset type."""

    if asset_type == "crypto":
        symbols = CRYPTO_SYMBOLS
        interval = "4h"
    else:
        symbols = STOCK_SYMBOLS
        interval = "1h"

    print(f"\n{'='*70}")
    print(f"ER IMPACT ANALYSIS: {asset_type.upper()}")
    print(f"{'='*70}")
    print(f"Symbols: {len(symbols)}")
    print(f"Interval: {interval}")
    print(f"Months: {months}")
    print(f"Fixed R:R: >= {FIXED_RR}")
    print(f"Fixed Score: >= {FIXED_SCORE}")
    print(f"ER values to test: {ER_VALUES}")
    print(f"{'='*70}\n")

    results = []

    for er in ER_VALUES:
        if verbose:
            print(f"Testing ER >= {er:.2f}...", end=" ", flush=True)

        result = run_er_backtest(
            symbols=symbols,
            interval=interval,
            months=months,
            er_threshold=er,
            asset_type=asset_type,
            verbose=False,
        )
        results.append(result)

        if verbose:
            print(
                f"Signals: {result.total_signals}, Filtered: {result.filter_rate:.0f}%, "
                f"Trades: {result.total_trades}, WR: {result.win_rate*100:.1f}%, "
                f"PnL: ${result.net_pnl:.2f}"
            )

    return results


def print_er_analysis(results: list[ERResult]):
    """Print comprehensive ER analysis."""

    if not results:
        return

    asset_type = results[0].asset_type

    print(f"\n{'='*90}")
    print(f"ER IMPACT RESULTS: {asset_type.upper()}")
    print(f"{'='*90}")

    print(
        f"\n{'ER':>6} {'Signals':>8} {'Filtered':>9} {'Trades':>7} {'Wins':>5} {'WR%':>6} "
        f"{'Net PnL':>10} {'PF':>6} {'AvgER Win':>10} {'AvgER Loss':>10}"
    )
    print("-" * 90)

    for r in results:
        print(
            f"{r.er_threshold:>6.2f} {r.total_signals:>8} {r.filter_rate:>8.0f}% "
            f"{r.total_trades:>7} {r.wins:>5} {r.win_rate*100:>5.1f}% "
            f"${r.net_pnl:>9.2f} {r.profit_factor:>6.2f} "
            f"{r.avg_er_winners:>10.3f} {r.avg_er_losers:>10.3f}"
        )

    # Find optimal ER
    profitable = [r for r in results if r.net_pnl > 0 and r.total_trades >= 10]
    if profitable:
        best_pnl = max(profitable, key=lambda x: x.net_pnl)
        best_pf = max(profitable, key=lambda x: x.profit_factor)
        best_wr = max(profitable, key=lambda x: x.win_rate)

        print(f"\n{'='*90}")
        print("OPTIMAL ER THRESHOLDS")
        print(f"{'='*90}")
        print(
            f"Best by Net PnL:       ER >= {best_pnl.er_threshold:.2f} (${best_pnl.net_pnl:.2f}, {best_pnl.total_trades} trades)"
        )
        print(
            f"Best by Profit Factor: ER >= {best_pf.er_threshold:.2f} (PF={best_pf.profit_factor:.2f}, {best_pf.total_trades} trades)"
        )
        print(
            f"Best by Win Rate:      ER >= {best_wr.er_threshold:.2f} (WR={best_wr.win_rate*100:.1f}%, {best_wr.total_trades} trades)"
        )

    # ER distribution analysis (from ER=0 baseline)
    baseline = next((r for r in results if r.er_threshold == 0), None)
    if baseline and baseline.total_signals > 0:
        print(f"\n{'='*90}")
        print("SIGNAL ER DISTRIBUTION (baseline, no filter)")
        print(f"{'='*90}")
        total = baseline.total_signals
        print(
            f"ER < 0.10:    {baseline.er_below_10:>5} ({baseline.er_below_10/total*100:>5.1f}%) - Very choppy"
        )
        print(
            f"ER 0.10-0.20: {baseline.er_10_20:>5} ({baseline.er_10_20/total*100:>5.1f}%) - Choppy"
        )
        print(
            f"ER 0.20-0.30: {baseline.er_20_30:>5} ({baseline.er_20_30/total*100:>5.1f}%) - Moderate trend"
        )
        print(
            f"ER > 0.30:    {baseline.er_above_30:>5} ({baseline.er_above_30/total*100:>5.1f}%) - Strong trend"
        )

    # Winner vs Loser ER comparison
    baseline_with_trades = next(
        (r for r in results if r.er_threshold == 0 and r.total_trades > 0), None
    )
    if baseline_with_trades:
        print(f"\n{'='*90}")
        print("WINNER VS LOSER ER ANALYSIS (no ER filter)")
        print(f"{'='*90}")
        print(f"Average ER of WINNERS: {baseline_with_trades.avg_er_winners:.3f}")
        print(f"Average ER of LOSERS:  {baseline_with_trades.avg_er_losers:.3f}")

        if baseline_with_trades.avg_er_winners > baseline_with_trades.avg_er_losers:
            diff = (
                baseline_with_trades.avg_er_winners - baseline_with_trades.avg_er_losers
            )
            print(f"→ Winners have {diff:.3f} HIGHER ER than losers")
            print(
                f"→ RECOMMENDATION: ER filter IS useful, threshold ~{baseline_with_trades.avg_er_losers:.2f}"
            )
        else:
            print("→ Winners and losers have similar ER")
            print(f"→ RECOMMENDATION: ER filter may NOT be useful for {asset_type}")


def main():
    parser = argparse.ArgumentParser(description="ER Impact Backtest")
    parser.add_argument("--asset", choices=["crypto", "stock", "both"], default="both")
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--output", type=str)

    args = parser.parse_args()

    all_results = []

    if args.asset in ("crypto", "both"):
        crypto_results = run_er_sweep("crypto", args.months)
        all_results.extend(crypto_results)
        print_er_analysis(crypto_results)

    if args.asset in ("stock", "both"):
        stock_results = run_er_sweep("stock", args.months)
        all_results.extend(stock_results)
        print_er_analysis(stock_results)

    # Save results
    output_path = (
        Path(args.output)
        if args.output
        else Path(__file__).parent / "er_impact_results.json"
    )

    with open(output_path, "w") as f:
        json.dump(
            [
                {
                    "er": r.er_threshold,
                    "asset": r.asset_type,
                    "signals": r.total_signals,
                    "filtered_pct": round(r.filter_rate, 1),
                    "trades": r.total_trades,
                    "wins": r.wins,
                    "win_rate": round(r.win_rate * 100, 1),
                    "net_pnl": round(r.net_pnl, 2),
                    "profit_factor": round(r.profit_factor, 2),
                    "avg_er_winners": round(r.avg_er_winners, 3),
                    "avg_er_losers": round(r.avg_er_losers, 3),
                }
                for r in all_results
            ],
            f,
            indent=2,
        )

    print(f"\nResults saved to: {output_path}")


if __name__ == "__main__":
    main()
