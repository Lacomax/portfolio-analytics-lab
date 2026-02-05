#!/usr/bin/env python3
"""
CONSERVATIVE Portfolio Parameter Sweep Backtest
================================================
Intensive parameter testing to find optimal settings for CON portfolio.

Tests variations of:
- Score thresholds: 35, 40, 45, 50, 55, 60
- ATR multipliers for stops: 1.5, 2.0, 2.5, 3.0
- R:R ratios: 1.0, 1.2, 1.5, 2.0
- Correlation thresholds: 0.60, 0.70, 0.80

Created: 2026-01-24
"""

import argparse
import itertools
import json
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

warnings.filterwarnings("ignore")

from collections import OrderedDict

import numpy as np
import pandas as pd
import yfinance as yf

from src.config import get_config
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# P2-10 FIX: Maximum cache size to prevent memory growth during long sweeps
MAX_DATA_CACHE_SIZE = 100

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

# Quantum symbols to exclude
QUANTUM_SYMBOLS = {"IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"}


@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    shares: float
    stop_loss: float
    target: float
    is_crypto: bool
    trailing_stop: float = 0.0
    at_breakeven: bool = False

    def unrealized_pct(self, price: float) -> float:
        mult = 1 if self.direction == "long" else -1
        return mult * (price - self.entry_price) / self.entry_price * 100


@dataclass
class Trade:
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str
    is_crypto: bool


@dataclass
class BacktestResult:
    """Results from a single backtest run"""

    score_threshold: int
    atr_multiplier: float
    rr_ratio: float
    correlation_threshold: float
    total_trades: int
    win_rate: float
    total_pnl: float
    crypto_pnl: float
    stock_pnl: float
    max_drawdown: float
    profit_factor: float
    sharpe_ratio: float
    avg_win: float
    avg_loss: float
    avg_bars_held: float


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


