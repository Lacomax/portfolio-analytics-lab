#!/usr/bin/env python3
"""
Backtest MAX Extended - Full 12-Month All-Symbol Test
=====================================================
Production-level backtest with:
- 12 months of data (vs 3 months default)
- All 87 validated symbols
- Verified fee calculations
- Full 4-portfolio comparison (CON, HYBRID, SMART, CARVER)
- Sharpe ratio, Profit Factor, Max Drawdown metrics

This addresses concerns about previous backtest showing all negative P&L:
1. Extended period reduces bias from short-term market conditions
2. All symbols increase trade sample size
3. Fee verification ensures accurate P&L calculation

Created: 2026-01-25 (Phase 1 backtest suite)
"""

import argparse
import json
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_LEVERAGED,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    CARVER_MAX_POSITION_PCT,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    COMMISSION_STOCK_MAX_PCT,
    COMMISSION_STOCK_MIN,
    INITIAL_CAPITAL,
    LEVERAGED_ETFS,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    QUANTUM_SYMBOLS,
    SLIPPAGE_PCT_STOCK,
    SMART_PARTIAL_EXIT_PCT,
    SMART_SCORE_EXCELLENT,
    SMART_SCORE_GOOD,
    SMART_VOLUME_MULTIPLIER,
    SPREAD_PCT_STOCK,
)
from backtests.shared_config import (
    CARVER_KELLY_DEFAULT as CARVER_KELLY_FRACTION,
)
from backtests.shared_config import (
    SMART_MAX_HOLD_HOURS as SMART_MAX_HOLD_BARS,
)
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer


def load_validated_symbols() -> Dict[str, List[str]]:
    """Load symbols from validated_watchlist.json."""
    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"

    with open(watchlist_path) as f:
        data = json.load(f)

    symbols = {
        "us_5m": [],
        "crypto_4h": [],
        "europe_4h": [],
        "asia_1h": [],
        "emerging_1h": [],
    }

    for item in data.get("symbols", []):
        symbol = item["symbol"]
        region = item["region"]

        if region == "us":
            symbols["us_5m"].append(symbol)
        elif region == "crypto":
            symbols["crypto_4h"].append(symbol)
        elif region == "europe":
            symbols["europe_4h"].append(symbol)
        elif region == "asia":
            symbols["asia_1h"].append(symbol)
        elif region == "emerging":
            symbols["emerging_1h"].append(symbol)

    return symbols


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
    portfolio: str
    is_crypto: bool
    is_leveraged: bool = False
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    partial_exit_done: bool = False
    trailing_resets: int = 0
    last_reset_bar: int = 0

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
    gross_pnl: float
    fees: float
    net_pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str
    portfolio: str
    is_crypto: bool
    is_leveraged: bool = False


