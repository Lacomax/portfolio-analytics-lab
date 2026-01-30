#!/usr/bin/env python3
"""
Professional Metrics Backtest - All 6 Portfolios + 400+ Symbols
===============================================================
Calculates 6 professional trading metrics for each portfolio:
1. EXPECTANCY - Average $ per trade
2. R-MULTIPLES - Return per unit of risk
3. MAE/MFE - Max adverse/favorable excursion
4. CONSECUTIVE LOSSES - Max losing streak
5. EXIT REASONS - Breakdown of how trades exit
6. KELLY CRITERION - Optimal position sizing

Tests all validated symbols to identify which portfolios have real edge.
"""

import argparse
import json
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf
from tqdm import tqdm

# NOTE: RedditStrategy removed 2026-01-22 (REDDIT portfolio eliminated)
# from src.strategies.reddit_strategy import RedditStrategy
# =============================================================================
# CONFIGURATION (loaded from config.yaml via shared_config)
# =============================================================================
# FIX (2026-01-23): Load from config.yaml instead of hardcoding
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    BREAKEVEN_PCT,
    INITIAL_CAPITAL,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
)
from backtests.shared_config import (
    CARVER_MIN_SCORE as CVR_MIN_SCORE,
)
from backtests.shared_config import (
    COMMISSION_CRYPTO as COMMISSION_RATE,
)
from backtests.shared_config import (
    CONSERVATIVE_MIN_SCORE as CON_MIN_SCORE,
)
from backtests.shared_config import (
    HYBRID_MIN_SCORE as HYB_MIN_SCORE,
)
from backtests.shared_config import (
    SMART_MAX_HOLD_HOURS as SMART_MAX_HOLD_BARS,
)
from backtests.shared_config import (
    SMART_MIN_SCORE as SMT_MIN_SCORE,
)
from src.indicators.core import atr as calculate_atr
from src.signals.unified_scorer import UnifiedSignalScorer

# Legacy constants for backwards compatibility (portfolios eliminated 2026-01-22)
AGG_MIN_SCORE = 35  # AGGRESSIVE eliminated
RDT_MIN_SCORE = 30  # REDDIT eliminated

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class Position:
    """Represents an open position."""

    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    shares: float
    stop_loss: float
    target: float
    portfolio: str
    atr: float

    # MAE/MFE tracking
    highest_price: float = 0.0
    lowest_price: float = 999999.0
    mae: float = 0.0  # Max Adverse Excursion (%)
    mfe: float = 0.0  # Max Favorable Excursion (%)

    # Exit management
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    partial_exit_done: bool = False

    def update_mae_mfe(self, current_price: float):
        """Update MAE and MFE based on current price."""
        self.highest_price = max(self.highest_price, current_price)
        self.lowest_price = min(self.lowest_price, current_price)

        if self.direction == "long":
            # MFE: Best profit
            self.mfe = max(
                self.mfe,
                (self.highest_price - self.entry_price) / self.entry_price * 100,
            )
            # MAE: Worst drawdown
            self.mae = min(
                self.mae,
                (self.lowest_price - self.entry_price) / self.entry_price * 100,
            )
        else:  # short
            # MFE: Best profit (price going down)
            self.mfe = max(
                self.mfe,
                (self.entry_price - self.lowest_price) / self.entry_price * 100,
            )
            # MAE: Worst drawdown (price going up)
            self.mae = min(
                self.mae,
                (self.entry_price - self.highest_price) / self.entry_price * 100,
            )

    def unrealized_pnl_pct(self, price: float) -> float:
        """Calculate unrealized P&L %."""
        mult = 1 if self.direction == "long" else -1
        return mult * (price - self.entry_price) / self.entry_price * 100


@dataclass
class Trade:
    """Represents a closed trade."""

    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    entry_bar: int
    exit_bar: int
    portfolio: str
    exit_reason: str
    mae: float  # Max Adverse Excursion (%)
    mfe: float  # Max Favorable Excursion (%)

    @property
    def hold_bars(self) -> int:
        return self.exit_bar - self.entry_bar

    @property
    def is_win(self) -> bool:
        return self.pnl > 1

    @property
    def is_loss(self) -> bool:
        return self.pnl < -1

    @property
    def is_breakeven(self) -> bool:
        return -1 <= self.pnl <= 1


