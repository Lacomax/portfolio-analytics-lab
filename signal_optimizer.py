#!/usr/bin/env python3
"""
Signal Parameter Optimizer
==========================
Finds optimal trading parameters through systematic backtesting.
This is what professional quants do before deploying capital.

Optimizes:
- Entry score thresholds (when to enter)
- Stop loss percentages (when to cut losses)
- Target percentages (when to take profit)
- Trailing stop activation (when to protect gains)
- Position sizing (how much to risk)

Usage:
    python signal_optimizer.py                    # Full optimization
    python signal_optimizer.py --symbol SPY       # Single symbol
    python signal_optimizer.py --quick            # Quick mode (fewer combinations)
    python signal_optimizer.py --param stops      # Optimize specific parameter
    python signal_optimizer.py --apply            # Apply best params to config
"""

import argparse
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
import statistics

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


@dataclass
class BacktestResult:
    """Result of a single backtest run."""
    params: Dict[str, Any]
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    profit_factor: float
    max_drawdown: float
    sharpe_ratio: float
    avg_win: float
    avg_loss: float
    expectancy: float  # Expected $ per trade
    score: float  # Overall optimization score


@dataclass
class OptimizationResult:
    """Complete optimization results."""
    best_params: Dict[str, Any]
    best_score: float
    all_results: List[BacktestResult]
    improvement_vs_default: float
    recommendations: List[str]


