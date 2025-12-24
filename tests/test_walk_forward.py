#!/usr/bin/env python3
"""
WALK-FORWARD VALIDATION
=======================
Comprehensive walk-forward analysis for strategy validation

Walk-forward analysis:
1. Split data into training and testing periods
2. Optimize on training period
3. Test on out-of-sample test period
4. Roll forward and repeat
5. Analyze consistency of results

This prevents overfitting and validates strategy robustness.
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
try:
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

try:
    import seaborn as sns
    HAS_SEABORN = True
except ImportError:
    HAS_SEABORN = False


@dataclass
class WalkForwardConfig:
    """Configuration for walk-forward analysis"""
    train_period_days: int = 180  # 6 months training
    test_period_days: int = 60  # 2 months testing
    step_days: int = 30  # Roll forward by 1 month
    min_trades_required: int = 20  # Minimum trades per period
    optimization_method: str = "improved_genetic"  # Optimization method to use


class WalkForwardAnalyzer:
    """
    Walk-forward analysis for strategy validation

    Prevents overfitting by testing on unseen data
    """

    def __init__(self, data: pd.DataFrame, config: WalkForwardConfig = None):
        """
        Initialize walk-forward analyzer

        Args:
            data: DataFrame with OHLC data and timestamps
            config: Walk-forward configuration
        """
        self.data = data
        self.config = config or WalkForwardConfig()
        self.results: List[Dict] = []

    def run_analysis(
        self,
        strategy_func,
        parameter_space: Dict,
        fitness_func
    ) -> Dict:
        """
        Run complete walk-forward analysis

        Args:
            strategy_func: Function that runs strategy with given parameters
            parameter_space: Parameter ranges to optimize
            fitness_func: Function to evaluate strategy performance

        Returns:
            Analysis results dictionary
        """
        print("\n" + "="*70)
        print("WALK-FORWARD ANALYSIS")
        print("="*70)
        print(f"Training period: {self.config.train_period_days} days")
        print(f"Testing period: {self.config.test_period_days} days")
        print(f"Step size: {self.config.step_days} days")
        print("="*70)

        # Generate walk-forward windows
        windows = self._generate_windows()
        print(f"\nGenerated {len(windows)} walk-forward windows")

        # Process each window
        for i, (train_start, train_end, test_start, test_end) in enumerate(windows, 1):
            print(f"\n{'='*70}")
            print(f"Window {i}/{len(windows)}")
            print(f"Train: {train_start} to {train_end}")
            print(f"Test:  {test_start} to {test_end}")
            print(f"{'='*70}")

            # Split data
            train_data = self.data[
                (self.data.index >= train_start) &
                (self.data.index <= train_end)
            ]
            test_data = self.data[
                (self.data.index >= test_start) &
                (self.data.index <= test_end)
            ]

            print(f"Train bars: {len(train_data):,} | Test bars: {len(test_data):,}")

            # Optimize on training data
            print(f"\n🔬 Optimizing on training period...")
            best_params = self._optimize(
                train_data,
                parameter_space,
                strategy_func,
                fitness_func
            )

            # Evaluate on training data (in-sample)
            print(f"\n📊 In-sample performance:")
            train_results = strategy_func(train_data, best_params)
            train_metrics = fitness_func(train_results)
            self._print_metrics(train_metrics)

            # Test on out-of-sample data
            print(f"\n📊 Out-of-sample performance:")
            test_results = strategy_func(test_data, best_params)
            test_metrics = fitness_func(test_results)
            self._print_metrics(test_metrics)

            # Check minimum trades
            if test_metrics.get('num_trades', 0) < self.config.min_trades_required:
                print(f"⚠️ Warning: Only {test_metrics['num_trades']} trades in test period")

            # Store results
            self.results.append({
                'window': i,
                'train_start': train_start,
                'train_end': train_end,
                'test_start': test_start,
                'test_end': test_end,
                'best_params': best_params,
                'train_metrics': train_metrics,
                'test_metrics': test_metrics,
                'degradation': self._calculate_degradation(train_metrics, test_metrics)
            })

        # Aggregate results
        aggregate_results = self._aggregate_results()

        print("\n" + "="*70)
        print("WALK-FORWARD ANALYSIS COMPLETE")
        print("="*70)
        self._print_aggregate_results(aggregate_results)

        return {
            'windows': self.results,
            'aggregate': aggregate_results,
            'config': self.config.__dict__
        }

    def _generate_windows(self) -> List[Tuple]:
        """
        Generate walk-forward windows

        Returns:
            List of (train_start, train_end, test_start, test_end) tuples
        """
        windows = []
        start_date = self.data.index[0]
        end_date = self.data.index[-1]

        current_date = start_date

        while True:
            # Training period
            train_start = current_date
            train_end = train_start + timedelta(days=self.config.train_period_days)

            # Test period
            test_start = train_end + timedelta(days=1)
            test_end = test_start + timedelta(days=self.config.test_period_days)

            # Check if we have enough data
            if test_end > end_date:
                break

            windows.append((train_start, train_end, test_start, test_end))

            # Roll forward
            current_date += timedelta(days=self.config.step_days)

        return windows

    def _optimize(
        self,
        data: pd.DataFrame,
        parameter_space: Dict,
        strategy_func,
        fitness_func
    ) -> Dict:
        """
        Optimize parameters on training data

        Args:
            data: Training data
            parameter_space: Parameters to optimize
            strategy_func: Strategy function
            fitness_func: Fitness function

        Returns:
            Best parameters
        """
        # This would integrate with optimization module
        # For now, return middle of parameter space
        best_params = {}
        for param_name, (min_val, max_val) in parameter_space.items():
            if isinstance(min_val, int) and isinstance(max_val, int):
                best_params[param_name] = (min_val + max_val) // 2
            else:
                best_params[param_name] = (min_val + max_val) / 2

        return best_params

    def _calculate_degradation(
        self,
        train_metrics: Dict,
        test_metrics: Dict
    ) -> Dict:
        """
        Calculate performance degradation from train to test

        Args:
            train_metrics: Training metrics
            test_metrics: Testing metrics

        Returns:
            Degradation dictionary
        """
        degradation = {}

        for key in ['return', 'sharpe', 'profit_factor', 'win_rate']:
            if key in train_metrics and key in test_metrics:
                train_val = train_metrics[key]
                test_val = test_metrics[key]

                if train_val != 0:
                    degradation[key] = ((test_val - train_val) / abs(train_val)) * 100
                else:
                    degradation[key] = 0.0

        return degradation

    def _aggregate_results(self) -> Dict:
        """
        Aggregate results across all windows

        Returns:
            Aggregate statistics
        """
        if not self.results:
            return {}

        # Extract test metrics from all windows
        test_returns = [w['test_metrics'].get('return', 0) for w in self.results]
        test_sharpes = [w['test_metrics'].get('sharpe', 0) for w in self.results]
        test_win_rates = [w['test_metrics'].get('win_rate', 0) for w in self.results]
        test_trades = [w['test_metrics'].get('num_trades', 0) for w in self.results]

        # Calculate degradations
        return_degrad = [w['degradation'].get('return', 0) for w in self.results]
        sharpe_degrad = [w['degradation'].get('sharpe', 0) for w in self.results]

        # Count profitable windows
        profitable_windows = sum(1 for r in test_returns if r > 0)

        return {
            'num_windows': len(self.results),
            'profitable_windows': profitable_windows,
            'profitability_rate': profitable_windows / len(self.results),
            'avg_return': np.mean(test_returns),
            'std_return': np.std(test_returns),
            'min_return': np.min(test_returns),
            'max_return': np.max(test_returns),
            'avg_sharpe': np.mean(test_sharpes),
            'std_sharpe': np.std(test_sharpes),
            'avg_win_rate': np.mean(test_win_rates),
            'avg_trades_per_window': np.mean(test_trades),
            'total_trades': sum(test_trades),
            'avg_return_degradation': np.mean(return_degrad),
            'avg_sharpe_degradation': np.mean(sharpe_degrad),
            'consistency_score': self._calculate_consistency_score()
        }

    def _calculate_consistency_score(self) -> float:
        """
        Calculate strategy consistency score (0-100)

        Based on:
        - Profitability across windows
        - Low degradation
        - Stable Sharpe ratio
        """
        if not self.results:
            return 0.0

        # Profitability rate (0-40 points)
        test_returns = [w['test_metrics'].get('return', 0) for w in self.results]
        profitable_rate = sum(1 for r in test_returns if r > 0) / len(test_returns)
        profitability_score = profitable_rate * 40

        # Low degradation (0-30 points)
        return_degrad = [abs(w['degradation'].get('return', 0)) for w in self.results]
        avg_degrad = np.mean(return_degrad)
        degradation_score = max(0, 30 - (avg_degrad / 2))  # Lower is better

        # Stable Sharpe (0-30 points)
        test_sharpes = [w['test_metrics'].get('sharpe', 0) for w in self.results]
        sharpe_std = np.std(test_sharpes)
        stability_score = max(0, 30 - (sharpe_std * 10))  # Lower std is better

        return profitability_score + degradation_score + stability_score

    def _print_metrics(self, metrics: Dict):
        """Print metrics nicely"""
        for key, value in metrics.items():
            if isinstance(value, float):
                print(f"   {key:20} {value:>12.4f}")
            else:
                print(f"   {key:20} {value:>12}")

    def _print_aggregate_results(self, results: Dict):
        """Print aggregate results"""
        print(f"\n📊 AGGREGATE RESULTS ({results['num_windows']} windows)")
        print("-" * 70)
        print(f"   Profitable windows:    {results['profitable_windows']}/{results['num_windows']} ({results['profitability_rate']:.1%})")
        print(f"   Average return:        {results['avg_return']:.2%} ± {results['std_return']:.2%}")
        print(f"   Return range:          {results['min_return']:.2%} to {results['max_return']:.2%}")
        print(f"   Average Sharpe:        {results['avg_sharpe']:.2f} ± {results['std_sharpe']:.2f}")
        print(f"   Average win rate:      {results['avg_win_rate']:.1%}")
        print(f"   Total trades:          {results['total_trades']}")
        print(f"   Avg trades/window:     {results['avg_trades_per_window']:.1f}")
        print(f"\n⚠️ DEGRADATION (Train → Test)")
        print(f"   Return degradation:    {results['avg_return_degradation']:+.1f}%")
        print(f"   Sharpe degradation:    {results['avg_sharpe_degradation']:+.1f}%")
        print(f"\n🎯 CONSISTENCY SCORE:     {results['consistency_score']:.1f}/100")

        # Interpretation
        score = results['consistency_score']
        if score >= 80:
            interpretation = "🏆 EXCELLENT - Strategy is robust and consistent"
        elif score >= 60:
            interpretation = "✅ GOOD - Strategy is reliable with minor inconsistencies"
        elif score >= 40:
            interpretation = "⚠️ FAIR - Strategy shows some inconsistency"
        else:
            interpretation = "❌ POOR - Strategy is not reliable, likely overfit"

        print(f"   {interpretation}")

    def plot_results(self, save_path: Optional[str] = None):
        """
        Plot walk-forward analysis results

        Args:
            save_path: Path to save plot
        """
        if not HAS_MATPLOTLIB:
            print("matplotlib not available for plotting")
            return

        if not self.results:
            print("No results to plot")
            return

        fig, axes = plt.subplots(2, 2, figsize=(15, 10))

        # Extract data
        windows = [r['window'] for r in self.results]
        train_returns = [r['train_metrics'].get('return', 0) * 100 for r in self.results]
        test_returns = [r['test_metrics'].get('return', 0) * 100 for r in self.results]
        train_sharpes = [r['train_metrics'].get('sharpe', 0) for r in self.results]
        test_sharpes = [r['test_metrics'].get('sharpe', 0) for r in self.results]

        # Plot 1: Returns
        axes[0, 0].plot(windows, train_returns, 'o-', label='In-Sample', color='blue')
        axes[0, 0].plot(windows, test_returns, 's-', label='Out-of-Sample', color='red')
        axes[0, 0].axhline(y=0, color='black', linestyle='--', alpha=0.3)
        axes[0, 0].set_xlabel('Window')
        axes[0, 0].set_ylabel('Return (%)')
        axes[0, 0].set_title('Returns: In-Sample vs Out-of-Sample')
        axes[0, 0].legend()
        axes[0, 0].grid(True, alpha=0.3)

        # Plot 2: Sharpe Ratios
        axes[0, 1].plot(windows, train_sharpes, 'o-', label='In-Sample', color='blue')
        axes[0, 1].plot(windows, test_sharpes, 's-', label='Out-of-Sample', color='red')
        axes[0, 1].axhline(y=1.0, color='green', linestyle='--', alpha=0.3, label='Good (>1.0)')
        axes[0, 1].set_xlabel('Window')
        axes[0, 1].set_ylabel('Sharpe Ratio')
        axes[0, 1].set_title('Sharpe Ratio: In-Sample vs Out-of-Sample')
        axes[0, 1].legend()
        axes[0, 1].grid(True, alpha=0.3)

        # Plot 3: Degradation
        return_degrad = [r['degradation'].get('return', 0) for r in self.results]
        sharpe_degrad = [r['degradation'].get('sharpe', 0) for r in self.results]

        axes[1, 0].bar(windows, return_degrad, alpha=0.7, label='Return')
        axes[1, 0].bar(windows, sharpe_degrad, alpha=0.7, label='Sharpe')
        axes[1, 0].axhline(y=0, color='black', linestyle='-', linewidth=0.8)
        axes[1, 0].set_xlabel('Window')
        axes[1, 0].set_ylabel('Degradation (%)')
        axes[1, 0].set_title('Performance Degradation (In → Out)')
        axes[1, 0].legend()
        axes[1, 0].grid(True, alpha=0.3)

        # Plot 4: Cumulative Returns
        cumulative_test = np.cumsum(test_returns)
        axes[1, 1].plot(windows, cumulative_test, 'o-', color='red', linewidth=2)
        axes[1, 1].fill_between(windows, 0, cumulative_test, alpha=0.3, color='red')
        axes[1, 1].axhline(y=0, color='black', linestyle='--', alpha=0.3)
        axes[1, 1].set_xlabel('Window')
        axes[1, 1].set_ylabel('Cumulative Return (%)')
        axes[1, 1].set_title('Cumulative Out-of-Sample Returns')
        axes[1, 1].grid(True, alpha=0.3)

        plt.tight_layout()

        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
            print(f"💾 Plot saved to: {save_path}")
        else:
            plt.show()

    def save_results(self, filepath: str):
        """Save walk-forward results to JSON"""
        output = {
            'config': self.config.__dict__,
            'windows': self.results,
            'aggregate': self._aggregate_results() if self.results else {},
            'timestamp': datetime.now().isoformat()
        }

        with open(filepath, 'w') as f:
            json.dump(output, f, indent=2, default=str)

        print(f"💾 Results saved to: {filepath}")


if __name__ == "__main__":
    # Example usage
    print("="*70)
    print("Walk-Forward Analysis Example")
    print("="*70)

    # Generate sample data
    dates = pd.date_range('2020-01-01', '2023-12-31', freq='1h')
    data = pd.DataFrame({
        'open': np.random.uniform(100, 110, len(dates)),
        'high': np.random.uniform(100, 110, len(dates)),
        'low': np.random.uniform(100, 110, len(dates)),
        'close': np.random.uniform(100, 110, len(dates)),
        'volume': np.random.uniform(1000, 5000, len(dates))
    }, index=dates)

    # Configure
    config = WalkForwardConfig(
        train_period_days=180,
        test_period_days=60,
        step_days=30
    )

    # Create analyzer
    analyzer = WalkForwardAnalyzer(data, config)

    # Define dummy strategy and fitness
    def dummy_strategy(data, params):
        return {'returns': np.random.normal(0.001, 0.02, 100)}

    def dummy_fitness(results):
        returns = results['returns']
        return {
            'return': np.mean(returns),
            'sharpe': np.mean(returns) / np.std(returns) if np.std(returns) > 0 else 0,
            'num_trades': len(returns),
            'win_rate': (returns > 0).sum() / len(returns)
        }

    # Run analysis
    param_space = {'param1': (0, 10), 'param2': (0, 100)}
    results = analyzer.run_analysis(dummy_strategy, param_space, dummy_fitness)

    # Save results
    analyzer.save_results("walk_forward_results.json")

    print("\n✅ Walk-forward analysis complete")
