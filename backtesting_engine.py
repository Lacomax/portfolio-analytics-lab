# backtesting_engine.py - Optimized Backtesting Engine
import numpy as np
import pandas as pd
from numba import jit, prange
import warnings
from datetime import datetime, timedelta
warnings.filterwarnings('ignore')

class OptimizedBacktester:
    """High-performance backtesting engine with vectorized calculations"""
    
    def __init__(self):
        self.trades_cache = {}
        self.performance_cache = {}
        
    def run_backtest(self, df, signals, config):
        """Run complete backtest with given signals"""
        # Validate inputs
        if len(df) == 0:
            return None
        
        if isinstance(signals, dict):
            signal_array = signals.get('signal', np.zeros(len(df)))
            confidence_array = signals.get('confidence', np.ones(len(df)))
        else:
            signal_array = np.array(signals) if hasattr(signals, '__len__') else np.zeros(len(df))
            confidence_array = np.ones(len(df))
        
        # Ensure arrays are the right length
        if len(signal_array) != len(df):
            signal_array = np.resize(signal_array, len(df))
        if len(confidence_array) != len(df):
            confidence_array = np.resize(confidence_array, len(df))
        
        # Extract price arrays
        opens = df['O'].values.astype(np.float64)
        highs = df['H'].values.astype(np.float64)
        lows = df['L'].values.astype(np.float64)
        closes = df['C'].values.astype(np.float64)
        
        # Calculate ATR for position sizing
        atr_values = self._calculate_atr_fast(highs, lows, closes)
        
        # Run vectorized backtest
        trades, equity_curve = self._run_vectorized_backtest(
            opens, highs, lows, closes, signal_array, confidence_array,
            atr_values, config
        )
        
        # Convert trades to DataFrame
        if len(trades) > 0:
            trades_df = pd.DataFrame(trades, columns=[
                'entry_time', 'exit_time', 'side', 'entry_price', 'exit_price', 
                'quantity', 'pnl', 'exit_reason'
            ])
        else:
            trades_df = pd.DataFrame(columns=[
                'entry_time', 'exit_time', 'side', 'entry_price', 'exit_price', 
                'quantity', 'pnl', 'exit_reason'
            ])
        
        # Create result dictionary
        result = {
            'trades': trades_df,
            'equity_curve': equity_curve,
            'final_capital': equity_curve[-1] if len(equity_curve) > 0 else config.INITIAL_CAPITAL,
            'initial_capital': config.INITIAL_CAPITAL
        }
        
        return result
    
    @staticmethod
    @jit(nopython=True, cache=True)
    def _calculate_atr_fast(highs, lows, closes, period=14):
        """Fast ATR calculation using Numba"""
        n = len(highs)
        atr = np.zeros(n)
        
        if n <= period:
            return atr
        
        # Calculate True Range
        tr = np.zeros(n)
        tr[0] = highs[0] - lows[0]
        
        for i in range(1, n):
            tr[i] = max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i-1]),
                abs(lows[i] - closes[i-1])
            )
        
        # Calculate ATR
        atr[period-1] = np.mean(tr[:period])
        for i in range(period, n):
            atr[i] = (atr[i-1] * (period - 1) + tr[i]) / period
        
        # Forward fill initial values
        for i in range(period-1):
            atr[i] = atr[period-1]
        
        return atr
    
    def _run_vectorized_backtest(self, opens, highs, lows, closes, signals, 
                                confidence, atr_values, config):
        """Main vectorized backtesting logic"""
        return self._backtest_numba(
            opens, highs, lows, closes, signals, confidence, atr_values,
            config.INITIAL_CAPITAL, config.COMMISSION, config.SLIPPAGE,
            config.RISK_PER_TRADE, config.ATR_MULTIPLIER_STOP, 
            config.ATR_MULTIPLIER_TARGET
        )
    
    @staticmethod
    @jit(nopython=True, cache=True)
    def _backtest_numba(opens, highs, lows, closes, signals, confidence, atr_values,
                       initial_capital, commission, slippage, risk_per_trade,
                       atr_stop_mult, atr_target_mult):
        """Numba-optimized backtesting core"""
        n = len(opens)
        trades = []
        equity = np.full(n, initial_capital)
        
        # Trading state
        position = 0.0
        entry_price = 0.0
        entry_index = 0
        stop_loss = 0.0
        take_profit = 0.0
        current_capital = initial_capital
        
        for i in range(1, n):
            current_price = closes[i]
            
            # Position management
            if position != 0:
                # Check exits
                exit_price = 0.0
                exit_reason = ""
                
                if position > 0:  # Long position
                    if lows[i] <= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "SL"
                    elif highs[i] >= take_profit:
                        exit_price = take_profit
                        exit_reason = "TP"
                else:  # Short position
                    if highs[i] >= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "SL"
                    elif lows[i] <= take_profit:
                        exit_price = take_profit
                        exit_reason = "TP"
                
                # Process exit
                if exit_price > 0:
                    # Apply transaction costs
                    if position > 0:
                        exit_price *= (1 - commission - slippage)
                    else:
                        exit_price *= (1 + commission + slippage)
                    
                    # Calculate PnL
                    if position > 0:
                        pnl = (exit_price - entry_price) * abs(position)
                    else:
                        pnl = (entry_price - exit_price) * abs(position)
                    
                    current_capital += pnl
                    
                    # Record trade (simplified for Numba)
                    side = 1 if position > 0 else -1
                    trade_data = (entry_index, i, side, entry_price, exit_price, 
                                abs(position), pnl, exit_reason)
                    trades.append(trade_data)
                    
                    # Reset position
                    position = 0.0
                    entry_price = 0.0
                    stop_loss = 0.0
                    take_profit = 0.0
            
            # Entry logic
            if position == 0 and abs(signals[i]) > 0 and confidence[i] > 0.5:
                # Calculate position size
                if atr_values[i] > 0:
                    risk_amount = current_capital * risk_per_trade
                    atr_stop_distance = atr_values[i] * atr_stop_mult
                    position_size = risk_amount / atr_stop_distance
                    position_size = min(position_size, current_capital * 0.95 / current_price)
                else:
                    position_size = current_capital * 0.02 / current_price
                
                # Apply confidence scaling
                position_size *= min(confidence[i], 1.0)
                
                if position_size > 0:
                    entry_price = opens[i+1] if i+1 < len(opens) else current_price
                    
                    # Apply transaction costs
                    if signals[i] > 0:  # Long entry
                        entry_price *= (1 + commission + slippage)
                        position = position_size
                        stop_loss = entry_price - atr_values[i] * atr_stop_mult
                        take_profit = entry_price + atr_values[i] * atr_target_mult
                    else:  # Short entry
                        entry_price *= (1 - commission - slippage)
                        position = -position_size
                        stop_loss = entry_price + atr_values[i] * atr_stop_mult
                        take_profit = entry_price - atr_values[i] * atr_target_mult
                    
                    entry_index = i
            
            # Update equity
            if position != 0:
                unrealized_pnl = 0.0
                if position > 0:
                    unrealized_pnl = (current_price - entry_price) * position
                else:
                    unrealized_pnl = (entry_price - current_price) * abs(position)
                equity[i] = current_capital + unrealized_pnl
            else:
                equity[i] = current_capital
        
        # Close any remaining position
        if position != 0:
            exit_price = closes[-1]
            if position > 0:
                exit_price *= (1 - commission - slippage)
                pnl = (exit_price - entry_price) * position
            else:
                exit_price *= (1 + commission + slippage)
                pnl = (entry_price - exit_price) * abs(position)
            
            side = 1 if position > 0 else -1
            trade_data = (entry_index, n-1, side, entry_price, exit_price, 
                        abs(position), pnl, "EOD")
            trades.append(trade_data)
        
        return trades, equity