@dataclass
class PortfolioState:
    """Tracks state of a portfolio."""

    name: str
    capital: float = INITIAL_CAPITAL
    positions: List[Position] = field(default_factory=list)
    trades: List[Trade] = field(default_factory=list)

    @property
    def equity(self) -> float:
        return self.capital

    @property
    def num_positions(self) -> int:
        return len(self.positions)


# =============================================================================
# PROFESSIONAL METRICS CALCULATOR
# =============================================================================


class ProfessionalMetrics:
    """Calculate 6 professional trading metrics."""

    @staticmethod
    def calculate_expectancy(trades: List[Trade]) -> float:
        """
        1. EXPECTANCY: Average $ per trade
        Formula: (Win Rate × Avg Win) + (Loss Rate × Avg Loss)
        """
        wins = [t for t in trades if t.is_win]
        losses = [t for t in trades if t.is_loss]

        if not wins and not losses:
            return 0.0

        total_decisive = len(wins) + len(losses)
        win_rate = len(wins) / total_decisive if total_decisive > 0 else 0
        loss_rate = 1 - win_rate

        avg_win = sum(t.pnl for t in wins) / len(wins) if wins else 0
        avg_loss = sum(t.pnl for t in losses) / len(losses) if losses else 0

        expectancy = (win_rate * avg_win) + (loss_rate * avg_loss)
        return expectancy

    @staticmethod
    def calculate_r_multiples(trades: List[Trade]) -> Tuple[float, List[float]]:
        """
        2. R-MULTIPLES: P&L / Initial Risk
        Uses MAE as proxy for initial risk.
        """
        r_mults = []
        for t in trades:
            # Initial risk = max(|MAE|, 2%) - conservative estimate
            initial_risk_pct = max(abs(t.mae), 2.0)

            # R-multiple = P&L% / Initial Risk%
            if initial_risk_pct > 0:
                r_mult = t.pnl_pct / initial_risk_pct
                r_mults.append(r_mult)

        avg_r = sum(r_mults) / len(r_mults) if r_mults else 0
        return avg_r, r_mults

    @staticmethod
    def calculate_mae_mfe(trades: List[Trade]) -> Dict[str, float]:
        """
        3. MAE/MFE: Max Adverse/Favorable Excursion
        """
        if not trades:
            return {"avg_mae": 0, "avg_mfe": 0, "money_left": 0}

        mae_values = [abs(t.mae) for t in trades]
        mfe_values = [abs(t.mfe) for t in trades]

        # Money left on table = MFE - |Exit P&L|
        money_left = []
        for t in trades:
            mfe_pct = abs(t.mfe)
            exit_pct = abs(t.pnl_pct)
            if mfe_pct > exit_pct:
                money_left.append(mfe_pct - exit_pct)

        return {
            "avg_mae": sum(mae_values) / len(mae_values),
            "avg_mfe": sum(mfe_values) / len(mfe_values),
            "money_left": sum(money_left) / len(money_left) if money_left else 0,
        }

    @staticmethod
    def calculate_consecutive_losses(trades: List[Trade]) -> int:
        """
        4. CONSECUTIVE LOSSES: Max losing streak
        """
        max_streak = 0
        current_streak = 0

        for t in sorted(trades, key=lambda x: x.exit_bar):
            if t.is_loss:
                current_streak += 1
                max_streak = max(max_streak, current_streak)
            else:
                current_streak = 0

        return max_streak

    @staticmethod
    def calculate_exit_reasons(trades: List[Trade]) -> Dict[str, int]:
        """
        5. EXIT REASON BREAKDOWN
        """
        reasons = defaultdict(int)
        for t in trades:
            # Extract main reason (before parenthesis)
            main_reason = t.exit_reason.split("(")[0].strip()
            reasons[main_reason] += 1
        return dict(reasons)

    @staticmethod
    def calculate_kelly(trades: List[Trade], avg_r: float) -> float:
        """
        6. KELLY CRITERION: Optimal position size
        Formula: ((Win Rate × Avg R) - Loss Rate) / Avg R
        """
        wins = [t for t in trades if t.is_win]
        losses = [t for t in trades if t.is_loss]

        if not wins and not losses:
            return 0.0

        total_decisive = len(wins) + len(losses)
        win_rate = len(wins) / total_decisive if total_decisive > 0 else 0
        loss_rate = 1 - win_rate

        if avg_r <= 0:
            return 0.0

        kelly_pct = ((win_rate * avg_r) - loss_rate) / avg_r * 100
        kelly_pct = max(0, min(kelly_pct, 100))  # Clamp 0-100%

        return kelly_pct

    @classmethod
    def generate_report(cls, portfolio_name: str, trades: List[Trade]) -> Dict:
        """Generate full metrics report for a portfolio."""
        if not trades:
            return {
                "portfolio": portfolio_name,
                "total_trades": 0,
                "expectancy": 0,
                "avg_r": 0,
                "mae_mfe": {},
                "max_streak": 0,
                "exit_reasons": {},
                "kelly": 0,
            }

        expectancy = cls.calculate_expectancy(trades)
        avg_r, r_mults = cls.calculate_r_multiples(trades)
        mae_mfe = cls.calculate_mae_mfe(trades)
        max_streak = cls.calculate_consecutive_losses(trades)
        exit_reasons = cls.calculate_exit_reasons(trades)
        kelly = cls.calculate_kelly(trades, avg_r)

        wins = [t for t in trades if t.is_win]
        losses = [t for t in trades if t.is_loss]
        breakevens = [t for t in trades if t.is_breakeven]

        return {
            "portfolio": portfolio_name,
            "total_trades": len(trades),
            "wins": len(wins),
            "losses": len(losses),
            "breakevens": len(breakevens),
            "win_rate": len(wins) / (len(wins) + len(losses)) * 100
            if (wins or losses)
            else 0,
            "expectancy": expectancy,
            "avg_r": avg_r,
            "avg_mae": mae_mfe["avg_mae"],
            "avg_mfe": mae_mfe["avg_mfe"],
            "money_left": mae_mfe["money_left"],
            "max_streak": max_streak,
            "exit_reasons": exit_reasons,
            "kelly": kelly,
            "total_pnl": sum(t.pnl for t in trades),
            "avg_win": sum(t.pnl for t in wins) / len(wins) if wins else 0,
            "avg_loss": sum(t.pnl for t in losses) / len(losses) if losses else 0,
        }