@dataclass
class PortfolioResult:
    name: str
    trades: List[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL
    daily_equity: List[float] = field(default_factory=list)
    partial_exits: int = 0

    @property
    def total_trades(self) -> int:
        return len(self.trades)

    @property
    def crypto_trades(self) -> List[Trade]:
        return [t for t in self.trades if t.is_crypto]

    @property
    def stock_trades(self) -> List[Trade]:
        return [t for t in self.trades if not t.is_crypto]

    @property
    def gross_pnl(self) -> float:
        return sum(t.gross_pnl for t in self.trades)

    @property
    def total_fees(self) -> float:
        return sum(t.fees for t in self.trades)

    @property
    def net_pnl(self) -> float:
        return sum(t.net_pnl for t in self.trades)

    def win_rate(self, trades: List[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        return sum(1 for x in t if x.net_pnl > 0) / len(t) * 100

    def profit_factor(self, trades: List[Trade] = None) -> float:
        t = trades or self.trades
        wins = sum(x.net_pnl for x in t if x.net_pnl > 0)
        losses = abs(sum(x.net_pnl for x in t if x.net_pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    def max_drawdown(self) -> float:
        if not self.daily_equity:
            return 0.0
        peak = self.daily_equity[0]
        max_dd = 0.0
        for eq in self.daily_equity:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd

    def sharpe_ratio(self) -> float:
        if len(self.daily_equity) < 2:
            return 0.0
        returns = []
        for i in range(1, len(self.daily_equity)):
            ret = (self.daily_equity[i] - self.daily_equity[i - 1]) / self.daily_equity[
                i - 1
            ]
            returns.append(ret)
        if not returns:
            return 0.0
        mean_ret = np.mean(returns)
        std_ret = np.std(returns)
        if std_ret == 0:
            return 0.0
        # Annualized (assuming daily data, ~252 trading days)
        return (mean_ret * 252) / (std_ret * np.sqrt(252))

    def sortino_ratio(self) -> float:
        if len(self.daily_equity) < 2:
            return 0.0
        returns = []
        for i in range(1, len(self.daily_equity)):
            ret = (self.daily_equity[i] - self.daily_equity[i - 1]) / self.daily_equity[
                i - 1
            ]
            returns.append(ret)
        if not returns:
            return 0.0
        mean_ret = np.mean(returns)
        downside_returns = [r for r in returns if r < 0]
        if not downside_returns:
            return float("inf")
        downside_std = np.std(downside_returns)
        if downside_std == 0:
            return 0.0
        return (mean_ret * 252) / (downside_std * np.sqrt(252))

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "total_trades": self.total_trades,
            "crypto_trades": len(self.crypto_trades),
            "stock_trades": len(self.stock_trades),
            "gross_pnl": round(self.gross_pnl, 2),
            "total_fees": round(self.total_fees, 2),
            "net_pnl": round(self.net_pnl, 2),
            "win_rate": round(self.win_rate(), 2),
            "profit_factor": round(self.profit_factor(), 2),
            "max_drawdown": round(self.max_drawdown(), 2),
            "sharpe_ratio": round(self.sharpe_ratio(), 3),
            "sortino_ratio": round(self.sortino_ratio(), 3),
            "partial_exits": self.partial_exits,
            "final_equity": round(self.equity, 2),
        }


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


class MaxBacktester:
    """Extended backtest engine with realistic fee calculation."""

    def __init__(self, months: int = 12):
        self.months = months
        self.unified = UnifiedSignalScorer()

        # Initialize all 4 portfolios
        self.results = {
            name: PortfolioResult(name=name)
            for name in ["CONSERVATIVE", "HYBRID", "SMART", "CARVER"]
        }

        self.positions: Dict[str, Dict[str, Position]] = {
            name: {} for name in self.results.keys()
        }

        self.equity = dict.fromkeys(self.results.keys(), INITIAL_CAPITAL)

        # CARVER Kelly tracking
        self.carver_wins = 0
        self.carver_losses = 0
        self.carver_avg_win = 0.0
        self.carver_avg_loss = 0.0

        # Fee tracking for verification
        self.total_fees_by_type = {"crypto": 0.0, "stock": 0.0, "leveraged": 0.0}

    def _fetch_data(self, symbol: str, interval: str) -> Optional[pd.DataFrame]:
        """Fetch historical data from Yahoo Finance."""
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception:
            return None

    def _calculate_fees(
        self, symbol: str, entry_price: float, exit_price: float, shares: float
    ) -> Tuple[float, str]:
        """
        Calculate realistic trading fees.
        Returns (total_fees, fee_type)
        """
        trade_value = (entry_price + exit_price) * shares / 2  # Average value

        is_crypto = "-USD" in symbol
        is_leveraged = symbol in LEVERAGED_ETFS

        if is_crypto:
            # Crypto: Flat percentage
            fees = (entry_price + exit_price) * shares * COMMISSION_CRYPTO
            fee_type = "crypto"
        else:
            # Stocks: Per-share with min/max
            per_share_fee = shares * COMMISSION_STOCK * 2  # Entry + Exit
            min_fee = COMMISSION_STOCK_MIN * 2  # Both legs
            max_fee = trade_value * COMMISSION_STOCK_MAX_PCT

            base_commission = max(min_fee, min(per_share_fee, max_fee))

            # Add spread + slippage
            spread_cost = trade_value * SPREAD_PCT_STOCK
            slippage_cost = trade_value * SLIPPAGE_PCT_STOCK

            fees = base_commission + spread_cost + slippage_cost
            fee_type = "leveraged" if is_leveraged else "stock"

        self.total_fees_by_type[fee_type] += fees
        return fees, fee_type

    def _get_trail_mult(self, symbol: str) -> float:
        if "-USD" in symbol:
            return ATR_TRAIL_CRYPTO
        elif symbol in LEVERAGED_ETFS:
            return ATR_TRAIL_LEVERAGED
        return ATR_TRAIL_STOCK

    def _check_entry(
        self,
        pf_name: str,
        signal,
        symbol: str,
        df: pd.DataFrame,
        regime: str,
        atr_val: float,
        is_crypto: bool,
    ) -> Tuple[bool, str, float]:
        """Entry check with proper portfolio logic."""
        if pf_name == "CONSERVATIVE":
            return self._conservative_entry(signal, symbol, regime)
        elif pf_name == "SMART":
            return self._smart_entry(signal, df, regime)
        elif pf_name == "CARVER":
            return self._carver_entry(signal, regime)
        elif pf_name == "HYBRID":
            if is_crypto:
                return self._smart_entry(signal, df, regime)
            else:
                return self._carver_entry(signal, regime)
        return False, None, 1.0

    def _conservative_entry(
        self, signal, symbol: str, regime: str
    ) -> Tuple[bool, str, float]:
        if not signal or symbol in QUANTUM_SYMBOLS:
            return False, None, 1.0
        if signal.entry_quality not in ["EXCELLENT", "GOOD"] or abs(signal.score) <= 40:
            return False, None, 1.0
        direction = "long" if signal.score > 0 else "short"
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0
        return True, direction, 0.7 if regime == "NEUTRAL" else 1.0

    def _smart_entry(
        self, signal, df: pd.DataFrame, regime: str
    ) -> Tuple[bool, str, float]:
        if (
            not signal
            or signal.entry_quality not in ["EXCELLENT", "GOOD"]
            or abs(signal.score) <= 40
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # A2: Momentum (2 consecutive bars)
        if len(df) >= 3:
            closes = df["Close"].values
            if direction == "long" and not (closes[-1] > closes[-2] > closes[-3]):
                return False, None, 1.0
            if direction == "short" and not (closes[-1] < closes[-2] < closes[-3]):
                return False, None, 1.0

        # A3: Volume filter
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            if vol[-1] < np.mean(vol[-21:-1]) * SMART_VOLUME_MULTIPLIER:
                return False, None, 1.0

        # A5: Dynamic sizing
        abs_score = abs(signal.score)
        if abs_score >= SMART_SCORE_EXCELLENT:
            size_mult = 1.0
        elif abs_score >= SMART_SCORE_GOOD:
            size_mult = 0.75
        else:
            size_mult = 0.5

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, size_mult

    def _carver_entry(self, signal, regime: str) -> Tuple[bool, str, float]:
        if (
            not signal
            or signal.entry_quality not in ["EXCELLENT", "GOOD"]
            or abs(signal.score) <= 40
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # Half-Kelly sizing
        total = self.carver_wins + self.carver_losses
        if total >= 20 and self.carver_avg_loss != 0:
            wr = self.carver_wins / total
            wlr = (
                abs(self.carver_avg_win / self.carver_avg_loss)
                if self.carver_avg_loss != 0
                else 1
            )
            kelly = max(0, min((wr - (1 - wr) / wlr) * CARVER_KELLY_FRACTION, 0.10))
            size_mult = kelly / MAX_POSITION_PCT
        else:
            size_mult = 0.5

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, max(0.3, min(size_mult, 1.0))

    def _should_do_partial_exit(self, pos: Position) -> bool:
        if pos.portfolio == "SMART":
            return True
        if pos.portfolio == "HYBRID" and pos.is_crypto:
            return True
        return False

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float, signal=None
    ) -> Tuple[bool, str, float, float]:
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # A1: Partial exit
        if self._should_do_partial_exit(pos) and not pos.partial_exit_done:
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT * 100:
                partial_shares = pos.shares * 0.5
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.results[pos.portfolio].partial_exits += 1

        # A4: Time exit
        if pos.portfolio == "SMART" or (pos.portfolio == "HYBRID" and pos.is_crypto):
            if (bar - pos.entry_bar) >= SMART_MAX_HOLD_BARS:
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

        # Calculate fees
        fees, fee_type = self._calculate_fees(
            pos.symbol, pos.entry_price, exit_price, shares
        )

        # Calculate P&L
        if pos.direction == "long":
            gross_pnl = (exit_price - pos.entry_price) * shares
        else:
            gross_pnl = (pos.entry_price - exit_price) * shares

        net_pnl = gross_pnl - fees

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=shares,
            gross_pnl=gross_pnl,
            fees=fees,
            net_pnl=net_pnl,
            pnl_pct=net_pnl / (pos.entry_price * shares) * 100,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            portfolio=pos.portfolio,
            is_crypto=pos.is_crypto,
            is_leveraged=pos.is_leveraged,
        )

        self.equity[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)
        self.results[pos.portfolio].equity = self.equity[pos.portfolio]

        # CARVER Kelly update
        if pos.portfolio == "CARVER":
            if net_pnl > 0:
                self.carver_wins += 1
                self.carver_avg_win = (
                    self.carver_avg_win * (self.carver_wins - 1) + net_pnl
                ) / self.carver_wins
            else:
                self.carver_losses += 1
                if self.carver_losses > 0:
                    self.carver_avg_loss = (
                        self.carver_avg_loss * (self.carver_losses - 1) + net_pnl
                    ) / self.carver_losses

    def _run_symbol(self, symbol: str, interval: str):
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = "-USD" in symbol
        is_leveraged = symbol in LEVERAGED_ETFS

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
            regime = detect_regime(df_slice["Close"].values)

            # Generate signal
            signal = None
            try:
                signal = self.unified.generate_signal(df_slice, symbol)
            except Exception:
                pass

            # Check exits
            for pf_name, pf_positions in self.positions.items():
                if symbol in pf_positions:
                    pos = pf_positions[symbol]
                    should_exit, reason, exit_price, partial = self._check_exit(
                        pos, price, i, atr_val, signal
                    )

                    if partial > 0:
                        self._close_position(pos, price, i, "partial_a1", partial)

                    if should_exit:
                        self._close_position(pos, exit_price, i, reason)
                        del pf_positions[symbol]

            # Update daily equity for all portfolios
            for pf_name in self.results.keys():
                self.results[pf_name].daily_equity.append(self.equity[pf_name])

            # Check entries
            for pf_name in self.results.keys():
                if symbol in self.positions[pf_name]:
                    continue
                if len(self.positions[pf_name]) >= MAX_POSITIONS:
                    continue

                can_enter, direction, size_mult = self._check_entry(
                    pf_name, signal, symbol, df_slice, regime, atr_val, is_crypto
                )

                if can_enter and direction:
                    base_pct = (
                        CARVER_MAX_POSITION_PCT
                        if pf_name == "CARVER"
                        else MAX_POSITION_PCT
                    )
                    shares = (self.equity[pf_name] * base_pct * size_mult) / price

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

                    self.positions[pf_name][symbol] = Position(
                        symbol=symbol,
                        direction=direction,
                        entry_price=price,
                        entry_bar=i,
                        shares=shares,
                        initial_shares=shares,
                        stop_loss=stop,
                        target=target,
                        portfolio=pf_name,
                        is_crypto=is_crypto,
                        is_leveraged=is_leveraged,
                        trailing_stop=stop,
                    )

        # Close remaining
        last_price = df["Close"].iloc[-1]
        last_bar = len(df) - 1
        for pf_name, pf_positions in self.positions.items():
            if symbol in pf_positions:
                self._close_position(pf_positions[symbol], last_price, last_bar, "end")
                del pf_positions[symbol]

    def run(self, symbols_dict: Dict[str, List[str]], verbose: bool = True):
        """Run full backtest."""
        total_symbols = sum(len(s) for s in symbols_dict.values())

        print(f"\n{'#'*80}")
        print("# MAX EXTENDED BACKTEST - 4 Portfolios")
        print(f"# Period: {self.months} months | Symbols: {total_symbols}")
        print(f"{'#'*80}")

        intervals = {
            "us_5m": "1h",  # Use 1h (5m too slow)
            "crypto_4h": "4h",
            "europe_4h": "4h",
            "asia_1h": "1h",
            "emerging_1h": "1h",
        }

        processed = 0
        for category, symbols in symbols_dict.items():
            interval = intervals.get(category, "1h")
            if verbose:
                print(
                    f"\n{category.upper()} ({interval} interval): {len(symbols)} symbols"
                )

            for symbol in symbols:
                processed += 1
                if verbose:
                    print(
                        f"  [{processed}/{total_symbols}] {symbol}...",
                        end="",
                        flush=True,
                    )
                self._run_symbol(symbol, interval)
                if verbose:
                    print(" done")

        # Update final equity
        for name, result in self.results.items():
            result.equity = self.equity[name]

    def print_results(self):
        """Print comprehensive results."""
        print(f"\n{'='*110}")
        print("MAX EXTENDED BACKTEST - RESULTS")
        print(f"Period: {self.months} months")
        print(f"{'='*110}\n")

        # Summary table
        header = f"{'Portfolio':<12} {'Trades':>7} {'Crypto':>6} {'Stock':>6} {'WR%':>7} {'Gross P&L':>12} {'Fees':>10} {'Net P&L':>12} {'PF':>7} {'Sharpe':>8} {'MaxDD':>7}"
        print(header)
        print("-" * 110)

        sorted_results = sorted(
            self.results.values(), key=lambda x: x.net_pnl, reverse=True
        )

        for r in sorted_results:
            ct = len(r.crypto_trades)
            st = len(r.stock_trades)
            marker = " <-- BEST" if r == sorted_results[0] else ""
            print(
                f"{r.name:<12} {r.total_trades:>7} {ct:>6} {st:>6} {r.win_rate():>6.1f}% "
                f"${r.gross_pnl:>10,.0f} ${r.total_fees:>8,.0f} ${r.net_pnl:>10,.0f} "
                f"{r.profit_factor():>6.2f} {r.sharpe_ratio():>7.3f} {r.max_drawdown():>6.1f}%{marker}"
            )

        # Fee verification
        print(f"\n{'='*110}")
        print("FEE VERIFICATION")
        print(f"{'='*110}")
        total_fees = sum(self.total_fees_by_type.values())
        print(f"  Crypto fees:    ${self.total_fees_by_type['crypto']:>10,.2f}")
        print(f"  Stock fees:     ${self.total_fees_by_type['stock']:>10,.2f}")
        print(f"  Leveraged fees: ${self.total_fees_by_type['leveraged']:>10,.2f}")
        print(f"  TOTAL:          ${total_fees:>10,.2f}")

        # Per-trade avg fee
        all_trades = sum(len(r.trades) for r in self.results.values())
        if all_trades > 0:
            avg_fee = total_fees / all_trades
            print(f"\n  Average fee per trade: ${avg_fee:.2f}")

        # HYBRID delegation verification
        print(f"\n{'='*110}")
        print("HYBRID DELEGATION VERIFICATION")
        print(f"{'='*110}")

        hybrid = self.results["HYBRID"]
        smart = self.results["SMART"]
        carver = self.results["CARVER"]

        print("\nCRYPTO (HYBRID should use SMART logic):")
        print(
            f"  HYBRID crypto: {len(hybrid.crypto_trades)} trades, ${sum(t.net_pnl for t in hybrid.crypto_trades):,.0f}"
        )
        print(
            f"  SMART crypto:  {len(smart.crypto_trades)} trades, ${sum(t.net_pnl for t in smart.crypto_trades):,.0f}"
        )

        print("\nSTOCKS (HYBRID should use CARVER logic):")
        print(
            f"  HYBRID stocks: {len(hybrid.stock_trades)} trades, ${sum(t.net_pnl for t in hybrid.stock_trades):,.0f}"
        )
        print(
            f"  CARVER stocks: {len(carver.stock_trades)} trades, ${sum(t.net_pnl for t in carver.stock_trades):,.0f}"
        )

        # Winner
        winner = sorted_results[0]
        print(f"\n{'='*110}")
        print(f"WINNER: {winner.name}")
        print(f"  - Net P&L: ${winner.net_pnl:,.2f}")
        print(f"  - Sharpe Ratio: {winner.sharpe_ratio():.3f}")
        print(f"  - Sortino Ratio: {winner.sortino_ratio():.3f}")
        print(f"  - Max Drawdown: {winner.max_drawdown():.1f}%")
        print(f"  - Profit Factor: {winner.profit_factor():.2f}")
        print(f"  - Win Rate: {winner.win_rate():.1f}%")
        print(f"{'='*110}\n")

        # Save results
        output_path = Path(__file__).parent / "results" / "max_extended_results.json"
        output_path.parent.mkdir(exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(
                {
                    "timestamp": datetime.now().isoformat(),
                    "months": self.months,
                    "results": {name: r.to_dict() for name, r in self.results.items()},
                    "fee_breakdown": self.total_fees_by_type,
                    "winner": winner.name,
                },
                f,
                indent=2,
            )

        print(f"Results saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="MAX Extended Backtest")
    parser.add_argument(
        "--months", type=int, default=12, help="Backtest period in months (default: 12)"
    )
    parser.add_argument("--quick", action="store_true", help="Quick 3-month test")
    parser.add_argument("--quiet", action="store_true", help="Suppress verbose output")
    args = parser.parse_args()

    symbols = load_validated_symbols()
    total = sum(len(s) for s in symbols.values())
    print(f"Loaded {total} validated symbols")

    bt = MaxBacktester(months=3 if args.quick else args.months)
    bt.run(symbols, verbose=not args.quiet)
    bt.print_results()


if __name__ == "__main__":
    main()
