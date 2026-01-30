#!/usr/bin/env python3
"""
SMART Portfolio A1-A5 Enhancement Optimization
===============================================
Tests each SMART enhancement independently and in combination to determine
which features add value and their optimal parameter values.

A1: Partial Exit - Take 50% profit at threshold
A2: Momentum Confirmation - Require N consecutive bars
A3: Volume Filter - Entry volume > N * average
A4: Time Exit - Exit after N hours if no target
A5: Dynamic Sizing - Scale position by signal score

Usage:
    python backtests/backtest_smart_optimization.py
    python backtests/backtest_smart_optimization.py --quick  # Faster test
"""

import argparse
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

from src.config import get_config
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# Load configuration
_cfg = get_config()

# =============================================================================
# CONFIGURATION (loaded from config.yaml)
# =============================================================================

INITIAL_CAPITAL = _cfg._raw.get("defaults", {}).get("initial_capital", 10000)
MAX_POSITIONS = _cfg._raw.get("positions", {}).get("max_total", 5)
MAX_POSITION_PCT = _cfg._raw.get("positions", {}).get("max_position_pct", 0.20)
BREAKEVEN_PCT = (
    _cfg._raw.get("exit", {}).get("breakeven_pct", 0.75) / 100
)  # Convert to decimal
_comm = _cfg._raw.get("commissions", {})
COMMISSION_CRYPTO = _comm.get("crypto", {}).get("rate_pct", 0.0014)
COMMISSION_STOCK = (
    _comm.get("stocks", {}).get("per_share", 0.005) / 1000
)  # Per share to approx pct

# Default ATR trailing from config
_trail = _cfg._raw.get("exit", {}).get("trailing_stop", {})
ATR_TRAIL_STOCK = _trail.get("stock", 2.0)
ATR_TRAIL_CRYPTO = _trail.get("crypto", 1.5)

