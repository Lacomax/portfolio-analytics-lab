#!/usr/bin/env python3
"""
ADVANCED TRADING METRICS
=========================
Professional risk and performance metrics beyond Sharpe Ratio

Implemented Metrics:
- Calmar Ratio: Return / Max Drawdown
- Sortino Ratio: Return / Downside Deviation
- Omega Ratio: Probability-weighted gains vs losses
- Information Ratio: Excess return / Tracking error
- Kelly Criterion: Optimal position sizing
- Value at Risk (VaR): Maximum expected loss at confidence level
- Conditional VaR (CVaR): Expected loss beyond VaR
- Maximum Adverse Excursion (MAE): Risk analysis
- Maximum Favorable Excursion (MFE): Profit potential analysis
- Ulcer Index: Depth and duration of drawdowns
- Pain Index: Average drawdown

All metrics are annualized where applicable.
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from scipy import stats


@dataclass
class MetricResult:
    """Result container for a metric"""
    name: str
    value: float
    interpretation: str
    benchmark: Optional[float] = None  # Reference value for comparison

    def __repr__(self):
        return f"{self.name}: {self.value:.4f} ({self.interpretation})"


class CalmarRatio:
    """
    Calmar Ratio = Annualized Return / Maximum Drawdown

    Measures return per unit of downside risk.
    Higher is better. Typically > 1.0 is good, > 2.0 is excellent.
    """

    @staticmethod
    def calculate(returns: pd.Series, periods_per_year: int = 252) -> float:
        """
        Calculate Calmar Ratio

        Args:
            returns: Series of returns
            periods_per_year: 252 for daily, 12 for monthly

        Returns:
            Calmar ratio
        """
        if len(returns) == 0:
            return 0.0

        # Annualized return
        total_return = (1 + returns).prod() - 1
        num_years = len(returns) / periods_per_year
        annualized_return = (1 + total_return) ** (1 / num_years) - 1

        # Maximum drawdown
        cumulative = (1 + returns).cumprod()
        running_max = cumulative.expanding().max()
        drawdown = (cumulative - running_max) / running_max
        max_drawdown = abs(drawdown.min())

        if max_drawdown == 0:
            return float('inf') if annualized_return > 0 else 0.0

        return annualized_return / max_drawdown

    @staticmethod
    def interpret(value: float) -> str:
        """Interpret Calmar Ratio value"""
        if value >= 2.0:
            return "Excellent"
        elif value >= 1.0:
            return "Good"
        elif value >= 0.5:
            return "Fair"
        else:
            return "Poor"


class SortinoRatio:
    """
    Sortino Ratio = (Return - Risk Free Rate) / Downside Deviation

    Similar to Sharpe but only penalizes downside volatility.
    Better for strategies with asymmetric returns.
    Higher is better. > 1.0 is good, > 2.0 is excellent.
    """

    @staticmethod
    def calculate(returns: pd.Series, risk_free_rate: float = 0.0, periods_per_year: int = 252) -> float:
        """
        Calculate Sortino Ratio

        Args:
            returns: Series of returns
            risk_free_rate: Annual risk-free rate (default: 0)
            periods_per_year: 252 for daily

        Returns:
            Sortino ratio
        """
        if len(returns) == 0:
            return 0.0

        # Annualized return
        total_return = (1 + returns).prod() - 1
        num_years = len(returns) / periods_per_year
        annualized_return = (1 + total_return) ** (1 / num_years) - 1

        # Downside deviation (only negative returns)
        downside_returns = returns[returns < 0]
        if len(downside_returns) == 0:
            return float('inf') if annualized_return > risk_free_rate else 0.0

        downside_std = downside_returns.std()
        annualized_downside_std = downside_std * np.sqrt(periods_per_year)

        if annualized_downside_std == 0:
            return float('inf') if annualized_return > risk_free_rate else 0.0

        return (annualized_return - risk_free_rate) / annualized_downside_std

    @staticmethod
    def interpret(value: float) -> str:
        """Interpret Sortino Ratio value"""
        if value >= 2.0:
            return "Excellent"
        elif value >= 1.0:
            return "Good"
        elif value >= 0.5:
            return "Fair"
        else:
            return "Poor"


class OmegaRatio:
    """
    Omega Ratio = Probability-weighted gains / Probability-weighted losses

    Considers entire distribution of returns, not just mean and variance.
    Threshold typically set at 0 or risk-free rate.
    > 1.0 means more gains than losses. > 1.5 is good.
    """

    @staticmethod
    def calculate(returns: pd.Series, threshold: float = 0.0) -> float:
        """
        Calculate Omega Ratio

        Args:
            returns: Series of returns
            threshold: Return threshold (default: 0)

        Returns:
            Omega ratio
        """
        if len(returns) == 0:
            return 0.0

        # Gains and losses relative to threshold
        excess_returns = returns - threshold

        gains = excess_returns[excess_returns > 0].sum()
        losses = -excess_returns[excess_returns < 0].sum()

        if losses == 0:
            return float('inf') if gains > 0 else 1.0

        return gains / losses

    @staticmethod
    def interpret(value: float) -> str:
        """Interpret Omega Ratio value"""
        if value >= 2.0:
            return "Excellent"
        elif value >= 1.5:
            return "Very Good"
        elif value >= 1.0:
            return "Good"
        else:
            return "Poor - More losses than gains"


class InformationRatio:
    """
    Information Ratio = (Portfolio Return - Benchmark Return) / Tracking Error

    Measures risk-adjusted excess return relative to benchmark.
    Higher is better. > 0.5 is good, > 1.0 is excellent.
    """

    @staticmethod
    def calculate(
        returns: pd.Series,
        benchmark_returns: pd.Series,
        periods_per_year: int = 252
    ) -> float:
        """
        Calculate Information Ratio

        Args:
            returns: Portfolio returns
            benchmark_returns: Benchmark returns
            periods_per_year: 252 for daily

        Returns:
            Information ratio
        """
        if len(returns) == 0 or len(benchmark_returns) == 0:
            return 0.0

        # Align series
        common_index = returns.index.intersection(benchmark_returns.index)
        if len(common_index) == 0:
            return 0.0

        returns = returns.loc[common_index]
        benchmark_returns = benchmark_returns.loc[common_index]

        # Excess returns
        excess_returns = returns - benchmark_returns

        # Annualized excess return
        mean_excess = excess_returns.mean() * periods_per_year

        # Tracking error (annualized std of excess returns)
        tracking_error = excess_returns.std() * np.sqrt(periods_per_year)

        if tracking_error == 0:
            return float('inf') if mean_excess > 0 else 0.0

        return mean_excess / tracking_error

    @staticmethod
    def interpret(value: float) -> str:
        """Interpret Information Ratio value"""
        if value >= 1.0:
            return "Excellent"
        elif value >= 0.5:
            return "Good"
        elif value >= 0.0:
            return "Fair"
        else:
            return "Underperforming"


class KellyCriterion:
    """
    Kelly Criterion = (Win Rate * Avg Win - Loss Rate * Avg Loss) / Avg Win

    Optimal position sizing formula.
    Suggests fraction of capital to risk per trade.
    Typically use half-Kelly or quarter-Kelly for safety.
    """

    @staticmethod
    def calculate(
        win_rate: float,
        avg_win: float,
        avg_loss: float
    ) -> float:
        """
        Calculate Kelly Criterion

        Args:
            win_rate: Fraction of winning trades (0-1)
            avg_win: Average winning trade size
            avg_loss: Average losing trade size (positive number)

        Returns:
            Optimal fraction of capital to risk (0-1)
        """
        if avg_win <= 0 or avg_loss <= 0:
            return 0.0

        loss_rate = 1 - win_rate
        kelly = (win_rate * avg_win - loss_rate * avg_loss) / avg_win

        # Kelly can be negative (don't trade) or > 1 (over-leveraged)
        return max(0.0, min(kelly, 1.0))

    @staticmethod
    def calculate_from_trades(trades: pd.DataFrame) -> Tuple[float, float, float]:
        """
        Calculate Kelly from trade history

        Args:
            trades: DataFrame with 'pnl' column

        Returns:
            (kelly_full, kelly_half, kelly_quarter)
        """
        if 'pnl' not in trades.columns or len(trades) == 0:
            return 0.0, 0.0, 0.0

        winning_trades = trades[trades['pnl'] > 0]
        losing_trades = trades[trades['pnl'] < 0]

        if len(trades) == 0:
            return 0.0, 0.0, 0.0

        win_rate = len(winning_trades) / len(trades)
        avg_win = winning_trades['pnl'].mean() if len(winning_trades) > 0 else 0.0
        avg_loss = abs(losing_trades['pnl'].mean()) if len(losing_trades) > 0 else 0.0

        kelly_full = KellyCriterion.calculate(win_rate, avg_win, avg_loss)
        kelly_half = kelly_full * 0.5
        kelly_quarter = kelly_full * 0.25

        return kelly_full, kelly_half, kelly_quarter

    @staticmethod
    def interpret(value: float) -> str:
        """Interpret Kelly value"""
        if value >= 0.25:
            return f"Aggressive ({value*100:.1f}% of capital)"
        elif value >= 0.10:
            return f"Moderate ({value*100:.1f}% of capital)"
        elif value >= 0.05:
            return f"Conservative ({value*100:.1f}% of capital)"
        elif value > 0:
            return f"Very Conservative ({value*100:.1f}% of capital)"
        else:
            return "Negative edge - Do not trade"


class ValueAtRisk:
    """
    Value at Risk (VaR): Maximum expected loss at confidence level

    95% VaR = 5th percentile of returns distribution
    Answers: "What is the worst loss in 95% of cases?"
    """

    @staticmethod
    def calculate_historical(
        returns: pd.Series,
        confidence_level: float = 0.95
    ) -> float:
        """
        Historical VaR (non-parametric)

        Args:
            returns: Series of returns
            confidence_level: 0.95 = 95% confidence

        Returns:
            VaR (negative number representing loss)
        """
        if len(returns) == 0:
            return 0.0

        return np.percentile(returns, (1 - confidence_level) * 100)

    @staticmethod
    def calculate_parametric(
        returns: pd.Series,
        confidence_level: float = 0.95
    ) -> float:
        """
        Parametric VaR (assumes normal distribution)

        Args:
            returns: Series of returns
            confidence_level: 0.95 = 95% confidence

        Returns:
            VaR (negative number representing loss)
        """
        if len(returns) == 0:
            return 0.0

        mean = returns.mean()
        std = returns.std()

        # Z-score for confidence level
        z_score = stats.norm.ppf(1 - confidence_level)

        return mean + z_score * std

    @staticmethod
    def interpret(value: float, capital: float) -> str:
        """Interpret VaR value"""
        loss_amount = abs(value * capital)
        return f"Max expected loss: ${loss_amount:,.2f} ({abs(value)*100:.2f}%)"


class ConditionalVaR:
    """
    Conditional Value at Risk (CVaR / Expected Shortfall)

    Average loss beyond VaR.
    More conservative than VaR.
    Answers: "What is the average loss when things go really bad?"
    """

    @staticmethod
    def calculate(
        returns: pd.Series,
        confidence_level: float = 0.95
    ) -> float:
        """
        Calculate CVaR

        Args:
            returns: Series of returns
            confidence_level: 0.95 = 95% confidence

        Returns:
            CVaR (negative number representing average loss beyond VaR)
        """
        if len(returns) == 0:
            return 0.0

        var = ValueAtRisk.calculate_historical(returns, confidence_level)

        # Average of returns worse than VaR
        tail_returns = returns[returns <= var]

        if len(tail_returns) == 0:
            return var

        return tail_returns.mean()

    @staticmethod
    def interpret(value: float, capital: float) -> str:
        """Interpret CVaR value"""
        loss_amount = abs(value * capital)
        return f"Average tail loss: ${loss_amount:,.2f} ({abs(value)*100:.2f}%)"


class MaximumAdverseExcursion:
    """
    Maximum Adverse Excursion (MAE)

    Largest unrealized loss during a trade before exit.
    Helps optimize stop-loss levels.
    """

    @staticmethod
    def calculate_from_trades(trades: pd.DataFrame) -> Dict:
        """
        Calculate MAE statistics from trade history

        Args:
            trades: DataFrame with 'entry_price', 'exit_price', 'low_during_trade'

        Returns:
            Dict with MAE statistics
        """
        if 'low_during_trade' not in trades.columns or len(trades) == 0:
            return {
                'mean_mae': 0.0,
                'max_mae': 0.0,
                'mae_to_stop_ratio': 0.0
            }

        # Calculate MAE for each trade
        mae = abs((trades['low_during_trade'] - trades['entry_price']) / trades['entry_price'])

        return {
            'mean_mae': mae.mean(),
            'max_mae': mae.max(),
            'median_mae': mae.median(),
            'mae_95th': mae.quantile(0.95)
        }


class MaximumFavorableExcursion:
    """
    Maximum Favorable Excursion (MFE)

    Largest unrealized profit during a trade before exit.
    Helps optimize take-profit levels.
    """

    @staticmethod
    def calculate_from_trades(trades: pd.DataFrame) -> Dict:
        """
        Calculate MFE statistics from trade history

        Args:
            trades: DataFrame with 'entry_price', 'exit_price', 'high_during_trade'

        Returns:
            Dict with MFE statistics
        """
        if 'high_during_trade' not in trades.columns or len(trades) == 0:
            return {
                'mean_mfe': 0.0,
                'max_mfe': 0.0,
                'mfe_capture_ratio': 0.0
            }

        # Calculate MFE for each trade
        mfe = abs((trades['high_during_trade'] - trades['entry_price']) / trades['entry_price'])

        # How much of MFE was captured at exit
        actual_profit = abs((trades['exit_price'] - trades['entry_price']) / trades['entry_price'])
        capture_ratio = (actual_profit / mfe.replace(0, np.nan)).mean()

        return {
            'mean_mfe': mfe.mean(),
            'max_mfe': mfe.max(),
            'median_mfe': mfe.median(),
            'mfe_95th': mfe.quantile(0.95),
            'capture_ratio': capture_ratio
        }


class UlcerIndex:
    """
    Ulcer Index: Measures depth and duration of drawdowns

    Considers both magnitude and persistence of losses.
    Lower is better. Alternative to standard deviation.
    """

    @staticmethod
    def calculate(returns: pd.Series, periods_per_year: int = 252) -> float:
        """
        Calculate Ulcer Index

        Args:
            returns: Series of returns
            periods_per_year: 252 for daily

        Returns:
            Ulcer Index (lower is better)
        """
        if len(returns) == 0:
            return 0.0

        cumulative = (1 + returns).cumprod()
        running_max = cumulative.expanding().max()
        drawdown_pct = ((cumulative - running_max) / running_max) * 100

        # Ulcer Index = sqrt(mean of squared drawdowns)
        ulcer = np.sqrt((drawdown_pct ** 2).mean())

        return ulcer

    @staticmethod
    def interpret(value: float) -> str:
        """Interpret Ulcer Index"""
        if value < 5:
            return "Excellent - Very stable"
        elif value < 10:
            return "Good - Moderate drawdowns"
        elif value < 20:
            return "Fair - Noticeable drawdowns"
        else:
            return "Poor - Severe drawdowns"


class PainIndex:
    """
    Pain Index: Average of all drawdowns

    Simpler than Ulcer Index.
    Measures average underwater time/depth.
    """

    @staticmethod
    def calculate(returns: pd.Series) -> float:
        """
        Calculate Pain Index

        Args:
            returns: Series of returns

        Returns:
            Pain Index (lower is better)
        """
        if len(returns) == 0:
            return 0.0

        cumulative = (1 + returns).cumprod()
        running_max = cumulative.expanding().max()
        drawdown = (cumulative - running_max) / running_max

        return abs(drawdown.mean())


class MetricsCalculator:
    """
    Comprehensive metrics calculator

    Calculates all metrics from returns and trade history
    """

    def __init__(self, periods_per_year: int = 252, risk_free_rate: float = 0.0):
        """
        Args:
            periods_per_year: 252 for daily, 12 for monthly
            risk_free_rate: Annual risk-free rate
        """
        self.periods_per_year = periods_per_year
        self.risk_free_rate = risk_free_rate

    def calculate_all(
        self,
        returns: pd.Series,
        trades: Optional[pd.DataFrame] = None,
        benchmark_returns: Optional[pd.Series] = None,
        initial_capital: float = 100000
    ) -> Dict[str, MetricResult]:
        """
        Calculate all available metrics

        Args:
            returns: Series of returns
            trades: Optional DataFrame with trade history
            benchmark_returns: Optional benchmark returns
            initial_capital: Starting capital

        Returns:
            Dict of metric name -> MetricResult
        """
        results = {}

        # Calmar Ratio
        calmar = CalmarRatio.calculate(returns, self.periods_per_year)
        results['calmar_ratio'] = MetricResult(
            'Calmar Ratio',
            calmar,
            CalmarRatio.interpret(calmar)
        )

        # Sortino Ratio
        sortino = SortinoRatio.calculate(returns, self.risk_free_rate, self.periods_per_year)
        results['sortino_ratio'] = MetricResult(
            'Sortino Ratio',
            sortino,
            SortinoRatio.interpret(sortino)
        )

        # Omega Ratio
        omega = OmegaRatio.calculate(returns, self.risk_free_rate)
        results['omega_ratio'] = MetricResult(
            'Omega Ratio',
            omega,
            OmegaRatio.interpret(omega)
        )

        # Information Ratio (if benchmark provided)
        if benchmark_returns is not None:
            info_ratio = InformationRatio.calculate(returns, benchmark_returns, self.periods_per_year)
            results['information_ratio'] = MetricResult(
                'Information Ratio',
                info_ratio,
                InformationRatio.interpret(info_ratio)
            )

        # Kelly Criterion (if trades provided)
        if trades is not None and len(trades) > 0:
            kelly_full, kelly_half, kelly_quarter = KellyCriterion.calculate_from_trades(trades)
            results['kelly_full'] = MetricResult(
                'Kelly Criterion (Full)',
                kelly_full,
                KellyCriterion.interpret(kelly_full)
            )
            results['kelly_half'] = MetricResult(
                'Kelly Criterion (Half)',
                kelly_half,
                "Recommended: " + KellyCriterion.interpret(kelly_half)
            )

        # Value at Risk
        var_95 = ValueAtRisk.calculate_historical(returns, 0.95)
        results['var_95'] = MetricResult(
            'VaR (95%)',
            var_95,
            ValueAtRisk.interpret(var_95, initial_capital)
        )

        # Conditional VaR
        cvar_95 = ConditionalVaR.calculate(returns, 0.95)
        results['cvar_95'] = MetricResult(
            'CVaR (95%)',
            cvar_95,
            ConditionalVaR.interpret(cvar_95, initial_capital)
        )

        # Ulcer Index
        ulcer = UlcerIndex.calculate(returns, self.periods_per_year)
        results['ulcer_index'] = MetricResult(
            'Ulcer Index',
            ulcer,
            UlcerIndex.interpret(ulcer)
        )

        # Pain Index
        pain = PainIndex.calculate(returns)
        results['pain_index'] = MetricResult(
            'Pain Index',
            pain,
            f"Average drawdown: {pain*100:.2f}%"
        )

        return results

    def print_report(self, results: Dict[str, MetricResult]):
        """Print formatted metrics report"""
        print("\n" + "="*70)
        print("ADVANCED METRICS REPORT")
        print("="*70)

        # Group metrics
        risk_adjusted = ['calmar_ratio', 'sortino_ratio', 'omega_ratio', 'information_ratio']
        position_sizing = ['kelly_full', 'kelly_half']
        risk_metrics = ['var_95', 'cvar_95', 'ulcer_index', 'pain_index']

        print("\n📊 RISK-ADJUSTED RETURNS:")
        print("-" * 70)
        for key in risk_adjusted:
            if key in results:
                metric = results[key]
                print(f"   {metric.name:25} {metric.value:>12.4f}  ({metric.interpretation})")

        print("\n💰 POSITION SIZING:")
        print("-" * 70)
        for key in position_sizing:
            if key in results:
                metric = results[key]
                print(f"   {metric.name:25} {metric.value:>12.4f}  ({metric.interpretation})")

        print("\n⚠️ RISK METRICS:")
        print("-" * 70)
        for key in risk_metrics:
            if key in results:
                metric = results[key]
                print(f"   {metric.name:25} {metric.value:>12.4f}  ({metric.interpretation})")

        print("\n" + "="*70)


if __name__ == "__main__":
    # Example usage
    np.random.seed(42)

    # Generate sample returns (slightly positive drift, realistic volatility)
    n_days = 252
    daily_returns = np.random.normal(0.0005, 0.015, n_days)  # ~12% annual return, ~24% volatility

    returns_series = pd.Series(daily_returns)

    # Calculate metrics
    calculator = MetricsCalculator(periods_per_year=252, risk_free_rate=0.02)
    results = calculator.calculate_all(returns_series, initial_capital=100000)

    # Print report
    calculator.print_report(results)
