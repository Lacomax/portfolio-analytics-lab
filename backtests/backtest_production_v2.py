#!/usr/bin/env python3
"""
Production Backtest V2 - Combined Crypto + Stocks
=================================================
Runs crypto AND stocks together so HYBRID properly delegates:
- Crypto symbols → SMART logic (including A1-A5)
- Stock symbols → CARVER logic (including Kelly)

This is the correct way to test HYBRID.

TIMEFRAME NOTE (P2-13 Audit 2026-01-31):
----------------------------------------
This backtest intentionally uses different timeframes than production:
  - Production: Crypto=4h, US stocks=5m, European=4h, Asian=1h
  - Backtest:   Crypto=4h, Stocks=1h

The 1h interval for stocks (vs 5m production) is deliberate because:
1. yfinance limits 5m history to ~60 days, insufficient for 3+ month backtests
2. 1h captures same swing trading dynamics with 12x less data
3. Focus is on validating strategy logic, not micro-execution timing
"""

import argparse
import logging
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta

warnings.filterwarnings("ignore")

logger = logging.getLogger(__name__)

import numpy as np
import pandas as pd
import yfinance as yf

# NOTE: RedditStrategy removed 2026-01-22 (portfolio eliminated)
# =============================================================================
# CONSTANTS (loaded from config.yaml via shared_config)
# =============================================================================
# FIX (2026-01-23): Load from config.yaml instead of hardcoding
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    CARVER_MAX_POSITION_PCT,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    INITIAL_CAPITAL,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    QUANTUM_SYMBOLS,
    SMART_PARTIAL_EXIT_PCT,
    SMART_SCORE_EXCELLENT,
    SMART_SCORE_GOOD,
    SMART_VOLUME_MULTIPLIER,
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

# Symbol lists (can still be customized per backtest)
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

# =============================================================================
# DATA CLASSES
# =============================================================================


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
    pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str
    portfolio: str
    is_crypto: bool