# Symbols for testing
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
STOCK_SYMBOLS = ["NVDA", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA"]

# Load SMART A1-A5 defaults from config.yaml
_smart_cfg = _cfg._raw.get("smart", {})
_SMART_DEFAULTS = {
    "partial_exit_pct": _smart_cfg.get("partial_exit_pct", 2.5),
    "momentum_bars": _smart_cfg.get("momentum_bars", 0),  # 0 = disabled per config
    "volume_multiplier": _smart_cfg.get("volume_multiplier", 1.3),
    "max_hold_hours": _smart_cfg.get("max_hold_hours", 48),
    "dynamic_sizing_enabled": _smart_cfg.get("dynamic_sizing_enabled", False),
    "score_excellent": _smart_cfg.get("score_size_excellent", 80),
    "score_good": _smart_cfg.get("score_size_good", 60),
    "score_fair": _smart_cfg.get("score_size_fair", 40),
}

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class SMARTConfig:
    """Configuration for SMART A1-A5 features. Defaults loaded from config.yaml."""

    name: str

    # A1: Partial Exit
    a1_enabled: bool = True
    a1_partial_exit_pct: float = _SMART_DEFAULTS["partial_exit_pct"]

    # A2: Momentum Confirmation
    a2_enabled: bool = _SMART_DEFAULTS["momentum_bars"] > 0  # Disabled if 0 in config
    a2_momentum_bars: int = (
        _SMART_DEFAULTS["momentum_bars"] if _SMART_DEFAULTS["momentum_bars"] > 0 else 2
    )

    # A3: Volume Filter
    a3_enabled: bool = True
    a3_volume_multiplier: float = _SMART_DEFAULTS["volume_multiplier"]

    # A4: Time Exit
    a4_enabled: bool = True
    a4_max_hold_bars: int = _SMART_DEFAULTS["max_hold_hours"]  # In bars (approx)

    # A5: Dynamic Sizing
    a5_enabled: bool = _SMART_DEFAULTS["dynamic_sizing_enabled"]
    a5_score_excellent: int = _SMART_DEFAULTS["score_excellent"]
    a5_score_good: int = _SMART_DEFAULTS["score_good"]
    a5_score_fair: int = _SMART_DEFAULTS["score_fair"]


@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    shares: float
    initial_shares: float
    stop_loss: float
    target: float
    is_crypto: bool
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    partial_exit_done: bool = False
    signal_score: float = 0.0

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
    config_name: str
    trades: List[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL
    partial_exits: int = 0
    time_exits: int = 0
    volume_filters: int = 0
    momentum_filters: int = 0

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    def win_rate(self) -> float:
        if not self.trades:
            return 0.0
        return sum(1 for t in self.trades if t.pnl > 0) / len(self.trades) * 100

    def profit_factor(self) -> float:
        wins = sum(t.pnl for t in self.trades if t.pnl > 0)
        losses = abs(sum(t.pnl for t in self.trades if t.pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    def max_drawdown(self) -> float:
        if not self.trades:
            return 0.0
        curve = [INITIAL_CAPITAL]
        for trade in self.trades:
            curve.append(curve[-1] + trade.pnl)
        peak = curve[0]
        max_dd = 0.0
        for eq in curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd


# =============================================================================
# BACKTESTER
# =============================================================================


class SMARTOptimizer:
    def __init__(self, config: SMARTConfig, months: int = 3):
        self.config = config
        self.months = months
        self.scorer = UnifiedSignalScorer()

        self.result = BacktestResult(config_name=config.name)
        self.positions: Dict[str, Position] = {}
        self.equity = INITIAL_CAPITAL

    def _fetch_data(self, symbol: str, interval: str) -> Optional[pd.DataFrame]:
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception:
            return None

    def _get_commission(self, symbol: str) -> float:
        return COMMISSION_CRYPTO if "-USD" in symbol else COMMISSION_STOCK

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if "-USD" in symbol else ATR_TRAIL_STOCK

    def _detect_regime(self, closes: np.ndarray) -> str:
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

    def _check_entry(
        self, signal, df: pd.DataFrame, regime: str
    ) -> Tuple[bool, str, float]:
        """Check SMART entry with A2, A3, A5."""
        if (
            not signal
            or signal.entry_quality not in ["EXCELLENT", "GOOD"]
            or abs(signal.score) <= 35
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # A2: Momentum filter
        if self.config.a2_enabled and len(df) >= self.config.a2_momentum_bars + 1:
            closes = df["Close"].values
            bars = self.config.a2_momentum_bars
            if direction == "long":
                for i in range(bars):
                    if closes[-1 - i] <= closes[-2 - i]:
                        self.result.momentum_filters += 1
                        return False, None, 1.0
            else:
                for i in range(bars):
                    if closes[-1 - i] >= closes[-2 - i]:
                        self.result.momentum_filters += 1
                        return False, None, 1.0

        # A3: Volume filter
        if self.config.a3_enabled and "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            if vol[-1] < np.mean(vol[-21:-1]) * self.config.a3_volume_multiplier:
                self.result.volume_filters += 1
                return False, None, 1.0

        # A5: Dynamic sizing
        size_mult = 1.0
        if self.config.a5_enabled:
            abs_score = abs(signal.score)
            if abs_score >= self.config.a5_score_excellent:
                size_mult = 1.0
            elif abs_score >= self.config.a5_score_good:
                size_mult = 0.75
            elif abs_score >= self.config.a5_score_fair:
                size_mult = 0.50
            else:
                size_mult = 0.25

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, size_mult

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float
    ) -> Tuple[bool, str, float, float]:
        """Check exit with A1, A4."""
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # A1: Partial exit
        if self.config.a1_enabled and not pos.partial_exit_done:
            if pnl_pct >= self.config.a1_partial_exit_pct:
                partial_shares = pos.shares * 0.5
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.result.partial_exits += 1

        # A4: Time exit
        if self.config.a4_enabled:
            if (bar - pos.entry_bar) >= self.config.a4_max_hold_bars:
                self.result.time_exits += 1
                return True, "time_exit", price, partial_shares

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

            trail_dist = atr_val * mult
            if pos.direction == "long":
                pos.trailing_stop = max(pos.trailing_stop, price - trail_dist)
            else:
                pos.trailing_stop = min(pos.trailing_stop, price + trail_dist)

        # Stop checks
        if pos.direction == "long":
            if price <= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price <= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop, partial_shares
            if price >= pos.target:
                return True, "target", pos.target, partial_shares
        else:
            if price >= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price >= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop, partial_shares
            if price <= pos.target:
                return True, "target", pos.target, partial_shares

        return False, "", 0.0, partial_shares

    def _close_position(
        self,
        pos: Position,
        exit_price: float,
        bar: int,
        reason: str,
        partial_shares: float = 0.0,
    ):
        shares = partial_shares if partial_shares > 0 else pos.shares
        commission = self._get_commission(pos.symbol)

        if pos.direction == "long":
            gross = (exit_price - pos.entry_price) * shares
        else:
            gross = (pos.entry_price - exit_price) * shares

        fees = (pos.entry_price + exit_price) * shares * commission
        net_pnl = gross - fees

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=shares,
            pnl=net_pnl,
            pnl_pct=net_pnl / (pos.entry_price * shares) * 100 if shares > 0 else 0,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            is_crypto=pos.is_crypto,
        )

        self.equity += net_pnl
        self.result.trades.append(trade)

    def _run_symbol(self, symbol: str, interval: str):
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = "-USD" in symbol
        atr_values = calculate_atr(
            df["High"].values, df["Low"].values, df["Close"].values, 14
        )

        for i in range(50, len(df)):
            price = df["Close"].iloc[i]
            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else (df["High"].iloc[i] - df["Low"].iloc[i])
            )
            df_slice = df.iloc[: i + 1].copy()
            regime = self._detect_regime(df_slice["Close"].values)

            # Generate signal
            signal = None
            try:
                signal = self.scorer.generate_signal(df_slice, symbol)
            except Exception:
                pass

            # Check exits
            if symbol in self.positions:
                pos = self.positions[symbol]
                should_exit, reason, exit_price, partial = self._check_exit(
                    pos, price, i, atr_val
                )

                if partial > 0:
                    self._close_position(pos, price, i, "partial_a1", partial)

                if should_exit:
                    self._close_position(pos, exit_price, i, reason)
                    del self.positions[symbol]

            # Check entries
            if symbol not in self.positions and len(self.positions) < MAX_POSITIONS:
                can_enter, direction, size_mult = self._check_entry(
                    signal, df_slice, regime
                )

                if can_enter and direction:
                    shares = (self.equity * MAX_POSITION_PCT * size_mult) / price

                    stop = (
                        price - (2 * atr_val)
                        if direction == "long"
                        else price + (2 * atr_val)
                    )
                    target = (
                        price + (3 * atr_val)
                        if direction == "long"
                        else price - (3 * atr_val)
                    )

                    self.positions[symbol] = Position(
                        symbol=symbol,
                        direction=direction,
                        entry_price=price,
                        entry_bar=i,
                        shares=shares,
                        initial_shares=shares,
                        stop_loss=stop,
                        target=target,
                        is_crypto=is_crypto,
                        trailing_stop=stop,
                        signal_score=signal.score if signal else 0,
                    )

        # Close remaining
        last_price = df["Close"].iloc[-1]
        last_bar = len(df) - 1
        if symbol in self.positions:
            self._close_position(self.positions[symbol], last_price, last_bar, "end")
            del self.positions[symbol]

    def run(self):
        # Run crypto (4h)
        for symbol in CRYPTO_SYMBOLS:
            self._run_symbol(symbol, "4h")

        # Run stocks (1h)
        for symbol in STOCK_SYMBOLS:
            self._run_symbol(symbol, "1h")

        self.result.equity = self.equity
        return self.result


# =============================================================================
# TEST CONFIGURATIONS
# =============================================================================


def create_test_configs() -> List[SMARTConfig]:
    """Create test configurations for A1-A5 optimization."""
    configs = []

    # 1. BASELINE: All features enabled with defaults
    configs.append(
        SMARTConfig(
            name="BASELINE (All A1-A5)",
            a1_enabled=True,
            a1_partial_exit_pct=2.5,
            a2_enabled=True,
            a2_momentum_bars=2,
            a3_enabled=True,
            a3_volume_multiplier=1.3,
            a4_enabled=True,
            a4_max_hold_bars=48,
            a5_enabled=True,
            a5_score_excellent=80,
            a5_score_good=60,
            a5_score_fair=40,
        )
    )

    # 2. NO FEATURES (pure SMART without A1-A5)
    configs.append(
        SMARTConfig(
            name="NO_FEATURES",
            a1_enabled=False,
            a2_enabled=False,
            a3_enabled=False,
            a4_enabled=False,
            a5_enabled=False,
        )
    )

    # 3. INDIVIDUAL FEATURE TESTS
    # A1 only
    configs.append(
        SMARTConfig(
            name="A1_ONLY (Partial Exit)",
            a1_enabled=True,
            a1_partial_exit_pct=2.5,
            a2_enabled=False,
            a3_enabled=False,
            a4_enabled=False,
            a5_enabled=False,
        )
    )

    # A2 only
    configs.append(
        SMARTConfig(
            name="A2_ONLY (Momentum)",
            a1_enabled=False,
            a2_enabled=True,
            a2_momentum_bars=2,
            a3_enabled=False,
            a4_enabled=False,
            a5_enabled=False,
        )
    )

    # A3 only
    configs.append(
        SMARTConfig(
            name="A3_ONLY (Volume)",
            a1_enabled=False,
            a2_enabled=False,
            a3_enabled=True,
            a3_volume_multiplier=1.3,
            a4_enabled=False,
            a5_enabled=False,
        )
    )

    # A4 only
    configs.append(
        SMARTConfig(
            name="A4_ONLY (Time Exit)",
            a1_enabled=False,
            a2_enabled=False,
            a3_enabled=False,
            a4_enabled=True,
            a4_max_hold_bars=48,
            a5_enabled=False,
        )
    )

    # A5 only
    configs.append(
        SMARTConfig(
            name="A5_ONLY (Dynamic Sizing)",
            a1_enabled=False,
            a2_enabled=False,
            a3_enabled=False,
            a4_enabled=False,
            a5_enabled=True,
            a5_score_excellent=80,
            a5_score_good=60,
            a5_score_fair=40,
        )
    )

    # 4. A1 PARAMETER SWEEP
    for pct in [1.0, 1.5, 2.0, 2.5, 3.0]:
        configs.append(
            SMARTConfig(
                name=f"A1_pct_{pct}",
                a1_enabled=True,
                a1_partial_exit_pct=pct,
                a2_enabled=False,
                a3_enabled=False,
                a4_enabled=False,
                a5_enabled=False,
            )
        )

    # 5. A2 PARAMETER SWEEP
    for bars in [1, 2, 3, 4]:
        configs.append(
            SMARTConfig(
                name=f"A2_bars_{bars}",
                a1_enabled=False,
                a2_enabled=True,
                a2_momentum_bars=bars,
                a3_enabled=False,
                a4_enabled=False,
                a5_enabled=False,
            )
        )

    # 6. A3 PARAMETER SWEEP
    for mult in [1.0, 1.3, 1.5, 2.0]:
        configs.append(
            SMARTConfig(
                name=f"A3_vol_{mult}",
                a1_enabled=False,
                a2_enabled=False,
                a3_enabled=True,
                a3_volume_multiplier=mult,
                a4_enabled=False,
                a5_enabled=False,
            )
        )

    # 7. A4 PARAMETER SWEEP
    for bars in [24, 48, 72, 96, 9999]:  # 9999 = effectively disabled
        name = "A4_unlimited" if bars == 9999 else f"A4_hold_{bars}"
        configs.append(
            SMARTConfig(
                name=name,
                a1_enabled=False,
                a2_enabled=False,
                a3_enabled=False,
                a4_enabled=True if bars < 9999 else False,
                a4_max_hold_bars=bars,
                a5_enabled=False,
            )
        )

    return configs


def create_combination_configs() -> List[SMARTConfig]:
    """Create configs for feature combinations."""
    configs = []

    # Test pairs to find synergies
    pairs = [
        ("A1+A2", True, True, False, False, False),
        ("A1+A3", True, False, True, False, False),
        ("A1+A4", True, False, False, True, False),
        ("A1+A5", True, False, False, False, True),
        ("A2+A3", False, True, True, False, False),
        ("A2+A4", False, True, False, True, False),
        ("A2+A5", False, True, False, False, True),
        ("A3+A4", False, False, True, True, False),
        ("A3+A5", False, False, True, False, True),
        ("A4+A5", False, False, False, True, True),
    ]

    for name, a1, a2, a3, a4, a5 in pairs:
        configs.append(
            SMARTConfig(
                name=name,
                a1_enabled=a1,
                a1_partial_exit_pct=2.5,
                a2_enabled=a2,
                a2_momentum_bars=2,
                a3_enabled=a3,
                a3_volume_multiplier=1.3,
                a4_enabled=a4,
                a4_max_hold_bars=48,
                a5_enabled=a5,
                a5_score_excellent=80,
                a5_score_good=60,
                a5_score_fair=40,
            )
        )

    # Test triplets for best combination
    triples = [
        ("A1+A2+A3", True, True, True, False, False),
        ("A1+A2+A5", True, True, False, False, True),
        ("A1+A3+A5", True, False, True, False, True),
        ("A2+A3+A5", False, True, True, False, True),
        ("A1+A4+A5", True, False, False, True, True),
    ]

    for name, a1, a2, a3, a4, a5 in triples:
        configs.append(
            SMARTConfig(
                name=name,
                a1_enabled=a1,
                a1_partial_exit_pct=2.5,
                a2_enabled=a2,
                a2_momentum_bars=2,
                a3_enabled=a3,
                a3_volume_multiplier=1.3,
                a4_enabled=a4,
                a4_max_hold_bars=48,
                a5_enabled=a5,
                a5_score_excellent=80,
                a5_score_good=60,
                a5_score_fair=40,
            )
        )

    return configs


# =============================================================================
# MAIN
# =============================================================================


def print_results(results: List[BacktestResult]):
    """Print comparison table."""
    print("\n" + "=" * 100)
    print("SMART A1-A5 OPTIMIZATION RESULTS")
    print("=" * 100)

    # Sort by P&L
    sorted_results = sorted(results, key=lambda r: r.total_pnl, reverse=True)

    print(
        f"\n{'Config':<25} {'Trades':>7} {'WR%':>7} {'P&L':>12} {'PF':>7} {'MaxDD':>7} {'PartEx':>7} {'TimeEx':>7}"
    )
    print("-" * 100)

    for r in sorted_results:
        pf = r.profit_factor()
        pf_str = f"{pf:.2f}" if pf < 100 else "inf"
        print(
            f"{r.config_name:<25} {len(r.trades):>7} {r.win_rate():>6.1f}% ${r.total_pnl:>10,.0f} {pf_str:>7} {r.max_drawdown():>6.1f}% {r.partial_exits:>7} {r.time_exits:>7}"
        )

    print("-" * 100)

    # Find best individual features
    print("\n" + "=" * 100)
    print("ANALYSIS")
    print("=" * 100)

    baseline = next((r for r in results if "BASELINE" in r.config_name), None)
    no_features = next((r for r in results if "NO_FEATURES" in r.config_name), None)

    if baseline and no_features:
        print(f"\nBASELINE (all features): ${baseline.total_pnl:,.0f}")
        print(f"NO FEATURES (pure SMART): ${no_features.total_pnl:,.0f}")
        print(f"Delta: ${baseline.total_pnl - no_features.total_pnl:,.0f}")

        if baseline.total_pnl > no_features.total_pnl:
            print("  --> A1-A5 features ADD VALUE")
        else:
            print("  --> A1-A5 features SUBTRACT VALUE")

    # Individual feature impact
    print("\n--- Individual Feature Impact (vs NO_FEATURES) ---")
    for r in results:
        if r.config_name.endswith("_ONLY"):
            if no_features:
                delta = r.total_pnl - no_features.total_pnl
                print(
                    f"{r.config_name:<25}: ${r.total_pnl:>8,.0f} (delta: ${delta:>+8,.0f})"
                )

    # Best parameter values
    print("\n--- Best Parameter Values ---")

    # A1 partial exit
    a1_results = [r for r in results if r.config_name.startswith("A1_pct_")]
    if a1_results:
        best_a1 = max(a1_results, key=lambda r: r.total_pnl)
        print(
            f"A1 (Partial Exit): Best = {best_a1.config_name.split('_')[-1]}%, P&L = ${best_a1.total_pnl:,.0f}"
        )

    # A2 momentum bars
    a2_results = [r for r in results if r.config_name.startswith("A2_bars_")]
    if a2_results:
        best_a2 = max(a2_results, key=lambda r: r.total_pnl)
        print(
            f"A2 (Momentum): Best = {best_a2.config_name.split('_')[-1]} bars, P&L = ${best_a2.total_pnl:,.0f}"
        )

    # A3 volume multiplier
    a3_results = [r for r in results if r.config_name.startswith("A3_vol_")]
    if a3_results:
        best_a3 = max(a3_results, key=lambda r: r.total_pnl)
        print(
            f"A3 (Volume): Best = {best_a3.config_name.split('_')[-1]}x, P&L = ${best_a3.total_pnl:,.0f}"
        )

    # A4 max hold
    a4_results = [
        r
        for r in results
        if r.config_name.startswith("A4_hold_") or r.config_name == "A4_unlimited"
    ]
    if a4_results:
        best_a4 = max(a4_results, key=lambda r: r.total_pnl)
        print(
            f"A4 (Time Exit): Best = {best_a4.config_name.replace('A4_', '')}, P&L = ${best_a4.total_pnl:,.0f}"
        )

    # Best combinations
    print("\n--- Best Feature Combinations ---")
    combo_results = [r for r in results if "+" in r.config_name]
    if combo_results:
        sorted_combos = sorted(combo_results, key=lambda r: r.total_pnl, reverse=True)[
            :5
        ]
        for r in sorted_combos:
            print(
                f"{r.config_name:<25}: ${r.total_pnl:>8,.0f}, WR: {r.win_rate():.1f}%, MaxDD: {r.max_drawdown():.1f}%"
            )

    # RECOMMENDATION
    print("\n" + "=" * 100)
    print("RECOMMENDATION")
    print("=" * 100)

    winner = sorted_results[0]
    print(f"\nBEST CONFIG: {winner.config_name}")
    print(f"  P&L: ${winner.total_pnl:,.0f}")
    print(f"  Win Rate: {winner.win_rate():.1f}%")
    print(f"  Profit Factor: {winner.profit_factor():.2f}")
    print(f"  Max Drawdown: {winner.max_drawdown():.1f}%")
    print(f"  Trades: {len(winner.trades)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="Run quick test (1 month)")
    parser.add_argument("--months", type=int, default=3, help="Months of data")
    parser.add_argument(
        "--combinations", action="store_true", help="Test feature combinations"
    )
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    print("\n" + "=" * 100)
    print("SMART PORTFOLIO A1-A5 OPTIMIZATION")
    print("=" * 100)
    print(f"\nPeriod: {months} months")
    print(f"Crypto: {len(CRYPTO_SYMBOLS)} symbols (4h)")
    print(f"Stocks: {len(STOCK_SYMBOLS)} symbols (1h)")

    # Create configs
    configs = create_test_configs()
    if args.combinations:
        configs.extend(create_combination_configs())

    print(f"\nRunning {len(configs)} test configurations...")

    results = []
    for i, config in enumerate(configs, 1):
        print(f"\n[{i}/{len(configs)}] Testing: {config.name}")
        optimizer = SMARTOptimizer(config, months=months)
        result = optimizer.run()
        results.append(result)
        print(
            f"  -> {len(result.trades)} trades, ${result.total_pnl:,.0f} P&L, {result.win_rate():.1f}% WR"
        )

    print_results(results)


if __name__ == "__main__":
    main()