# =============================================================================
# BACKTEST ENGINE
# =============================================================================


def load_symbols() -> List[str]:
    """Load all validated symbols."""
    watchlist_file = Path(__file__).parent.parent / "data" / "validated_watchlist.json"

    if watchlist_file.exists():
        with open(watchlist_file) as f:
            data = json.load(f)
            return data.get("symbols", [])

    # Fallback to smaller list
    return [
        "BTC-USD",
        "ETH-USD",
        "SOL-USD",
        "AVAX-USD",
        "LINK-USD",
        "NVDA",
        "AMD",
        "AAPL",
        "MSFT",
        "GOOGL",
        "TSLA",
        "IONQ",
        "RGTI",
        "QBTS",
    ]


def fetch_data(symbol: str, start_date: str, end_date: str) -> Optional[pd.DataFrame]:
    """Fetch historical data for symbol."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(start=start_date, end=end_date, interval="1d")

        if df.empty or len(df) < 30:
            return None

        df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        df.columns = ["open", "high", "low", "close", "volume"]
        df.index = pd.to_datetime(df.index)

        return df
    except Exception:
        return None


def should_enter(
    portfolio: str, signal_score: float, quality: str, df: pd.DataFrame, bar: int
) -> bool:
    """Check if portfolio should enter based on its rules."""
    score_abs = abs(signal_score)

    # Basic quality + score checks per portfolio
    if portfolio == "AGG":
        return quality == "EXCELLENT" and score_abs > AGG_MIN_SCORE
    elif portfolio == "CON":
        return quality in ["EXCELLENT", "GOOD"] and score_abs > CON_MIN_SCORE
    elif portfolio == "SMT":
        # SMART: needs momentum + volume (simplified for backtest)
        return quality in ["EXCELLENT", "GOOD"] and score_abs > SMT_MIN_SCORE
    elif portfolio == "HYB":
        return quality in ["EXCELLENT", "GOOD"] and score_abs > HYB_MIN_SCORE
    elif portfolio == "CVR":
        return quality in ["EXCELLENT", "GOOD"] and score_abs > CVR_MIN_SCORE
    elif portfolio == "RDT":
        return quality in ["EXCELLENT", "GOOD", "FAIR"] and score_abs > RDT_MIN_SCORE

    return False


def check_exit(
    pos: Position, current_price: float, bar: int, atr: float
) -> Tuple[bool, str]:
    """Check if position should exit. Returns (should_exit, exit_reason)."""

    # Update MAE/MFE
    pos.update_mae_mfe(current_price)

    # Calculate unrealized P&L
    pnl_pct = pos.unrealized_pnl_pct(current_price)

    # 1. Target hit
    if pos.direction == "long" and current_price >= pos.target:
        return True, "TARGET"
    if pos.direction == "short" and current_price <= pos.target:
        return True, "TARGET"

    # 2. Stop loss hit
    if pos.direction == "long" and current_price <= pos.stop_loss:
        return True, "STOP_LOSS"
    if pos.direction == "short" and current_price >= pos.stop_loss:
        return True, "STOP_LOSS"

    # 3. Breakeven move
    if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
        pos.at_breakeven = True
        pos.stop_loss = pos.entry_price

    # 4. Trailing stop
    if pos.direction == "long":
        new_trailing = current_price - (ATR_TRAIL_CRYPTO * atr)
        if new_trailing > pos.trailing_stop:
            pos.trailing_stop = new_trailing

        if current_price <= pos.trailing_stop:
            return True, "TRAILING_STOP"

    else:  # short
        new_trailing = current_price + (ATR_TRAIL_CRYPTO * atr)
        if pos.trailing_stop == 0 or new_trailing < pos.trailing_stop:
            pos.trailing_stop = new_trailing

        if current_price >= pos.trailing_stop:
            return True, "TRAILING_STOP"

    # 5. Max hold time (SMART only)
    if pos.portfolio == "SMT" and (bar - pos.entry_bar) >= SMART_MAX_HOLD_BARS:
        return True, "TIME_EXIT"

    return False, ""


def run_backtest_symbol(
    symbol: str,
    portfolios: Dict[str, PortfolioState],
    start_date: str,
    end_date: str,
    scorer: UnifiedSignalScorer,
) -> None:
    """Run backtest for one symbol across all portfolios."""

    df = fetch_data(symbol, start_date, end_date)
    if df is None or len(df) < 30:
        return

    # Calculate ATR
    atr_series = calculate_atr(df["high"], df["low"], df["close"], period=14)

    for bar in range(20, len(df)):
        current_price = df["close"].iloc[bar]
        current_atr = atr_series[bar] if not np.isnan(atr_series[bar]) else 0

        if current_atr == 0:
            continue

        # Get signal
        df_window = df.iloc[: bar + 1]
        try:
            signal = scorer.score(symbol, df_window)
        except Exception:
            continue  # Skip bars with scoring errors

        if signal is None:
            continue

        signal_score = signal.get("score", 0)
        quality = signal.get("quality", "POOR")
        direction = "long" if signal_score > 0 else "short"

        # Check each portfolio
        for pf_name, pf_state in portfolios.items():
            # === EXIT MANAGEMENT ===
            exited_positions = []
            for pos in pf_state.positions:
                if pos.symbol != symbol:
                    continue

                should_exit, exit_reason = check_exit(
                    pos, current_price, bar, current_atr
                )

                if should_exit:
                    # Close position
                    exit_price = current_price
                    pnl_pct = pos.unrealized_pnl_pct(exit_price)
                    pnl_dollar = (
                        pos.shares
                        * (exit_price - pos.entry_price)
                        * (1 if pos.direction == "long" else -1)
                    )
                    pnl_dollar -= (
                        pos.shares * pos.entry_price * COMMISSION_RATE
                    )  # Entry commission
                    pnl_dollar -= (
                        pos.shares * exit_price * COMMISSION_RATE
                    )  # Exit commission

                    trade = Trade(
                        symbol=pos.symbol,
                        direction=pos.direction,
                        entry_price=pos.entry_price,
                        exit_price=exit_price,
                        shares=pos.shares,
                        pnl=pnl_dollar,
                        pnl_pct=pnl_pct,
                        entry_bar=pos.entry_bar,
                        exit_bar=bar,
                        portfolio=pf_name,
                        exit_reason=exit_reason,
                        mae=pos.mae,
                        mfe=pos.mfe,
                    )

                    pf_state.trades.append(trade)
                    pf_state.capital += pnl_dollar
                    exited_positions.append(pos)

            # Remove exited positions
            for pos in exited_positions:
                pf_state.positions.remove(pos)

            # === ENTRY MANAGEMENT ===
            if pf_state.num_positions >= MAX_POSITIONS:
                continue

            # Check if should enter
            if not should_enter(pf_name, signal_score, quality, df_window, bar):
                continue

            # Calculate position size
            position_value = pf_state.capital * MAX_POSITION_PCT
            shares = position_value / current_price

            # Calculate stop/target (simplified)
            if direction == "long":
                stop_loss = current_price - (2.0 * current_atr)
                target = current_price + (3.0 * current_atr)
                trailing_stop = current_price - (ATR_TRAIL_CRYPTO * current_atr)
            else:
                stop_loss = current_price + (2.0 * current_atr)
                target = current_price - (3.0 * current_atr)
                trailing_stop = current_price + (ATR_TRAIL_CRYPTO * current_atr)

            pos = Position(
                symbol=symbol,
                direction=direction,
                entry_price=current_price,
                entry_bar=bar,
                shares=shares,
                stop_loss=stop_loss,
                target=target,
                portfolio=pf_name,
                atr=current_atr,
                trailing_stop=trailing_stop,
                highest_price=current_price,
                lowest_price=current_price,
            )

            pf_state.positions.append(pos)
            pf_state.capital -= (
                shares * current_price * COMMISSION_RATE
            )  # Entry commission


def print_metrics_report(metrics: Dict, show_detail: bool = False):
    """Print formatted metrics report."""
    pf = metrics["portfolio"]

    print(f"\n{'='*70}")
    print(f"  {pf} - PROFESSIONAL METRICS")
    print(f"{'='*70}")

    # Check if any trades
    if metrics["total_trades"] == 0:
        print("\n[!] No trades executed for this portfolio")
        print(f"{'='*70}\n")
        return

    # Basic stats
    print(
        f"\nTrades: {metrics['total_trades']}T  |  "
        + f"Wins: {metrics['wins']}  |  "
        + f"Losses: {metrics['losses']}  |  "
        + f"BE: {metrics['breakevens']}"
    )
    print(
        f"Win Rate: {metrics['win_rate']:.1f}%  |  "
        + f"Total P&L: ${metrics['total_pnl']:+,.0f}"
    )

    # === 6 PROFESSIONAL METRICS ===
    print(f"\n{'-'*70}")
    print("PROFESSIONAL METRICS:")
    print(f"{'-'*70}")

    # 1. Expectancy
    exp = metrics["expectancy"]
    exp_status = "[OK]" if exp > 0 else "[FAIL]"
    print(f"1. Expectancy:      ${exp:+.2f} {exp_status}  (avg $ per trade)")

    # 2. R-Multiples
    avg_r = metrics["avg_r"]
    r_status = "[OK]" if avg_r > 0.5 else "[WARN]" if avg_r > 0 else "[FAIL]"
    print(f"2. Avg R-multiple:  {avg_r:+.2f}R {r_status}  (return / risk)")

    # 3. MAE/MFE
    print(f"3. Avg MAE:         {metrics['avg_mae']:.2f}%  (max adverse)")
    print(f"   Avg MFE:         {metrics['avg_mfe']:.2f}%  (max favorable)")
    if metrics["money_left"] > 0:
        print(f"   Money Left:      {metrics['money_left']:.2f}%  (on table)")

    # 4. Consecutive Losses
    streak = metrics["max_streak"]
    streak_status = "[WARN]" if streak >= 5 else "[OK]"
    print(f"4. Max Loss Streak: {streak}L {streak_status}")

    # 5. Exit Reasons
    if metrics["exit_reasons"]:
        print("5. Exit Reasons (top 3):")
        sorted_exits = sorted(
            metrics["exit_reasons"].items(), key=lambda x: x[1], reverse=True
        )[:3]
        for reason, count in sorted_exits:
            pct = count / metrics["total_trades"] * 100
            print(f"   {reason:15s} {count:3d}T  {pct:4.0f}%")

    # 6. Kelly
    kelly = metrics["kelly"]
    kelly_status = "[WARN] high" if kelly > 25 else "low edge" if kelly < 10 else "[OK]"
    print(f"6. Kelly Criterion: {kelly:.1f}%  {kelly_status}")

    # Avg Win/Loss
    print(f"\nAvg Win:  ${metrics['avg_win']:+.2f}")
    print(f"Avg Loss: ${metrics['avg_loss']:+.2f}")

    print(f"{'='*70}\n")


def main():
    """Main backtest execution."""
    parser = argparse.ArgumentParser(description="Backtest with Professional Metrics")
    parser.add_argument(
        "--days", type=int, default=90, help="Days to backtest (default: 90)"
    )
    parser.add_argument(
        "--symbols", type=str, help="Comma-separated symbols (default: all validated)"
    )
    parser.add_argument(
        "--portfolio",
        type=str,
        help="Single portfolio to test (AGG/CON/HYB/SMT/CVR/RDT)",
    )
    parser.add_argument("--output", type=str, help="Output JSON file for metrics")
    args = parser.parse_args()

    # Date range
    end_date = datetime.now()
    start_date = end_date - timedelta(days=args.days)

    print(f"\n{'='*70}")
    print("  PROFESSIONAL METRICS BACKTEST")
    print(f"{'='*70}")
    print(f"Period: {start_date.date()} to {end_date.date()} ({args.days} days)")

    # Load symbols
    if args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",")]
    else:
        symbols = load_symbols()

    print(f"Symbols: {len(symbols)} total")

    # Initialize portfolios
    if args.portfolio:
        pf_short = args.portfolio.upper()
        pf_map = {
            "AGG": "aggressive",
            "CON": "conservative",
            "HYB": "hybrid",
            "SMT": "smart",
            "CVR": "carver",
            "RDT": "reddit",
        }
        if pf_short not in pf_map:
            print(
                f"Error: Invalid portfolio '{args.portfolio}'. Use: AGG/CON/HYB/SMT/CVR/RDT"
            )
            return
        portfolios = {pf_short: PortfolioState(name=pf_map[pf_short])}
    else:
        portfolios = {
            "AGG": PortfolioState(name="aggressive"),
            "CON": PortfolioState(name="conservative"),
            "HYB": PortfolioState(name="hybrid"),
            "SMT": PortfolioState(name="smart"),
            "CVR": PortfolioState(name="carver"),
            "RDT": PortfolioState(name="reddit"),
        }

    print(f"Portfolios: {', '.join(portfolios.keys())}")
    print("\nRunning backtest...")

    # Initialize scorer
    scorer = UnifiedSignalScorer()

    # Run backtest per symbol
    for symbol in tqdm(symbols, desc="Backtesting"):
        run_backtest_symbol(
            symbol,
            portfolios,
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d"),
            scorer,
        )

    # Calculate metrics for each portfolio
    all_metrics = []
    for pf_name, pf_state in portfolios.items():
        metrics = ProfessionalMetrics.generate_report(pf_name, pf_state.trades)
        all_metrics.append(metrics)
        print_metrics_report(metrics)

    # Save to JSON if requested
    if args.output:
        output_path = Path(args.output)
        with open(output_path, "w") as f:
            json.dump(
                {
                    "backtest_config": {
                        "start_date": start_date.isoformat(),
                        "end_date": end_date.isoformat(),
                        "days": args.days,
                        "num_symbols": len(symbols),
                    },
                    "metrics": all_metrics,
                },
                f,
                indent=2,
            )
        print(f"\n[OK] Metrics saved to: {output_path}")

    # Summary ranking
    print(f"\n{'='*70}")
    print("  PORTFOLIO RANKING BY EXPECTANCY")
    print(f"{'='*70}")
    ranked = sorted(all_metrics, key=lambda x: x.get("expectancy", 0), reverse=True)
    for i, m in enumerate(ranked, 1):
        if m["total_trades"] == 0:
            print(f"{i}. {m['portfolio']:3s}  No trades")
        else:
            exp_status = "[OK]" if m["expectancy"] > 0 else "[FAIL]"
            print(
                f"{i}. {m['portfolio']:3s}  Exp: ${m['expectancy']:+6.2f} {exp_status}  |  "
                + f"R: {m['avg_r']:+.2f}R  |  "
                + f"WR: {m['win_rate']:4.1f}%  |  "
                + f"Trades: {m['total_trades']:3d}T"
            )

    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