class TradeAnalyzer:
    """Analyze individual trades and trading patterns"""
    
    def __init__(self):
        pass
    
    def analyze_trades(self, trades_df):
        """Comprehensive trade analysis"""
        if len(trades_df) == 0:
            return {}
        
        analysis = {}
        
        # Basic statistics
        analysis['total_trades'] = len(trades_df)
        analysis['winning_trades'] = len(trades_df[trades_df['pnl'] > 0])
        analysis['losing_trades'] = len(trades_df[trades_df['pnl'] <= 0])
        analysis['win_rate'] = analysis['winning_trades'] / analysis['total_trades']
        
        # PnL statistics
        winning_pnls = trades_df[trades_df['pnl'] > 0]['pnl']
        losing_pnls = trades_df[trades_df['pnl'] <= 0]['pnl']
        
        analysis['total_pnl'] = trades_df['pnl'].sum()
        analysis['avg_win'] = winning_pnls.mean() if len(winning_pnls) > 0 else 0
        analysis['avg_loss'] = losing_pnls.mean() if len(losing_pnls) > 0 else 0
        analysis['largest_win'] = winning_pnls.max() if len(winning_pnls) > 0 else 0
        analysis['largest_loss'] = losing_pnls.min() if len(losing_pnls) > 0 else 0
        
        # Profit factor
        gross_profit = winning_pnls.sum() if len(winning_pnls) > 0 else 0
        gross_loss = abs(losing_pnls.sum()) if len(losing_pnls) > 0 else 0.01
        analysis['profit_factor'] = gross_profit / gross_loss
        
        # Expectancy
        analysis['expectancy'] = trades_df['pnl'].mean()
        
        # Exit reason analysis
        analysis['exit_reasons'] = trades_df['exit_reason'].value_counts().to_dict()
        
        # Side analysis
        long_trades = trades_df[trades_df['side'] == 1]
        short_trades = trades_df[trades_df['side'] == -1]
        
        analysis['long_stats'] = {
            'count': len(long_trades),
            'win_rate': (long_trades['pnl'] > 0).mean() if len(long_trades) > 0 else 0,
            'avg_pnl': long_trades['pnl'].mean() if len(long_trades) > 0 else 0
        }
        
        analysis['short_stats'] = {
            'count': len(short_trades),
            'win_rate': (short_trades['pnl'] > 0).mean() if len(short_trades) > 0 else 0,
            'avg_pnl': short_trades['pnl'].mean() if len(short_trades) > 0 else 0
        }
        
        # Trade duration analysis (if timestamps available)
        if 'entry_time' in trades_df.columns and 'exit_time' in trades_df.columns:
            try:
                # Convert to numeric if needed
                entry_times = pd.to_numeric(trades_df['entry_time'], errors='coerce')
                exit_times = pd.to_numeric(trades_df['exit_time'], errors='coerce')
                
                if not entry_times.isna().all() and not exit_times.isna().all():
                    durations = exit_times - entry_times
                    analysis['avg_duration'] = durations.mean()
                    analysis['max_duration'] = durations.max()
                    analysis['min_duration'] = durations.min()
            except:
                pass
        
        # Consecutive wins/losses
        analysis['max_consecutive_wins'] = self._calculate_max_consecutive(trades_df['pnl'] > 0)
        analysis['max_consecutive_losses'] = self._calculate_max_consecutive(trades_df['pnl'] <= 0)
        
        return analysis
    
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


