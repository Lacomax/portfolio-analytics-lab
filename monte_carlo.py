#!/usr/bin/env python3
"""
Monte Carlo Risk Simulator
==========================
Answers the most critical question: What's my probability of ruin?

Uses your actual trade history to run thousands of simulations
with randomized trade order to understand:
- Probability of hitting your profit target
- Probability of hitting your max drawdown limit (ruin)
- Expected range of outcomes
- Optimal position sizing
- Risk of consecutive losses

This is what professional traders use to size positions and
understand their true edge.

Usage:
    python monte_carlo.py                    # Run simulation
    python monte_carlo.py --simulations 10000  # More simulations
    python monte_carlo.py --target 50        # 50% profit target
    python monte_carlo.py --ruin 25          # 25% drawdown = ruin
    python monte_carlo.py --trades 100       # Project 100 future trades
    python monte_carlo.py --sizing           # Find optimal position size
"""

import argparse
import json
import random
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class SimulationResult:
    """Result of a single simulation run."""
    final_equity: float
    max_drawdown: float
    max_runup: float
    hit_target: bool
    hit_ruin: bool
    peak_equity: float
    lowest_equity: float
    num_trades: int


@dataclass
class MonteCarloAnalysis:
    """Complete Monte Carlo analysis results."""
    # Inputs
    num_simulations: int
    trades_per_sim: int
    starting_capital: float
    target_pct: float
    ruin_pct: float

    # Historical data
    historical_trades: int
    historical_win_rate: float
    historical_avg_win: float
    historical_avg_loss: float
    historical_expectancy: float

    # Probability outcomes
    prob_profit: float
    prob_target: float
    prob_ruin: float

    # Distribution of outcomes
    median_return: float
    mean_return: float
    std_return: float
    percentile_5: float
    percentile_25: float
    percentile_75: float
    percentile_95: float
    worst_case: float
    best_case: float

    # Risk metrics
    avg_max_drawdown: float
    worst_drawdown: float
    max_consecutive_losses: int

    # Recommendations
    recommendations: List[str]


