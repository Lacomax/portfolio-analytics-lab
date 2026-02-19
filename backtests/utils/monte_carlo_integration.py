"""
Monte Carlo Integration for Backtests
======================================
Integrates Monte Carlo risk analysis with backtest results.

Usage in backtest_production_v2.py:
    from backtests.utils.monte_carlo_integration import run_monte_carlo_analysis

    # After backtest completes
    mc_result = run_monte_carlo_analysis(trades, initial_capital=10000)

    print(f"VaR (95%): ${mc_result.var_95:.0f}")
    print(f"P(Loss): {mc_result.prob_loss:.1%}")
    print(f"P(Ruin): {mc_result.prob_ruin:.2%}")
"""

import logging
from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from src.montecarlo.simulator import (
    MonteCarloSimulator,
    SimulationConfig,
    SimulationMethod,
)

logger = logging.getLogger(__name__)


@dataclass
class MonteCarloBacktestResult:
    """Monte Carlo analysis results for backtest."""

    var_95: float  # Value at Risk (95%)
    cvar_95: float  # Conditional VaR (95%)
    prob_loss: float  # Probability of loss
    prob_ruin: float  # Probability of >50% drawdown
    return_ci_low: float  # 95% confidence interval (low)
    return_ci_high: float  # 95% confidence interval (high)
    median_return: float  # Median simulated return
    num_simulations: int  # Number of simulations run


def run_monte_carlo_analysis(
    trades: List[dict],
    initial_capital: float = 10000.0,
    num_simulations: int = 5000,
    confidence_level: float = 0.95,
) -> Optional[MonteCarloBacktestResult]:
    """
    Run Monte Carlo analysis on backtest trade results.

    Args:
        trades: List of trade dictionaries with 'pnl_pct' or 'pnl' and 'entry_value'
        initial_capital: Initial capital
        num_simulations: Number of MC simulations
        confidence_level: Confidence level for VaR/CVaR

    Returns:
        MonteCarloBacktestResult or None if not enough trades
    """
    if not trades or len(trades) < 10:
        logger.warning(f"Not enough trades for Monte Carlo ({len(trades)} < 10)")
        return None

    try:
        # Extract returns from trades
        returns = []
        for trade in trades:
            if "pnl_pct" in trade:
                returns.append(trade["pnl_pct"])
            elif "pnl" in trade and "entry_value" in trade:
                pnl_pct = (
                    trade["pnl"] / trade["entry_value"]
                    if trade["entry_value"] > 0
                    else 0
                )
                returns.append(pnl_pct)

        if not returns:
            logger.warning("Could not extract returns from trades")
            return None

        returns = np.array(returns)

        # Initialize simulator with historical returns
        config = SimulationConfig(
            num_simulations=num_simulations,
            time_horizon=len(trades),  # Simulate same number of trades
            confidence_level=confidence_level,
            method=SimulationMethod.HISTORICAL,
        )

        simulator = MonteCarloSimulator(config)
        simulator.fit(returns)

        # Run simulation
        result = simulator.simulate(
            initial_value=initial_capital, time_horizon=len(trades)
        )

        # Extract key metrics
        final_values = result.final_values
        returns_sim = (final_values - initial_capital) / initial_capital

        # Calculate probabilities
        prob_loss = np.sum(final_values < initial_capital) / len(final_values)
        prob_ruin = np.sum(final_values < initial_capital * 0.5) / len(final_values)

        # Confidence intervals
        return_ci_low = np.percentile(returns_sim, (1 - confidence_level) / 2 * 100)
        return_ci_high = np.percentile(returns_sim, (1 + confidence_level) / 2 * 100)

        # Median return
        median_return = np.median(returns_sim)

        return MonteCarloBacktestResult(
            var_95=result.risk_metrics.var,
            cvar_95=result.risk_metrics.cvar,
            prob_loss=prob_loss,
            prob_ruin=prob_ruin,
            return_ci_low=return_ci_low,
            return_ci_high=return_ci_high,
            median_return=median_return,
            num_simulations=num_simulations,
        )

    except Exception as e:
        logger.error(f"Monte Carlo analysis failed: {e}")
        import traceback

        traceback.print_exc()
        return None


def print_monte_carlo_summary(
    mc_result: MonteCarloBacktestResult, initial_capital: float = 10000
):
    """
    Print Monte Carlo analysis summary.

    Args:
        mc_result: Monte Carlo result
        initial_capital: Initial capital
    """
    print("\n" + "=" * 60)
    print(f"MONTE CARLO RISK ANALYSIS ({mc_result.num_simulations:,} simulations)")
    print("=" * 60)

    print("\nValue at Risk (95%):")
    print(
        f"  VaR:      ${mc_result.var_95:>10,.0f} ({mc_result.var_95/initial_capital:>6.1%})"
    )
    print(
        f"  CVaR:     ${mc_result.cvar_95:>10,.0f} ({mc_result.cvar_95/initial_capital:>6.1%})"
    )

    print("\nProbabilities:")
    print(f"  P(Loss):     {mc_result.prob_loss:>6.1%}")
    print(f"  P(Ruin):     {mc_result.prob_ruin:>6.2%} (>50% drawdown)")

    print("\nReturn Distribution:")
    print(f"  Median:      {mc_result.median_return:>6.1%}")
    print(
        f"  95% CI:      [{mc_result.return_ci_low:>6.1%}, {mc_result.return_ci_high:>6.1%}]"
    )

    # Risk assessment
    print("\nRisk Assessment:")
    if mc_result.prob_ruin < 0.01:
        print(f"  [OK] Low ruin risk ({mc_result.prob_ruin:.2%})")
    elif mc_result.prob_ruin < 0.05:
        print(f"  [WARN] Moderate ruin risk ({mc_result.prob_ruin:.2%})")
    else:
        print(f"  [ALERT] High ruin risk ({mc_result.prob_ruin:.1%})!")

    if mc_result.prob_loss < 0.30:
        print(f"  [OK] Low loss probability ({mc_result.prob_loss:.1%})")
    elif mc_result.prob_loss < 0.50:
        print(f"  [WARN] Moderate loss probability ({mc_result.prob_loss:.1%})")
    else:
        print(f"  [ALERT] High loss probability ({mc_result.prob_loss:.1%})!")


if __name__ == "__main__":
    # Example with synthetic trades
    print("Monte Carlo Integration Example\n" + "=" * 50)

    # Generate sample trades
    np.random.seed(42)
    trades = []

    for _i in range(100):
        entry_value = 1000
        pnl_pct = np.random.normal(0.02, 0.05)  # 2% mean, 5% std
        pnl = entry_value * pnl_pct

        trades.append({"entry_value": entry_value, "pnl": pnl, "pnl_pct": pnl_pct})

    # Run analysis
    mc_result = run_monte_carlo_analysis(
        trades, initial_capital=10000, num_simulations=5000
    )

    if mc_result:
        print_monte_carlo_summary(mc_result)
    else:
        print("Monte Carlo analysis failed")