class EquityAnalyzer:
    """Analyze equity curve and drawdown patterns"""
    
    def __init__(self):
        pass
    
    def analyze_equity_curve(self, equity_curve, initial_capital):
        """Comprehensive equity curve analysis"""
        if len(equity_curve) == 0:
            return {}
        
        equity = np.array(equity_curve)
        returns = np.diff(equity) / equity[:-1]
        
        analysis = {}
        
        # Basic performance
        analysis['total_return'] = (equity[-1] - initial_capital) / initial_capital
        analysis['total_return_pct'] = analysis['total_return'] * 100
        analysis['final_capital'] = equity[-1]
        
        # Volatility and risk
        analysis['volatility'] = np.std(returns) * np.sqrt(252 * 390)  # Annualized
        analysis['downside_volatility'] = np.std(returns[returns < 0]) * np.sqrt(252 * 390)
        
        # Sharpe ratio
        if analysis['volatility'] > 0:
            analysis['sharpe_ratio'] = np.mean(returns) / np.std(returns) * np.sqrt(252 * 390)
        else:
            analysis['sharpe_ratio'] = 0
        
        # Sortino ratio
        if analysis['downside_volatility'] > 0:
            analysis['sortino_ratio'] = np.mean(returns) / analysis['downside_volatility'] * np.sqrt(252 * 390)
        else:
            analysis['sortino_ratio'] = 0
        
        # Drawdown analysis
        running_max = np.maximum.accumulate(equity)
        drawdown = (equity - running_max) / running_max
        
        analysis['max_drawdown'] = abs(np.min(drawdown))
        analysis['max_drawdown_pct'] = analysis['max_drawdown'] * 100
        analysis['avg_drawdown'] = abs(np.mean(drawdown[drawdown < 0])) if np.any(drawdown < 0) else 0
        
        # Recovery analysis
        analysis['time_to_recovery'] = self._calculate_recovery_time(drawdown)
        
        # Win/Loss streaks in equity
        equity_increases = np.diff(equity) > 0
        analysis['longest_winning_streak'] = self._calculate_max_consecutive(equity_increases)
        analysis['longest_losing_streak'] = self._calculate_max_consecutive(~equity_increases)
        
        return analysis
    
    def _calculate_recovery_time(self, drawdown):
        """Calculate average time to recover from drawdowns"""
        recovery_times = []
        in_drawdown = False
        drawdown_start = 0
        
        for i, dd in enumerate(drawdown):
            if dd < -0.01 and not in_drawdown:  # Start of significant drawdown
                in_drawdown = True
                drawdown_start = i
            elif dd >= 0 and in_drawdown:  # Recovery
                recovery_times.append(i - drawdown_start)
                in_drawdown = False
        
        return np.mean(recovery_times) if recovery_times else 0
    
    def _calculate_max_consecutive(self, boolean_array):
        """Calculate maximum consecutive True values"""
        if len(boolean_array) == 0:
            return 0
        
        max_count = 0
        current_count = 0
        
        for value in boolean_array:
            if value:
                current_count += 1
                max_count = max(max_count, current_count)
            else:
                current_count = 0
        
        return max_count
