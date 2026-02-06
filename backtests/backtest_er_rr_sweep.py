#!/usr/bin/env python3
"""
ER/R:R/Score Parametric Sweep Backtest
======================================
Finds optimal values for:
- Efficiency Ratio (ER): Perry Kaufman filter for choppy markets
- Risk:Reward (R:R): Minimum R:R to enter
- Min Score: Signal strength threshold

Usage:
    python backtests/backtest_er_rr_sweep.py                    # Full sweep (180 combos)
    python backtests/backtest_er_rr_sweep.py --quick            # Quick sweep (30 combos)
    python backtests/backtest_er_rr_sweep.py --asset crypto     # Crypto only
    python backtests/backtest_er_rr_sweep.py --asset stock      # Stock only
    python backtests/backtest_er_rr_sweep.py --months 6         # 6 months of data

Created: 2026-01-30
Purpose: Investigate why MAX portfolio is too restrictive
"""

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

from src.config import get_config
from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# CONFIGURATION
# =============================================================================

_cfg = get_config()

# Base settings
INITIAL_CAPITAL = 10000.0
MAX_POSITIONS = 5
MAX_POSITION_PCT = 0.20
COMMISSION_CRYPTO = 0.0014  # 0.14%
COMMISSION_STOCK = 0.0008  # $0.80 per trade estimated

# ATR settings (from config)
ATR_PERIOD = 14
ATR_MULTIPLIER_STOP = 2.0
ATR_MULTIPLIER_TRAIL_CRYPTO = 1.5
ATR_MULTIPLIER_TRAIL_STOCK = 2.5
ATR_MULTIPLIER_TARGET = 3.0

# Breakeven (C8 FIX: 0.75% matches config.yaml exit.breakeven_pct)
BREAKEVEN_PCT = 0.75  # Move to breakeven at +0.75%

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
    # US
    "NVDA",
    "AAPL",
    "MRNA",
    "UPST",
    "QBTS",
    "GE",
    "HOOD",
    "PLTR",
    # European
    "BA.L",
    "TEF.MC",
    "RIO.L",
    "RR.L",
    "HSBA.L",
    "SAN.MC",
    "AZN.L",
    "INGA.AS",
]

# =============================================================================
# PARAMETER GRID
# =============================================================================

# Full sweep grid
ER_VALUES = [0.0, 0.05, 0.10, 0.15, 0.20, 0.25]
RR_VALUES = [1.0, 1.2, 1.5, 2.0, 2.5, 3.0]
SCORE_VALUES = [35, 40, 45, 50, 55]

# Quick sweep grid
ER_VALUES_QUICK = [0.0, 0.10, 0.20]
RR_VALUES_QUICK = [1.2, 2.0, 3.0]
SCORE_VALUES_QUICK = [40, 50]

# =============================================================================
# EFFICIENCY RATIO CALCULATION
# =============================================================================


def calculate_efficiency_ratio(prices: pd.Series, period: int = 10) -> float:
    """
    Calculate Perry Kaufman's Efficiency Ratio.

    ER = |Net Change| / Sum of |Individual Changes|

    ER close to 1.0 = Strong trend (efficient price movement)
    ER close to 0.0 = Choppy/ranging market (inefficient)

    Args:
        prices: Price series (close prices)
        period: Lookback period

    Returns:
        Efficiency ratio between 0 and 1
    """
    if len(prices) < period + 1:
        return 0.0

    # Net change over period
    net_change = abs(prices.iloc[-1] - prices.iloc[-period - 1])

    # Sum of absolute individual changes
    individual_changes = prices.diff().abs().iloc[-period:]
    sum_changes = individual_changes.sum()

    if sum_changes == 0:
        return 0.0

    return net_change / sum_changes


def calculate_risk_reward(
    entry: float, stop: float, target: float, direction: str
) -> float:
    """Calculate R:R ratio for a trade setup."""
    if direction == "long":
        risk = entry - stop
        reward = target - entry
    else:  # short
        risk = stop - entry
        reward = entry - target

    if risk <= 0:
        return 0.0

    return reward / risk


# =============================================================================
# BACKTEST ENGINE
# =============================================================================


@dataclass
class SweepTrade:
    """Trade record for parametric sweep backtests (includes stop/target tracking)."""

    symbol: str
    direction: str
    entry_price: float
    entry_time: datetime
    exit_price: float = 0.0
    exit_time: datetime | None = None
    pnl: float = 0.0
    exit_reason: str = ""
    shares: float = 0.0
    stop_loss: float = 0.0
    target: float = 0.0
    commission: float = 0.0