@dataclass
class PortfolioResult:
    name: str
    trades: list[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL
    partial_exits: int = 0
    trailing_resets: int = 0

    @property
    def crypto_trades(self) -> list[Trade]:
        return [t for t in self.trades if t.is_crypto]

    @property
    def stock_trades(self) -> list[Trade]:
        return [t for t in self.trades if not t.is_crypto]

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def crypto_pnl(self) -> float:
        return sum(t.pnl for t in self.crypto_trades)

    @property
    def stock_pnl(self) -> float:
        return sum(t.pnl for t in self.stock_trades)

    def win_rate(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        return sum(1 for x in t if x.pnl > 0) / len(t) * 100

    def profit_factor(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        wins = sum(x.pnl for x in t if x.pnl > 0)
        losses = abs(sum(x.pnl for x in t if x.pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    def max_drawdown(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        curve = [INITIAL_CAPITAL]
        for trade in t:
            curve.append(curve[-1] + trade.pnl)
        peak = curve[0]
        max_dd = 0.0
        for eq in curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd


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


# =============================================================================
# BACKTEST ENGINE
# =============================================================================


class ProductionBacktesterV2:
    def __init__(self, months: int = 3):
        self.months = months

        # All 4 portfolios use unified scorer (AGGRESSIVE/REDDIT eliminated 2026-01-22)
        self.unified = UnifiedSignalScorer()

        self.results = {
            name: PortfolioResult(name=name)
            for name in ["CONSERVATIVE", "HYBRID", "SMART", "CARVER"]
        }

        self.positions: dict[str, dict[str, Position]] = {
            name: {} for name in self.results
        }

        self.equity = dict.fromkeys(self.results.keys(), INITIAL_CAPITAL)

        # CARVER Kelly tracking
        self.carver_wins = 0
        self.carver_losses = 0
        self.carver_avg_win = 0.0
        self.carver_avg_loss = 0.0

        self.cooling_until = dict.fromkeys(self.results.keys(), 0)
        self.consecutive_losses = dict.fromkeys(self.results.keys(), 0)

    def _fetch_data(self, symbol: str, interval: str) -> pd.DataFrame | None:
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception as e:
            logger.debug(f"Error fetching data for {symbol}: {e}")
            return None

    def _get_commission(self, symbol: str) -> float:
        return COMMISSION_CRYPTO if "-USD" in symbol else COMMISSION_STOCK

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if "-USD" in symbol else ATR_TRAIL_STOCK

    # =========================================================================
    # ENTRY CHECKS - Now with proper HYBRID delegation
    # =========================================================================

    def _check_entry(
        self,
        pf_name: str,
        signal,
        symbol: str,
        df: pd.DataFrame,
        regime: str,
        atr_val: float,
        is_crypto: bool,
    ) -> tuple[bool, str, float]:
        """
        Unified entry check that properly handles HYBRID delegation.
        4 portfolios only (AGGRESSIVE/REDDIT eliminated 2026-01-22).
        """
        if pf_name == "CONSERVATIVE":
            return self._conservative_entry(signal, symbol, regime)
        elif pf_name == "SMART":
            return self._smart_entry(signal, df, regime)
        elif pf_name == "CARVER":
            return self._carver_entry(signal, regime)
        elif pf_name == "HYBRID":
            # KEY: HYBRID delegates based on asset type
            if is_crypto:
                return self._smart_entry(signal, df, regime)  # Use SMART for crypto
            else:
                return self._carver_entry(signal, regime)  # Use CARVER for stocks
        return False, None, 1.0

    def _conservative_entry(
        self, signal, symbol: str, regime: str
    ) -> tuple[bool, str, float]:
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
    ) -> tuple[bool, str, float]:
        if (
            not signal
            or signal.entry_quality not in ["EXCELLENT", "GOOD"]
            or abs(signal.score) <= 40
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter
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

    def _carver_entry(self, signal, regime: str) -> tuple[bool, str, float]:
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

    # =========================================================================
    # EXIT LOGIC - Proper A1 for SMART and HYBRID-crypto
    # =========================================================================

    def _should_do_partial_exit(self, pos: Position) -> bool:
        """Check if position should do A1 partial exit."""
        # A1 applies to SMART, and to HYBRID when trading crypto
        if pos.portfolio == "SMART":
            return True
        return bool(pos.portfolio == "HYBRID" and pos.is_crypto)

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float, signal=None
    ) -> tuple[bool, str, float, float]:
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # A1: Partial exit (SMART and HYBRID-crypto)
        if self._should_do_partial_exit(pos) and not pos.partial_exit_done:
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT * 100:
                partial_shares = pos.shares * 0.5
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.results[pos.portfolio].partial_exits += 1

        # A4: Time exit (SMART and HYBRID-crypto)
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
                # Signal-aware trailing for HYBRID, SMART, CARVER
                if (
                    (
                        pos.portfolio in ["HYBRID", "SMART", "CARVER"]
                        and pos.trailing_resets < 2
                    )
                    and bar - pos.last_reset_bar >= 6
                    and signal
                    and signal.score >= 20
                ):
                    pos.trailing_resets += 1
                    pos.last_reset_bar = bar
                    pos.trailing_stop = price - (atr_val * trail_mult)
                    self.results[pos.portfolio].trailing_resets += 1
                    return False, "", 0.0, partial_shares
                return True, "trailing", pos.trailing_stop, partial_shares
            if price >= pos.target:
                return True, "target", pos.target, partial_shares
        else:
            if price >= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price >= pos.trailing_stop:
                if (
                    (
                        pos.portfolio in ["HYBRID", "SMART", "CARVER"]
                        and pos.trailing_resets < 2
                    )
                    and bar - pos.last_reset_bar >= 6
                    and signal
                    and signal.score <= -20
                ):
                    pos.trailing_resets += 1
                    pos.last_reset_bar = bar
                    pos.trailing_stop = price + (atr_val * trail_mult)
                    self.results[pos.portfolio].trailing_resets += 1
                    return False, "", 0.0, partial_shares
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
            pnl_pct=net_pnl / (pos.entry_price * shares) * 100,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            portfolio=pos.portfolio,
            is_crypto=pos.is_crypto,
        )

        self.equity[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)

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
        print(f"  {symbol} ({'CRYPTO' if is_crypto else 'STOCK'}): {len(df)} bars")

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

            # Generate signal (all 4 portfolios use unified scorer)
            unified_signal = None
            try:
                unified_signal = self.unified.generate_signal(df_slice, symbol)
            except Exception as e:
                logger.debug(f"Error generating signal for {symbol} at bar {i}: {e}")

            # Check exits
            for _pf_name, pf_positions in self.positions.items():
                if symbol in pf_positions:
                    pos = pf_positions[symbol]
                    should_exit, reason, exit_price, partial = self._check_exit(
                        pos, price, i, atr_val, unified_signal
                    )

                    if partial > 0:
                        self._close_position(pos, price, i, "partial_a1", partial)

                    if should_exit:
                        self._close_position(pos, exit_price, i, reason)
                        del pf_positions[symbol]

            # Check entries
            for pf_name in self.results:
                if symbol in self.positions[pf_name]:
                    continue
                if len(self.positions[pf_name]) >= MAX_POSITIONS:
                    continue
                if i < self.cooling_until[pf_name]:
                    continue

                can_enter, direction, size_mult = self._check_entry(
                    pf_name,
                    unified_signal,
                    symbol,
                    df_slice,
                    regime,
                    atr_val,
                    is_crypto,
                )

                if can_enter and direction:
                    base_pct = (
                        CARVER_MAX_POSITION_PCT
                        if pf_name == "CARVER"
                        else MAX_POSITION_PCT
                    )
                    shares = (self.equity[pf_name] * base_pct * size_mult) / price

                    # ATR-based stop and target for all portfolios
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
                        trailing_stop=stop,
                    )

        # Close remaining
        last_price = df["Close"].iloc[-1]
        last_bar = len(df) - 1
        for _pf_name, pf_positions in self.positions.items():
            if symbol in pf_positions:
                self._close_position(pf_positions[symbol], last_price, last_bar, "end")
                del pf_positions[symbol]

    def run(self):
        print(f"\n{'='*90}")
        print("PRODUCTION BACKTEST V2 - COMBINED CRYPTO + STOCKS")
        print(f"{'='*90}")
        print(
            f"Crypto: {len(CRYPTO_SYMBOLS)} symbols (4h) | Stocks: {len(STOCK_SYMBOLS)} symbols (1h)"
        )
        print(
            f"Period: {self.months} months | HYBRID properly delegates to SMART/CARVER"
        )
        print(f"{'='*90}\n")

        # Run crypto (4h)
        print("CRYPTO (4h interval):")
        for symbol in CRYPTO_SYMBOLS:
            self._run_symbol(symbol, "4h")

        # Run stocks (1h)
        print("\nSTOCKS (1h interval):")
        for symbol in STOCK_SYMBOLS:
            self._run_symbol(symbol, "1h")

        for name, result in self.results.items():
            result.equity = self.equity[name]

    def print_results(self):
        print(f"\n{'='*100}")
        print("COMBINED RESULTS (Crypto + Stocks)")
        print(f"{'='*100}\n")

        header = f"{'Portfolio':<12} {'Total':>7} {'Crypto':>7} {'Stock':>6} {'WR%':>7} {'P&L':>10} {'CryptoP&L':>10} {'StockP&L':>10} {'MaxDD':>7}"
        print(header)
        print("-" * 100)

        sorted_results = sorted(
            self.results.values(), key=lambda x: x.total_pnl, reverse=True
        )

        for r in sorted_results:
            ct = len(r.crypto_trades)
            st = len(r.stock_trades)
            print(
                f"{r.name:<12} {len(r.trades):>7} {ct:>7} {st:>6} {r.win_rate():>6.1f}% ${r.total_pnl:>9,.0f} ${r.crypto_pnl:>9,.0f} ${r.stock_pnl:>9,.0f} {r.max_drawdown():>6.1f}%"
            )

        # Verification: HYBRID crypto should match SMART crypto
        print(f"\n{'='*100}")
        print("VERIFICATION: HYBRID Delegation")
        print(f"{'='*100}")

        hybrid = self.results["HYBRID"]
        smart = self.results["SMART"]
        carver = self.results["CARVER"]

        print("\nCRYPTO comparison (HYBRID should use SMART logic):")
        print(
            f"  HYBRID crypto: {len(hybrid.crypto_trades)} trades, ${hybrid.crypto_pnl:,.0f} P&L"
        )
        print(
            f"  SMART crypto:  {len(smart.crypto_trades)} trades, ${smart.crypto_pnl:,.0f} P&L"
        )

        print("\nSTOCKS comparison (HYBRID should use CARVER logic):")
        print(
            f"  HYBRID stocks: {len(hybrid.stock_trades)} trades, ${hybrid.stock_pnl:,.0f} P&L"
        )
        print(
            f"  CARVER stocks: {len(carver.stock_trades)} trades, ${carver.stock_pnl:,.0f} P&L"
        )

        print(f"\n{'='*100}")
        winner = sorted_results[0]
        print(f"WINNER: {winner.name} with ${winner.total_pnl:,.2f} total P&L")
        print(f"{'='*100}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    bt = ProductionBacktesterV2(months=months)
    bt.run()
    bt.print_results()


if __name__ == "__main__":
    main()
