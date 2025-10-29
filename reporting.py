# reporting.py - Enhanced Results Reporting
import warnings
warnings.filterwarnings("ignore", message=".*Glyph.*missing from font.*")

import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from datetime import datetime
from config import *

def save_outputs(df, best, outdir=OUTPUT_DIR):
    """Save trading results to CSV and generate performance charts"""
    r = best['res']
    invert_tag = "_INVERTED" if best.get('invert', False) else ""
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    
    # Create filename with BB parameters
    tag = f"wf{best['wf']}_ws{best['ws']}_sf{best['sf']:.1f}_ss{best['ss']:.1f}_stop{best['stop']:.3f}_tp{best['tp']:.3f}{invert_tag}"
    trades_path = os.path.join(outdir, f"trades_BB_{ts}_{tag}.csv")
    png_path = os.path.join(outdir, f"equity_BB_{ts}_{tag}.png")
    
    # Save trades
    r['trades'].to_csv(trades_path, index=False)
    
    # Generate enhanced charts
    create_performance_dashboard(r, best, png_path)
    
    return trades_path, png_path

def create_performance_dashboard(r, best, png_path):
    """Create comprehensive performance dashboard"""
    tt, ev = r['eq']
    strategy_type = "🔄 INVERTED BB STRATEGY" if best.get('invert', False) else "📈 BOLLINGER BANDS STRATEGY"
    
    plt.figure(figsize=(16, 12))
    
    # 1. Equity Curve
    plt.subplot(3, 3, 1)
    plt.plot(tt, ev, 'b-', linewidth=2)
    plt.title(f"Equity Curve - Final: ${r['final_capital']:.0f} ({((r['final_capital']/INITIAL_CAPITAL-1)*100):+.1f}%)")
    plt.ylabel("Capital ($)")
    plt.grid(True, alpha=0.3)
    
    # 2. Drawdown
    plt.subplot(3, 3, 2)
    eq_array = np.array(ev)
    peak = np.maximum.accumulate(eq_array)
    dd = (eq_array - peak) / INITIAL_CAPITAL * 100
    plt.fill_between(tt, dd, 0, color='red', alpha=0.3)
    plt.plot(tt, dd, 'r-', linewidth=1)
    plt.title(f"Drawdown - Max: {r['maxdd']:.1f}%")
    plt.ylabel("DD (%)")
    plt.grid(True, alpha=0.3)
    
    # 3. Trade PnL Distribution
    plt.subplot(3, 3, 3)
    if len(r['trades']) > 0:
        plt.hist(r['trades']['pnl'], bins=20, alpha=0.7, edgecolor='black')
        plt.title(f"Trade PnL Distribution - {len(r['trades'])} Trades")
        plt.xlabel("PnL ($)")
        plt.ylabel("Frequency")
        plt.axvline(0, color='red', linestyle='--', alpha=0.7)
        plt.grid(True, alpha=0.3)
    
    # 4. Performance Metrics
    plt.subplot(3, 3, 4)
    plt.axis('off')
    freq = r['frequency']
    bb_params = f"WF:{best['wf']} WS:{best['ws']} SF:{best['sf']:.1f} SS:{best['ss']:.1f}"
    strategy_label = "INVERTED" if best.get('invert', False) else "NORMAL"
    metrics_text = f"""
{strategy_label} BB STRATEGY

BB Parameters: {bb_params}
Stop: {best['stop']:.3f}% TP: {best['tp']:.3f}%

Performance:
  Profit Factor: {r['pf']:.2f}
  Win Rate: {r['winp']:.1f}%
  Sharpe: {r['enhanced'].get('sharpe_ratio', 0):.1f}
  Fitness: {r['fitness']:.3f}

Trade Frequency:
  Per Day: {freq['trades_per_day']:.2f}
  Per Hour: {freq['trades_per_hour']:.3f}

Risk Metrics:
  Avg Win: ${r['enhanced'].get('avg_win', 0):.0f}
  Avg Loss: ${r['enhanced'].get('avg_loss', 0):.0f}
  Max Win Streak: {r['enhanced'].get('max_consecutive_wins', 0)}
  Max Loss Streak: {r['enhanced'].get('max_consecutive_losses', 0)}
    """
    plt.text(0.05, 0.95, metrics_text, fontsize=9, verticalalignment='top', 
             transform=plt.gca().transAxes, fontfamily='monospace')
    
    # 5. Exit Reasons
    plt.subplot(3, 3, 5)
    if len(r['trades']) > 0:
        exit_counts = r['trades']['exit_reason'].value_counts()
        colors = ['lightgreen', 'lightcoral', 'lightblue']
        plt.pie(exit_counts.values, labels=exit_counts.index, autopct='%1.1f%%', colors=colors)
        plt.title("Exit Reasons")
    
    # 6. Hourly Performance
    plt.subplot(3, 3, 6)
    if len(r['trades']) > 0:
        r['trades']['hour'] = pd.to_datetime(r['trades']['entry_time']).dt.hour
        hourly_pnl = r['trades'].groupby('hour')['pnl'].sum()
        colors = ['g' if x > 0 else 'r' for x in hourly_pnl.values]
        plt.bar(hourly_pnl.index, hourly_pnl.values, color=colors, alpha=0.7)
        plt.title("PnL by Hour of Day")
        plt.xlabel("Hour")
        plt.ylabel("Total PnL ($)")
        plt.axhline(0, color='gray', linestyle='-', alpha=0.5)
        plt.grid(True, alpha=0.3)
    
    # 7. Monthly Performance
    plt.subplot(3, 3, 7)
    if len(r['trades']) > 0:
        # Fix timezone warning
        r['trades']['month'] = pd.to_datetime(r['trades']['entry_time']).dt.tz_localize(None).dt.to_period('M')
        monthly_pnl = r['trades'].groupby('month')['pnl'].sum()
        colors = ['g' if x > 0 else 'r' for x in monthly_pnl.values]
        plt.bar(range(len(monthly_pnl)), monthly_pnl.values, color=colors, alpha=0.7)
        plt.title("Monthly PnL")
        plt.xlabel("Month")
        plt.ylabel("PnL ($)")
        plt.xticks(range(len(monthly_pnl)), [str(m) for m in monthly_pnl.index], rotation=45)
        plt.axhline(0, color='gray', linestyle='-', alpha=0.5)
        plt.grid(True, alpha=0.3)
    
    # 8. Rolling Sharpe Ratio
    plt.subplot(3, 3, 8)
    if len(r['trades']) >= 20:
        returns = r['trades']['pnl'].values
        rolling_sharpe = []
        window = 20
        for i in range(window, len(returns)):
            window_returns = returns[i-window:i]
            sharpe = np.mean(window_returns) / (np.std(window_returns) + 1e-8)
            rolling_sharpe.append(sharpe)
        
        plt.plot(rolling_sharpe, 'purple', linewidth=1.5)
        plt.title(f"Rolling Sharpe Ratio (Window: {window})")
        plt.xlabel("Trade Number")
        plt.ylabel("Sharpe Ratio")
        plt.axhline(0, color='gray', linestyle='--', alpha=0.5)
        plt.grid(True, alpha=0.3)
    
    # 9. Trade Duration Analysis
    plt.subplot(3, 3, 9)
    if len(r['trades']) > 0:
        durations = []
        for _, trade in r['trades'].iterrows():
            duration = (pd.to_datetime(trade['exit_time']) - pd.to_datetime(trade['entry_time'])).total_seconds() / 60
            durations.append(duration)
        
        plt.hist(durations, bins=15, alpha=0.7, color='orange', edgecolor='black')
        avg_duration = np.mean(durations)
        plt.axvline(avg_duration, color='red', linestyle='--', 
                   label=f'Avg: {avg_duration:.0f} min')
        plt.title("Trade Duration Distribution")
        plt.xlabel("Duration (minutes)")
        plt.ylabel("Frequency")
        plt.legend()
        plt.grid(True, alpha=0.3)
    
    plt.suptitle(f"{strategy_type} - Performance Dashboard", fontsize=16, fontweight='bold')
    plt.tight_layout()
    plt.savefig(png_path, dpi=150, bbox_inches='tight')
    plt.close()

