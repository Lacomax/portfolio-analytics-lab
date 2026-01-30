#!/usr/bin/env python3
"""
CONSERVATIVE Portfolio Parameter Sweep - Optimized Version
===========================================================
Pre-computes all signals once, then varies entry/exit parameters.
Much faster than re-running full backtest for each parameter set.

Created: 2026-01-24
"""

import argparse
import itertools
import time
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import yfinance as yf

from src.config import get_config
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# Load configuration
_cfg = get_config()

# Constants from config.yaml
INITIAL_CAPITAL = _cfg._raw.get("defaults", {}).get("initial_capital", 10000.0)
MAX_POSITIONS = _cfg._raw.get("positions", {}).get("max_total", 5)
MAX_POSITION_PCT = _cfg._raw.get("positions", {}).get("max_position_pct", 0.20)
BREAKEVEN_PCT = (
    _cfg._raw.get("exit", {}).get("breakeven_pct", 0.75) / 100
)  # Convert to decimal
_comm = _cfg._raw.get("commissions", {})
COMMISSION_CRYPTO = _comm.get("crypto", {}).get("rate_pct", 0.0014)
COMMISSION_STOCK = _comm.get("stocks", {}).get("per_share", 0.005)

# Symbol lists
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",
    "DOT-USD",
    "ADA-USD",
]
STOCK_SYMBOLS = ["NVDA", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "COIN"]
QUANTUM_SYMBOLS = {"IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"}


@dataclass
class PrecomputedBar:
    """Pre-computed data for a single bar"""

    bar_idx: int
    price: float
    atr: float
    regime: str
    signal_score: float
    signal_quality: str


@dataclass
class BacktestResult:
    score_threshold: int
    atr_multiplier: float
    rr_ratio: float
    total_trades: int
    win_rate: float
    total_pnl: float
    crypto_pnl: float
    stock_pnl: float
    max_drawdown: float
    profit_factor: float
    sharpe_ratio: float


def detect_regime(closes: np.ndarray) -> str:
    if len(closes) < 50:
        return "NEUTRAL"
    sma20 = sma(closes, 20)
    sma50 = sma(closes, 50)
    if np.isnan(sma20[-1]) or np.isnan(sma50[-1]):
        return "NEUTRAL"
    if sma20[-1] > sma50[-1] and closes[-1] > sma20[-1]:
        return "BULL"
    elif sma20[-1] < sma50[-1] and closes[-1] < sma20[-1]:
        return "BEAR"
    return "NEUTRAL"


