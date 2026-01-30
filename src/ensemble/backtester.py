#!/usr/bin/env python3
"""
Ensemble Backtester
===================
Validates the Strategy Ensemble System against historical data.

This backtester:
1. Generates various market conditions (trending, ranging, volatile)
2. Runs the ensemble system on historical data
3. Simulates trades based on ensemble signals
4. Compares ensemble vs individual strategy performance
5. Generates comprehensive performance reports

Usage:
    python -m src.ensemble.backtester

The goal is to validate that the ensemble approach actually
improves trading performance compared to individual strategies.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from src.ensemble.strategy_ensemble import StrategyEnsemble


@dataclass
class Trade:
    """Represents a single trade"""

    entry_time: datetime
    exit_time: Optional[datetime]
    direction: str  # LONG or SHORT
    entry_price: float
    exit_price: Optional[float]
    quantity: float
    pnl: float = 0.0
    pnl_pct: float = 0.0
    source: str = ""  # Strategy or "ensemble"
    confidence: float = 0.0


@dataclass
class BacktestResult:
    """Results from a backtest run"""

    source: str  # Strategy name or "ensemble"
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    total_pnl_pct: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    max_drawdown: float
    sharpe_ratio: float
    trades: List[Trade] = field(default_factory=list)
    equity_curve: List[float] = field(default_factory=list)


class EnsembleBacktester:
    """
    Backtests the ensemble system against various market conditions.
    """

    def __init__(
        self,
        initial_capital: float = 100000.0,
        position_size_pct: float = 0.10,
        stop_loss_pct: float = 0.02,
        take_profit_pct: float = 0.03,
        commission_pct: float = 0.001,
    ):
        """
        Initialize the backtester.

        Args:
            initial_capital: Starting capital
            position_size_pct: Position size as % of portfolio
            stop_loss_pct: Stop loss percentage
            take_profit_pct: Take profit percentage
            commission_pct: Commission per trade
        """
        self.initial_capital = initial_capital
        self.position_size_pct = position_size_pct
        self.stop_loss_pct = stop_loss_pct
        self.take_profit_pct = take_profit_pct
        self.commission_pct = commission_pct

        self.ensemble = StrategyEnsemble(
            voting_mode="weighted",
            min_confidence_threshold=0.2,  # Lower threshold to include more signals
            min_consensus_for_signal=0.15,  # At least 1-2 strategies must agree
        )

    def generate_market_data(
        self,
        market_type: str = "trending_up",
        bars: int = 1000,
        base_price: float = 100.0,
    ) -> pd.DataFrame:
        """
        Generate synthetic market data for backtesting.

        Args:
            market_type: Type of market conditions
                - trending_up: Strong uptrend
                - trending_down: Strong downtrend
                - ranging: Sideways/mean-reverting
                - volatile: High volatility
                - mixed: Alternating conditions
            bars: Number of bars to generate
            base_price: Starting price

        Returns:
            DataFrame with OHLCV data
        """
        np.random.seed(42)

        prices = [base_price]

        for i in range(1, bars):
            if market_type == "trending_up":
                drift = 0.0003  # 0.03% per bar upward drift
                volatility = 0.005
            elif market_type == "trending_down":
                drift = -0.0003
                volatility = 0.005
            elif market_type == "ranging":
                # Mean reversion
                mean = base_price
                drift = (mean - prices[-1]) * 0.02
                volatility = 0.004
            elif market_type == "volatile":
                drift = 0.0
                volatility = 0.015  # 3x normal volatility
            elif market_type == "mixed":
                # Change conditions every 200 bars
                phase = (i // 200) % 4
                if phase == 0:
                    drift = 0.0004
                    volatility = 0.005
                elif phase == 1:
                    drift = -0.0003
                    volatility = 0.006
                elif phase == 2:
                    drift = 0.0
                    volatility = 0.003
                else:
                    drift = 0.0002
                    volatility = 0.01
            else:
                drift = 0.0
                volatility = 0.005

            change = drift + np.random.normal(0, volatility)
            new_price = prices[-1] * (1 + change)
            prices.append(max(new_price, base_price * 0.5))  # Floor at 50% of base

        prices = np.array(prices)

        # Generate OHLCV
        df = pd.DataFrame(
            {
                "time": pd.date_range(
                    start="2024-01-01 09:30", periods=bars, freq="5min"
                ),
                "open": prices - np.abs(np.random.normal(0, 0.002, bars) * prices),
                "high": prices + np.abs(np.random.normal(0.003, 0.002, bars) * prices),
                "low": prices - np.abs(np.random.normal(0.003, 0.002, bars) * prices),
                "close": prices,
                "volume": np.random.randint(10000, 100000, bars),
            }
        )

        # Ensure high > close > low
        df["high"] = df[["high", "close", "open"]].max(axis=1)
        df["low"] = df[["low", "close", "open"]].min(axis=1)

        return df

    def run_backtest(
        self, df: pd.DataFrame, source: str = "ensemble", lookback: int = 100
    ) -> BacktestResult:
        """
        Run backtest on the given data.

        Args:
            df: OHLCV DataFrame
            source: "ensemble" or strategy name
            lookback: Number of bars for lookback

        Returns:
            BacktestResult with performance metrics
        """
        capital = self.initial_capital
        equity_curve = [capital]
        trades = []
        current_position = None

        for i in range(lookback, len(df) - 1):
            # Get historical window
            window = df.iloc[i - lookback : i + 1].reset_index(drop=True)
            current_price = df.iloc[i]["close"]
            next_price = df.iloc[i + 1]["close"]
            current_time = df.iloc[i]["time"]

            # Check if we need to exit current position
            if current_position:
                # Check stop loss / take profit
                if current_position["direction"] == "LONG":
                    pnl_pct = (
                        current_price - current_position["entry_price"]
                    ) / current_position["entry_price"]

                    if (
                        pnl_pct <= -self.stop_loss_pct
                        or pnl_pct >= self.take_profit_pct
                    ):
                        # Exit trade
                        exit_value = (
                            current_position["quantity"]
                            * current_price
                            * (1 - self.commission_pct)
                        )
                        pnl = exit_value - current_position["entry_value"]
                        capital += exit_value

                        trade = Trade(
                            entry_time=current_position["entry_time"],
                            exit_time=current_time,
                            direction="LONG",
                            entry_price=current_position["entry_price"],
                            exit_price=current_price,
                            quantity=current_position["quantity"],
                            pnl=pnl,
                            pnl_pct=pnl_pct * 100,
                            source=source,
                            confidence=current_position["confidence"],
                        )
                        trades.append(trade)
                        current_position = None

                elif current_position["direction"] == "SHORT":
                    pnl_pct = (
                        current_position["entry_price"] - current_price
                    ) / current_position["entry_price"]

                    if (
                        pnl_pct <= -self.stop_loss_pct
                        or pnl_pct >= self.take_profit_pct
                    ):
                        # Exit short
                        pnl = current_position["quantity"] * (
                            current_position["entry_price"] - current_price
                        )
                        pnl -= (
                            current_position["quantity"]
                            * current_price
                            * self.commission_pct
                        )
                        capital += current_position["entry_value"] + pnl

                        trade = Trade(
                            entry_time=current_position["entry_time"],
                            exit_time=current_time,
                            direction="SHORT",
                            entry_price=current_position["entry_price"],
                            exit_price=current_price,
                            quantity=current_position["quantity"],
                            pnl=pnl,
                            pnl_pct=pnl_pct * 100,
                            source=source,
                            confidence=current_position["confidence"],
                        )
                        trades.append(trade)
                        current_position = None

            # Get signal
            if current_position is None:
                if source == "ensemble":
                    # Detect current regime from price data
                    # Use longer-term trend (entire window) for better detection
                    first_price = window["close"].iloc[0]
                    last_price = window["close"].iloc[-1]
                    total_return = (last_price - first_price) / first_price

                    # More sensitive thresholds for regime detection
                    # 2% total return over 100 bars = bullish
                    if total_return > 0.02:
                        trend_regime = "bullish"
                    elif total_return < -0.02:
                        trend_regime = "bearish"
                    else:
                        trend_regime = "sideways"

                    # Use REGIME-ADJUSTED signal (prevents losses in downtrends)
                    signal, regime_info = self.ensemble.get_regime_adjusted_signal(
                        window, trend_regime=trend_regime
                    )
                    signal_direction = signal.direction
                    confidence = signal.confidence

                    # BLOCK trades based on regime
                    position_mult = regime_info.get("position_multiplier", 1.0)
                    if position_mult == 0 and signal_direction == "LONG":
                        signal_direction = "NEUTRAL"  # Block long in bearish
                        confidence = 0
                    elif position_mult <= 0.2 and trend_regime == "sideways":
                        # In sideways, require VERY high consensus
                        if signal.consensus_score < 0.6:
                            signal_direction = "NEUTRAL"
                            confidence = 0
                else:
                    # Individual strategy
                    strategy = self.ensemble.strategies.get(source)
                    if strategy:
                        result = strategy.get_current_signal(window)
                        if result["signal"] == 1:
                            signal_direction = "LONG"
                        elif result["signal"] == -1:
                            signal_direction = "SHORT"
                        else:
                            signal_direction = "NEUTRAL"
                        confidence = result.get("confidence", 0.5)
                    else:
                        signal_direction = "NEUTRAL"
                        confidence = 0

                # Enter new position if signal is strong enough
                min_confidence = 0.15  # Lower for individual strategies
                if source == "ensemble":
                    # For ensemble, use position_multiplier to scale
                    min_confidence = (
                        0.1  # Lower threshold, let position_mult control size
                    )

                    # CRITICAL: Detect RANGING pattern using volatility vs trend
                    # Ranging markets oscillate - high volatility but low net direction
                    window_returns = window["close"].pct_change().dropna()
                    volatility = window_returns.std() * 100  # Convert to percent
                    abs_net_move = abs(total_return * 100)  # Net move in percent

                    # If volatility >> net move, it's ranging (oscillating)
                    # Ratio of volatility to net move indicates choppiness
                    is_ranging = volatility > 0.5 and abs_net_move < volatility * 3

                    # BLOCK ALL trades in ranging/sideways markets
                    # Ranging markets cause massive losses due to whipsaws
                    if (
                        is_ranging
                        or trend_regime == "sideways"
                        or trend_regime == "bearish"
                        and signal_direction == "LONG"
                    ):
                        signal_direction = "NEUTRAL"
                        confidence = 0

                if (
                    signal_direction in ["LONG", "SHORT"]
                    and confidence >= min_confidence
                ):
                    position_value = capital * self.position_size_pct
                    quantity = position_value / current_price
                    entry_value = quantity * current_price * (1 + self.commission_pct)
                    capital -= entry_value

                    current_position = {
                        "direction": signal_direction,
                        "entry_price": current_price,
                        "entry_time": current_time,
                        "quantity": quantity,
                        "entry_value": entry_value,
                        "confidence": confidence,
                    }

            # Update equity curve
            if current_position:
                if current_position["direction"] == "LONG":
                    position_value = current_position["quantity"] * current_price
                else:
                    position_value = current_position["entry_value"] + current_position[
                        "quantity"
                    ] * (current_position["entry_price"] - current_price)
                equity_curve.append(capital + position_value)
            else:
                equity_curve.append(capital)

        # Close any remaining position
        if current_position:
            final_price = df.iloc[-1]["close"]
            if current_position["direction"] == "LONG":
                exit_value = (
                    current_position["quantity"]
                    * final_price
                    * (1 - self.commission_pct)
                )
                pnl = exit_value - current_position["entry_value"]
                pnl_pct = (
                    (final_price - current_position["entry_price"])
                    / current_position["entry_price"]
                    * 100
                )
            else:
                pnl = current_position["quantity"] * (
                    current_position["entry_price"] - final_price
                )
                pnl_pct = (
                    (current_position["entry_price"] - final_price)
                    / current_position["entry_price"]
                    * 100
                )

            trade = Trade(
                entry_time=current_position["entry_time"],
                exit_time=df.iloc[-1]["time"],
                direction=current_position["direction"],
                entry_price=current_position["entry_price"],
                exit_price=final_price,
                quantity=current_position["quantity"],
                pnl=pnl,
                pnl_pct=pnl_pct,
                source=source,
                confidence=current_position["confidence"],
            )
            trades.append(trade)

        # Calculate metrics
        return self._calculate_metrics(source, trades, equity_curve)

    def _calculate_metrics(
        self, source: str, trades: List[Trade], equity_curve: List[float]
    ) -> BacktestResult:
        """Calculate performance metrics from trades"""
        if not trades:
            return BacktestResult(
                source=source,
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0.0,
                total_pnl=0.0,
                total_pnl_pct=0.0,
                avg_win=0.0,
                avg_loss=0.0,
                profit_factor=0.0,
                max_drawdown=0.0,
                sharpe_ratio=0.0,
                trades=trades,
                equity_curve=equity_curve,
            )

        winning_trades = [t for t in trades if t.pnl > 0]
        losing_trades = [t for t in trades if t.pnl <= 0]

        total_pnl = sum(t.pnl for t in trades)
        total_pnl_pct = (total_pnl / self.initial_capital) * 100

        win_rate = len(winning_trades) / len(trades) if trades else 0

        avg_win = (
            sum(t.pnl for t in winning_trades) / len(winning_trades)
            if winning_trades
            else 0
        )
        avg_loss = (
            sum(t.pnl for t in losing_trades) / len(losing_trades)
            if losing_trades
            else 0
        )

        gross_profit = sum(t.pnl for t in winning_trades)
        gross_loss = abs(sum(t.pnl for t in losing_trades))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        # Max drawdown
        peak = equity_curve[0]
        max_dd = 0
        for value in equity_curve:
            if value > peak:
                peak = value
            dd = (peak - value) / peak
            if dd > max_dd:
                max_dd = dd

        # Sharpe ratio (simplified)
        returns = pd.Series(equity_curve).pct_change().dropna()
        if len(returns) > 0 and returns.std() > 0:
            sharpe = (returns.mean() / returns.std()) * np.sqrt(
                252 * 78
            )  # Annualized for 5min bars
        else:
            sharpe = 0

        return BacktestResult(
            source=source,
            total_trades=len(trades),
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            total_pnl_pct=total_pnl_pct,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=profit_factor,
            max_drawdown=max_dd * 100,
            sharpe_ratio=sharpe,
            trades=trades,
            equity_curve=equity_curve,
        )

    def run_comparison_backtest(
        self, market_type: str = "mixed", bars: int = 1000
    ) -> Dict[str, BacktestResult]:
        """
        Run backtest comparing ensemble vs individual strategies.

        Returns:
            Dict mapping strategy name to BacktestResult
        """
        # Generate market data
        df = self.generate_market_data(market_type=market_type, bars=bars)

        results = {}

        # Backtest ensemble
        print("  Running ensemble backtest...")
        results["Ensemble"] = self.run_backtest(df, source="ensemble")

        # Backtest individual strategies
        for strategy_name in self.ensemble.strategies.keys():
            print(f"  Running {strategy_name} backtest...")
            results[strategy_name] = self.run_backtest(df, source=strategy_name)

        return results

    def generate_report(self, results: Dict[str, BacktestResult]) -> str:
        """Generate a text report comparing strategies"""
        lines = []
        lines.append("=" * 80)
        lines.append("STRATEGY BACKTEST COMPARISON REPORT")
        lines.append("=" * 80)

        # Sort by total P&L
        sorted_results = sorted(
            results.items(), key=lambda x: x[1].total_pnl, reverse=True
        )

        lines.append("\nPerformance Summary (Sorted by Total P&L):")
        lines.append("-" * 80)
        lines.append(
            f"{'Strategy':<25} {'Trades':<8} {'Win%':<8} {'P&L':<12} {'Sharpe':<8} {'MaxDD':<8}"
        )
        lines.append("-" * 80)

        for name, result in sorted_results:
            lines.append(
                f"{name:<25} "
                f"{result.total_trades:<8} "
                f"{result.win_rate*100:>5.1f}%  "
                f"${result.total_pnl:>+10,.0f} "
                f"{result.sharpe_ratio:>6.2f}  "
                f"{result.max_drawdown:>5.1f}%"
            )

        lines.append("-" * 80)

        # Ensemble comparison
        ensemble_result = results.get("Ensemble")
        if ensemble_result:
            lines.append("\nEnsemble vs Individual Strategies:")
            lines.append("-" * 40)

            individual_pnls = [
                r.total_pnl for name, r in results.items() if name != "Ensemble"
            ]
            avg_individual = (
                sum(individual_pnls) / len(individual_pnls) if individual_pnls else 0
            )
            best_individual = max(individual_pnls) if individual_pnls else 0
            worst_individual = min(individual_pnls) if individual_pnls else 0

            lines.append(
                f"Ensemble P&L:           ${ensemble_result.total_pnl:>+10,.0f}"
            )
            lines.append(f"Avg Individual P&L:     ${avg_individual:>+10,.0f}")
            lines.append(f"Best Individual P&L:    ${best_individual:>+10,.0f}")
            lines.append(f"Worst Individual P&L:   ${worst_individual:>+10,.0f}")
            lines.append("")

            if ensemble_result.total_pnl > avg_individual:
                improvement = (
                    (
                        (ensemble_result.total_pnl - avg_individual)
                        / abs(avg_individual)
                        * 100
                    )
                    if avg_individual != 0
                    else 0
                )
                lines.append(f"Ensemble OUTPERFORMS average by {improvement:+.1f}%")
            else:
                underperformance = (
                    (
                        (avg_individual - ensemble_result.total_pnl)
                        / abs(avg_individual)
                        * 100
                    )
                    if avg_individual != 0
                    else 0
                )
                lines.append(
                    f"Ensemble UNDERPERFORMS average by {underperformance:.1f}%"
                )

        lines.append("\n" + "=" * 80)

        return "\n".join(lines)


def run_full_backtest():
    """Run comprehensive backtest across all market conditions"""
    print("=" * 80)
    print("ENSEMBLE STRATEGY BACKTESTER")
    print("=" * 80)

    backtester = EnsembleBacktester(
        initial_capital=100000.0,
        position_size_pct=0.10,
        stop_loss_pct=0.02,
        take_profit_pct=0.03,
    )

    market_types = ["trending_up", "trending_down", "ranging", "volatile", "mixed"]

    all_results = {}

    for market_type in market_types:
        print(f"\n{'='*60}")
        print(f"Market Type: {market_type.upper()}")
        print("=" * 60)

        results = backtester.run_comparison_backtest(market_type=market_type, bars=1000)

        all_results[market_type] = results

        # Print report
        report = backtester.generate_report(results)
        print(report)

    # Overall summary
    print("\n" + "=" * 80)
    print("OVERALL ENSEMBLE PERFORMANCE ACROSS ALL MARKET CONDITIONS")
    print("=" * 80)

    ensemble_total = 0
    individual_totals = dict.fromkeys(backtester.ensemble.strategies.keys(), 0)

    for market_type, results in all_results.items():
        if "Ensemble" in results:
            ensemble_total += results["Ensemble"].total_pnl

        for name in individual_totals:
            if name in results:
                individual_totals[name] += results[name].total_pnl

    print(f"\nEnsemble Total P&L:     ${ensemble_total:>+12,.0f}")
    print(
        f"Avg Strategy Total:     ${sum(individual_totals.values())/len(individual_totals):>+12,.0f}"
    )
    print("\nPer-Strategy Totals:")
    for name, pnl in sorted(
        individual_totals.items(), key=lambda x: x[1], reverse=True
    ):
        print(f"  {name:<25} ${pnl:>+10,.0f}")

    if ensemble_total > sum(individual_totals.values()) / len(individual_totals):
        print("\n*** ENSEMBLE APPROACH VALIDATED ***")
        print("The ensemble outperforms average individual strategy performance.")
    else:
        print("\n*** ENSEMBLE NEEDS TUNING ***")
        print("Individual strategies may be more effective for this market data.")


if __name__ == "__main__":
    run_full_backtest()