class ConservativeParameterSweep:
    """Runs parameter sweep for CONSERVATIVE portfolio"""

    def __init__(self, months: int = 3, verbose: bool = False):
        self.months = months
        self.verbose = verbose
        self.unified = UnifiedSignalScorer()
        # P2-10 FIX: Use OrderedDict for LRU eviction with size limit
        self.data_cache: OrderedDict[str, pd.DataFrame] = OrderedDict()

    def _fetch_data(self, symbol: str, interval: str) -> pd.DataFrame | None:
        """Fetch data with caching (LRU eviction at MAX_DATA_CACHE_SIZE)."""
        cache_key = f"{symbol}_{interval}"
        if cache_key in self.data_cache:
            # Move to end (most recently used)
            self.data_cache.move_to_end(cache_key)
            return self.data_cache[cache_key]

        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None

            # P2-10 FIX: Evict oldest entries if cache is full
            while len(self.data_cache) >= MAX_DATA_CACHE_SIZE:
                self.data_cache.popitem(last=False)  # Remove oldest

            self.data_cache[cache_key] = df
            return df
        except Exception:
            return None

    def _get_commission(self, symbol: str, price: float, shares: float) -> float:
        """Calculate commission"""
        if "-USD" in symbol:
            return price * shares * COMMISSION_CRYPTO
        else:
            # IBKR-style: $0.005/share, min $1
            return max(1.0, shares * COMMISSION_STOCK)

    def run_backtest(
        self,
        score_threshold: int,
        atr_multiplier: float,
        rr_ratio: float,
        correlation_threshold: float,
    ) -> BacktestResult:
        """Run a single backtest with specified parameters"""

        positions: dict[str, Position] = {}
        trades: list[Trade] = []
        equity = INITIAL_CAPITAL
        equity_curve = [INITIAL_CAPITAL]

        trail_mult_crypto = 1.5
        trail_mult_stock = 2.0

        # Track correlations (simplified - just position count limit)
        def can_enter_position(symbol: str, is_crypto: bool) -> bool:
            return not len(positions) >= MAX_POSITIONS

        def check_entry(signal, symbol: str, regime: str) -> tuple[bool, str, float]:
            """CONSERVATIVE entry logic with parameter variations"""
            if not signal or symbol in QUANTUM_SYMBOLS:
                return False, None, 1.0
            if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                return False, None, 1.0
            if abs(signal.score) <= score_threshold:
                return False, None, 1.0

            direction = "long" if signal.score > 0 else "short"

            # Regime filter
            if (direction == "long" and regime == "BEAR") or (
                direction == "short" and regime == "BULL"
            ):
                return False, None, 1.0

            return True, direction, 0.7 if regime == "NEUTRAL" else 1.0

        def process_symbol(symbol: str, interval: str, is_crypto: bool):
            nonlocal equity

            df = self._fetch_data(symbol, interval)
            if df is None:
                return

            atr_values = calculate_atr(
                df["High"].values, df["Low"].values, df["Close"].values, 14
            )
            trail_mult = trail_mult_crypto if is_crypto else trail_mult_stock

            for i in range(50, len(df)):
                price = df["Close"].iloc[i]
                atr_val = (
                    atr_values[i]
                    if i < len(atr_values) and not np.isnan(atr_values[i])
                    else (df["High"].iloc[i] - df["Low"].iloc[i])
                )
                df_slice = df.iloc[: i + 1].copy()
                regime = detect_regime(df_slice["Close"].values)

                # Generate signal
                signal = None
                try:
                    signal = self.unified.generate_signal(df_slice, symbol)
                except Exception:
                    pass

                # Check exits
                if symbol in positions:
                    pos = positions[symbol]
                    pnl_pct = pos.unrealized_pct(price)

                    should_exit = False
                    exit_reason = ""
                    exit_price = price

                    # Breakeven check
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

                        trail_dist = atr_val * mult
                        if pos.direction == "long":
                            pos.trailing_stop = max(
                                pos.trailing_stop, price - trail_dist
                            )
                        else:
                            pos.trailing_stop = min(
                                pos.trailing_stop, price + trail_dist
                            )

                    # Stop checks
                    if pos.direction == "long":
                        if price <= pos.stop_loss:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "stop_loss",
                                pos.stop_loss,
                            )
                        elif pos.at_breakeven and price <= pos.trailing_stop:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "trailing",
                                pos.trailing_stop,
                            )
                        elif price >= pos.target:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "target",
                                pos.target,
                            )
                    else:
                        if price >= pos.stop_loss:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "stop_loss",
                                pos.stop_loss,
                            )
                        elif pos.at_breakeven and price >= pos.trailing_stop:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "trailing",
                                pos.trailing_stop,
                            )
                        elif price <= pos.target:
                            should_exit, exit_reason, exit_price = (
                                True,
                                "target",
                                pos.target,
                            )

                    if should_exit:
                        # Calculate P&L
                        if pos.direction == "long":
                            gross = (exit_price - pos.entry_price) * pos.shares
                        else:
                            gross = (pos.entry_price - exit_price) * pos.shares

                        fees = self._get_commission(
                            symbol, pos.entry_price, pos.shares
                        ) + self._get_commission(symbol, exit_price, pos.shares)
                        net_pnl = gross - fees

                        trade = Trade(
                            symbol=symbol,
                            direction=pos.direction,
                            entry_price=pos.entry_price,
                            exit_price=exit_price,
                            shares=pos.shares,
                            pnl=net_pnl,
                            pnl_pct=net_pnl / (pos.entry_price * pos.shares) * 100,
                            bars_held=i - pos.entry_bar,
                            exit_reason=exit_reason,
                            is_crypto=is_crypto,
                        )
                        trades.append(trade)
                        equity += net_pnl
                        equity_curve.append(equity)
                        del positions[symbol]

                # Check entries
                if symbol not in positions and can_enter_position(symbol, is_crypto):
                    can_enter, direction, size_mult = check_entry(
                        signal, symbol, regime
                    )

                    if can_enter and direction:
                        # ATR-based stop and target with parameter variations
                        stop_dist = atr_multiplier * atr_val
                        target_dist = stop_dist * rr_ratio

                        if direction == "long":
                            stop = price - stop_dist
                            target = price + target_dist
                        else:
                            stop = price + stop_dist
                            target = price - target_dist

                        # Check R:R minimum
                        actual_rr = target_dist / stop_dist if stop_dist > 0 else 0
                        if actual_rr < 1.0:  # Minimum R:R check
                            continue

                        shares = (equity * MAX_POSITION_PCT * size_mult) / price

                        positions[symbol] = Position(
                            symbol=symbol,
                            direction=direction,
                            entry_price=price,
                            entry_bar=i,
                            shares=shares,
                            stop_loss=stop,
                            target=target,
                            is_crypto=is_crypto,
                            trailing_stop=stop,
                        )

            # Close remaining positions at end
            last_price = df["Close"].iloc[-1]
            last_bar = len(df) - 1
            if symbol in positions:
                pos = positions[symbol]
                if pos.direction == "long":
                    gross = (last_price - pos.entry_price) * pos.shares
                else:
                    gross = (pos.entry_price - last_price) * pos.shares

                fees = self._get_commission(
                    symbol, pos.entry_price, pos.shares
                ) + self._get_commission(symbol, last_price, pos.shares)
                net_pnl = gross - fees

                trade = Trade(
                    symbol=symbol,
                    direction=pos.direction,
                    entry_price=pos.entry_price,
                    exit_price=last_price,
                    shares=pos.shares,
                    pnl=net_pnl,
                    pnl_pct=net_pnl / (pos.entry_price * pos.shares) * 100,
                    bars_held=last_bar - pos.entry_bar,
                    exit_reason="end",
                    is_crypto=is_crypto,
                )
                trades.append(trade)
                equity += net_pnl
                equity_curve.append(equity)
                del positions[symbol]

        # Run crypto
        for symbol in CRYPTO_SYMBOLS:
            process_symbol(symbol, "4h", True)

        # Run stocks
        for symbol in STOCK_SYMBOLS:
            process_symbol(symbol, "1h", False)

        # Calculate metrics
        if not trades:
            return BacktestResult(
                score_threshold=score_threshold,
                atr_multiplier=atr_multiplier,
                rr_ratio=rr_ratio,
                correlation_threshold=correlation_threshold,
                total_trades=0,
                win_rate=0.0,
                total_pnl=0.0,
                crypto_pnl=0.0,
                stock_pnl=0.0,
                max_drawdown=0.0,
                profit_factor=0.0,
                sharpe_ratio=0.0,
                avg_win=0.0,
                avg_loss=0.0,
                avg_bars_held=0.0,
            )

        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]
        crypto_trades = [t for t in trades if t.is_crypto]
        stock_trades = [t for t in trades if not t.is_crypto]

        win_rate = len(wins) / len(trades) * 100 if trades else 0.0
        total_pnl = sum(t.pnl for t in trades)
        crypto_pnl = sum(t.pnl for t in crypto_trades)
        stock_pnl = sum(t.pnl for t in stock_trades)

        # Max drawdown
        peak = equity_curve[0]
        max_dd = 0.0
        for eq in equity_curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)

        # Profit factor
        total_wins = sum(t.pnl for t in wins) if wins else 0.0
        total_losses = abs(sum(t.pnl for t in losses)) if losses else 0.0
        profit_factor = total_wins / total_losses if total_losses > 0 else float("inf")

        # Sharpe ratio (simplified)
        returns = [t.pnl_pct for t in trades]
        if len(returns) > 1:
            avg_return = np.mean(returns)
            std_return = np.std(returns)
            sharpe_ratio = (
                (avg_return / std_return) * np.sqrt(252) if std_return > 0 else 0.0
            )
        else:
            sharpe_ratio = 0.0

        avg_win = np.mean([t.pnl for t in wins]) if wins else 0.0
        avg_loss = np.mean([t.pnl for t in losses]) if losses else 0.0
        avg_bars_held = np.mean([t.bars_held for t in trades]) if trades else 0.0

        return BacktestResult(
            score_threshold=score_threshold,
            atr_multiplier=atr_multiplier,
            rr_ratio=rr_ratio,
            correlation_threshold=correlation_threshold,
            total_trades=len(trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            crypto_pnl=crypto_pnl,
            stock_pnl=stock_pnl,
            max_drawdown=max_dd,
            profit_factor=profit_factor,
            sharpe_ratio=sharpe_ratio,
            avg_win=avg_win,
            avg_loss=avg_loss,
            avg_bars_held=avg_bars_held,
        )

    def run_sweep(
        self,
        score_thresholds: list[int],
        atr_multipliers: list[float],
        rr_ratios: list[float],
        correlation_thresholds: list[float],
    ) -> list[BacktestResult]:
        """Run full parameter sweep"""

        total_combos = (
            len(score_thresholds)
            * len(atr_multipliers)
            * len(rr_ratios)
            * len(correlation_thresholds)
        )
        print(f"\n{'='*80}")
        print("CONSERVATIVE PORTFOLIO PARAMETER SWEEP")
        print(f"{'='*80}")
        print(f"Period: {self.months} months")
        print(f"Score thresholds: {score_thresholds}")
        print(f"ATR multipliers: {atr_multipliers}")
        print(f"R:R ratios: {rr_ratios}")
        print(f"Correlation thresholds: {correlation_thresholds}")
        print(f"Total combinations: {total_combos}")
        print(f"{'='*80}\n")

        results = []
        count = 0

        for score, atr, rr, corr in itertools.product(
            score_thresholds, atr_multipliers, rr_ratios, correlation_thresholds
        ):
            count += 1
            if self.verbose:
                print(
                    f"[{count}/{total_combos}] Score={score}, ATR={atr}, RR={rr}, Corr={corr}"
                )
            else:
                print(f"Running {count}/{total_combos}...", end="\r")

            result = self.run_backtest(score, atr, rr, corr)
            results.append(result)

        print(f"\nCompleted {len(results)} backtests\n")
        return results

    def print_results(self, results: list[BacktestResult]):
        """Print summary table of results"""

        if not results:
            print("No results to display")
            return

        # Sort by different metrics
        by_pnl = sorted(results, key=lambda x: x.total_pnl, reverse=True)
        by_winrate = sorted(results, key=lambda x: x.win_rate, reverse=True)
        by_sharpe = sorted(results, key=lambda x: x.sharpe_ratio, reverse=True)
        by_drawdown = sorted(results, key=lambda x: x.max_drawdown)
        by_pf = sorted(
            [r for r in results if r.profit_factor < float("inf")],
            key=lambda x: x.profit_factor,
            reverse=True,
        )

        # Header
        header = f"{'Score':>5} {'ATR':>5} {'RR':>4} {'Corr':>5} | {'Trades':>6} {'WR%':>6} {'P&L':>10} {'MaxDD':>7} {'PF':>6} {'Sharpe':>7}"
        divider = "-" * 80

        print(f"\n{'='*80}")
        print("TOP 10 BY TOTAL P&L")
        print(f"{'='*80}")
        print(header)
        print(divider)
        for r in by_pnl[:10]:
            pf_str = (
                f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
            )
            print(
                f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} {r.correlation_threshold:>5.2f} | "
                f"{r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
            )

        print(f"\n{'='*80}")
        print("TOP 10 BY WIN RATE")
        print(f"{'='*80}")
        print(header)
        print(divider)
        for r in by_winrate[:10]:
            pf_str = (
                f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
            )
            print(
                f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} {r.correlation_threshold:>5.2f} | "
                f"{r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
            )

        print(f"\n{'='*80}")
        print("TOP 10 BY SHARPE RATIO")
        print(f"{'='*80}")
        print(header)
        print(divider)
        for r in by_sharpe[:10]:
            pf_str = (
                f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
            )
            print(
                f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} {r.correlation_threshold:>5.2f} | "
                f"{r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
            )

        print(f"\n{'='*80}")
        print("TOP 10 BY LOWEST DRAWDOWN")
        print(f"{'='*80}")
        print(header)
        print(divider)
        for r in by_drawdown[:10]:
            pf_str = (
                f"{r.profit_factor:.2f}" if r.profit_factor < float("inf") else "inf"
            )
            print(
                f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} {r.correlation_threshold:>5.2f} | "
                f"{r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
            )

        if by_pf:
            print(f"\n{'='*80}")
            print("TOP 10 BY PROFIT FACTOR")
            print(f"{'='*80}")
            print(header)
            print(divider)
            for r in by_pf[:10]:
                pf_str = (
                    f"{r.profit_factor:.2f}"
                    if r.profit_factor < float("inf")
                    else "inf"
                )
                print(
                    f"{r.score_threshold:>5} {r.atr_multiplier:>5.1f} {r.rr_ratio:>4.1f} {r.correlation_threshold:>5.2f} | "
                    f"{r.total_trades:>6} {r.win_rate:>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown:>6.1f}% {pf_str:>6} {r.sharpe_ratio:>7.2f}"
                )

        # Best overall (composite score)
        print(f"\n{'='*80}")
        print("OPTIMAL PARAMETERS SUMMARY")
        print(f"{'='*80}")

        # Filter for profitable results only
        profitable = [r for r in results if r.total_pnl > 0]
        if profitable:
            best_pnl = by_pnl[0]
            print("\n[HIGHEST P&L]")
            print(f"  Score threshold: {best_pnl.score_threshold}")
            print(f"  ATR multiplier:  {best_pnl.atr_multiplier}")
            print(f"  R:R ratio:       {best_pnl.rr_ratio}")
            print(f"  Correlation:     {best_pnl.correlation_threshold}")
            print(
                f"  Results: {best_pnl.total_trades} trades, {best_pnl.win_rate:.1f}% WR, ${best_pnl.total_pnl:,.0f} P&L, {best_pnl.max_drawdown:.1f}% DD"
            )

            best_wr = by_winrate[0]
            print("\n[HIGHEST WIN RATE]")
            print(f"  Score threshold: {best_wr.score_threshold}")
            print(f"  ATR multiplier:  {best_wr.atr_multiplier}")
            print(f"  R:R ratio:       {best_wr.rr_ratio}")
            print(f"  Correlation:     {best_wr.correlation_threshold}")
            print(
                f"  Results: {best_wr.total_trades} trades, {best_wr.win_rate:.1f}% WR, ${best_wr.total_pnl:,.0f} P&L, {best_wr.max_drawdown:.1f}% DD"
            )

            best_sharpe = by_sharpe[0]
            print("\n[HIGHEST SHARPE RATIO]")
            print(f"  Score threshold: {best_sharpe.score_threshold}")
            print(f"  ATR multiplier:  {best_sharpe.atr_multiplier}")
            print(f"  R:R ratio:       {best_sharpe.rr_ratio}")
            print(f"  Correlation:     {best_sharpe.correlation_threshold}")
            print(
                f"  Results: {best_sharpe.total_trades} trades, {best_sharpe.win_rate:.1f}% WR, ${best_sharpe.total_pnl:,.0f} P&L, Sharpe={best_sharpe.sharpe_ratio:.2f}"
            )

            best_dd = by_drawdown[0]
            print("\n[LOWEST DRAWDOWN]")
            print(f"  Score threshold: {best_dd.score_threshold}")
            print(f"  ATR multiplier:  {best_dd.atr_multiplier}")
            print(f"  R:R ratio:       {best_dd.rr_ratio}")
            print(f"  Correlation:     {best_dd.correlation_threshold}")
            print(
                f"  Results: {best_dd.total_trades} trades, {best_dd.win_rate:.1f}% WR, ${best_dd.total_pnl:,.0f} P&L, {best_dd.max_drawdown:.1f}% DD"
            )
        else:
            print("\nNo profitable parameter combinations found!")
            print("Best loss:")
            print(
                f"  Score={by_pnl[0].score_threshold}, ATR={by_pnl[0].atr_multiplier}, RR={by_pnl[0].rr_ratio}"
            )
            print(f"  P&L: ${by_pnl[0].total_pnl:,.0f}")

    def save_results(self, results: list[BacktestResult], filename: str = None):
        """Save results to JSON file"""
        if filename is None:
            filename = f"backtests/logs/con_sweep_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

        Path(filename).parent.mkdir(parents=True, exist_ok=True)

        data = {
            "timestamp": datetime.now().isoformat(),
            "months": self.months,
            "results": [
                {
                    "score_threshold": r.score_threshold,
                    "atr_multiplier": r.atr_multiplier,
                    "rr_ratio": r.rr_ratio,
                    "correlation_threshold": r.correlation_threshold,
                    "total_trades": r.total_trades,
                    "win_rate": r.win_rate,
                    "total_pnl": r.total_pnl,
                    "crypto_pnl": r.crypto_pnl,
                    "stock_pnl": r.stock_pnl,
                    "max_drawdown": r.max_drawdown,
                    "profit_factor": r.profit_factor
                    if r.profit_factor < float("inf")
                    else "inf",
                    "sharpe_ratio": r.sharpe_ratio,
                    "avg_win": r.avg_win,
                    "avg_loss": r.avg_loss,
                    "avg_bars_held": r.avg_bars_held,
                }
                for r in results
            ],
        }

        with open(filename, "w") as f:
            json.dump(data, f, indent=2)

        print(f"\nResults saved to: {filename}")


def main():
    parser = argparse.ArgumentParser(
        description="CONSERVATIVE Portfolio Parameter Sweep"
    )
    parser.add_argument(
        "--months", type=int, default=3, help="Backtest period in months"
    )
    parser.add_argument(
        "--quick", action="store_true", help="Quick run with fewer parameters"
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument("--save", action="store_true", help="Save results to JSON")
    args = parser.parse_args()

    # Parameter ranges
    if args.quick:
        score_thresholds = [35, 40, 50]
        atr_multipliers = [1.5, 2.0, 2.5]
        rr_ratios = [1.0, 1.5, 2.0]
        correlation_thresholds = [0.70]
    else:
        score_thresholds = [35, 40, 45, 50, 55, 60]
        atr_multipliers = [1.5, 2.0, 2.5, 3.0]
        rr_ratios = [1.0, 1.2, 1.5, 2.0]
        correlation_thresholds = [0.60, 0.70, 0.80]

    sweep = ConservativeParameterSweep(months=args.months, verbose=args.verbose)
    results = sweep.run_sweep(
        score_thresholds, atr_multipliers, rr_ratios, correlation_thresholds
    )
    sweep.print_results(results)

    if args.save:
        sweep.save_results(results)


if __name__ == "__main__":
    main()