class OptimizedConservativeSweep:
    """Optimized parameter sweep with pre-computed signals"""

    def __init__(self, months: int = 1):
        self.months = months
        self.unified = UnifiedSignalScorer()
        self.precomputed: Dict[str, List[PrecomputedBar]] = {}

    def fetch_and_precompute(
        self, symbol: str, interval: str
    ) -> Optional[List[PrecomputedBar]]:
        """Fetch data and pre-compute all signals"""
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None

            atr_values = calculate_atr(
                df["High"].values, df["Low"].values, df["Close"].values, 14
            )

            bars = []
            for i in range(50, len(df)):
                price = df["Close"].iloc[i]
                atr_val = (
                    atr_values[i]
                    if i < len(atr_values) and not np.isnan(atr_values[i])
                    else (df["High"].iloc[i] - df["Low"].iloc[i])
                )
                df_slice = df.iloc[: i + 1].copy()
                regime = detect_regime(df_slice["Close"].values)

                signal_score = 0.0
                signal_quality = "POOR"
                try:
                    signal = self.unified.generate_signal(df_slice, symbol)
                    if signal:
                        signal_score = signal.score
                        signal_quality = signal.entry_quality
                except Exception:
                    pass

                bars.append(
                    PrecomputedBar(
                        bar_idx=i,
                        price=price,
                        atr=atr_val,
                        regime=regime,
                        signal_score=signal_score,
                        signal_quality=signal_quality,
                    )
                )

            return bars
        except Exception as e:
            print(f"Error fetching {symbol}: {e}")
            return None

    def precompute_all(self):
        """Pre-compute data for all symbols"""
        print("Pre-computing signals for all symbols...")

        for symbol in CRYPTO_SYMBOLS:
            print(f"  {symbol} (crypto, 4h)...", end=" ", flush=True)
            bars = self.fetch_and_precompute(symbol, "4h")
            if bars:
                self.precomputed[symbol] = bars
                print(f"{len(bars)} bars")
            else:
                print("FAILED")

        for symbol in STOCK_SYMBOLS:
            print(f"  {symbol} (stock, 1h)...", end=" ", flush=True)
            bars = self.fetch_and_precompute(symbol, "1h")
            if bars:
                self.precomputed[symbol] = bars
                print(f"{len(bars)} bars")
            else:
                print("FAILED")

        print(f"Pre-computed {len(self.precomputed)} symbols\n")

    def run_backtest(
        self, score_threshold: int, atr_multiplier: float, rr_ratio: float
    ) -> BacktestResult:
        """Run backtest with pre-computed data"""

        class Position:
            def __init__(
                self,
                symbol,
                direction,
                entry_price,
                entry_bar,
                shares,
                stop_loss,
                target,
                is_crypto,
            ):
                self.symbol = symbol
                self.direction = direction
                self.entry_price = entry_price
                self.entry_bar = entry_bar
                self.shares = shares
                self.stop_loss = stop_loss
                self.target = target
                self.is_crypto = is_crypto
                self.trailing_stop = stop_loss
                self.at_breakeven = False

        positions: Dict[str, Position] = {}
        trades = []
        equity = INITIAL_CAPITAL
        equity_curve = [INITIAL_CAPITAL]

        trail_mult_crypto = 1.5
        trail_mult_stock = 2.0

        def get_commission(symbol, price, shares):
            if "-USD" in symbol:
                return price * shares * COMMISSION_CRYPTO
            return max(1.0, shares * COMMISSION_STOCK)

        def check_entry(bar: PrecomputedBar, symbol: str) -> Tuple[bool, str, float]:
            if symbol in QUANTUM_SYMBOLS:
                return False, None, 1.0
            if bar.signal_quality not in ["EXCELLENT", "GOOD"]:
                return False, None, 1.0
            if abs(bar.signal_score) <= score_threshold:
                return False, None, 1.0

            direction = "long" if bar.signal_score > 0 else "short"

            if (direction == "long" and bar.regime == "BEAR") or (
                direction == "short" and bar.regime == "BULL"
            ):
                return False, None, 1.0

            return True, direction, 0.7 if bar.regime == "NEUTRAL" else 1.0

        for symbol, bars in self.precomputed.items():
            is_crypto = "-USD" in symbol
            trail_mult = trail_mult_crypto if is_crypto else trail_mult_stock

            for bar in bars:
                # Check exits
                if symbol in positions:
                    pos = positions[symbol]
                    pnl_pct = (bar.price - pos.entry_price) / pos.entry_price * 100
                    if pos.direction == "short":
                        pnl_pct = -pnl_pct

                    should_exit = False
                    exit_reason = ""
                    exit_price = bar.price

                    # Breakeven
                    if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
                        pos.at_breakeven = True
                        pos.trailing_stop = pos.entry_price

                    # Tiered trailing
                    if pos.at_breakeven:
                        if pnl_pct >= 3.0:
                            mult = 0.75
                        elif pnl_pct >= 1.5:
                            mult = 1.0
                        else:
                            mult = trail_mult

                        trail_dist = bar.atr * mult
                        if pos.direction == "long":
                            pos.trailing_stop = max(
                                pos.trailing_stop, bar.price - trail_dist
                            )
                        else:
                            pos.trailing_stop = min(
                                pos.trailing_stop, bar.price + trail_dist
                            )

                    # Stop checks
                    if pos.direction == "long":
                        if bar.price <= pos.stop_loss:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "stop_loss",
                                pos.stop_loss,
                            )
                        elif pos.at_breakeven and bar.price <= pos.trailing_stop:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "trailing",
                                pos.trailing_stop,
                            )
                        elif bar.price >= pos.target:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "target",
                                pos.target,
                            )
                    else:
                        if bar.price >= pos.stop_loss:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "stop_loss",
                                pos.stop_loss,
                            )
                        elif pos.at_breakeven and bar.price >= pos.trailing_stop:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "trailing",
                                pos.trailing_stop,
                            )
                        elif bar.price <= pos.target:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "target",
                                pos.target,
                            )

                    if should_exit:
                        if pos.direction == "long":
                            gross = (exit_price - pos.entry_price) * pos.shares
                        else:
                            gross = (pos.entry_price - exit_price) * pos.shares

                        fees = get_commission(
                            symbol, pos.entry_price, pos.shares
                        ) + get_commission(symbol, exit_price, pos.shares)
                        net_pnl = gross - fees

                        trades.append(
                            {
                                "symbol": symbol,
                                "pnl": net_pnl,
                                "is_crypto": is_crypto,
                                "bars_held": bar.bar_idx - pos.entry_bar,
                            }
                        )
                        equity += net_pnl
                        equity_curve.append(equity)
                        del positions[symbol]

                # Check entries
                if symbol not in positions and len(positions) < MAX_POSITIONS:
                    can_enter, direction, size_mult = check_entry(bar, symbol)

                    if can_enter and direction:
                        stop_dist = atr_multiplier * bar.atr
                        target_dist = stop_dist * rr_ratio

                        if direction == "long":
                            stop = bar.price - stop_dist
                            target = bar.price + target_dist
                        else:
                            stop = bar.price + stop_dist
                            target = bar.price - target_dist

                        shares = (equity * MAX_POSITION_PCT * size_mult) / bar.price

                        positions[symbol] = Position(
                            symbol=symbol,
                            direction=direction,
                            entry_price=bar.price,
                            entry_bar=bar.bar_idx,
                            shares=shares,
                            stop_loss=stop,
                            target=target,
                            is_crypto=is_crypto,
                        )

            # Close remaining at end
            if symbol in positions:
                pos = positions[symbol]
                last_bar = bars[-1]
                if pos.direction == "long":
                    gross = (last_bar.price - pos.entry_price) * pos.shares
                else:
                    gross = (pos.entry_price - last_bar.price) * pos.shares

                fees = get_commission(
                    symbol, pos.entry_price, pos.shares
                ) + get_commission(symbol, last_bar.price, pos.shares)
                net_pnl = gross - fees

                trades.append(
                    {
                        "symbol": symbol,
                        "pnl": net_pnl,
                        "is_crypto": is_crypto,
                        "bars_held": last_bar.bar_idx - pos.entry_bar,
                    }
                )
                equity += net_pnl
                equity_curve.append(equity)
                del positions[symbol]

        # Calculate metrics
        if not trades:
            return BacktestResult(
                score_threshold=score_threshold,
                atr_multiplier=atr_multiplier,
                rr_ratio=rr_ratio,
                total_trades=0,
                win_rate=0.0,
                total_pnl=0.0,
                crypto_pnl=0.0,
                stock_pnl=0.0,
                max_drawdown=0.0,
                profit_factor=0.0,
                sharpe_ratio=0.0,
            )

        wins = [t for t in trades if t["pnl"] > 0]
        losses = [t for t in trades if t["pnl"] <= 0]
        crypto_trades = [t for t in trades if t["is_crypto"]]
        stock_trades = [t for t in trades if not t["is_crypto"]]

        win_rate = len(wins) / len(trades) * 100
        total_pnl = sum(t["pnl"] for t in trades)
        crypto_pnl = sum(t["pnl"] for t in crypto_trades)
        stock_pnl = sum(t["pnl"] for t in stock_trades)

        peak = equity_curve[0]
        max_dd = 0.0
        for eq in equity_curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)

        total_wins = sum(t["pnl"] for t in wins) if wins else 0.0
        total_losses = abs(sum(t["pnl"] for t in losses)) if losses else 0.0
        profit_factor = total_wins / total_losses if total_losses > 0 else float("inf")

        returns = [t["pnl"] / INITIAL_CAPITAL * 100 for t in trades]
        if len(returns) > 1:
            sharpe_ratio = (
                (np.mean(returns) / np.std(returns)) * np.sqrt(252)
                if np.std(returns) > 0
                else 0.0
            )
        else:
            sharpe_ratio = 0.0

        return BacktestResult(
            score_threshold=score_threshold,
            atr_multiplier=atr_multiplier,
            rr_ratio=rr_ratio,
            total_trades=len(trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            crypto_pnl=crypto_pnl,
            stock_pnl=stock_pnl,
            max_drawdown=max_dd,
            profit_factor=profit_factor,
            sharpe_ratio=sharpe_ratio,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=1)
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()

    # Parameter ranges
    if args.quick:
        score_thresholds = [35, 40, 50, 60]
        atr_multipliers = [1.5, 2.0, 2.5]
        rr_ratios = [1.0, 1.5, 2.0]
    else:
        score_thresholds = [35, 40, 45, 50, 55, 60]
        atr_multipliers = [1.5, 2.0, 2.5, 3.0]
        rr_ratios = [1.0, 1.2, 1.5, 2.0]

    sweep = OptimizedConservativeSweep(months=args.months)
    sweep.precompute_all()

    total = len(score_thresholds) * len(atr_multipliers) * len(rr_ratios)
    print(f"Running {total} parameter combinations...\n")

    results = []
    start_time = time.time()
    count = 0

    for score, atr, rr in itertools.product(
        score_thresholds, atr_multipliers, rr_ratios
    ):
        count += 1
        result = sweep.run_backtest(score, atr, rr)
        results.append(result)
        print(
            f"[{count}/{total}] Score={score}, ATR={atr}, RR={rr} -> {result.total_trades} trades, WR={result.win_rate:.1f}%, P&L=${result.total_pnl:.0f}"
        )

    elapsed = time.time() - start_time
    print(
        f"\nCompleted {total} combinations in {elapsed:.1f}s ({elapsed/total:.2f}s per combo)"
    )

    # Print summary tables
    print("\n" + "=" * 90)
    print("TOP 10 BY TOTAL P&L")
    print("=" * 90)
    header = f"{'Score':>5} {'ATR':>5} {'RR':>4} | {'Trades':>6} {'WR%':>6} {'P&L':>10} {'MaxDD':>7} {'PF':>6} {'Sharpe':>7}"
    print(header)
    print("-" * 90)

    by_pnl = sorted(results, key=lambda x: x.total_pnl, reverse=True)
    for r in by_pnl[:10]:
        pf_str = f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
        print(
            f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} | {r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
        )

    print("\n" + "=" * 90)
    print("TOP 10 BY WIN RATE")
    print("=" * 90)
    print(header)
    print("-" * 90)

    by_wr = sorted(results, key=lambda x: x.win_rate, reverse=True)
    for r in by_wr[:10]:
        pf_str = f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
        print(
            f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} | {r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
        )

    print("\n" + "=" * 90)
    print("TOP 10 BY SHARPE RATIO")
    print("=" * 90)
    print(header)
    print("-" * 90)

    by_sharpe = sorted(results, key=lambda x: x.sharpe_ratio, reverse=True)
    for r in by_sharpe[:10]:
        pf_str = f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
        print(
            f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} | {r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
        )

    print("\n" + "=" * 90)
    print("TOP 10 BY LOWEST DRAWDOWN")
    print("=" * 90)
    print(header)
    print("-" * 90)

    by_dd = sorted(results, key=lambda x: x.max_drawdown)
    for r in by_dd[:10]:
        pf_str = f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
        print(
            f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} | {r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
        )

    # Best parameters summary
    print("\n" + "=" * 90)
    print("OPTIMAL PARAMETERS SUMMARY")
    print("=" * 90)

    best_pnl = by_pnl[0]
    print("\n[HIGHEST P&L]")
    print(f"  Score threshold: {best_pnl.score_threshold}")
    print(f"  ATR multiplier:  {best_pnl.atr_multiplier}")
    print(f"  R:R ratio:       {best_pnl.rr_ratio}")
    print(
        f"  Results: {best_pnl.total_trades} trades, {best_pnl.win_rate:.1f}% WR, ${best_pnl.total_pnl:,.0f} P&L, {best_pnl.max_drawdown:.1f}% DD"
    )

    best_wr = by_wr[0]
    print("\n[HIGHEST WIN RATE]")
    print(f"  Score threshold: {best_wr.score_threshold}")
    print(f"  ATR multiplier:  {best_wr.atr_multiplier}")
    print(f"  R:R ratio:       {best_wr.rr_ratio}")
    print(
        f"  Results: {best_wr.total_trades} trades, {best_wr.win_rate:.1f}% WR, ${best_wr.total_pnl:,.0f} P&L, {best_wr.max_drawdown:.1f}% DD"
    )

    best_sharpe = by_sharpe[0]
    print("\n[HIGHEST SHARPE RATIO]")
    print(f"  Score threshold: {best_sharpe.score_threshold}")
    print(f"  ATR multiplier:  {best_sharpe.atr_multiplier}")
    print(f"  R:R ratio:       {best_sharpe.rr_ratio}")
    print(
        f"  Results: {best_sharpe.total_trades} trades, {best_sharpe.win_rate:.1f}% WR, ${best_sharpe.total_pnl:,.0f} P&L, Sharpe={best_sharpe.sharpe_ratio:.2f}"
    )

    best_dd = by_dd[0]
    print("\n[LOWEST DRAWDOWN]")
    print(f"  Score threshold: {best_dd.score_threshold}")
    print(f"  ATR multiplier:  {best_dd.atr_multiplier}")
    print(f"  R:R ratio:       {best_dd.rr_ratio}")
    print(
        f"  Results: {best_dd.total_trades} trades, {best_dd.win_rate:.1f}% WR, ${best_dd.total_pnl:,.0f} P&L, {best_dd.max_drawdown:.1f}% DD"
    )


if __name__ == "__main__":
    main()