class MonteCarloSimulator:
    """Monte Carlo simulation for trading risk analysis."""

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.data_dir = self.project_dir / "data"
        self.paper_db = self.data_dir / "paper_trading.db"
        self.signals_db = self.data_dir / "signals.db"

    def get_historical_trades(self) -> List[Dict]:
        """Get historical trade data from paper trading."""
        trades = []

        if not self.paper_db.exists():
            return trades

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                    ORDER BY exit_time
                """).fetchall()

                trades = [dict(row) for row in rows]

        except Exception as e:
            print(f"Error reading trades: {e}")

        return trades

    def calculate_trade_returns(self, trades: List[Dict]) -> List[float]:
        """Calculate percentage returns for each trade."""
        returns = []

        for trade in trades:
            entry = trade.get('entry_price', 0) or 0
            exit_price = trade.get('exit_price', 0)

            if not exit_price:
                # Use P&L if available
                pnl = trade.get('pnl', 0) or 0
                shares = trade.get('shares', 1) or 1
                if entry > 0:
                    exit_price = entry + (pnl / shares)
                else:
                    continue

            if entry > 0:
                direction = trade.get('direction', 'long')
                if direction == 'long':
                    ret = (exit_price - entry) / entry * 100
                else:
                    ret = (entry - exit_price) / entry * 100
                returns.append(ret)

        return returns

    def run_single_simulation(
        self,
        returns: List[float],
        num_trades: int,
        starting_capital: float,
        target_pct: float,
        ruin_pct: float
    ) -> SimulationResult:
        """Run a single simulation with randomized trade order."""
        equity = starting_capital
        peak_equity = starting_capital
        lowest_equity = starting_capital
        max_drawdown = 0
        max_runup = 0

        target_equity = starting_capital * (1 + target_pct / 100)
        ruin_equity = starting_capital * (1 - ruin_pct / 100)

        hit_target = False
        hit_ruin = False

        for _ in range(num_trades):
            # Random sample from historical returns
            ret = random.choice(returns)

            # Apply return
            equity = equity * (1 + ret / 100)

            # Track peaks and troughs
            if equity > peak_equity:
                peak_equity = equity
            if equity < lowest_equity:
                lowest_equity = equity

            # Calculate drawdown from peak
            drawdown = (peak_equity - equity) / peak_equity * 100
            if drawdown > max_drawdown:
                max_drawdown = drawdown

            # Calculate runup from trough
            runup = (equity - lowest_equity) / lowest_equity * 100 if lowest_equity > 0 else 0
            if runup > max_runup:
                max_runup = runup

            # Check target and ruin
            if equity >= target_equity:
                hit_target = True
            if equity <= ruin_equity:
                hit_ruin = True
                break  # Stop if ruined

        return SimulationResult(
            final_equity=equity,
            max_drawdown=max_drawdown,
            max_runup=max_runup,
            hit_target=hit_target,
            hit_ruin=hit_ruin,
            peak_equity=peak_equity,
            lowest_equity=lowest_equity,
            num_trades=num_trades
        )

    def run_monte_carlo(
        self,
        num_simulations: int = 5000,
        trades_per_sim: int = 100,
        starting_capital: float = 10000,
        target_pct: float = 50.0,
        ruin_pct: float = 20.0
    ) -> Optional[MonteCarloAnalysis]:
        """Run full Monte Carlo simulation."""

        # Get historical trades
        trades = self.get_historical_trades()

        if len(trades) < 10:
            print(f"Need at least 10 historical trades for simulation.")
            print(f"Currently have: {len(trades)} trades")
            print("Run paper trading first: python paper_trader.py --auto")
            return None

        # Calculate returns
        returns = self.calculate_trade_returns(trades)

        if len(returns) < 10:
            print("Not enough valid trade data for simulation")
            return None

        # Historical statistics
        wins = [r for r in returns if r > 0]
        losses = [r for r in returns if r <= 0]

        win_rate = len(wins) / len(returns) * 100 if returns else 0
        avg_win = statistics.mean(wins) if wins else 0
        avg_loss = abs(statistics.mean(losses)) if losses else 0

        # Expectancy per trade
        expectancy = (win_rate / 100 * avg_win) - ((100 - win_rate) / 100 * avg_loss)

        print(f"\nRunning {num_simulations:,} Monte Carlo simulations...")
        print(f"Based on {len(returns)} historical trades")
        print(f"Projecting {trades_per_sim} future trades each\n")

        # Run simulations
        results: List[SimulationResult] = []

        for i in range(num_simulations):
            if (i + 1) % 1000 == 0:
                print(f"  Progress: {i + 1:,}/{num_simulations:,}")

            result = self.run_single_simulation(
                returns=returns,
                num_trades=trades_per_sim,
                starting_capital=starting_capital,
                target_pct=target_pct,
                ruin_pct=ruin_pct
            )
            results.append(result)

        # Analyze results
        final_equities = [r.final_equity for r in results]
        final_returns = [(e - starting_capital) / starting_capital * 100 for e in final_equities]
        max_drawdowns = [r.max_drawdown for r in results]

        # Probabilities
        prob_profit = len([e for e in final_equities if e > starting_capital]) / len(results) * 100
        prob_target = len([r for r in results if r.hit_target]) / len(results) * 100
        prob_ruin = len([r for r in results if r.hit_ruin]) / len(results) * 100

        # Distribution
        sorted_returns = sorted(final_returns)
        n = len(sorted_returns)

        # Calculate consecutive losses from original data
        max_consecutive = 0
        current_streak = 0
        for r in returns:
            if r <= 0:
                current_streak += 1
                max_consecutive = max(max_consecutive, current_streak)
            else:
                current_streak = 0

        # Recommendations
        recommendations = []

        if prob_ruin > 10:
            recommendations.append(
                f"HIGH RISK: {prob_ruin:.1f}% chance of {ruin_pct}% drawdown. "
                "Reduce position sizes."
            )

        if prob_ruin > 25:
            recommendations.append(
                "DANGER: Strategy has >25% ruin probability. "
                "Do NOT trade live until this improves."
            )

        if prob_target > 50:
            recommendations.append(
                f"GOOD: {prob_target:.1f}% chance of reaching {target_pct}% target."
            )

        if expectancy <= 0:
            recommendations.append(
                "WARNING: Negative expectancy. Strategy loses money on average."
            )
        elif expectancy < 0.5:
            recommendations.append(
                f"MARGINAL: Expectancy {expectancy:.2f}% per trade. Aim for 0.5%+ for robust edge."
            )
        else:
            recommendations.append(
                f"SOLID: Expectancy {expectancy:.2f}% per trade indicates a real edge."
            )

        if win_rate < 50 and avg_win < avg_loss * 1.5:
            recommendations.append(
                "ISSUE: Low win rate without compensating larger wins. "
                "Either improve accuracy or increase R:R."
            )

        if max_consecutive >= 5:
            recommendations.append(
                f"PSYCHOLOGY: Historical {max_consecutive} consecutive losses. "
                "Prepare mentally for losing streaks."
            )

        if statistics.stdev(final_returns) > 50:
            recommendations.append(
                "HIGH VARIANCE: Outcomes vary widely. Consider smaller position sizes for smoother equity curve."
            )

        return MonteCarloAnalysis(
            num_simulations=num_simulations,
            trades_per_sim=trades_per_sim,
            starting_capital=starting_capital,
            target_pct=target_pct,
            ruin_pct=ruin_pct,
            historical_trades=len(returns),
            historical_win_rate=win_rate,
            historical_avg_win=avg_win,
            historical_avg_loss=avg_loss,
            historical_expectancy=expectancy,
            prob_profit=prob_profit,
            prob_target=prob_target,
            prob_ruin=prob_ruin,
            median_return=sorted_returns[n // 2],
            mean_return=statistics.mean(final_returns),
            std_return=statistics.stdev(final_returns),
            percentile_5=sorted_returns[int(n * 0.05)],
            percentile_25=sorted_returns[int(n * 0.25)],
            percentile_75=sorted_returns[int(n * 0.75)],
            percentile_95=sorted_returns[int(n * 0.95)],
            worst_case=min(final_returns),
            best_case=max(final_returns),
            avg_max_drawdown=statistics.mean(max_drawdowns),
            worst_drawdown=max(max_drawdowns),
            max_consecutive_losses=max_consecutive,
            recommendations=recommendations
        )

    def find_optimal_sizing(
        self,
        num_simulations: int = 2000,
        trades_per_sim: int = 100,
        starting_capital: float = 10000,
        ruin_pct: float = 20.0
    ) -> Dict:
        """Find optimal position size by testing different risk levels."""

        trades = self.get_historical_trades()
        if len(trades) < 10:
            return {}

        base_returns = self.calculate_trade_returns(trades)
        if len(base_returns) < 10:
            return {}

        print("\nFinding optimal position size...")
        print("Testing different risk percentages...\n")

        # Test different position sizes (as multiplier of base returns)
        size_multipliers = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
        results = []

        for mult in size_multipliers:
            # Scale returns by multiplier
            scaled_returns = [r * mult for r in base_returns]

            # Run simulation
            sim_results = []
            for _ in range(num_simulations):
                result = self.run_single_simulation(
                    returns=scaled_returns,
                    num_trades=trades_per_sim,
                    starting_capital=starting_capital,
                    target_pct=50.0,
                    ruin_pct=ruin_pct
                )
                sim_results.append(result)

            final_returns = [(r.final_equity - starting_capital) / starting_capital * 100
                           for r in sim_results]

            prob_ruin = len([r for r in sim_results if r.hit_ruin]) / len(sim_results) * 100
            mean_return = statistics.mean(final_returns)
            sharpe = mean_return / statistics.stdev(final_returns) if statistics.stdev(final_returns) > 0 else 0

            # Risk-adjusted score (maximize return while keeping ruin probability low)
            if prob_ruin > 25:
                score = -999  # Unacceptable risk
            else:
                score = mean_return * (1 - prob_ruin / 100) * (1 + sharpe)

            results.append({
                'multiplier': mult,
                'mean_return': mean_return,
                'prob_ruin': prob_ruin,
                'sharpe': sharpe,
                'score': score
            })

            print(f"  {mult:.2f}x size: Return {mean_return:+.1f}%, Ruin {prob_ruin:.1f}%, Score {score:.1f}")

        # Find optimal
        best = max(results, key=lambda x: x['score'])

        return {
            'optimal_multiplier': best['multiplier'],
            'expected_return': best['mean_return'],
            'ruin_probability': best['prob_ruin'],
            'all_results': results,
            'recommendation': f"Use {best['multiplier']:.0%} of your current position size for optimal risk-adjusted returns"
        }

    def print_analysis(self, analysis: MonteCarloAnalysis):
        """Print Monte Carlo analysis results."""
        print("\n" + "=" * 70)
        print("  MONTE CARLO RISK ANALYSIS")
        print("=" * 70)

        print(f"\n  SIMULATION PARAMETERS:")
        print("-" * 70)
        print(f"  Simulations:        {analysis.num_simulations:,}")
        print(f"  Trades per Sim:     {analysis.trades_per_sim}")
        print(f"  Starting Capital:   ${analysis.starting_capital:,.2f}")
        print(f"  Target:             +{analysis.target_pct:.0f}%")
        print(f"  Ruin Threshold:     -{analysis.ruin_pct:.0f}%")

        print(f"\n  HISTORICAL PERFORMANCE:")
        print("-" * 70)
        print(f"  Trades Analyzed:    {analysis.historical_trades}")
        print(f"  Win Rate:           {analysis.historical_win_rate:.1f}%")
        print(f"  Avg Win:            +{analysis.historical_avg_win:.2f}%")
        print(f"  Avg Loss:           -{analysis.historical_avg_loss:.2f}%")
        print(f"  Expectancy:         {analysis.historical_expectancy:+.2f}% per trade")
        print(f"  Max Losing Streak:  {analysis.max_consecutive_losses} trades")

        print(f"\n  PROBABILITY ANALYSIS:")
        print("-" * 70)

        # Visual probability bars
        def prob_bar(pct, width=30):
            filled = int(pct / 100 * width)
            return "[" + "#" * filled + " " * (width - filled) + "]"

        print(f"  P(Profit):          {analysis.prob_profit:5.1f}% {prob_bar(analysis.prob_profit)}")
        print(f"  P(+{analysis.target_pct:.0f}% Target):    {analysis.prob_target:5.1f}% {prob_bar(analysis.prob_target)}")
        print(f"  P(Ruin -{analysis.ruin_pct:.0f}%):     {analysis.prob_ruin:5.1f}% {prob_bar(analysis.prob_ruin)}")

        print(f"\n  RETURN DISTRIBUTION (after {analysis.trades_per_sim} trades):")
        print("-" * 70)
        print(f"  Worst Case (0%):    {analysis.worst_case:+.1f}%")
        print(f"  5th Percentile:     {analysis.percentile_5:+.1f}%")
        print(f"  25th Percentile:    {analysis.percentile_25:+.1f}%")
        print(f"  Median (50th):      {analysis.median_return:+.1f}%")
        print(f"  75th Percentile:    {analysis.percentile_75:+.1f}%")
        print(f"  95th Percentile:    {analysis.percentile_95:+.1f}%")
        print(f"  Best Case (100%):   {analysis.best_case:+.1f}%")

        print(f"\n  Mean Return:        {analysis.mean_return:+.1f}% +/- {analysis.std_return:.1f}%")

        print(f"\n  DRAWDOWN ANALYSIS:")
        print("-" * 70)
        print(f"  Average Max DD:     {analysis.avg_max_drawdown:.1f}%")
        print(f"  Worst Max DD:       {analysis.worst_drawdown:.1f}%")

        print(f"\n  RECOMMENDATIONS:")
        print("-" * 70)
        for i, rec in enumerate(analysis.recommendations, 1):
            print(f"  {i}. {rec}")

        # Overall assessment
        print(f"\n  OVERALL ASSESSMENT:")
        print("-" * 70)

        if analysis.prob_ruin > 25:
            print("  [XX] HIGH RISK - Strategy not ready for live trading")
        elif analysis.prob_ruin > 10:
            print("  [!!] MODERATE RISK - Reduce position sizes before going live")
        elif analysis.prob_ruin > 5:
            print("  [~~] ACCEPTABLE RISK - Proceed with caution")
        else:
            print("  [OK] LOW RISK - Strategy appears robust")

        if analysis.prob_target > 50 and analysis.prob_ruin < 10:
            print("  [OK] FAVORABLE ODDS - Good probability of reaching target")

        print("\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(description='Monte Carlo risk simulation')
    parser.add_argument('--simulations', '-s', type=int, default=5000,
                        help='Number of simulations (default: 5000)')
    parser.add_argument('--trades', '-t', type=int, default=100,
                        help='Trades per simulation (default: 100)')
    parser.add_argument('--capital', '-c', type=float, default=10000,
                        help='Starting capital (default: $10,000)')
    parser.add_argument('--target', type=float, default=50,
                        help='Profit target %% (default: 50)')
    parser.add_argument('--ruin', '-r', type=float, default=20,
                        help='Ruin threshold %% (default: 20)')
    parser.add_argument('--sizing', action='store_true',
                        help='Find optimal position size')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    sim = MonteCarloSimulator()

    if args.sizing:
        result = sim.find_optimal_sizing(
            num_simulations=args.simulations,
            trades_per_sim=args.trades,
            starting_capital=args.capital,
            ruin_pct=args.ruin
        )

        if result:
            print("\n" + "=" * 70)
            print("  OPTIMAL POSITION SIZING")
            print("=" * 70)
            print(f"\n  {result['recommendation']}")
            print(f"\n  Expected Return: {result['expected_return']:+.1f}%")
            print(f"  Ruin Probability: {result['ruin_probability']:.1f}%")
            print("=" * 70)
        return

    analysis = sim.run_monte_carlo(
        num_simulations=args.simulations,
        trades_per_sim=args.trades,
        starting_capital=args.capital,
        target_pct=args.target,
        ruin_pct=args.ruin
    )

    if analysis:
        if args.json:
            print(json.dumps({
                'parameters': {
                    'simulations': analysis.num_simulations,
                    'trades_per_sim': analysis.trades_per_sim,
                    'starting_capital': analysis.starting_capital,
                    'target_pct': analysis.target_pct,
                    'ruin_pct': analysis.ruin_pct
                },
                'historical': {
                    'trades': analysis.historical_trades,
                    'win_rate': analysis.historical_win_rate,
                    'avg_win': analysis.historical_avg_win,
                    'avg_loss': analysis.historical_avg_loss,
                    'expectancy': analysis.historical_expectancy
                },
                'probabilities': {
                    'profit': analysis.prob_profit,
                    'target': analysis.prob_target,
                    'ruin': analysis.prob_ruin
                },
                'distribution': {
                    'median': analysis.median_return,
                    'mean': analysis.mean_return,
                    'std': analysis.std_return,
                    'p5': analysis.percentile_5,
                    'p25': analysis.percentile_25,
                    'p75': analysis.percentile_75,
                    'p95': analysis.percentile_95,
                    'worst': analysis.worst_case,
                    'best': analysis.best_case
                },
                'drawdown': {
                    'average': analysis.avg_max_drawdown,
                    'worst': analysis.worst_drawdown
                },
                'recommendations': analysis.recommendations
            }, indent=2))
        else:
            sim.print_analysis(analysis)


if __name__ == '__main__':
    main()