class SignalOptimizer:
    """Optimizes trading parameters for maximum risk-adjusted returns."""

    # Default parameter ranges to test
    PARAM_RANGES = {
        'entry_threshold': [25, 30, 35, 40, 45, 50],
        'stop_loss_pct': [3.0, 5.0, 7.0, 8.0, 10.0],
        'target_pct': [8.0, 10.0, 12.0, 15.0, 20.0],
        'trailing_activation': [1.5, 2.0, 3.0, 4.0],
        'trailing_distance': [2.0, 3.0, 4.0, 5.0],
        'position_size_pct': [10.0, 15.0, 20.0, 25.0],
    }

    # Quick mode uses fewer combinations
    QUICK_RANGES = {
        'entry_threshold': [30, 40, 50],
        'stop_loss_pct': [5.0, 8.0],
        'target_pct': [10.0, 15.0],
        'trailing_activation': [2.0, 3.0],
        'trailing_distance': [3.0],
        'position_size_pct': [15.0, 20.0],
    }

    # Current defaults
    DEFAULTS = {
        'entry_threshold': 40,
        'stop_loss_pct': 8.0,
        'target_pct': 12.0,
        'trailing_activation': 2.0,
        'trailing_distance': 3.0,
        'position_size_pct': 20.0,
    }

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.data_dir = self.project_dir / "data"
        self.signals_db = self.data_dir / "signals.db"

    def get_historical_signals(self, days: int = 60, symbol: Optional[str] = None) -> List[Dict]:
        """Get historical signals from database."""
        signals = []

        if not self.signals_db.exists():
            return signals

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row

                query = """
                    SELECT * FROM signals
                    WHERE timestamp > datetime('now', ?)
                """
                params = [f'-{days} days']

                if symbol:
                    query += " AND symbol = ?"
                    params.append(symbol)

                query += " ORDER BY timestamp"

                rows = conn.execute(query, params).fetchall()
                signals = [dict(row) for row in rows]

        except Exception as e:
            print(f"Error reading signals: {e}")

        return signals

    def fetch_price_data(self, symbol: str, days: int = 90) -> Optional[Dict]:
        """Fetch historical price data for backtesting."""
        if not YFINANCE_AVAILABLE:
            return None

        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period=f'{days}d', interval='1h')

            if data.empty:
                return None

            # Convert to dict with timestamps
            prices = {}
            for idx, row in data.iterrows():
                ts = idx.isoformat()
                prices[ts] = {
                    'open': row['Open'],
                    'high': row['High'],
                    'low': row['Low'],
                    'close': row['Close'],
                    'volume': row['Volume']
                }

            return prices

        except Exception as e:
            print(f"Error fetching {symbol}: {e}")
            return None

    def simulate_trade(
        self,
        signal: Dict,
        prices: Dict,
        params: Dict
    ) -> Optional[Dict]:
        """Simulate a single trade with given parameters."""
        score = signal.get('score', 0)
        entry_price = signal.get('entry_price', 0)
        signal_time = signal.get('timestamp', '')

        if not entry_price or abs(score) < params['entry_threshold']:
            return None

        direction = 'long' if score > 0 else 'short'

        # Calculate stop and target
        if direction == 'long':
            stop_price = entry_price * (1 - params['stop_loss_pct'] / 100)
            target_price = entry_price * (1 + params['target_pct'] / 100)
        else:
            stop_price = entry_price * (1 + params['stop_loss_pct'] / 100)
            target_price = entry_price * (1 - params['target_pct'] / 100)

        # Simulate price action after entry
        trailing_stop = None
        highest_price = entry_price
        lowest_price = entry_price
        exit_price = None
        exit_reason = None

        # Find prices after signal time
        signal_dt = datetime.fromisoformat(signal_time.replace('Z', '+00:00')) if signal_time else None

        for ts, bar in sorted(prices.items()):
            try:
                bar_dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
            except ValueError:
                continue

            if signal_dt and bar_dt <= signal_dt:
                continue

            high = bar['high']
            low = bar['low']
            close = bar['close']

            if direction == 'long':
                highest_price = max(highest_price, high)

                # Check trailing stop activation
                if highest_price >= entry_price * (1 + params['trailing_activation'] / 100):
                    trailing_stop = highest_price * (1 - params['trailing_distance'] / 100)

                # Check exits
                if low <= stop_price:
                    exit_price = stop_price
                    exit_reason = 'stop_loss'
                    break
                elif trailing_stop and low <= trailing_stop:
                    exit_price = trailing_stop
                    exit_reason = 'trailing_stop'
                    break
                elif high >= target_price:
                    exit_price = target_price
                    exit_reason = 'target'
                    break

            else:  # short
                lowest_price = min(lowest_price, low)

                # Check trailing stop activation
                if lowest_price <= entry_price * (1 - params['trailing_activation'] / 100):
                    trailing_stop = lowest_price * (1 + params['trailing_distance'] / 100)

                # Check exits
                if high >= stop_price:
                    exit_price = stop_price
                    exit_reason = 'stop_loss'
                    break
                elif trailing_stop and high >= trailing_stop:
                    exit_price = trailing_stop
                    exit_reason = 'trailing_stop'
                    break
                elif low <= target_price:
                    exit_price = target_price
                    exit_reason = 'target'
                    break

        # Time stop after 50 bars
        if not exit_price:
            exit_price = close  # Exit at last price
            exit_reason = 'time_stop'

        # Calculate P&L
        if direction == 'long':
            pnl_pct = (exit_price - entry_price) / entry_price * 100
        else:
            pnl_pct = (entry_price - exit_price) / entry_price * 100

        # Position-sized P&L
        position_value = 10000 * (params['position_size_pct'] / 100)
        pnl_dollar = position_value * (pnl_pct / 100)

        return {
            'symbol': signal.get('symbol'),
            'direction': direction,
            'score': score,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'exit_reason': exit_reason,
            'pnl_pct': pnl_pct,
            'pnl_dollar': pnl_dollar,
            'won': pnl_pct > 0
        }

    def run_backtest(
        self,
        signals: List[Dict],
        price_cache: Dict[str, Dict],
        params: Dict
    ) -> BacktestResult:
        """Run backtest with given parameters."""
        trades = []

        for signal in signals:
            symbol = signal.get('symbol')
            if symbol not in price_cache:
                continue

            result = self.simulate_trade(signal, price_cache[symbol], params)
            if result:
                trades.append(result)

        if not trades:
            return BacktestResult(
                params=params,
                total_trades=0,
                wins=0,
                losses=0,
                win_rate=0,
                total_pnl=0,
                profit_factor=0,
                max_drawdown=0,
                sharpe_ratio=0,
                avg_win=0,
                avg_loss=0,
                expectancy=0,
                score=0
            )

        # Calculate metrics
        wins = [t for t in trades if t['won']]
        losses = [t for t in trades if not t['won']]

        total_trades = len(trades)
        win_count = len(wins)
        loss_count = len(losses)
        win_rate = win_count / total_trades * 100 if total_trades > 0 else 0

        pnls = [t['pnl_dollar'] for t in trades]
        total_pnl = sum(pnls)

        win_pnls = [t['pnl_dollar'] for t in wins]
        loss_pnls = [abs(t['pnl_dollar']) for t in losses]

        avg_win = statistics.mean(win_pnls) if win_pnls else 0
        avg_loss = statistics.mean(loss_pnls) if loss_pnls else 0

        gross_profit = sum(win_pnls) if win_pnls else 0
        gross_loss = sum(loss_pnls) if loss_pnls else 1
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

        # Expectancy
        expectancy = (win_rate / 100 * avg_win) - ((100 - win_rate) / 100 * avg_loss)

        # Drawdown
        equity_curve = []
        running = 0
        for pnl in pnls:
            running += pnl
            equity_curve.append(running)

        peak = 0
        max_dd = 0
        for value in equity_curve:
            if value > peak:
                peak = value
            dd = peak - value
            if dd > max_dd:
                max_dd = dd

        max_drawdown = (max_dd / peak * 100) if peak > 0 else 0

        # Sharpe ratio
        if len(pnls) > 1:
            avg_return = statistics.mean(pnls)
            std_return = statistics.stdev(pnls)
            sharpe = (avg_return / std_return) * (252 ** 0.5) if std_return > 0 else 0
        else:
            sharpe = 0

        # Overall optimization score
        # Weighted combination of metrics
        score = (
            (win_rate * 0.25) +  # Win rate contribution
            (min(profit_factor, 3) / 3 * 100 * 0.25) +  # Profit factor (capped at 3)
            (min(sharpe, 5) / 5 * 100 * 0.20) +  # Sharpe ratio (capped at 5)
            (max(0, 100 - max_drawdown) * 0.15) +  # Inverse drawdown
            (min(expectancy / 10, 10) * 10 * 0.15)  # Expectancy contribution
        )

        return BacktestResult(
            params=params,
            total_trades=total_trades,
            wins=win_count,
            losses=loss_count,
            win_rate=win_rate,
            total_pnl=total_pnl,
            profit_factor=profit_factor,
            max_drawdown=max_drawdown,
            sharpe_ratio=sharpe,
            avg_win=avg_win,
            avg_loss=avg_loss,
            expectancy=expectancy,
            score=score
        )

    def optimize(
        self,
        symbols: Optional[List[str]] = None,
        days: int = 60,
        quick: bool = False,
        param_to_optimize: Optional[str] = None
    ) -> OptimizationResult:
        """Run full parameter optimization."""
        print("\nSignal Parameter Optimizer")
        print("=" * 60)

        # Get signals
        signals = self.get_historical_signals(days)
        if not signals:
            print("No historical signals found!")
            print("Run the daemon first: python trader_daemon.py")
            return None

        print(f"Found {len(signals)} historical signals")

        # Get unique symbols
        signal_symbols = list(set(s.get('symbol') for s in signals if s.get('symbol')))
        if symbols:
            signal_symbols = [s for s in signal_symbols if s in symbols]

        print(f"Symbols: {', '.join(signal_symbols[:5])}{'...' if len(signal_symbols) > 5 else ''}")

        # Fetch price data
        print("\nFetching price data...")
        price_cache = {}
        for symbol in signal_symbols:
            prices = self.fetch_price_data(symbol, days + 30)
            if prices:
                price_cache[symbol] = prices
                print(f"  {symbol}: {len(prices)} bars")

        if not price_cache:
            print("No price data available!")
            return None

        # Generate parameter combinations
        ranges = self.QUICK_RANGES if quick else self.PARAM_RANGES

        if param_to_optimize:
            # Only optimize specified parameter
            param_combos = []
            for value in ranges.get(param_to_optimize, []):
                combo = self.DEFAULTS.copy()
                combo[param_to_optimize] = value
                param_combos.append(combo)
        else:
            # Full grid search
            keys = list(ranges.keys())
            values = [ranges[k] for k in keys]
            param_combos = [dict(zip(keys, combo)) for combo in product(*values)]

        print(f"\nTesting {len(param_combos)} parameter combinations...")

        # Run backtests
        results = []
        best_result = None
        default_result = None

        for i, params in enumerate(param_combos):
            if (i + 1) % 50 == 0:
                print(f"  Progress: {i + 1}/{len(param_combos)}")

            result = self.run_backtest(signals, price_cache, params)
            results.append(result)

            if params == self.DEFAULTS:
                default_result = result

            if best_result is None or result.score > best_result.score:
                best_result = result

        # Also test defaults if not in grid
        if default_result is None:
            default_result = self.run_backtest(signals, price_cache, self.DEFAULTS)
            results.append(default_result)

        # Calculate improvement
        improvement = best_result.score - default_result.score if default_result else 0

        # Generate recommendations
        recommendations = []

        if best_result.params['entry_threshold'] > self.DEFAULTS['entry_threshold']:
            recommendations.append(
                f"Raise entry threshold from {self.DEFAULTS['entry_threshold']} to "
                f"{best_result.params['entry_threshold']} for higher quality trades"
            )
        elif best_result.params['entry_threshold'] < self.DEFAULTS['entry_threshold']:
            recommendations.append(
                f"Lower entry threshold from {self.DEFAULTS['entry_threshold']} to "
                f"{best_result.params['entry_threshold']} to catch more opportunities"
            )

        if best_result.params['stop_loss_pct'] != self.DEFAULTS['stop_loss_pct']:
            recommendations.append(
                f"Adjust stop loss from {self.DEFAULTS['stop_loss_pct']}% to "
                f"{best_result.params['stop_loss_pct']}%"
            )

        if best_result.params['target_pct'] != self.DEFAULTS['target_pct']:
            recommendations.append(
                f"Adjust target from {self.DEFAULTS['target_pct']}% to "
                f"{best_result.params['target_pct']}%"
            )

        if improvement > 10:
            recommendations.append(
                f"Significant improvement found ({improvement:.1f} points). "
                "Consider applying these parameters."
            )
        elif improvement > 0:
            recommendations.append(
                f"Modest improvement found ({improvement:.1f} points). "
                "Current settings are reasonable."
            )
        else:
            recommendations.append("Current default settings are optimal or near-optimal.")

        return OptimizationResult(
            best_params=best_result.params,
            best_score=best_result.score,
            all_results=results,
            improvement_vs_default=improvement,
            recommendations=recommendations
        )

    def print_results(self, opt_result: OptimizationResult):
        """Print optimization results."""
        print("\n" + "=" * 60)
        print("OPTIMIZATION RESULTS")
        print("=" * 60)

        best = opt_result.best_params
        print("\nBest Parameters Found:")
        print("-" * 60)
        print(f"  Entry Threshold:      {best['entry_threshold']} (score >= this)")
        print(f"  Stop Loss:            {best['stop_loss_pct']}%")
        print(f"  Target:               {best['target_pct']}%")
        print(f"  Trailing Activation:  {best['trailing_activation']}%")
        print(f"  Trailing Distance:    {best['trailing_distance']}%")
        print(f"  Position Size:        {best['position_size_pct']}%")

        # Find best result details
        best_result = next(r for r in opt_result.all_results if r.params == best)

        print("\nPerformance with Best Parameters:")
        print("-" * 60)
        print(f"  Total Trades:    {best_result.total_trades}")
        print(f"  Win Rate:        {best_result.win_rate:.1f}%")
        print(f"  Profit Factor:   {best_result.profit_factor:.2f}")
        print(f"  Sharpe Ratio:    {best_result.sharpe_ratio:.2f}")
        print(f"  Max Drawdown:    {best_result.max_drawdown:.1f}%")
        print(f"  Total P&L:       ${best_result.total_pnl:,.2f}")
        print(f"  Avg Win:         ${best_result.avg_win:.2f}")
        print(f"  Avg Loss:        ${best_result.avg_loss:.2f}")
        print(f"  Expectancy:      ${best_result.expectancy:.2f}/trade")

        print(f"\nOptimization Score: {opt_result.best_score:.1f}/100")
        print(f"Improvement vs Default: {opt_result.improvement_vs_default:+.1f} points")

        print("\nRecommendations:")
        print("-" * 60)
        for i, rec in enumerate(opt_result.recommendations, 1):
            print(f"  {i}. {rec}")

        # Top 5 parameter combinations
        print("\nTop 5 Parameter Combinations:")
        print("-" * 60)
        sorted_results = sorted(opt_result.all_results, key=lambda x: x.score, reverse=True)[:5]

        print(f"  {'Entry':>6} {'Stop':>6} {'Target':>7} {'WinRate':>8} {'PF':>6} {'Score':>6}")
        for r in sorted_results:
            print(f"  {r.params['entry_threshold']:>6} {r.params['stop_loss_pct']:>5.1f}% "
                  f"{r.params['target_pct']:>6.1f}% {r.win_rate:>7.1f}% "
                  f"{r.profit_factor:>5.2f} {r.score:>6.1f}")

        print("\n" + "=" * 60)

    def apply_to_config(self, params: Dict):
        """Apply optimized parameters to config file."""
        config_file = self.project_dir / "config" / "trading_config.yaml"

        print(f"\nTo apply these parameters, update {config_file}:")
        print("-" * 60)
        print("risk_management:")
        print(f"  stop_loss_pct: {params['stop_loss_pct']}")
        print(f"  take_profit_pct: {params['target_pct']}")
        print(f"  max_position_pct: {params['position_size_pct']}")
        print(f"  trailing_stop_activation: {params['trailing_activation']}")
        print(f"  trailing_stop_distance: {params['trailing_distance']}")
        print("\nsignal_filters:")
        print(f"  min_score: {params['entry_threshold']}")
        print("-" * 60)

        # Save to JSON for programmatic use
        output_file = self.data_dir / "optimized_params.json"
        with open(output_file, 'w') as f:
            json.dump({
                'timestamp': datetime.now().isoformat(),
                'params': params
            }, f, indent=2)

        print(f"\nOptimized parameters saved to: {output_file}")


def main():
    parser = argparse.ArgumentParser(description='Signal parameter optimizer')
    parser.add_argument('--symbol', '-s', type=str, help='Optimize for specific symbol')
    parser.add_argument('--days', '-d', type=int, default=60, help='Days of history to use')
    parser.add_argument('--quick', '-q', action='store_true', help='Quick mode (fewer combinations)')
    parser.add_argument('--param', '-p', type=str,
                        choices=['entry_threshold', 'stop_loss_pct', 'target_pct',
                                'trailing_activation', 'trailing_distance', 'position_size_pct'],
                        help='Optimize specific parameter only')
    parser.add_argument('--apply', '-a', action='store_true', help='Show how to apply best params')

    args = parser.parse_args()

    optimizer = SignalOptimizer()

    symbols = [args.symbol] if args.symbol else None
    result = optimizer.optimize(
        symbols=symbols,
        days=args.days,
        quick=args.quick,
        param_to_optimize=args.param
    )

    if result:
        optimizer.print_results(result)

        if args.apply:
            optimizer.apply_to_config(result.best_params)


if __name__ == '__main__':
    main()