@dataclass
class BacktestResult:
    er_threshold: float
    rr_threshold: float
    min_score: int
    asset_type: str
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    gross_pnl: float = 0.0
    total_commission: float = 0.0
    net_pnl: float = 0.0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    max_drawdown: float = 0.0
    sharpe: float = 0.0
    signals_seen: int = 0
    signals_filtered_er: int = 0
    signals_filtered_rr: int = 0
    signals_filtered_score: int = 0

    def to_dict(self) -> dict:
        return {
            "er": self.er_threshold,
            "rr": self.rr_threshold,
            "score": self.min_score,
            "asset": self.asset_type,
            "trades": self.total_trades,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": round(self.win_rate * 100, 1),
            "net_pnl": round(self.net_pnl, 2),
            "profit_factor": round(self.profit_factor, 2),
            "sharpe": round(self.sharpe, 2),
            "max_dd": round(self.max_drawdown, 2),
            "filtered_er": self.signals_filtered_er,
            "filtered_rr": self.signals_filtered_rr,
            "filtered_score": self.signals_filtered_score,
        }


def run_single_backtest(
    symbols: list[str],
    interval: str,
    months: int,
    er_threshold: float,
    rr_threshold: float,
    min_score: int,
    asset_type: str,
    verbose: bool = False,
) -> BacktestResult:
    """Run a single backtest with specific parameters."""

    result = BacktestResult(
        er_threshold=er_threshold,
        rr_threshold=rr_threshold,
        min_score=min_score,
        asset_type=asset_type,
    )

    scorer = UnifiedSignalScorer()
    trades: list[SweepTrade] = []
    equity_curve = [INITIAL_CAPITAL]

    # Download data for all symbols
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

            # Flatten MultiIndex columns if present (yfinance issue)
            if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                df.columns = df.columns.get_level_values(0)

            if len(df) > 50:
                # Calculate ATR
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
                print(f"  Error downloading {symbol}: {e}")

    if not all_data:
        return result

    # Get common date range
    common_dates = None
    for _symbol, df in all_data.items():
        dates = set(df.index)
        if common_dates is None:
            common_dates = dates
        else:
            common_dates = common_dates.intersection(dates)

    if not common_dates:
        return result

    common_dates = sorted(common_dates)

    # Simulate trading
    positions = {}  # symbol -> Trade
    equity = INITIAL_CAPITAL
    peak_equity = INITIAL_CAPITAL
    max_dd = 0.0

    # Commission rate
    commission_rate = COMMISSION_CRYPTO if asset_type == "crypto" else COMMISSION_STOCK

    # Trail multiplier
    trail_mult = (
        ATR_MULTIPLIER_TRAIL_CRYPTO
        if asset_type == "crypto"
        else ATR_MULTIPLIER_TRAIL_STOCK
    )

    for _i, date in enumerate(common_dates[50:], 50):  # Skip warmup
        # Update existing positions
        symbols_to_close = []
        for symbol, pos in list(positions.items()):
            if symbol not in all_data:
                continue

            df = all_data[symbol]
            if date not in df.index:
                continue

            bar = df.loc[date]
            current_price = bar["Close"]
            atr = bar["atr"] if not pd.isna(bar["atr"]) else pos.entry_price * 0.02

            # Check exit conditions
            exit_reason = None
            exit_price = current_price

            if pos.direction == "long":
                # Stop loss hit
                if current_price <= pos.stop_loss:
                    exit_reason = "stop_loss"
                    exit_price = pos.stop_loss
                # Target hit
                elif current_price >= pos.target:
                    exit_reason = "target"
                    exit_price = pos.target
                # Update trailing stop
                else:
                    # Breakeven check
                    pct_gain = (current_price - pos.entry_price) / pos.entry_price * 100
                    if pct_gain >= BREAKEVEN_PCT:
                        new_stop = max(pos.stop_loss, pos.entry_price)
                        pos.stop_loss = new_stop
                    # Trailing stop
                    new_trail = current_price - atr * trail_mult
                    if new_trail > pos.stop_loss:
                        pos.stop_loss = new_trail
            else:  # short
                # Stop loss hit
                if current_price >= pos.stop_loss:
                    exit_reason = "stop_loss"
                    exit_price = pos.stop_loss
                # Target hit
                elif current_price <= pos.target:
                    exit_reason = "target"
                    exit_price = pos.target
                # Update trailing stop
                else:
                    # Breakeven check
                    pct_gain = (pos.entry_price - current_price) / pos.entry_price * 100
                    if pct_gain >= BREAKEVEN_PCT:
                        new_stop = min(pos.stop_loss, pos.entry_price)
                        pos.stop_loss = new_stop
                    # Trailing stop
                    new_trail = current_price + atr * trail_mult
                    if new_trail < pos.stop_loss:
                        pos.stop_loss = new_trail

            if exit_reason:
                # Calculate P&L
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
                symbols_to_close.append(symbol)

        # Remove closed positions
        for symbol in symbols_to_close:
            del positions[symbol]

        # Track drawdown
        peak_equity = max(peak_equity, equity)
        dd = (peak_equity - equity) / peak_equity * 100
        max_dd = max(max_dd, dd)

        equity_curve.append(equity)

        # Check for new entries (limit positions)
        if len(positions) >= MAX_POSITIONS:
            continue

        # Generate and filter signals
        for symbol in all_data:
            if symbol in positions:
                continue

            df = all_data[symbol]
            if date not in df.index:
                continue

            # Get lookback data for signal generation
            idx = df.index.get_loc(date)
            if idx < 50:
                continue

            lookback_df = df.iloc[idx - 50 : idx + 1].copy()

            # Generate signal
            try:
                signal = scorer.generate_signal(lookback_df, symbol)
            except Exception:
                continue

            if not signal or signal.entry_quality not in ("EXCELLENT", "GOOD"):
                continue

            result.signals_seen += 1

            score = abs(signal.score)
            raw_direction = signal.direction

            # Convert direction format
            if raw_direction in ("STRONG_LONG", "LONG"):
                direction = "long"
            elif raw_direction in ("STRONG_SHORT", "SHORT"):
                direction = "short"
            else:
                direction = "neutral"

            if direction == "neutral":
                continue

            # FILTER 1: Score threshold
            if score < min_score:
                result.signals_filtered_score += 1
                continue

            # Get current bar data
            bar = df.loc[date]
            current_price = bar["Close"]
            atr = bar["atr"] if not pd.isna(bar["atr"]) else current_price * 0.02

            # FILTER 2: Efficiency Ratio (use signal's ER if available)
            if er_threshold > 0:
                er = (
                    signal.efficiency_ratio
                    if hasattr(signal, "efficiency_ratio") and signal.efficiency_ratio
                    else 0
                )
                if er < er_threshold:
                    result.signals_filtered_er += 1
                    continue

            # Use signal's stop/target if available, otherwise calculate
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

            # FILTER 3: Risk:Reward threshold (use signal's R:R if available)
            if hasattr(signal, "risk_reward") and signal.risk_reward:
                rr = signal.risk_reward
            else:
                rr = calculate_risk_reward(current_price, stop_loss, target, direction)

            if rr < rr_threshold:
                result.signals_filtered_rr += 1
                continue

            # Position sizing
            position_value = equity * MAX_POSITION_PCT
            shares = position_value / current_price
            entry_commission = current_price * shares * commission_rate

            # Open position
            pos = SweepTrade(
                symbol=symbol,
                direction=direction,
                entry_price=current_price,
                entry_time=date,
                shares=shares,
                stop_loss=stop_loss,
                target=target,
                commission=entry_commission,
            )
            positions[symbol] = pos

            if len(positions) >= MAX_POSITIONS:
                break

    # Close any remaining positions at last price
    for symbol, pos in positions.items():
        if symbol in all_data:
            df = all_data[symbol]
            exit_price = df["Close"].iloc[-1]

            if pos.direction == "long":
                raw_pnl = (exit_price - pos.entry_price) * pos.shares
            else:
                raw_pnl = (pos.entry_price - exit_price) * pos.shares

            exit_commission = exit_price * pos.shares * commission_rate
            net_pnl = raw_pnl - pos.commission - exit_commission

            pos.exit_price = exit_price
            pos.exit_time = common_dates[-1]
            pos.exit_reason = "end_of_backtest"
            pos.pnl = net_pnl
            pos.commission += exit_commission

            trades.append(pos)
            equity += net_pnl

    # Calculate metrics
    result.total_trades = len(trades)

    if trades:
        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]

        result.wins = len(wins)
        result.losses = len(losses)
        result.gross_pnl = sum(t.pnl + t.commission for t in trades)
        result.total_commission = sum(t.commission for t in trades)
        result.net_pnl = sum(t.pnl for t in trades)
        result.win_rate = len(wins) / len(trades) if trades else 0

        if wins:
            result.avg_win = sum(t.pnl for t in wins) / len(wins)
        if losses:
            result.avg_loss = abs(sum(t.pnl for t in losses) / len(losses))

        gross_wins = sum(t.pnl for t in wins) if wins else 0
        gross_losses = abs(sum(t.pnl for t in losses)) if losses else 0
        result.profit_factor = gross_wins / gross_losses if gross_losses > 0 else 0

        result.max_drawdown = max_dd

        # Sharpe (simplified)
        if len(equity_curve) > 1:
            returns = pd.Series(equity_curve).pct_change().dropna()
            if returns.std() > 0:
                result.sharpe = (returns.mean() / returns.std()) * np.sqrt(
                    252 * (24 / 4)
                )  # Annualized for 4h

    return result