def print_summary(best):
    """Print comprehensive results summary"""
    r = best['res']
    freq = r.get('frequency', {})  # Safe get with default
    is_inverted = best.get('invert', False)
    
    print(f"\n{'='*90}")
    print(f"BOLLINGER BANDS TRADING SYSTEM v3.0 {'(INVERTED STRATEGY)' if is_inverted else '(NORMAL STRATEGY)'}")
    print(f"{'='*90}")
    
    strategy_emoji = "INVERTED" if is_inverted else "NORMAL"
    print(f"Strategy Type ->  {strategy_emoji} {'INVERTED BB SIGNALS' if is_inverted else 'BOLLINGER BANDS STRATEGY'}")
    
    print(f"\nBollinger Bands Parameters:")
    print(f"  Fast Window     ->  {best['wf']} periods")
    print(f"  Slow Window     ->  {best['ws']} periods") 
    print(f"  Fast Std Dev    ->  {best['sf']:.2f}")
    print(f"  Slow Std Dev    ->  {best['ss']:.2f}")
    print(f"  Stop Loss       ->  {best['stop']:.3f}%")
    print(f"  Take Profit     ->  {best['tp']:.3f}%")
    print(f"  Spread          ->  {best['spr']:.4f}")
    print(f"  Slippage        ->  {best['slp']:.4f}")
    
    print(f"\nCore Performance:")
    print(f"  Profit Factor   ->  {r['pf']:.3f}")
    print(f"  Max Drawdown    ->  {r['maxdd']:.3f}%")
    print(f"  Win Rate        ->  {r['winp']:.2f}%")
    print(f"  Net PnL         ->  ${r['pnl']:.2f}")
    print(f"  Initial Capital ->  ${INITIAL_CAPITAL:,.0f}")
    print(f"  Final Capital   ->  ${r['final_capital']:,.0f}")
    print(f"  Total Return    ->  {((r['final_capital']/INITIAL_CAPITAL-1)*100):+.2f}%")
    print(f"  Fitness Score   ->  {r['fitness']:.3f}")
    
    if is_inverted:
        print(f"\nSTRATEGY INVERSION ANALYSIS:")
        print(f"   • BB squeeze signals reversed for better performance")
        print(f"   • Expansion becomes compression entry signal")
        print(f"   • Strategy performs better in mean-reversion mode")
    
    print(f"\nTrade Activity Analysis:")
    print(f"  Total Trades    ->  {len(r['trades'])}")
    
    # Safe access to frequency data
    if freq:
        print(f"  Trades per Day  ->  {freq.get('trades_per_day', 0):.2f}")
        print(f"  Trades per Hour ->  {freq.get('trades_per_hour', 0):.3f}")
        print(f"  Trading Period  ->  {freq.get('total_days', 0)} days ({freq.get('total_trading_hours', 0):.0f} hours)")
        
        # Frequency assessment
        trades_per_day = freq.get('trades_per_day', 0)
        if trades_per_day < 0.3:
            print(f"  VERY LOW: Less than 0.3 trades/day - strategy very selective")
        elif trades_per_day < 0.5:
            print(f"  LOW: Less than 0.5 trades/day - consider more aggressive parameters")
        elif trades_per_day > 3:
            print(f"  HIGH: More than 3 trades/day - verify not overtrading")
        else:
            print(f"  OPTIMAL: Well-balanced trade frequency")
    else:
        print(f"  No frequency data available")
    
    if ENABLE_ENHANCED_METRICS and r['enhanced']:
        print(f"\nRisk-Adjusted Metrics:")
        print(f"  Sharpe Ratio    ->  {r['enhanced']['sharpe_ratio']:.2f}")
        print(f"  Average Win     ->  ${r['enhanced']['avg_win']:.2f}")
        print(f"  Average Loss    ->  ${r['enhanced']['avg_loss']:.2f}")
        print(f"  Largest Win     ->  ${r['enhanced']['largest_win']:.2f}")
        print(f"  Largest Loss    ->  ${r['enhanced']['largest_loss']:.2f}")
        print(f"  Max Win Streak  ->  {r['enhanced']['max_consecutive_wins']}")
        print(f"  Max Loss Streak ->  {r['enhanced']['max_consecutive_losses']}")
    
    if len(r['trades']) > 0:
        print(f"\nTrade Breakdown:")
        exit_reasons = r['trades']['exit_reason'].value_counts()
        for reason, count in exit_reasons.items():
            pct = (count / len(r['trades'])) * 100
            print(f"  {reason:12} ->  {count:3d} trades ({pct:5.1f}%)")
        
        if ENABLE_POSITION_SIZING:
            avg_size = r['trades']['size'].mean()
            min_size = r['trades']['size'].min()
            max_size = r['trades']['size'].max()
            print(f"\nPosition Sizing:")
            print(f"  Average Size    ->  {avg_size:.2f} units")
            print(f"  Size Range      ->  {min_size:.2f} - {max_size:.2f} units")
    else:
        print(f"\nNo trades generated - strategy too restrictive or invalid parameters")
    
    print(f"\nActive Features:")
    features = [
        ("Bollinger Bands", True),
        ("Strategy Inversion", ENABLE_STRATEGY_INVERSION),
        ("Adaptive Stops", ENABLE_ADAPTIVE_STOPS),
        ("Position Sizing", ENABLE_POSITION_SIZING),
        ("Breakeven Stops", ENABLE_BREAKEVEN),
        ("Trailing Stops", ENABLE_TRAILING_STOP),
        ("Momentum Filter", ENABLE_MOMENTUM_FILTER),
        ("Anti-Noise Filter", ENABLE_ANTI_NOISE),
        ("Quality Filter", ENABLE_QUALITY_FILTER),
        ("Volatility Filter", ENABLE_VOLATILITY_FILTER),
    ]
    
    for name, enabled in features:
        status = "ON" if enabled else "OFF"
        print(f"  {name:20} ->  {status}")
    
    print(f"\n{'='*90}")