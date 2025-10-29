# performance_analytics.py - Advanced Performance Analytics System
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
import warnings
from datetime import datetime, timedelta
warnings.filterwarnings('ignore')

class PerformanceAnalytics:
    """Advanced performance analytics with statistical validation"""
    
    def __init__(self):
        self.benchmark_data = None
        self.risk_free_rate = 0.02  # 2% annual risk-free rate
        
    def calculate_metrics(self, backtest_result):
        """Calculate comprehensive performance metrics"""
        if not backtest_result or 'equity_curve' not in backtest_result:
            return self._empty_metrics()
        
        equity_curve = backtest_result['equity_curve']
        trades_df = backtest_result.get('trades', pd.DataFrame())
        initial_capital = backtest_result.get('initial_capital', 100000)
        
        if len(equity_curve) == 0:
            return self._empty_metrics()
        
        metrics = {}
        
        # Basic performance metrics
        metrics.update(self._calculate_basic_metrics(equity_curve, initial_capital))
        
        # Risk metrics
        metrics.update(self._calculate_risk_metrics(equity_curve, initial_capital))
        
        # Trade-based metrics
        if len(trades_df) > 0:
            metrics.update(self._calculate_trade_metrics(trades_df))
        else:
            metrics.update(self._empty_trade_metrics())
        
        # Advanced statistical metrics
        metrics.update(self._calculate_statistical_metrics(equity_curve))
        
        return metrics
    
    def _calculate_basic_metrics(self, equity_curve, initial_capital):
        """Calculate basic performance metrics"""
        final_capital = equity_curve[-1]
        total_return = (final_capital - initial_capital) / initial_capital
        
        # Calculate returns series
        returns = np.diff(equity_curve) / np.array(equity_curve[:-1])
        returns = returns[np.isfinite(returns)]  # Remove inf/nan
        
        if len(returns) == 0:
            return {
                'total_return': total_return,
                'annualized_return': 0,
                'final_capital': final_capital
            }
        
        # Annualized return (assuming 252 trading days, 6.5 hours, 60 minutes)
        periods_per_year = 252 * 6.5 * 60
        n_periods = len(equity_curve)
        years = n_periods / periods_per_year
        
        if years > 0:
            annualized_return = (final_capital / initial_capital) ** (1/years) - 1
        else:
            annualized_return = 0
        
        return {
            'total_return': total_return,
            'annualized_return': annualized_return,
            'final_capital': final_capital,
            'periods_traded': n_periods
        }
    
    def _calculate_risk_metrics(self, equity_curve, initial_capital):
        """Calculate risk-related metrics"""
        equity_array = np.array(equity_curve)
        returns = np.diff(equity_array) / equity_array[:-1]
        returns = returns[np.isfinite(returns)]
        
        if len(returns) == 0:
            return self._empty_risk_metrics()
        
        # Volatility (annualized)
        periods_per_year = 252 * 6.5 * 60  # 1-minute data
        volatility = np.std(returns) * np.sqrt(periods_per_year)
        
        # Downside volatility
        negative_returns = returns[returns < 0]
        downside_volatility = np.std(negative_returns) * np.sqrt(periods_per_year) if len(negative_returns) > 0 else 0
        
        # Sharpe ratio
        mean_return = np.mean(returns)
        excess_return = mean_return - (self.risk_free_rate / periods_per_year)
        sharpe_ratio = excess_return / np.std(returns) * np.sqrt(periods_per_year) if np.std(returns) > 0 else 0
        
        # Sortino ratio
        sortino_ratio = excess_return / downside_volatility * np.sqrt(periods_per_year) if downside_volatility > 0 else 0
        
        # Drawdown analysis
        running_max = np.maximum.accumulate(equity_array)
        drawdown = (equity_array - running_max) / running_max
        max_drawdown = abs(np.min(drawdown))
        
        # Value at Risk (VaR)
        var_95 = np.percentile(returns, 5)
        var_99 = np.percentile(returns, 1)
        
        # Conditional VaR (Expected Shortfall)
        cvar_95 = np.mean(returns[returns <= var_95]) if np.any(returns <= var_95) else 0
        cvar_99 = np.mean(returns[returns <= var_99]) if np.any(returns <= var_99) else 0
        
        # Calmar ratio
        calmar_ratio = (mean_return * periods_per_year) / max_drawdown if max_drawdown > 0 else 0
        
        return {
            'volatility': volatility,
            'downside_volatility': downside_volatility,
            'sharpe_ratio': sharpe_ratio,
            'sortino_ratio': sortino_ratio,
            'max_drawdown': max_drawdown,
            'var_95': var_95,
            'var_99': var_99,
            'cvar_95': cvar_95,
            'cvar_99': cvar_99,
            'calmar_ratio': calmar_ratio
        }
    
    def _calculate_trade_metrics(self, trades_df):
        """Calculate trade-based metrics"""
        if len(trades_df) == 0:
            return self._empty_trade_metrics()
        
        total_trades = len(trades_df)
        winning_trades = (trades_df['pnl'] > 0).sum()
        losing_trades = total_trades - winning_trades
        
        win_rate = winning_trades / total_trades if total_trades > 0 else 0
        
        # PnL statistics
        winning_pnls = trades_df[trades_df['pnl'] > 0]['pnl']
        losing_pnls = trades_df[trades_df['pnl'] <= 0]['pnl']
        
        avg_win = winning_pnls.mean() if len(winning_pnls) > 0 else 0
        avg_loss = losing_pnls.mean() if len(losing_pnls) > 0 else 0
        largest_win = winning_pnls.max() if len(winning_pnls) > 0 else 0
        largest_loss = losing_pnls.min() if len(losing_pnls) > 0 else 0
        
        # Profit factor
        gross_profit = winning_pnls.sum() if len(winning_pnls) > 0 else 0
        gross_loss = abs(losing_pnls.sum()) if len(losing_pnls) > 0 else 0.01
        profit_factor = gross_profit / gross_loss
        
        # Expectancy
        expectancy = trades_df['pnl'].mean()
        
        # Kelly criterion
        if abs(avg_loss) > 0:
            kelly_f = (win_rate * avg_win + (1 - win_rate) * avg_loss) / avg_win
        else:
            kelly_f = 0
        
        # Consecutive wins/losses
        consecutive_wins = self._calculate_max_consecutive(trades_df['pnl'] > 0)
        consecutive_losses = self._calculate_max_consecutive(trades_df['pnl'] <= 0)
        
        return {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': win_rate,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'largest_win': largest_win,
            'largest_loss': largest_loss,
            'profit_factor': profit_factor,
            'expectancy': expectancy,
            'kelly_f': kelly_f,
            'consecutive_wins': consecutive_wins,
            'consecutive_losses': consecutive_losses
        }
    
    def _calculate_statistical_metrics(self, equity_curve):
        """Calculate advanced statistical metrics"""
        returns = np.diff(equity_curve) / np.array(equity_curve[:-1])
        returns = returns[np.isfinite(returns)]
        
        if len(returns) < 3:
            return {}
        
        # Skewness and Kurtosis
        skewness = stats.skew(returns)
        kurtosis = stats.kurtosis(returns)
        
        # Normality test
        _, normality_p_value = stats.jarque_bera(returns)
        is_normal = normality_p_value > 0.05
        
        # Autocorrelation (lag-1)
        autocorr = np.corrcoef(returns[:-1], returns[1:])[0, 1] if len(returns) > 1 else 0
        
        # Stability metrics
        rolling_sharpe = self._calculate_rolling_sharpe(returns, window=1000)
        sharpe_stability = np.std(rolling_sharpe) if len(rolling_sharpe) > 0 else 0
        
        return {
            'skewness': skewness,
            'kurtosis': kurtosis,
            'is_normal_distribution': is_normal,
            'normality_p_value': normality_p_value,
            'autocorrelation': autocorr,
            'sharpe_stability': sharpe_stability
        }
    
    def _calculate_rolling_sharpe(self, returns, window=252):
        """Calculate rolling Sharpe ratio"""
        if len(returns) < window:
            return []
        
        rolling_sharpe = []
        for i in range(window, len(returns)):
            window_returns = returns[i-window:i]
            if np.std(window_returns) > 0:
                sharpe = np.mean(window_returns) / np.std(window_returns) * np.sqrt(252 * 390)
                rolling_sharpe.append(sharpe)
        
        return rolling_sharpe
    
    def _calculate_max_consecutive(self, boolean_series):
        """Calculate maximum consecutive True values"""
        if len(boolean_series) == 0:
            return 0
        
        max_count = 0
        current_count = 0
        
        for value in boolean_series:
            if value:
                current_count += 1
                max_count = max(max_count, current_count)
            else:
                current_count = 0
        
        return max_count
    
    def walk_forward_analysis(self, df, strategy_manager, backtester, config, 
                            train_days=60, test_days=20):
        """Perform walk-forward analysis for strategy validation"""
        results = []
        
        # Convert days to bars (assuming 1-minute data, 6.5 trading hours)
        train_bars = train_days * 6.5 * 60
        test_bars = test_days * 6.5 * 60
        
        start_idx = int(train_bars)
        
        while start_idx + test_bars < len(df):
            try:
                # Define train and test periods
                train_start = max(0, start_idx - train_bars)
                train_end = start_idx
                test_start = start_idx
                test_end = min(len(df), start_idx + test_bars)
                
                # Extract data
                train_df = df.iloc[train_start:train_end].copy().reset_index(drop=True)
                test_df = df.iloc[test_start:test_end].copy().reset_index(drop=True)
                
                if len(train_df) < 1000 or len(test_df) < 100:
                    start_idx += test_bars
                    continue
                
                # Generate signals on test data (no look-ahead bias)
                signals = strategy_manager.generate_ensemble_signals(test_df)
                
                # Run backtest on test period
                result = backtester.run_backtest(test_df, signals, config)
                
                if result and len(result.get('trades', [])) >= config.WF_MIN_TRADES:
                    # Calculate metrics for this period
                    metrics = self.calculate_metrics(result)
                    
                    # Add period information
                    period_result = {
                        'period_start': test_df['Datetime'].iloc[0],
                        'period_end': test_df['Datetime'].iloc[-1],
                        'train_start': train_df['Datetime'].iloc[0],
                        'train_end': train_df['Datetime'].iloc[-1],
                        **metrics
                    }
                    
                    results.append(period_result)
                
                # Move to next period
                start_idx += test_bars
                
            except Exception as e:
                print(f"Walk-forward period failed: {e}")
                start_idx += test_bars
                continue
        
        return results
    
    def monte_carlo_simulation(self, trades_df, n_simulations=1000):
        """Monte Carlo simulation for strategy validation"""
        if len(trades_df) == 0:
            return {}
        
        trade_returns = trades_df['pnl'].values
        results = {
            'total_returns': [],
            'max_drawdowns': [],
            'sharpe_ratios': []
        }
        
        for _ in range(n_simulations):
            # Resample trades with replacement
            simulated_trades = np.random.choice(trade_returns, size=len(trade_returns), replace=True)
            
            # Calculate cumulative equity
            cumulative_equity = np.cumsum(simulated_trades) + 100000
            
            # Calculate metrics
            total_return = (cumulative_equity[-1] - 100000) / 100000
            
            # Drawdown
            running_max = np.maximum.accumulate(cumulative_equity)
            drawdown = (cumulative_equity - running_max) / running_max
            max_drawdown = abs(np.min(drawdown))
            
            # Sharpe (simplified)
            returns = np.diff(cumulative_equity) / cumulative_equity[:-1]
            sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252) if np.std(returns) > 0 else 0
            
            results['total_returns'].append(total_return)
            results['max_drawdowns'].append(max_drawdown)
            results['sharpe_ratios'].append(sharpe)
        
        # Calculate confidence intervals
        return {
            'return_95_confidence': (
                np.percentile(results['total_returns'], 2.5),
                np.percentile(results['total_returns'], 97.5)
            ),
            'drawdown_95_confidence': (
                np.percentile(results['max_drawdowns'], 2.5),
                np.percentile(results['max_drawdowns'], 97.5)
            ),
            'sharpe_95_confidence': (
                np.percentile(results['sharpe_ratios'], 2.5),
                np.percentile(results['sharpe_ratios'], 97.5)
            ),
            'probability_profitable': np.mean(np.array(results['total_returns']) > 0),
            'median_return': np.median(results['total_returns'])
        }
    
    def create_comprehensive_dashboard(self, result, metrics, output_path="performance_dashboard.png"):
        """Create comprehensive performance dashboard"""
        try:
            plt.style.use('seaborn-v0_8')
        except:
            plt.style.use('default')
        
        fig = plt.figure(figsize=(20, 16))
        
        # 1. Equity Curve (Top Left)
        ax1 = plt.subplot(3, 4, (1, 2))
        if 'equity_curve' in result and len(result['equity_curve']) > 0:
            equity = result['equity_curve']
            plt.plot(equity, 'b-', linewidth=2)
            plt.title('Equity Curve', fontsize=14, fontweight='bold')
            plt.ylabel('Capital (EUR)')
            plt.grid(True, alpha=0.3)
            plt.axhline(y=result.get('initial_capital', 100000), color='r', linestyle='--', alpha=0.7, label='Initial Capital')
            plt.legend()
        
        # 2. Drawdown (Top Right)
        ax2 = plt.subplot(3, 4, (3, 4))
        if 'equity_curve' in result and len(result['equity_curve']) > 0:
            equity = np.array(result['equity_curve'])
            running_max = np.maximum.accumulate(equity)
            drawdown = (equity - running_max) / running_max * 100
            plt.fill_between(range(len(drawdown)), drawdown, 0, color='red', alpha=0.3)
            plt.plot(drawdown, 'r-', linewidth=1)
            plt.title(f'Drawdown - Max: {metrics.get("max_drawdown", 0)*100:.1f}%', fontsize=14)
            plt.ylabel('Drawdown (%)')
            plt.grid(True, alpha=0.3)
        
        # 3. Trade PnL Distribution
        ax3 = plt.subplot(3, 4, 5)
        if 'trades' in result and len(result['trades']) > 0:
            pnl_data = result['trades']['pnl']
            plt.hist(pnl_data, bins=min(30, len(pnl_data)), alpha=0.7, edgecolor='black')
            plt.axvline(x=0, color='red', linestyle='--', alpha=0.7)
            plt.title(f'Trade PnL Distribution\n({len(pnl_data)} trades)')
            plt.xlabel('PnL (EUR)')
            plt.ylabel('Frequency')
            plt.grid(True, alpha=0.3)
        
        # 4. Monthly Returns Heatmap
        ax4 = plt.subplot(3, 4, 6)
        if 'trades' in result and len(result['trades']) > 0:
            try:
                trades_df = result['trades'].copy()
                trades_df['entry_date'] = pd.to_datetime(trades_df['entry_time'], unit='D', origin='1970-01-01', errors='coerce')
                trades_df['month'] = trades_df['entry_date'].dt.to_period('M')
                monthly_returns = trades_df.groupby('month')['pnl'].sum()
                
                if len(monthly_returns) > 0:
                    months_matrix = monthly_returns.values.reshape(-1, min(12, len(monthly_returns)))
                    im = plt.imshow(months_matrix, cmap='RdYlGn', aspect='auto')
                    plt.colorbar(im, ax=ax4)
                    plt.title('Monthly Returns Heatmap')
                    plt.xlabel('Month')
                    plt.ylabel('Period')
            except:
                plt.text(0.5, 0.5, 'Monthly data\nnot available', ha='center', va='center', transform=ax4.transAxes)
                plt.title('Monthly Returns')
        
        # 5. Performance Metrics Table
        ax5 = plt.subplot(3, 4, 7)
        ax5.axis('off')
        
        metrics_text = f"""PERFORMANCE METRICS
        
Total Return: {metrics.get('total_return', 0):.2%}
Annualized: {metrics.get('annualized_return', 0):.2%}
Sharpe Ratio: {metrics.get('sharpe_ratio', 0):.2f}
Sortino Ratio: {metrics.get('sortino_ratio', 0):.2f}
Max Drawdown: {metrics.get('max_drawdown', 0):.2%}
Calmar Ratio: {metrics.get('calmar_ratio', 0):.2f}

TRADE STATISTICS
Win Rate: {metrics.get('win_rate', 0):.1%}
Profit Factor: {metrics.get('profit_factor', 0):.2f}
Total Trades: {metrics.get('total_trades', 0)}
Expectancy: {metrics.get('expectancy', 0):.2f}
"""
        
        ax5.text(0.05, 0.95, metrics_text, fontsize=11, verticalalignment='top',
                transform=ax5.transAxes, fontfamily='monospace')
        
        # 6. Risk Metrics
        ax6 = plt.subplot(3, 4, 8)
        ax6.axis('off')
        
        risk_text = f"""RISK METRICS
        
Volatility: {metrics.get('volatility', 0):.2%}
Downside Vol: {metrics.get('downside_volatility', 0):.2%}
VaR (95%): {metrics.get('var_95', 0):.4f}
CVaR (95%): {metrics.get('cvar_95', 0):.4f}

TRADE QUALITY
Avg Win: {metrics.get('avg_win', 0):.2f}
Avg Loss: {metrics.get('avg_loss', 0):.2f}
Largest Win: {metrics.get('largest_win', 0):.2f}
Largest Loss: {metrics.get('largest_loss', 0):.2f}
Kelly F: {metrics.get('kelly_f', 0):.3f}
"""
        
        ax6.text(0.05, 0.95, risk_text, fontsize=11, verticalalignment='top',
                transform=ax6.transAxes, fontfamily='monospace')
        
        # 7. Rolling Sharpe
        ax7 = plt.subplot(3, 4, 9)
        if 'trades' in result and len(result['trades']) > 20:
            trades_pnl = result['trades']['pnl'].values
            rolling_sharpe = []
            window = min(20, len(trades_pnl) // 4)
            
            for i in range(window, len(trades_pnl)):
                window_pnl = trades_pnl[i-window:i]
                if np.std(window_pnl) > 0:
                    sharpe = np.mean(window_pnl) / np.std(window_pnl)
                    rolling_sharpe.append(sharpe)
            
            if rolling_sharpe:
                plt.plot(rolling_sharpe, 'purple', linewidth=1.5)
                plt.axhline(y=0, color='gray', linestyle='--', alpha=0.5)
                plt.title(f'Rolling Sharpe ({window} trades)')
                plt.ylabel('Sharpe Ratio')
                plt.grid(True, alpha=0.3)
        
        # 8. Exit Reasons Pie Chart
        ax8 = plt.subplot(3, 4, 10)
        if 'trades' in result and len(result['trades']) > 0 and 'exit_reason' in result['trades'].columns:
            exit_counts = result['trades']['exit_reason'].value_counts()
            colors = ['lightgreen', 'lightcoral', 'lightblue', 'yellow'][:len(exit_counts)]
            plt.pie(exit_counts.values, labels=exit_counts.index, autopct='%1.1f%%', colors=colors)
            plt.title('Exit Reasons')
        
        # 9. Statistical Analysis
        ax9 = plt.subplot(3, 4, 11)
        ax9.axis('off')
        
        stats_text = f"""STATISTICAL ANALYSIS
        
Skewness: {metrics.get('skewness', 0):.3f}
Kurtosis: {metrics.get('kurtosis', 0):.3f}
Normal Dist: {metrics.get('is_normal_distribution', 'N/A')}
Autocorr: {metrics.get('autocorrelation', 0):.3f}

CONSECUTIVE TRADES
Max Wins: {metrics.get('consecutive_wins', 0)}
Max Losses: {metrics.get('consecutive_losses', 0)}
"""
        
        ax9.text(0.05, 0.95, stats_text, fontsize=11, verticalalignment='top',
                transform=ax9.transAxes, fontfamily='monospace')
        
        # 10. Trade Timeline
        ax10 = plt.subplot(3, 4, 12)
        if 'trades' in result and len(result['trades']) > 0:
            cumsum_pnl = result['trades']['pnl'].cumsum()
            plt.plot(cumsum_pnl, 'g-', linewidth=2)
            plt.axhline(y=0, color='gray', linestyle='-', alpha=0.5)
            plt.title('Cumulative PnL by Trade')
            plt.xlabel('Trade Number')
            plt.ylabel('Cumulative PnL')
            plt.grid(True, alpha=0.3)
        
        plt.suptitle('DAX TRADING SYSTEM - PERFORMANCE DASHBOARD', fontsize=16, fontweight='bold', y=0.98)
        plt.tight_layout()
        plt.subplots_adjust(top=0.95)
        plt.savefig(output_path, dpi=300, bbox_inches='tight')
        plt.close()
        
    def _empty_metrics(self):
        """Return empty metrics dictionary"""
        return {
            'total_return': 0, 'annualized_return': 0, 'final_capital': 100000,
            'volatility': 0, 'sharpe_ratio': 0, 'sortino_ratio': 0, 'max_drawdown': 0,
            'total_trades': 0, 'win_rate': 0, 'profit_factor': 0, 'expectancy': 0
        }
    
    def _empty_risk_metrics(self):
        """Return empty risk metrics"""
        return {
            'volatility': 0, 'downside_volatility': 0, 'sharpe_ratio': 0,
            'sortino_ratio': 0, 'max_drawdown': 0, 'var_95': 0, 'var_99': 0,
            'cvar_95': 0, 'cvar_99': 0, 'calmar_ratio': 0
        }
    
    def _empty_trade_metrics(self):
        """Return empty trade metrics"""
        return {
            'total_trades': 0, 'winning_trades': 0, 'losing_trades': 0,
            'win_rate': 0, 'avg_win': 0, 'avg_loss': 0, 'largest_win': 0,
            'largest_loss': 0, 'profit_factor': 0, 'expectancy': 0,
            'kelly_f': 0, 'consecutive_wins': 0, 'consecutive_losses': 0
        }