def run_sweep(
    asset_type: str, months: int, quick: bool = False, verbose: bool = True
) -> list[BacktestResult]:
    """Run parameter sweep for an asset type."""

    if asset_type == "crypto":
        symbols = CRYPTO_SYMBOLS
        interval = "4h"
    else:
        symbols = STOCK_SYMBOLS
        interval = "1h"

    # Select grid
    if quick:
        er_values = ER_VALUES_QUICK
        rr_values = RR_VALUES_QUICK
        score_values = SCORE_VALUES_QUICK
    else:
        er_values = ER_VALUES
        rr_values = RR_VALUES
        score_values = SCORE_VALUES

    combos = list(product(er_values, rr_values, score_values))
    total_combos = len(combos)

    print(f"\n{'='*60}")
    print(f"PARAMETER SWEEP: {asset_type.upper()}")
    print(f"{'='*60}")
    print(f"Symbols: {len(symbols)}")
    print(f"Interval: {interval}")
    print(f"Months: {months}")
    print(f"Combinations: {total_combos}")
    print(f"ER values: {er_values}")
    print(f"R:R values: {rr_values}")
    print(f"Score values: {score_values}")
    print(f"{'='*60}\n")

    results = []

    for i, (er, rr, score) in enumerate(combos):
        if verbose:
            print(
                f"[{i+1}/{total_combos}] ER={er:.2f}, R:R={rr:.1f}, Score={score}...",
                end=" ",
                flush=True,
            )

        result = run_single_backtest(
            symbols=symbols,
            interval=interval,
            months=months,
            er_threshold=er,
            rr_threshold=rr,
            min_score=score,
            asset_type=asset_type,
            verbose=False,
        )
        results.append(result)

        if verbose:
            print(
                f"Trades={result.total_trades}, WR={result.win_rate*100:.1f}%, PnL=${result.net_pnl:.2f}"
            )

    return results


