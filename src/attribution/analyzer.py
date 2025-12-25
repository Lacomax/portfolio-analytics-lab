"""
Performance Attribution Analyzer
=================================
Analyze what factors drove portfolio returns.

Features:
- Brinson attribution (allocation/selection/interaction)
- Factor-based attribution (beta, size, momentum, etc.)
- Time-weighted vs money-weighted returns
- Sector/asset class decomposition
- Risk-adjusted attribution
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import pandas as pd


class AttributionMethod(Enum):
    """Attribution analysis methods."""
    BRINSON = "brinson"
    FACTOR = "factor"
    HOLDING_PERIOD = "holding_period"
    SECTOR = "sector"
    TIME_SERIES = "time_series"


@dataclass
class FactorContribution:
    """Contribution from a single factor."""
    name: str
    exposure: float  # Factor exposure/loading
    factor_return: float  # Factor return
    contribution: float  # Contribution to total return
    t_stat: float = 0.0  # Statistical significance

    @property
    def is_significant(self) -> bool:
        return abs(self.t_stat) > 2.0

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "exposure": round(self.exposure, 4),
            "factor_return": round(self.factor_return, 4),
            "contribution": round(self.contribution, 4),
            "t_stat": round(self.t_stat, 2),
            "is_significant": self.is_significant
        }


@dataclass
class AttributionResult:
    """Complete attribution analysis result."""
    total_return: float
    benchmark_return: float
    active_return: float
    allocation_effect: float = 0.0
    selection_effect: float = 0.0
    interaction_effect: float = 0.0
    factor_contributions: List[FactorContribution] = field(default_factory=list)
    sector_contributions: Dict[str, float] = field(default_factory=dict)
    residual: float = 0.0
    method: AttributionMethod = AttributionMethod.BRINSON
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def explained_return(self) -> float:
        """Return explained by factors."""
        return self.total_return - self.residual

    @property
    def r_squared(self) -> float:
        """R-squared (variance explained)."""
        if self.total_return == 0:
            return 0.0
        return (self.explained_return / self.total_return) ** 2 if self.total_return != 0 else 0

    @property
    def information_ratio(self) -> float:
        """Active return / tracking error approximation."""
        # Simplified - actual would need standard deviation of active returns
        return self.active_return / abs(self.residual) if self.residual != 0 else 0

    def to_dict(self) -> Dict:
        return {
            "total_return": round(self.total_return, 4),
            "benchmark_return": round(self.benchmark_return, 4),
            "active_return": round(self.active_return, 4),
            "allocation_effect": round(self.allocation_effect, 4),
            "selection_effect": round(self.selection_effect, 4),
            "interaction_effect": round(self.interaction_effect, 4),
            "factor_contributions": [f.to_dict() for f in self.factor_contributions],
            "sector_contributions": {k: round(v, 4) for k, v in self.sector_contributions.items()},
            "residual": round(self.residual, 4),
            "r_squared": round(self.r_squared, 4),
            "method": self.method.value,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class TimeSeriesAttribution:
    """Time series of attribution results."""
    periods: List[AttributionResult]
    cumulative_return: float = 0.0
    cumulative_benchmark: float = 0.0
    cumulative_active: float = 0.0

    @property
    def period_count(self) -> int:
        return len(self.periods)

    @property
    def avg_allocation_effect(self) -> float:
        if not self.periods:
            return 0.0
        return np.mean([p.allocation_effect for p in self.periods])

    @property
    def avg_selection_effect(self) -> float:
        if not self.periods:
            return 0.0
        return np.mean([p.selection_effect for p in self.periods])

    @property
    def hit_rate(self) -> float:
        """Percentage of periods with positive active return."""
        if not self.periods:
            return 0.0
        positive = sum(1 for p in self.periods if p.active_return > 0)
        return positive / len(self.periods)

    def to_dict(self) -> Dict:
        return {
            "period_count": self.period_count,
            "cumulative_return": round(self.cumulative_return, 4),
            "cumulative_benchmark": round(self.cumulative_benchmark, 4),
            "cumulative_active": round(self.cumulative_active, 4),
            "avg_allocation_effect": round(self.avg_allocation_effect, 4),
            "avg_selection_effect": round(self.avg_selection_effect, 4),
            "hit_rate": round(self.hit_rate, 4),
            "periods": [p.to_dict() for p in self.periods]
        }


class PerformanceAttribution:
    """
    Analyze what drove portfolio returns.

    Methods:
    - Brinson: Allocation vs selection decomposition
    - Factor: Beta, size, value, momentum contributions
    - Sector: Industry/sector breakdown
    - Time series: Period-by-period analysis

    Usage:
        analyzer = PerformanceAttribution()

        # Brinson attribution
        result = analyzer.brinson_attribution(
            portfolio_weights, portfolio_returns,
            benchmark_weights, benchmark_returns
        )

        # Factor attribution
        result = analyzer.factor_attribution(
            returns, factor_exposures, factor_returns
        )
    """

    def __init__(self, risk_free_rate: float = 0.04):
        """
        Initialize performance attribution analyzer.

        Args:
            risk_free_rate: Annual risk-free rate for calculations
        """
        self.risk_free_rate = risk_free_rate
        self.daily_rf = risk_free_rate / 252

    # ==================== Brinson Attribution ====================

    def brinson_attribution(
        self,
        portfolio_weights: Dict[str, float],
        portfolio_returns: Dict[str, float],
        benchmark_weights: Dict[str, float],
        benchmark_returns: Dict[str, float],
        period_start: Optional[datetime] = None,
        period_end: Optional[datetime] = None
    ) -> AttributionResult:
        """
        Brinson-Hood-Beebower attribution.

        Decomposes active return into:
        - Allocation effect: Over/underweight sectors that outperformed
        - Selection effect: Picking better securities within sectors
        - Interaction effect: Combined allocation and selection

        Args:
            portfolio_weights: {sector: weight} for portfolio
            portfolio_returns: {sector: return} for portfolio
            benchmark_weights: {sector: weight} for benchmark
            benchmark_returns: {sector: return} for benchmark

        Returns:
            AttributionResult with decomposition
        """
        all_sectors = set(portfolio_weights.keys()) | set(benchmark_weights.keys())

        allocation_effect = 0.0
        selection_effect = 0.0
        interaction_effect = 0.0
        sector_contributions = {}

        # Calculate benchmark total return
        benchmark_return = sum(
            benchmark_weights.get(s, 0) * benchmark_returns.get(s, 0)
            for s in all_sectors
        )

        for sector in all_sectors:
            pw = portfolio_weights.get(sector, 0)
            pr = portfolio_returns.get(sector, 0)
            bw = benchmark_weights.get(sector, 0)
            br = benchmark_returns.get(sector, 0)

            # Weight difference
            weight_diff = pw - bw

            # Return difference
            return_diff = pr - br

            # Allocation: weight diff * benchmark return
            alloc = weight_diff * (br - benchmark_return)
            allocation_effect += alloc

            # Selection: benchmark weight * return diff
            sel = bw * return_diff
            selection_effect += sel

            # Interaction: weight diff * return diff
            inter = weight_diff * return_diff
            interaction_effect += inter

            # Sector contribution
            sector_contributions[sector] = pw * pr - bw * br

        # Calculate totals
        portfolio_return = sum(
            portfolio_weights.get(s, 0) * portfolio_returns.get(s, 0)
            for s in all_sectors
        )

        active_return = portfolio_return - benchmark_return

        # Residual (should be near zero for proper Brinson)
        explained = allocation_effect + selection_effect + interaction_effect
        residual = active_return - explained

        return AttributionResult(
            total_return=portfolio_return,
            benchmark_return=benchmark_return,
            active_return=active_return,
            allocation_effect=allocation_effect,
            selection_effect=selection_effect,
            interaction_effect=interaction_effect,
            sector_contributions=sector_contributions,
            residual=residual,
            method=AttributionMethod.BRINSON,
            period_start=period_start,
            period_end=period_end
        )

    def brinson_fachler(
        self,
        portfolio_weights: Dict[str, float],
        portfolio_returns: Dict[str, float],
        benchmark_weights: Dict[str, float],
        benchmark_returns: Dict[str, float]
    ) -> AttributionResult:
        """
        Brinson-Fachler attribution (modified allocation effect).

        Similar to BHB but allocation uses sector return vs benchmark,
        not sector return vs total benchmark return.
        """
        all_sectors = set(portfolio_weights.keys()) | set(benchmark_weights.keys())

        allocation_effect = 0.0
        selection_effect = 0.0
        sector_contributions = {}

        benchmark_return = sum(
            benchmark_weights.get(s, 0) * benchmark_returns.get(s, 0)
            for s in all_sectors
        )

        for sector in all_sectors:
            pw = portfolio_weights.get(sector, 0)
            pr = portfolio_returns.get(sector, 0)
            bw = benchmark_weights.get(sector, 0)
            br = benchmark_returns.get(sector, 0)

            weight_diff = pw - bw

            # Brinson-Fachler allocation: use sector benchmark return
            alloc = weight_diff * br
            allocation_effect += alloc

            # Selection
            sel = pw * (pr - br)
            selection_effect += sel

            sector_contributions[sector] = pw * pr - bw * br

        portfolio_return = sum(
            portfolio_weights.get(s, 0) * portfolio_returns.get(s, 0)
            for s in all_sectors
        )

        active_return = portfolio_return - benchmark_return
        explained = allocation_effect + selection_effect
        residual = active_return - explained

        return AttributionResult(
            total_return=portfolio_return,
            benchmark_return=benchmark_return,
            active_return=active_return,
            allocation_effect=allocation_effect,
            selection_effect=selection_effect,
            interaction_effect=0.0,  # No interaction in Brinson-Fachler
            sector_contributions=sector_contributions,
            residual=residual,
            method=AttributionMethod.BRINSON
        )

    # ==================== Factor Attribution ====================

    def factor_attribution(
        self,
        portfolio_returns: pd.Series,
        factor_exposures: Dict[str, float],
        factor_returns: Dict[str, pd.Series],
        benchmark_return: Optional[float] = None
    ) -> AttributionResult:
        """
        Factor-based performance attribution.

        Decomposes return into contributions from systematic factors.

        Args:
            portfolio_returns: Time series of portfolio returns
            factor_exposures: {factor: beta/exposure}
            factor_returns: {factor: return series}

        Returns:
            AttributionResult with factor contributions
        """
        if len(portfolio_returns) == 0:
            return AttributionResult(
                total_return=0, benchmark_return=0, active_return=0,
                method=AttributionMethod.FACTOR
            )

        total_return = (1 + portfolio_returns).prod() - 1
        benchmark_return = benchmark_return or 0

        contributions = []
        total_factor_contribution = 0.0

        for factor, exposure in factor_exposures.items():
            if factor in factor_returns:
                factor_ret_series = factor_returns[factor]
                factor_ret = (1 + factor_ret_series).prod() - 1

                contribution = exposure * factor_ret
                total_factor_contribution += contribution

                # Calculate t-stat (simplified)
                if len(factor_ret_series) > 1:
                    corr = portfolio_returns.corr(factor_ret_series)
                    t_stat = corr * np.sqrt(len(factor_ret_series) - 2) / \
                             np.sqrt(1 - corr**2) if abs(corr) < 1 else 0
                else:
                    t_stat = 0

                contributions.append(FactorContribution(
                    name=factor,
                    exposure=exposure,
                    factor_return=factor_ret,
                    contribution=contribution,
                    t_stat=t_stat if np.isfinite(t_stat) else 0
                ))

        residual = total_return - total_factor_contribution

        return AttributionResult(
            total_return=total_return,
            benchmark_return=benchmark_return,
            active_return=total_return - benchmark_return,
            factor_contributions=contributions,
            residual=residual,
            method=AttributionMethod.FACTOR
        )

    def regression_attribution(
        self,
        portfolio_returns: pd.Series,
        factor_returns: pd.DataFrame
    ) -> AttributionResult:
        """
        Regression-based factor attribution.

        Uses OLS regression to estimate factor exposures.

        Args:
            portfolio_returns: Portfolio return series
            factor_returns: DataFrame of factor returns

        Returns:
            AttributionResult with estimated exposures
        """
        if len(portfolio_returns) < 10 or len(factor_returns.columns) == 0:
            return AttributionResult(
                total_return=0, benchmark_return=0, active_return=0,
                method=AttributionMethod.FACTOR
            )

        # Simple OLS regression
        # Add constant for alpha
        X = factor_returns.copy()
        X['const'] = 1.0

        # Align indices
        common_idx = portfolio_returns.index.intersection(X.index)
        y = portfolio_returns.loc[common_idx].values
        X = X.loc[common_idx].values

        if len(y) < len(X[0]) + 1:
            return AttributionResult(
                total_return=0, benchmark_return=0, active_return=0,
                method=AttributionMethod.FACTOR
            )

        # OLS: beta = (X'X)^-1 X'y
        try:
            XtX = np.dot(X.T, X)
            XtX_inv = np.linalg.inv(XtX)
            Xty = np.dot(X.T, y)
            betas = np.dot(XtX_inv, Xty)

            # Residuals
            y_pred = np.dot(X, betas)
            residuals = y - y_pred
            ssr = np.sum(residuals**2)
            sst = np.sum((y - np.mean(y))**2)
            r_squared = 1 - ssr/sst if sst > 0 else 0

            # Standard errors
            mse = ssr / (len(y) - len(betas))
            se = np.sqrt(np.diag(XtX_inv) * mse)
            t_stats = betas / se

        except np.linalg.LinAlgError:
            return AttributionResult(
                total_return=float((1 + portfolio_returns).prod() - 1),
                benchmark_return=0,
                active_return=0,
                method=AttributionMethod.FACTOR
            )

        # Build contributions
        contributions = []
        factor_names = list(factor_returns.columns) + ['alpha']

        for i, factor in enumerate(factor_names):
            if factor == 'alpha' or factor == 'const':
                exposure = betas[i]
                factor_ret = 1.0  # Alpha is its own return
                contribution = exposure
            else:
                exposure = betas[i]
                factor_ret = float((1 + factor_returns[factor]).prod() - 1)
                contribution = exposure * factor_ret

            contributions.append(FactorContribution(
                name=factor,
                exposure=exposure,
                factor_return=factor_ret if factor != 'alpha' else exposure,
                contribution=contribution,
                t_stat=float(t_stats[i]) if np.isfinite(t_stats[i]) else 0
            ))

        total_return = float((1 + portfolio_returns).prod() - 1)
        total_contribution = sum(c.contribution for c in contributions[:-1])

        return AttributionResult(
            total_return=total_return,
            benchmark_return=0,
            active_return=total_return,
            factor_contributions=contributions,
            residual=total_return - total_contribution - contributions[-1].contribution,
            method=AttributionMethod.FACTOR
        )

    # ==================== Holding Period Attribution ====================

    def holding_period_attribution(
        self,
        trades: List[Dict],
        prices: Dict[str, pd.Series]
    ) -> AttributionResult:
        """
        Attribution by holding period.

        Analyzes contribution of each position to total return.

        Args:
            trades: List of trade dicts with entry/exit info
            prices: {symbol: price series}

        Returns:
            AttributionResult with position contributions
        """
        total_pnl = 0.0
        sector_contributions = {}

        for trade in trades:
            symbol = trade.get('symbol', '')
            entry_price = trade.get('entry_price', 0)
            exit_price = trade.get('exit_price', entry_price)
            quantity = trade.get('quantity', 0)
            sector = trade.get('sector', 'Unknown')

            pnl = (exit_price - entry_price) * quantity
            total_pnl += pnl

            if sector in sector_contributions:
                sector_contributions[sector] += pnl
            else:
                sector_contributions[sector] = pnl

        # Normalize to return
        initial_capital = sum(
            t.get('entry_price', 0) * t.get('quantity', 0)
            for t in trades
        )

        if initial_capital > 0:
            total_return = total_pnl / initial_capital
            sector_contributions = {
                k: v / initial_capital for k, v in sector_contributions.items()
            }
        else:
            total_return = 0

        return AttributionResult(
            total_return=total_return,
            benchmark_return=0,
            active_return=total_return,
            sector_contributions=sector_contributions,
            method=AttributionMethod.HOLDING_PERIOD
        )

    # ==================== Time Series Attribution ====================

    def time_series_attribution(
        self,
        portfolio_returns: pd.Series,
        benchmark_returns: pd.Series,
        portfolio_weights: Optional[pd.DataFrame] = None,
        benchmark_weights: Optional[pd.DataFrame] = None,
        frequency: str = 'D'
    ) -> TimeSeriesAttribution:
        """
        Period-by-period attribution analysis.

        Args:
            portfolio_returns: Portfolio return series
            benchmark_returns: Benchmark return series
            portfolio_weights: Optional weights DataFrame
            benchmark_weights: Optional benchmark weights DataFrame
            frequency: 'D' daily, 'W' weekly, 'M' monthly

        Returns:
            TimeSeriesAttribution with period results
        """
        # Align series
        common_idx = portfolio_returns.index.intersection(benchmark_returns.index)
        port_rets = portfolio_returns.loc[common_idx]
        bench_rets = benchmark_returns.loc[common_idx]

        # Resample if needed
        if frequency == 'W':
            port_rets = port_rets.resample('W').apply(lambda x: (1+x).prod() - 1)
            bench_rets = bench_rets.resample('W').apply(lambda x: (1+x).prod() - 1)
        elif frequency == 'M':
            port_rets = port_rets.resample('ME').apply(lambda x: (1+x).prod() - 1)
            bench_rets = bench_rets.resample('ME').apply(lambda x: (1+x).prod() - 1)

        periods = []
        for date in port_rets.index:
            port_ret = port_rets.loc[date]
            bench_ret = bench_rets.loc[date]
            active_ret = port_ret - bench_ret

            period_result = AttributionResult(
                total_return=float(port_ret),
                benchmark_return=float(bench_ret),
                active_return=float(active_ret),
                period_start=date,
                period_end=date,
                method=AttributionMethod.TIME_SERIES
            )
            periods.append(period_result)

        # Cumulative returns
        cumulative_return = float((1 + port_rets).prod() - 1)
        cumulative_benchmark = float((1 + bench_rets).prod() - 1)
        cumulative_active = cumulative_return - cumulative_benchmark

        return TimeSeriesAttribution(
            periods=periods,
            cumulative_return=cumulative_return,
            cumulative_benchmark=cumulative_benchmark,
            cumulative_active=cumulative_active
        )

    # ==================== Risk-Adjusted Attribution ====================

    def risk_adjusted_attribution(
        self,
        portfolio_returns: pd.Series,
        benchmark_returns: pd.Series,
        factor_returns: Optional[pd.DataFrame] = None
    ) -> Dict:
        """
        Risk-adjusted performance attribution.

        Calculates various risk-adjusted metrics.

        Args:
            portfolio_returns: Portfolio return series
            benchmark_returns: Benchmark return series
            factor_returns: Optional factor returns

        Returns:
            Dict with risk-adjusted metrics
        """
        if len(portfolio_returns) < 2:
            return {
                "sharpe_ratio": 0,
                "sortino_ratio": 0,
                "treynor_ratio": 0,
                "information_ratio": 0,
                "alpha": 0,
                "beta": 0,
                "tracking_error": 0
            }

        # Basic stats
        port_mean = portfolio_returns.mean() * 252
        port_std = portfolio_returns.std() * np.sqrt(252)
        bench_mean = benchmark_returns.mean() * 252
        bench_std = benchmark_returns.std() * np.sqrt(252)

        # Sharpe ratio
        sharpe = (port_mean - self.risk_free_rate) / port_std if port_std > 0 else 0

        # Sortino ratio (downside deviation)
        downside = portfolio_returns[portfolio_returns < 0].std() * np.sqrt(252)
        sortino = (port_mean - self.risk_free_rate) / downside if downside > 0 else 0

        # Beta and alpha
        if len(benchmark_returns) > 1:
            covariance = portfolio_returns.cov(benchmark_returns)
            variance = benchmark_returns.var()
            beta = covariance / variance if variance > 0 else 1
            alpha = port_mean - self.risk_free_rate - beta * (bench_mean - self.risk_free_rate)
        else:
            beta = 1
            alpha = 0

        # Treynor ratio
        treynor = (port_mean - self.risk_free_rate) / beta if beta != 0 else 0

        # Tracking error and information ratio
        active_returns = portfolio_returns - benchmark_returns
        tracking_error = active_returns.std() * np.sqrt(252)
        info_ratio = active_returns.mean() * 252 / tracking_error if tracking_error > 0 else 0

        # Up/down capture
        up_days = benchmark_returns > 0
        down_days = benchmark_returns < 0

        if up_days.sum() > 0:
            up_capture = portfolio_returns[up_days].mean() / benchmark_returns[up_days].mean()
        else:
            up_capture = 1

        if down_days.sum() > 0:
            down_capture = portfolio_returns[down_days].mean() / benchmark_returns[down_days].mean()
        else:
            down_capture = 1

        return {
            "sharpe_ratio": round(sharpe, 4),
            "sortino_ratio": round(sortino, 4),
            "treynor_ratio": round(treynor, 4),
            "information_ratio": round(info_ratio, 4),
            "alpha": round(alpha, 4),
            "beta": round(beta, 4),
            "tracking_error": round(tracking_error, 4),
            "up_capture": round(up_capture, 4),
            "down_capture": round(down_capture, 4),
            "capture_ratio": round(up_capture / down_capture if down_capture != 0 else 0, 4)
        }

    # ==================== Sector Attribution ====================

    def sector_attribution(
        self,
        portfolio_holdings: pd.DataFrame,
        sector_returns: Dict[str, float],
        benchmark_sector_weights: Dict[str, float]
    ) -> AttributionResult:
        """
        Sector-based attribution.

        Args:
            portfolio_holdings: DataFrame with columns [symbol, weight, return, sector]
            sector_returns: {sector: benchmark sector return}
            benchmark_sector_weights: {sector: benchmark weight}

        Returns:
            AttributionResult with sector decomposition
        """
        if portfolio_holdings.empty:
            return AttributionResult(
                total_return=0, benchmark_return=0, active_return=0,
                method=AttributionMethod.SECTOR
            )

        # Aggregate to sector level
        sector_data = portfolio_holdings.groupby('sector').agg({
            'weight': 'sum',
            'return': lambda x: np.average(x, weights=portfolio_holdings.loc[x.index, 'weight'])
        }).to_dict('index')

        portfolio_weights = {s: d['weight'] for s, d in sector_data.items()}
        portfolio_returns = {s: d['return'] for s, d in sector_data.items()}

        return self.brinson_attribution(
            portfolio_weights,
            portfolio_returns,
            benchmark_sector_weights,
            sector_returns
        )

    # ==================== Analysis Helpers ====================

    def decompose_returns(
        self,
        total_return: float,
        contributions: List[Tuple[str, float]]
    ) -> Dict:
        """
        Decompose total return into labeled contributions.

        Args:
            total_return: Total return to decompose
            contributions: List of (label, value) tuples

        Returns:
            Dict with decomposition summary
        """
        total_explained = sum(c[1] for c in contributions)
        residual = total_return - total_explained

        return {
            "total_return": round(total_return, 4),
            "contributions": {label: round(val, 4) for label, val in contributions},
            "total_explained": round(total_explained, 4),
            "residual": round(residual, 4),
            "pct_explained": round(total_explained / total_return * 100 if total_return else 0, 2)
        }

    def compare_methods(
        self,
        portfolio_returns: pd.Series,
        benchmark_returns: pd.Series,
        portfolio_weights: Dict[str, float],
        benchmark_weights: Dict[str, float],
        sector_returns: Dict[str, float],
        factor_returns: Optional[pd.DataFrame] = None
    ) -> Dict[str, AttributionResult]:
        """
        Compare different attribution methods.

        Returns results from multiple methods for comparison.
        """
        results = {}

        # Brinson
        results['brinson'] = self.brinson_attribution(
            portfolio_weights,
            {s: sector_returns.get(s, 0) for s in portfolio_weights},
            benchmark_weights,
            sector_returns
        )

        # Time series
        results['time_series'] = self.time_series_attribution(
            portfolio_returns, benchmark_returns
        )

        # Factor (if provided)
        if factor_returns is not None:
            results['factor'] = self.regression_attribution(
                portfolio_returns, factor_returns
            )

        return results

    def attribution_summary(
        self,
        result: AttributionResult
    ) -> str:
        """
        Generate human-readable attribution summary.

        Args:
            result: AttributionResult to summarize

        Returns:
            Formatted string summary
        """
        lines = [
            f"Performance Attribution Summary",
            f"=" * 40,
            f"Total Return:     {result.total_return*100:+.2f}%",
            f"Benchmark Return: {result.benchmark_return*100:+.2f}%",
            f"Active Return:    {result.active_return*100:+.2f}%",
            f"",
            f"Decomposition ({result.method.value}):",
            f"  Allocation:     {result.allocation_effect*100:+.2f}%",
            f"  Selection:      {result.selection_effect*100:+.2f}%",
            f"  Interaction:    {result.interaction_effect*100:+.2f}%",
            f"  Residual:       {result.residual*100:+.2f}%",
        ]

        if result.factor_contributions:
            lines.append("")
            lines.append("Factor Contributions:")
            for fc in sorted(result.factor_contributions,
                           key=lambda x: abs(x.contribution), reverse=True):
                sig = "*" if fc.is_significant else ""
                lines.append(f"  {fc.name:15} {fc.contribution*100:+.2f}%{sig}")

        if result.sector_contributions:
            lines.append("")
            lines.append("Sector Contributions:")
            for sector, contrib in sorted(result.sector_contributions.items(),
                                         key=lambda x: abs(x[1]), reverse=True)[:5]:
                lines.append(f"  {sector:15} {contrib*100:+.2f}%")

        return "\n".join(lines)
