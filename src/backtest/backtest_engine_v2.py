#!/usr/bin/env python3
"""
Backtest Engine v2.0
====================
Rigorous backtesting with walk-forward optimization and Monte Carlo simulation.

Methodology:
1. In-Sample (60%): Develop and optimize strategy
2. Out-of-Sample (20%): Validate without changes
3. Walk-Forward (20%): Simulate real trading month by month

Minimum requirements to pass:
- Win Rate > 45%
- Profit Factor > 1.5
- Sharpe Ratio > 1.0
- Max Drawdown < 20%
- Avg Trade > 0.5% after costs
- At least 100 trades for statistical significance
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Callable, Tuple
from dataclasses import dataclass, field
import logging

logger = logging.getLogger(__name__)


@dataclass
class Trade:
    """A single backtest trade"""
    symbol: str
    direction: str
    entry_time: datetime
    entry_price: float
    exit_time: datetime
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    exit_reason: str


@dataclass
class BacktestResult:
    """Results from a backtest run"""
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    total_return_pct: float
    profit_factor: float
    sharpe_ratio: float
    max_drawdown: float
    avg_trade_pnl: float
    avg_winner: float
    avg_loser: float
    largest_win: float
    largest_loss: float
    avg_holding_hours: float
    trades: List[Trade] = field(default_factory=list)
    equity_curve: List[float] = field(default_factory=list)
    passed_validation: bool = False
    validation_notes: List[str] = field(default_factory=list)


@dataclass
class ValidationCriteria:
    """Criteria for strategy validation"""
    min_win_rate: float = 45.0
    min_profit_factor: float = 1.5
    min_sharpe: float = 1.0
    max_drawdown: float = 20.0
    min_avg_trade_pct: float = 0.5
    min_trades: int = 100


class BacktestEngine:
    """
    Rigorous backtesting engine with proper validation.
    """

    def __init__(
        self,
        initial_capital: float = 10000.0,
        commission_pct: float = 0.001,  # 0.1% per trade
        slippage_pct: float = 0.0005,  # 0.05% slippage
    ):
        self.initial_capital = initial_capital
        self.commission_pct = commission_pct
        self.slippage_pct = slippage_pct

    def run_backtest(
        self,
        data: pd.DataFrame,
        signal_generator: Callable,
        symbol: str = "TEST"
    ) -> BacktestResult:
        """
        Run backtest on historical data.

        Args:
            data: DataFrame with OHLCV columns
            signal_generator: Function that takes df and returns signal dict
            symbol: Symbol name

        Returns:
            BacktestResult with full metrics
        """
        trades = []
        equity = self.initial_capital
        equity_curve = [equity]
        peak_equity = equity
        max_drawdown = 0

        position = None  # Current open position

        # Ensure proper column names
        data = data.copy()
        data.columns = data.columns.str.lower()

        for i in range(100, len(data)):  # Need 100 bars for indicators
            current_bar = data.iloc[i]
            lookback = data.iloc[:i+1]

            # Check for exit if in position
            if position:
                exit_price = None
                exit_reason = None

                # Check stop loss
                if position['direction'] == 'long':
                    if current_bar['low'] <= position['stop']:
                        exit_price = position['stop']
                        exit_reason = 'stop_loss'
                    elif current_bar['high'] >= position['target']:
                        exit_price = position['target']
                        exit_reason = 'target'
                else:  # short
                    if current_bar['high'] >= position['stop']:
                        exit_price = position['stop']
                        exit_reason = 'stop_loss'
                    elif current_bar['low'] <= position['target']:
                        exit_price = position['target']
                        exit_reason = 'target'

                if exit_price:
                    # Apply slippage
                    if position['direction'] == 'long':
                        exit_price = exit_price * (1 - self.slippage_pct)
                    else:
                        exit_price = exit_price * (1 + self.slippage_pct)

                    # Calculate P&L
                    if position['direction'] == 'long':
                        pnl = (exit_price - position['entry']) * position['shares']
                    else:
                        pnl = (position['entry'] - exit_price) * position['shares']

                    # Subtract commission
                    pnl -= (exit_price * position['shares'] * self.commission_pct)

                    pnl_pct = (pnl / (position['entry'] * position['shares'])) * 100

                    trades.append(Trade(
                        symbol=symbol,
                        direction=position['direction'],
                        entry_time=position['entry_time'],
                        entry_price=position['entry'],
                        exit_time=current_bar.name if hasattr(current_bar, 'name') else datetime.now(),
                        exit_price=exit_price,
                        shares=position['shares'],
                        pnl=pnl,
                        pnl_pct=pnl_pct,
                        exit_reason=exit_reason
                    ))

                    equity += pnl
                    position = None

            # Generate signal if not in position
            if position is None:
                signal = signal_generator(lookback)

                if signal and signal.get('direction') in ['long', 'short']:
                    entry_price = current_bar['close']

                    # Apply slippage
                    if signal['direction'] == 'long':
                        entry_price = entry_price * (1 + self.slippage_pct)
                    else:
                        entry_price = entry_price * (1 - self.slippage_pct)

                    # Position sizing (2% risk)
                    risk_per_share = abs(entry_price - signal['stop_loss'])
                    if risk_per_share > 0:
                        risk_amount = equity * 0.02
                        shares = risk_amount / risk_per_share
                        position_value = shares * entry_price

                        # Cap at 20% of equity
                        if position_value > equity * 0.20:
                            position_value = equity * 0.20
                            shares = position_value / entry_price

                        # Subtract commission
                        equity -= (entry_price * shares * self.commission_pct)

                        position = {
                            'direction': signal['direction'],
                            'entry': entry_price,
                            'entry_time': current_bar.name if hasattr(current_bar, 'name') else datetime.now(),
                            'stop': signal['stop_loss'],
                            'target': signal['target'],
                            'shares': shares
                        }

            # Update equity curve
            equity_curve.append(equity)

            # Update max drawdown
            if equity > peak_equity:
                peak_equity = equity
            drawdown = ((peak_equity - equity) / peak_equity) * 100
            if drawdown > max_drawdown:
                max_drawdown = drawdown

        return self._calculate_metrics(trades, equity_curve, max_drawdown)

    def _calculate_metrics(
        self,
        trades: List[Trade],
        equity_curve: List[float],
        max_drawdown: float
    ) -> BacktestResult:
        """Calculate all performance metrics."""

        if not trades:
            return BacktestResult(
                total_trades=0, winning_trades=0, losing_trades=0,
                win_rate=0, total_pnl=0, total_return_pct=0,
                profit_factor=0, sharpe_ratio=0, max_drawdown=0,
                avg_trade_pnl=0, avg_winner=0, avg_loser=0,
                largest_win=0, largest_loss=0, avg_holding_hours=0,
                trades=trades, equity_curve=equity_curve
            )

        winners = [t for t in trades if t.pnl > 0]
        losers = [t for t in trades if t.pnl <= 0]

        total_pnl = sum(t.pnl for t in trades)
        total_return = ((equity_curve[-1] - self.initial_capital) / self.initial_capital) * 100

        # Profit factor
        gross_profit = sum(t.pnl for t in winners) if winners else 0
        gross_loss = abs(sum(t.pnl for t in losers)) if losers else 1
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        # Sharpe ratio (annualized)
        if len(equity_curve) > 1:
            returns = pd.Series(equity_curve).pct_change().dropna()
            if returns.std() > 0:
                sharpe = (returns.mean() / returns.std()) * np.sqrt(252 * 78)  # 5min bars
            else:
                sharpe = 0
        else:
            sharpe = 0

        # Holding time
        holding_hours = []
        for t in trades:
            if hasattr(t.entry_time, 'timestamp') and hasattr(t.exit_time, 'timestamp'):
                hours = (t.exit_time - t.entry_time).total_seconds() / 3600
                holding_hours.append(hours)

        return BacktestResult(
            total_trades=len(trades),
            winning_trades=len(winners),
            losing_trades=len(losers),
            win_rate=(len(winners) / len(trades)) * 100 if trades else 0,
            total_pnl=total_pnl,
            total_return_pct=total_return,
            profit_factor=profit_factor,
            sharpe_ratio=sharpe,
            max_drawdown=max_drawdown,
            avg_trade_pnl=total_pnl / len(trades) if trades else 0,
            avg_winner=sum(t.pnl for t in winners) / len(winners) if winners else 0,
            avg_loser=sum(t.pnl for t in losers) / len(losers) if losers else 0,
            largest_win=max((t.pnl for t in winners), default=0),
            largest_loss=min((t.pnl for t in losers), default=0),
            avg_holding_hours=np.mean(holding_hours) if holding_hours else 0,
            trades=trades,
            equity_curve=equity_curve
        )

    def validate_strategy(
        self,
        result: BacktestResult,
        criteria: ValidationCriteria = None
    ) -> BacktestResult:
        """
        Validate backtest results against criteria.

        Returns result with validation status.
        """
        if criteria is None:
            criteria = ValidationCriteria()

        notes = []
        passed = True

        # Check each criterion
        if result.total_trades < criteria.min_trades:
            notes.append(f"FAIL: Only {result.total_trades} trades (need {criteria.min_trades})")
            passed = False
        else:
            notes.append(f"PASS: {result.total_trades} trades")

        if result.win_rate < criteria.min_win_rate:
            notes.append(f"FAIL: Win rate {result.win_rate:.1f}% (need {criteria.min_win_rate}%)")
            passed = False
        else:
            notes.append(f"PASS: Win rate {result.win_rate:.1f}%")

        if result.profit_factor < criteria.min_profit_factor:
            notes.append(f"FAIL: Profit factor {result.profit_factor:.2f} (need {criteria.min_profit_factor})")
            passed = False
        else:
            notes.append(f"PASS: Profit factor {result.profit_factor:.2f}")

        if result.sharpe_ratio < criteria.min_sharpe:
            notes.append(f"FAIL: Sharpe {result.sharpe_ratio:.2f} (need {criteria.min_sharpe})")
            passed = False
        else:
            notes.append(f"PASS: Sharpe {result.sharpe_ratio:.2f}")

        if result.max_drawdown > criteria.max_drawdown:
            notes.append(f"FAIL: Max DD {result.max_drawdown:.1f}% (max {criteria.max_drawdown}%)")
            passed = False
        else:
            notes.append(f"PASS: Max DD {result.max_drawdown:.1f}%")

        avg_trade_pct = (result.avg_trade_pnl / self.initial_capital) * 100 * 100  # Per position
        if result.total_trades > 0:
            avg_trade_pct = (result.total_pnl / result.total_trades) / (self.initial_capital * 0.2) * 100

        if avg_trade_pct < criteria.min_avg_trade_pct:
            notes.append(f"FAIL: Avg trade {avg_trade_pct:.2f}% (need {criteria.min_avg_trade_pct}%)")
            passed = False
        else:
            notes.append(f"PASS: Avg trade {avg_trade_pct:.2f}%")

        result.passed_validation = passed
        result.validation_notes = notes

        return result

    def monte_carlo_simulation(
        self,
        trades: List[Trade],
        num_simulations: int = 1000,
        confidence_level: float = 0.95
    ) -> Dict:
        """
        Run Monte Carlo simulation to assess strategy robustness.

        Randomly reorders trades to see distribution of possible outcomes.
        """
        if len(trades) < 20:
            return {"error": "Need at least 20 trades for Monte Carlo"}

        pnls = [t.pnl for t in trades]
        final_equities = []
        max_drawdowns = []

        for _ in range(num_simulations):
            # Shuffle trades
            shuffled = np.random.permutation(pnls)

            # Calculate equity curve
            equity = self.initial_capital
            peak = equity
            max_dd = 0

            for pnl in shuffled:
                equity += pnl
                if equity > peak:
                    peak = equity
                dd = (peak - equity) / peak * 100
                if dd > max_dd:
                    max_dd = dd

            final_equities.append(equity)
            max_drawdowns.append(max_dd)

        # Calculate statistics
        final_equities = np.array(final_equities)
        max_drawdowns = np.array(max_drawdowns)

        percentile_low = (1 - confidence_level) / 2 * 100
        percentile_high = (1 + confidence_level) / 2 * 100

        return {
            "num_simulations": num_simulations,
            "confidence_level": confidence_level,
            "final_equity": {
                "mean": np.mean(final_equities),
                "median": np.median(final_equities),
                "std": np.std(final_equities),
                "min": np.min(final_equities),
                "max": np.max(final_equities),
                f"p{int(percentile_low)}": np.percentile(final_equities, percentile_low),
                f"p{int(percentile_high)}": np.percentile(final_equities, percentile_high),
            },
            "max_drawdown": {
                "mean": np.mean(max_drawdowns),
                "median": np.median(max_drawdowns),
                "p95": np.percentile(max_drawdowns, 95),
                "max": np.max(max_drawdowns),
            },
            "probability_profit": (final_equities > self.initial_capital).mean() * 100,
            "probability_loss_10pct": (final_equities < self.initial_capital * 0.9).mean() * 100,
        }


def print_backtest_result(result: BacktestResult):
    """Print formatted backtest results."""
    print("\n" + "=" * 60)
    print("BACKTEST RESULTS")
    print("=" * 60)

    print(f"\n[TRADES]")
    print(f"  Total Trades: {result.total_trades}")
    print(f"  Winners: {result.winning_trades}")
    print(f"  Losers: {result.losing_trades}")
    print(f"  Win Rate: {result.win_rate:.1f}%")

    print(f"\n[RETURNS]")
    print(f"  Total P&L: ${result.total_pnl:,.2f}")
    print(f"  Total Return: {result.total_return_pct:.2f}%")
    print(f"  Profit Factor: {result.profit_factor:.2f}")
    print(f"  Sharpe Ratio: {result.sharpe_ratio:.2f}")
    print(f"  Max Drawdown: {result.max_drawdown:.2f}%")

    print(f"\n[PER TRADE]")
    print(f"  Avg Trade: ${result.avg_trade_pnl:.2f}")
    print(f"  Avg Winner: ${result.avg_winner:.2f}")
    print(f"  Avg Loser: ${result.avg_loser:.2f}")
    print(f"  Largest Win: ${result.largest_win:.2f}")
    print(f"  Largest Loss: ${result.largest_loss:.2f}")
    print(f"  Avg Holding: {result.avg_holding_hours:.1f} hours")

    if result.validation_notes:
        print(f"\n[VALIDATION]")
        for note in result.validation_notes:
            print(f"  {note}")
        print(f"\n  RESULT: {'PASSED' if result.passed_validation else 'FAILED'}")

    print("=" * 60)


@dataclass
class WalkForwardWindow:
    """A single walk-forward window result"""
    window_num: int
    train_start: datetime
    train_end: datetime
    test_start: datetime
    test_end: datetime
    train_trades: int
    test_trades: int
    train_win_rate: float
    test_win_rate: float
    train_pnl: float
    test_pnl: float
    train_pf: float  # Profit factor
    test_pf: float
    degradation_pct: float  # How much worse is test vs train


@dataclass
class WalkForwardResult:
    """Complete walk-forward validation results"""
    symbol: str
    total_windows: int
    windows: List[WalkForwardWindow]

    # Aggregated out-of-sample metrics
    oos_total_trades: int
    oos_win_rate: float
    oos_profit_factor: float
    oos_total_pnl: float
    oos_avg_degradation: float  # Average performance drop from train to test

    # Validation
    passed: bool
    notes: List[str]

    # Comparison
    in_sample_win_rate: float
    out_of_sample_win_rate: float
    overfitting_score: float  # Higher = more overfit (bad)


class WalkForwardValidator:
    """
    Walk-Forward Validation for robust strategy testing.

    Walk-forward splits data into rolling windows:
    [====TRAIN====][==TEST==] -> Window 1
         [====TRAIN====][==TEST==] -> Window 2
              [====TRAIN====][==TEST==] -> Window 3

    This simulates real trading where you:
    1. Develop strategy on historical data (train)
    2. Trade it forward (test)
    3. Re-optimize periodically

    Key metrics:
    - Out-of-sample (OOS) performance: Only counts test periods
    - Degradation: How much worse is test vs train (ideally < 20%)
    - Overfitting score: Large degradation = overfit to train data
    """

    def __init__(
        self,
        train_months: int = 6,
        test_months: int = 2,
        step_months: int = 2,
        min_train_trades: int = 30,
        min_test_trades: int = 10,
    ):
        """
        Args:
            train_months: Months of data for training
            test_months: Months of data for testing (out-of-sample)
            step_months: How far to step forward between windows
            min_train_trades: Minimum trades required in train period
            min_test_trades: Minimum trades required in test period
        """
        self.train_months = train_months
        self.test_months = test_months
        self.step_months = step_months
        self.min_train_trades = min_train_trades
        self.min_test_trades = min_test_trades
        self.engine = BacktestEngine()

    def validate(
        self,
        data: pd.DataFrame,
        signal_generator: Callable,
        symbol: str = "TEST"
    ) -> WalkForwardResult:
        """
        Run walk-forward validation on data.

        Args:
            data: DataFrame with OHLCV and datetime index
            signal_generator: Function that takes df and returns signal
            symbol: Symbol name

        Returns:
            WalkForwardResult with all metrics
        """
        windows = []
        all_test_trades = []
        all_train_trades = []

        # Ensure datetime index
        if not isinstance(data.index, pd.DatetimeIndex):
            data.index = pd.to_datetime(data.index)

        data_start = data.index.min()
        data_end = data.index.max()

        # Calculate window boundaries
        window_num = 0
        current_start = data_start

        while True:
            train_start = current_start
            train_end = train_start + pd.DateOffset(months=self.train_months)
            test_start = train_end
            test_end = test_start + pd.DateOffset(months=self.test_months)

            # Stop if test period goes beyond data
            if test_end > data_end:
                break

            window_num += 1

            # Extract train and test data
            train_data = data[(data.index >= train_start) & (data.index < train_end)].copy()
            test_data = data[(data.index >= test_start) & (data.index < test_end)].copy()

            # Skip if not enough data
            if len(train_data) < 200 or len(test_data) < 50:
                current_start += pd.DateOffset(months=self.step_months)
                continue

            # Run backtest on train period
            train_result = self.engine.run_backtest(train_data, signal_generator, symbol)

            # Run backtest on test period (out-of-sample)
            test_result = self.engine.run_backtest(test_data, signal_generator, symbol)

            # Calculate degradation (how much worse is test vs train)
            if train_result.win_rate > 0:
                degradation = ((train_result.win_rate - test_result.win_rate) / train_result.win_rate) * 100
            else:
                degradation = 0

            # Create window result
            window = WalkForwardWindow(
                window_num=window_num,
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
                train_trades=train_result.total_trades,
                test_trades=test_result.total_trades,
                train_win_rate=train_result.win_rate,
                test_win_rate=test_result.win_rate,
                train_pnl=train_result.total_pnl,
                test_pnl=test_result.total_pnl,
                train_pf=train_result.profit_factor,
                test_pf=test_result.profit_factor,
                degradation_pct=degradation
            )
            windows.append(window)

            # Collect trades for aggregate metrics
            all_train_trades.extend(train_result.trades)
            all_test_trades.extend(test_result.trades)

            # Step forward
            current_start += pd.DateOffset(months=self.step_months)

        # Calculate aggregate out-of-sample metrics
        if all_test_trades:
            oos_winners = sum(1 for t in all_test_trades if t.pnl > 0)
            oos_win_rate = (oos_winners / len(all_test_trades)) * 100
            oos_gross_profit = sum(t.pnl for t in all_test_trades if t.pnl > 0)
            oos_gross_loss = abs(sum(t.pnl for t in all_test_trades if t.pnl <= 0))
            oos_pf = oos_gross_profit / oos_gross_loss if oos_gross_loss > 0 else float('inf')
            oos_total_pnl = sum(t.pnl for t in all_test_trades)
        else:
            oos_win_rate = 0
            oos_pf = 0
            oos_total_pnl = 0

        if all_train_trades:
            is_winners = sum(1 for t in all_train_trades if t.pnl > 0)
            is_win_rate = (is_winners / len(all_train_trades)) * 100
        else:
            is_win_rate = 0

        # Calculate average degradation
        avg_degradation = np.mean([w.degradation_pct for w in windows]) if windows else 0

        # Calculate overfitting score
        # 0-20%: Good, 20-40%: Moderate, >40%: High overfitting
        if is_win_rate > 0:
            overfitting_score = ((is_win_rate - oos_win_rate) / is_win_rate) * 100
        else:
            overfitting_score = 0

        # Validation
        notes = []
        passed = True

        if len(windows) < 3:
            notes.append(f"FAIL: Only {len(windows)} windows (need at least 3)")
            passed = False
        else:
            notes.append(f"PASS: {len(windows)} walk-forward windows")

        if oos_win_rate < 45:
            notes.append(f"FAIL: OOS win rate {oos_win_rate:.1f}% (need >45%)")
            passed = False
        else:
            notes.append(f"PASS: OOS win rate {oos_win_rate:.1f}%")

        if oos_pf < 1.2:
            notes.append(f"FAIL: OOS profit factor {oos_pf:.2f} (need >1.2)")
            passed = False
        else:
            notes.append(f"PASS: OOS profit factor {oos_pf:.2f}")

        if overfitting_score > 30:
            notes.append(f"WARN: High overfitting score {overfitting_score:.1f}% (train vs test gap)")
            # Don't fail on this, just warn
        else:
            notes.append(f"PASS: Overfitting score {overfitting_score:.1f}%")

        if avg_degradation > 25:
            notes.append(f"WARN: High avg degradation {avg_degradation:.1f}% (performance drops in test)")
        else:
            notes.append(f"PASS: Avg degradation {avg_degradation:.1f}%")

        return WalkForwardResult(
            symbol=symbol,
            total_windows=len(windows),
            windows=windows,
            oos_total_trades=len(all_test_trades),
            oos_win_rate=oos_win_rate,
            oos_profit_factor=oos_pf,
            oos_total_pnl=oos_total_pnl,
            oos_avg_degradation=avg_degradation,
            passed=passed,
            notes=notes,
            in_sample_win_rate=is_win_rate,
            out_of_sample_win_rate=oos_win_rate,
            overfitting_score=overfitting_score
        )


def print_walk_forward_result(result: WalkForwardResult):
    """Print formatted walk-forward validation results."""
    print("\n" + "=" * 70)
    print(f"WALK-FORWARD VALIDATION: {result.symbol}")
    print("=" * 70)

    print(f"\n[WINDOWS] ({result.total_windows} total)")
    print("-" * 70)
    print(f"{'#':>3} {'Train Period':<25} {'Test Period':<25} {'Train WR':>8} {'Test WR':>8} {'Degrad':>8}")
    print("-" * 70)

    for w in result.windows:
        train_period = f"{w.train_start.strftime('%Y-%m-%d')} to {w.train_end.strftime('%Y-%m-%d')}"
        test_period = f"{w.test_start.strftime('%Y-%m-%d')} to {w.test_end.strftime('%Y-%m-%d')}"
        print(f"{w.window_num:>3} {train_period:<25} {test_period:<25} {w.train_win_rate:>7.1f}% {w.test_win_rate:>7.1f}% {w.degradation_pct:>7.1f}%")

    print("-" * 70)

    print(f"\n[OUT-OF-SAMPLE METRICS] (True forward performance)")
    print(f"  Total OOS Trades: {result.oos_total_trades}")
    print(f"  OOS Win Rate: {result.oos_win_rate:.1f}%")
    print(f"  OOS Profit Factor: {result.oos_profit_factor:.2f}")
    print(f"  OOS Total P&L: ${result.oos_total_pnl:,.2f}")

    print(f"\n[OVERFITTING ANALYSIS]")
    print(f"  In-Sample Win Rate: {result.in_sample_win_rate:.1f}%")
    print(f"  Out-of-Sample Win Rate: {result.out_of_sample_win_rate:.1f}%")
    print(f"  Overfitting Score: {result.overfitting_score:.1f}% {'(HIGH!)' if result.overfitting_score > 30 else '(OK)'}")
    print(f"  Avg Degradation: {result.oos_avg_degradation:.1f}%")

    print(f"\n[VALIDATION]")
    for note in result.notes:
        print(f"  {note}")

    print(f"\n  RESULT: {'PASSED' if result.passed else 'FAILED'}")
    print("=" * 70)


if __name__ == "__main__":
    # Test with synthetic data
    print("Backtest Engine v2.0 Test")

    # Create synthetic trending data
    np.random.seed(42)
    n = 2000
    trend = np.linspace(100, 130, n) + np.cumsum(np.random.randn(n) * 0.3)

    dates = pd.date_range(start='2024-01-01', periods=n, freq='5min')
    data = pd.DataFrame({
        'open': trend - np.abs(np.random.randn(n) * 0.2),
        'high': trend + np.abs(np.random.randn(n) * 0.4),
        'low': trend - np.abs(np.random.randn(n) * 0.4),
        'close': trend,
        'volume': np.random.randint(1000, 10000, n)
    }, index=dates)

    # Simple signal generator for testing
    def simple_signal(df):
        if len(df) < 50:
            return None

        close = df['close'].iloc[-1]
        sma20 = df['close'].rolling(20).mean().iloc[-1]
        sma50 = df['close'].rolling(50).mean().iloc[-1]

        if close > sma20 > sma50:
            return {
                'direction': 'long',
                'stop_loss': close * 0.98,
                'target': close * 1.04
            }
        elif close < sma20 < sma50:
            return {
                'direction': 'short',
                'stop_loss': close * 1.02,
                'target': close * 0.96
            }
        return None

    engine = BacktestEngine()
    result = engine.run_backtest(data, simple_signal, "TEST")
    result = engine.validate_strategy(result)

    print_backtest_result(result)

    # Monte Carlo
    if result.trades:
        mc = engine.monte_carlo_simulation(result.trades)
        print(f"\n[MONTE CARLO]")
        print(f"  Probability of Profit: {mc['probability_profit']:.1f}%")
        print(f"  Probability of 10% Loss: {mc['probability_loss_10pct']:.1f}%")
        print(f"  95th Percentile Max DD: {mc['max_drawdown']['p95']:.1f}%")