def print_results(results: list[BacktestResult], top_n: int = 10):
    """Print top results sorted by different metrics."""

    if not results:
        print("No results to display")
        return

    print(f"\n{'='*80}")
    print("TOP RESULTS BY NET P&L")
    print(f"{'='*80}")

    by_pnl = sorted(results, key=lambda x: x.net_pnl, reverse=True)[:top_n]

    print(
        f"{'ER':>6} {'R:R':>5} {'Score':>6} {'Trades':>7} {'Wins':>5} {'WR%':>6} {'Net PnL':>10} {'PF':>6} {'Sharpe':>7} {'MaxDD':>7}"
    )
    print("-" * 80)

    for r in by_pnl:
        print(
            f"{r.er_threshold:>6.2f} {r.rr_threshold:>5.1f} {r.min_score:>6} {r.total_trades:>7} {r.wins:>5} {r.win_rate*100:>5.1f}% ${r.net_pnl:>9.2f} {r.profit_factor:>6.2f} {r.sharpe:>7.2f} {r.max_drawdown:>6.1f}%"
        )

    print(f"\n{'='*80}")
    print("TOP RESULTS BY WIN RATE (min 10 trades)")
    print(f"{'='*80}")

    with_trades = [r for r in results if r.total_trades >= 10]
    by_wr = sorted(with_trades, key=lambda x: x.win_rate, reverse=True)[:top_n]

    print(
        f"{'ER':>6} {'R:R':>5} {'Score':>6} {'Trades':>7} {'Wins':>5} {'WR%':>6} {'Net PnL':>10} {'PF':>6} {'Sharpe':>7} {'MaxDD':>7}"
    )
    print("-" * 80)

    for r in by_wr:
        print(
            f"{r.er_threshold:>6.2f} {r.rr_threshold:>5.1f} {r.min_score:>6} {r.total_trades:>7} {r.wins:>5} {r.win_rate*100:>5.1f}% ${r.net_pnl:>9.2f} {r.profit_factor:>6.2f} {r.sharpe:>7.2f} {r.max_drawdown:>6.1f}%"
        )

    print(f"\n{'='*80}")
    print("TOP RESULTS BY SHARPE RATIO (min 10 trades)")
    print(f"{'='*80}")

    by_sharpe = sorted(with_trades, key=lambda x: x.sharpe, reverse=True)[:top_n]

    print(
        f"{'ER':>6} {'R:R':>5} {'Score':>6} {'Trades':>7} {'Wins':>5} {'WR%':>6} {'Net PnL':>10} {'PF':>6} {'Sharpe':>7} {'MaxDD':>7}"
    )
    print("-" * 80)

    for r in by_sharpe:
        print(
            f"{r.er_threshold:>6.2f} {r.rr_threshold:>5.1f} {r.min_score:>6} {r.total_trades:>7} {r.wins:>5} {r.win_rate*100:>5.1f}% ${r.net_pnl:>9.2f} {r.profit_factor:>6.2f} {r.sharpe:>7.2f} {r.max_drawdown:>6.1f}%"
        )

    # Filter analysis
    print(f"\n{'='*80}")
    print("FILTER IMPACT ANALYSIS")
    print(f"{'='*80}")

    # Compare no filter vs current config
    no_filter = next(
        (
            r
            for r in results
            if r.er_threshold == 0.0 and r.rr_threshold == 1.0 and r.min_score == 35
        ),
        None,
    )
    current = next(
        (
            r
            for r in results
            if r.er_threshold == 0.20 and r.rr_threshold == 3.0 and r.min_score == 45
        ),
        None,
    )

    if no_filter and current:
        print("\nNo filters (ER=0, R:R=1.0, Score=35):")
        print(
            f"  Trades: {no_filter.total_trades}, Win Rate: {no_filter.win_rate*100:.1f}%, PnL: ${no_filter.net_pnl:.2f}"
        )
        print("\nCurrent MAX config (ER=0.20, R:R=3.0, Score=45):")
        print(
            f"  Trades: {current.total_trades}, Win Rate: {current.win_rate*100:.1f}%, PnL: ${current.net_pnl:.2f}"
        )
        print(f"  Signals filtered by ER: {current.signals_filtered_er}")
        print(f"  Signals filtered by R:R: {current.signals_filtered_rr}")
        print(f"  Signals filtered by Score: {current.signals_filtered_score}")


