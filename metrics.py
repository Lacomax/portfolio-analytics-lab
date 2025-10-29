# metrics.py - Performance Metrics and Analysis
import numpy as np
import pandas as pd
from config import *

def calculate_enhanced_metrics(trades_df):
    """Calculate extended performance metrics"""
    if len(trades_df) == 0 or not ENABLE_ENHANCED_METRICS:
        return {}
    
    consecutive_wins = 0
    consecutive_losses = 0
    max_consecutive_wins = 0
    max_consecutive_losses = 0
    
    for pnl in trades_df['pnl']:
        if pnl > 0:
            consecutive_wins += 1
            consecutive_losses = 0
            max_consecutive_wins = max(max_consecutive_wins, consecutive_wins)
        else:
            consecutive_losses += 1
            consecutive_wins = 0
            max_consecutive_losses = max(max_consecutive_losses, consecutive_losses)
    
    wins = trades_df[trades_df['pnl'] > 0]['pnl']
    losses = trades_df[trades_df['pnl'] <= 0]['pnl']
    total_pnl = trades_df['pnl'].sum()
    trade_returns = trades_df['pnl'] / INITIAL_CAPITAL
    sharpe_ratio = trade_returns.mean() / (trade_returns.std() + 1e-8) * np.sqrt(252 * 24 * 60)
    
    return {
        'avg_win': wins.mean() if len(wins) > 0 else 0,
        'avg_loss': losses.mean() if len(losses) > 0 else 0,
        'max_consecutive_wins': max_consecutive_wins,
        'max_consecutive_losses': max_consecutive_losses,
        'largest_win': wins.max() if len(wins) > 0 else 0,
        'largest_loss': losses.min() if len(losses) > 0 else 0,
        'sharpe_ratio': sharpe_ratio,
        'total_return_pct': (total_pnl / INITIAL_CAPITAL) * 100,
    }

def analyze_trade_frequency(df, trades_df):
    """Analyze trade frequency metrics"""
    total_days = (df.Datetime.max() - df.Datetime.min()).days
    
    # Handle zero trades case
    if len(trades_df) == 0:
        return {
            'trades_per_day': 0.0,
            'trades_per_hour': 0.0,
            'total_days': total_days,
            'total_trading_hours': total_days * 20
        }
    
    trades_per_day = len(trades_df) / max(1, total_days)
    trading_hours = 20
    total_trading_hours = total_days * trading_hours
    trades_per_hour = len(trades_df) / max(1, total_trading_hours)
    
    return {
        'trades_per_day': trades_per_day,
        'trades_per_hour': trades_per_hour,
        'total_days': total_days,
        'total_trading_hours': total_trading_hours
    }

def fitness_score(pf, maxdd, winp, total_pnl, num_trades, sharpe_ratio=0):
    """Composite fitness score balancing multiple objectives"""
    if num_trades < MIN_TRADES_REQUIRED:
        return -999 - (MIN_TRADES_REQUIRED - num_trades) * 10
    
    if pf <= 0 or maxdd > 50:
        return -999
    
    # Enhanced composite score
    abs_pnl = abs(total_pnl)
    pnl_component = np.log(max(1, abs_pnl + INITIAL_CAPITAL)) * 0.15
    pf_component = min(pf, 5.0) * 0.25
    dd_component = -maxdd * 0.20
    winp_component = (winp / 100) * 0.15
    sharpe_component = max(0, min(abs(sharpe_ratio), 3.0)) * 0.15
    trade_frequency_bonus = min(num_trades / 200, 1.0) * 0.10
    
    return pf_component + dd_component + winp_component + pnl_component + sharpe_component + trade_frequency_bonus