def main():
    parser = argparse.ArgumentParser(description="ER/R:R/Score Parameter Sweep")
    parser.add_argument(
        "--quick", action="store_true", help="Quick sweep (fewer combinations)"
    )
    parser.add_argument(
        "--asset",
        choices=["crypto", "stock", "both"],
        default="both",
        help="Asset type",
    )
    parser.add_argument("--months", type=int, default=3, help="Months of data")
    parser.add_argument("--output", type=str, help="Output JSON file")

    args = parser.parse_args()

    all_results = []

    if args.asset in ("crypto", "both"):
        crypto_results = run_sweep("crypto", args.months, args.quick)
        all_results.extend(crypto_results)
        print_results(crypto_results)

    if args.asset in ("stock", "both"):
        stock_results = run_sweep("stock", args.months, args.quick)
        all_results.extend(stock_results)
        print_results(stock_results)

    # Save results
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = Path(__file__).parent / "er_rr_sweep_results.json"

    with open(output_path, "w") as f:
        json.dump([r.to_dict() for r in all_results], f, indent=2)

    print(f"\nResults saved to: {output_path}")

    # Final recommendation
    print(f"\n{'='*80}")
    print("RECOMMENDED PARAMETERS")
    print(f"{'='*80}")

    # Best by Sharpe with reasonable trade count
    good_results = [
        r for r in all_results if r.total_trades >= 15 and r.profit_factor >= 1.0
    ]

    if good_results:
        best = max(good_results, key=lambda x: x.sharpe)
        print("\nBest overall (Sharpe + PF >= 1.0):")
        print(f"  ER: {best.er_threshold:.2f}")
        print(f"  R:R: {best.rr_threshold:.1f}")
        print(f"  Score: {best.min_score}")
        print(f"  Asset: {best.asset_type}")
        print(f"  Trades: {best.total_trades}")
        print(f"  Win Rate: {best.win_rate*100:.1f}%")
        print(f"  Net PnL: ${best.net_pnl:.2f}")
        print(f"  Sharpe: {best.sharpe:.2f}")


if __name__ == "__main__":
    main()
