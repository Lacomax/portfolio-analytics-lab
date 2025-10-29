# main_advanced.py - Sistema Avanzado de Bollinger Bands v3.1
"""
Sistema Avanzado de Bollinger Bands con Alertas Secuenciales
Nueva estrategia con sistema de 3 alertas para entradas más precisas
"""

import sys
import os
from datetime import datetime

# Import DEBUG configuration (less restrictive)
print("🔧 Loading DEBUG configuration (less restrictive)...")
from config_debug import *  # Use debug config instead of normal config

from utils import load_csv, validate_data, calculate_time_elapsed
from backtest_advanced import backtest_bb_advanced_strategy
from optimizer_advanced_debug import multi_start_optimization_advanced_debug

def main():
    """Main execution function for advanced BB strategy"""
    print(f"{'='*90}")
    print(f"SISTEMA AVANZADO BOLLINGER BANDS v3.1 - ALERTAS SECUENCIALES")
    print(f"{'='*90}")
    
    # Load and validate data
    try:
        print("Loading data...")
        df = load_csv(CSV_PATH)
        validate_data(df)
        
        print(f"✅ Loaded {len(df)} bars from {df.Datetime.iloc[0]} to {df.Datetime.iloc[-1]}")
        print(f"   Session: {SESSION_FROM[0]:02d}:{SESSION_FROM[1]:02d} - {SESSION_TO[0]:02d}:{SESSION_TO[1]:02d} {SESSION_TZ}")
        
    except Exception as e:
        print(f"❌ Data loading error: {e}")
        return
    
    # Test the new strategy with sample parameters first
    print(f"\n🧪 Testing Advanced BB Strategy...")
    print(f"   This strategy uses sequential alerts for more precise entries:")
    print(f"   • SHORT: Alert1(band expansion) → Alert2(positioning) → Alert3(price cross)")
    print(f"   • LONG: Symmetric logic with opposite conditions")
    print(f"   • Cancellation: Price breaks out of setup conditions")
    
    # Configuration summary
    print(f"\nSystem Configuration:")
    print(f"  Initial Capital     ->  ${INITIAL_CAPITAL:,}")
    print(f"  Risk per Trade      ->  {RISK_PER_TRADE*100:.1f}%")
    print(f"  Min Trades Required ->  {MIN_TRADES_REQUIRED}")
    
    # Feature status
    active_features = sum([
        ENABLE_ANTI_NOISE, ENABLE_ADAPTIVE_STOPS, ENABLE_QUALITY_FILTER,
        ENABLE_VOLATILITY_FILTER, ENABLE_BREAKEVEN, ENABLE_TRAILING_STOP,
        ENABLE_POSITION_SIZING, ENABLE_MOMENTUM_FILTER, ENABLE_STRATEGY_INVERSION,
        ENABLE_ENHANCED_METRICS
    ])
    print(f"  Active Features     ->  {active_features}/10")
    
    # Quick test with default parameters
    print(f"\n🔍 Quick test with sample parameters...")
    sample_result = backtest_bb_advanced_strategy(
        df, wf=7, ws=40, sf=2.0, ss=1.5, 
        stop_pct=1.0, tp_pct=2.0, spread=0.0, slippage=0.0, 
        invert_strategy=False
    )
    
    if len(sample_result['trades']) == 0:
        print("⚠️  No trades in quick test - strategy very selective")
        print("   This is expected for advanced strategy, but let's continue...")
    else:
        print(f"✅ Quick test successful: {len(sample_result['trades'])} trades, PnL: ${sample_result['pnl']:.2f}")
        print(f"   Win rate: {sample_result['winp']:.1f}%, PF: {sample_result['pf']:.2f}")
    
    # REDUCED Optimization parameters for debugging
    print(f"\n🔧 DEBUGGING MODE - Reduced Parameter Space")
    print(f"   Using minimal grid for faster testing...")
    
    total_debug_combinations = len(GRID_WF) * len(GRID_WS) * len(GRID_SF) * len(GRID_SS) * len(GRID_STOP) * len(GRID_TP) * len(GRID_SPR) * len(GRID_SLP)
    if ENABLE_STRATEGY_INVERSION:
        total_debug_combinations *= 2
    
    print(f"\nDEBUG Advanced BB Optimization:")
    print(f"  Strategy Type       ->  Sequential Alert System (DEBUG)")
    print(f"  Fast Windows        ->  {GRID_WF}")
    print(f"  Slow Windows        ->  {GRID_WS}")
    print(f"  Fast Std Devs       ->  {GRID_SF}")
    print(f"  Slow Std Devs       ->  {GRID_SS}")
    print(f"  Grid Combinations   ->  {total_debug_combinations}")
    print(f"  Random Trials       ->  {RAND_TRIALS}")
    print(f"  Local Iterations    ->  {BAYES_ITERS}")
    print(f"  Multi-start Runs    ->  {MULTI_START_RUNS}")
    print(f"  Strategy Inversion  ->  {'ENABLED' if ENABLE_STRATEGY_INVERSION else 'DISABLED'}")
    
    total_evaluations = (total_debug_combinations + RAND_TRIALS + BAYES_ITERS) * MULTI_START_RUNS
    print(f"  Total Evaluations   ->  ~{total_evaluations}")
    print(f"  ⚡ FAST DEBUG MODE: Should complete in <2 minutes")
    
    print(f"\n🔄 Strategy Logic Summary:")
    print(f"  SHORT Alerts:")
    print(f"    1️⃣ Band expansion: fl crosses above su")
    print(f"    2️⃣ Price positioning: fu > hl2 > fm > fl > su")
    print(f"    3️⃣ Entry trigger: price crosses fm downward")
    print(f"    ❌ Cancellation: hl2 > fu OR fl < su")
    print(f"  LONG Alerts:")
    print(f"    1️⃣ Band expansion: fu crosses above sl")
    print(f"    2️⃣ Price positioning: sl < fu < hl2 < fm < fl < su")
    print(f"    3️⃣ Entry trigger: price crosses fm upward")
    print(f"    ❌ Cancellation: hl2 < fl OR fu < sl")
    
    # Start optimization  
    print(f"\n🚀 Starting DEBUG Advanced BB optimization...")
    start_time = datetime.now()
    
    try:
        best = multi_start_optimization_advanced_debug(df)
        
        if best is None:
            print("❌ DEBUG Optimization failed - no valid parameters found")
            return
        
        end_time = datetime.now()
        optimization_time = calculate_time_elapsed(start_time)
        
        print(f"\n{'='*90}")
        print(f"DEBUG ADVANCED OPTIMIZATION COMPLETED")
        print(f"{'='*90}")
        print(f"Optimization time: {optimization_time}")
        print(f"Final best fitness: {best['res']['fitness']:.3f}")
        print(f"Strategy type: {'INVERTED' if best.get('invert', False) else 'NORMAL'} Advanced BB")
        
        # Print detailed results
        print_summary_advanced(best)
        
        # Save outputs
        print(f"\n💾 Saving DEBUG results...")
        trades_path, png_path = save_outputs_advanced(df, best)
        print(f"✅ Trades saved: {trades_path}")
        print(f"✅ Charts saved: {png_path}")
        
        # Final summary
        r = best['res']
        print(f"\n🎯 DEBUG ADVANCED BB RESULTS:")
        print(f"   Strategy: {'🔄 Inverted' if best.get('invert', False) else '📈 Normal'} Advanced BB (Sequential Alerts)")
        print(f"   Return: {((r['final_capital']/INITIAL_CAPITAL-1)*100):+.2f}% ({len(r['trades'])} trades)")
        print(f"   Risk-Reward: PF={r['pf']:.2f}, MaxDD={r['maxdd']:.1f}%, Win%={r['winp']:.1f}%")
        
        if r['frequency']:
            print(f"   Frequency: {r['frequency']['trades_per_day']:.2f} trades/day")
        
        # Debug assessment
        print(f"\n📊 DEBUG ASSESSMENT:")
        if len(r['trades']) == 0:
            print(f"   ❌ No trades generated - strategy too restrictive")
            print(f"   💡 Try different parameters or check alert conditions")
        elif len(r['trades']) < 10:
            print(f"   ⚠️  Very few trades ({len(r['trades'])}) - strategy very selective")
            print(f"   🔍 This might be expected for advanced strategy")
        elif r['pf'] < 1.0:
            print(f"   ❌ Profit Factor < 1.0 - strategy loses money overall")
            print(f"   💡 Need parameter adjustment or different approach")
        elif r['maxdd'] > 20:
            print(f"   ⚠️  High drawdown ({r['maxdd']:.1f}%) - risk management needed")
        else:
            print(f"   ✅ Reasonable performance for advanced strategy")
            print(f"   🎯 Ready for full optimization if satisfied")
        
        print(f"\n💡 NEXT STEPS:")
        print(f"   1. If results look good → Run full optimization")
        print(f"   2. If no/few trades → Check alert logic or parameters") 
        print(f"   3. If poor performance → Try different parameter ranges")
        print(f"   4. Compare with traditional BB strategy results")
        
        print(f"\n{'='*90}")
        
    except Exception as e:
        print(f"❌ DEBUG Optimization error: {e}")
        import traceback
        traceback.print_exc()

def print_summary_advanced(best):
    """Print comprehensive results summary for advanced strategy"""
    r = best['res']
    freq = r.get('frequency', {})
    is_inverted = best.get('invert', False)
    
    print(f"\n{'='*90}")
    print(f"SISTEMA AVANZADO BOLLINGER BANDS v3.1 {'(INVERTED STRATEGY)' if is_inverted else '(NORMAL STRATEGY)'}")
    print(f"{'='*90}")
    
    strategy_type = f"🔄 INVERTED ADVANCED BB" if is_inverted else f"📈 ADVANCED BB (SEQUENTIAL ALERTS)"
    print(f"Strategy Type ->  {strategy_type}")
    
    print(f"\nBollinger Bands Parameters:")
    print(f"  Fast Window     ->  {best['wf']} periods")
    print(f"  Slow Window     ->  {best['ws']} periods") 
    print(f"  Fast Std Dev    ->  {best['sf']:.2f}")
    print(f"  Slow Std Dev    ->  {best['ss']:.2f}")
    print(f"  Stop Loss       ->  {best['stop']:.3f}%")
    print(f"  Take Profit     ->  {best['tp']:.3f}%")
    print(f"  Spread          ->  {best['spr']:.4f}")
    print(f"  Slippage        ->  {best['slp']:.4f}")
    
    print(f"\nAdvanced Strategy Logic:")
    if is_inverted:
        print(f"  🔄 INVERTED SIGNALS: Entry/exit signals are reversed")
        print(f"     • Original SHORT alerts become LONG entries")
        print(f"     • Original LONG alerts become SHORT entries")
    else:
        print(f"  📊 SEQUENTIAL ALERTS: 3-phase entry system")
        print(f"     • Phase 1: Band expansion detection")
        print(f"     • Phase 2: Price positioning confirmation")
        print(f"     • Phase 3: Price crossing trigger")
    
    print(f"\nCore Performance:")
    print(f"  Profit Factor   ->  {r['pf']:.3f}")
    print(f"  Max Drawdown    ->  {r['maxdd']:.3f}%")
    print(f"  Win Rate        ->  {r['winp']:.2f}%")
    print(f"  Net PnL         ->  ${r['pnl']:.2f}")
    print(f"  Initial Capital ->  ${INITIAL_CAPITAL:,.0f}")
    print(f"  Final Capital   ->  ${r['final_capital']:,.0f}")
    print(f"  Total Return    ->  {((r['final_capital']/INITIAL_CAPITAL-1)*100):+.2f}%")
    print(f"  Fitness Score   ->  {r['fitness']:.3f}")
    
    print(f"\nTrade Activity Analysis:")
    print(f"  Total Trades    ->  {len(r['trades'])}")
    
    # Safe access to frequency data
    if freq:
        print(f"  Trades per Day  ->  {freq.get('trades_per_day', 0):.2f}")
        print(f"  Trades per Hour ->  {freq.get('trades_per_hour', 0):.3f}")
        print(f"  Trading Period  ->  {freq.get('total_days', 0)} days ({freq.get('total_trading_hours', 0):.0f} hours)")
        
        # Frequency assessment for advanced strategy
        trades_per_day = freq.get('trades_per_day', 0)
        if trades_per_day < 0.2:
            print(f"  📉 VERY SELECTIVE: <0.2 trades/day - highly restrictive advanced logic")
        elif trades_per_day < 0.4:
            print(f"  🎯 SELECTIVE: <0.4 trades/day - good for precision trading")
        elif trades_per_day > 2:
            print(f"  ⚡ ACTIVE: >2 trades/day - verify signal quality")
        else:
            print(f"  ✅ BALANCED: Optimal trade frequency for advanced strategy")
    
    # Enhanced metrics
    if ENABLE_ENHANCED_METRICS and r['enhanced']:
        print(f"\nRisk-Adjusted Metrics:")
        print(f"  Sharpe Ratio    ->  {r['enhanced']['sharpe_ratio']:.2f}")
        print(f"  Average Win     ->  ${r['enhanced']['avg_win']:.2f}")
        print(f"  Average Loss    ->  ${r['enhanced']['avg_loss']:.2f}")
        print(f"  Largest Win     ->  ${r['enhanced']['largest_win']:.2f}")
        print(f"  Largest Loss    ->  ${r['enhanced']['largest_loss']:.2f}")
        print(f"  Max Win Streak  ->  {r['enhanced']['max_consecutive_wins']}")
        print(f"  Max Loss Streak ->  {r['enhanced']['max_consecutive_losses']}")
    
    # Trade breakdown
    if len(r['trades']) > 0:
        print(f"\nTrade Breakdown:")
        exit_reasons = r['trades']['exit_reason'].value_counts()
        for reason, count in exit_reasons.items():
            pct = (count / len(r['trades'])) * 100
            print(f"  {reason:12} ->  {count:3d} trades ({pct:5.1f}%)")
    
    print(f"\nAdvanced Strategy Features:")
    features = [
        ("Sequential Alerts", True),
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

def save_outputs_advanced(df, best, outdir=OUTPUT_DIR):
    """Save trading results for advanced strategy - DEBUG SAFE"""
    r = best['res']
    invert_tag = "_INVERTED" if best.get('invert', False) else ""
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    
    # Create filename with advanced BB parameters
    tag = f"ADVANCED_DEBUG_wf{best['wf']}_ws{best['ws']}_sf{best['sf']:.1f}_ss{best['ss']:.1f}_stop{best['stop']:.3f}_tp{best['tp']:.3f}{invert_tag}"
    trades_path = os.path.join(outdir, f"trades_ADVANCED_DEBUG_{ts}_{tag}.csv")
    png_path = os.path.join(outdir, f"equity_ADVANCED_DEBUG_{ts}_{tag}.png")
    
    # Save trades with additional info
    if len(r['trades']) > 0:
        trades_df = r['trades'].copy()
        trades_df['strategy_type'] = 'ADVANCED_BB_DEBUG'
        trades_df['inverted'] = best.get('invert', False)
        trades_df.to_csv(trades_path, index=False)
        print(f"✅ Trades saved: {len(r['trades'])} trades")
    else:
        # Create empty trades file
        import pandas as pd
        empty_trades = pd.DataFrame(columns=['entry_time','side','entry_px','exit_time','exit_px','pnl','size','exit_reason','strategy_type','inverted'])
        empty_trades.to_csv(trades_path, index=False)
        print(f"⚠️ No trades to save - created empty file")
    
    # Generate DEBUG charts - skip complex charts if no trades
    try:
        create_performance_dashboard_debug(r, best, png_path)
        print(f"✅ DEBUG Charts saved")
    except Exception as e:
        print(f"⚠️ Chart generation skipped: {e}")
        # Create simple equity curve plot instead
        import matplotlib.pyplot as plt
        
        plt.figure(figsize=(12, 6))
        tt, ev = r['eq']
        plt.plot(tt, ev, 'b-', linewidth=2)
        plt.title(f"Advanced BB DEBUG - Equity Curve")
        plt.ylabel("Capital ($)")
        plt.grid(True, alpha=0.3)
        
        strategy_type = "INVERTED" if best.get('invert', False) else "NORMAL"
        plt.suptitle(f"{strategy_type} Advanced BB DEBUG Results", fontsize=14)
        
        plt.tight_layout()
        plt.savefig(png_path, dpi=150, bbox_inches='tight')
        plt.close()
        print(f"✅ Simple equity chart saved")
    
    return trades_path, png_path

def create_performance_dashboard_debug(r, best, png_path):
    """Create simple performance dashboard for DEBUG"""
    import matplotlib.pyplot as plt
    import numpy as np
    
    tt, ev = r['eq']
    strategy_type = "🔄 INVERTED BB DEBUG" if best.get('invert', False) else "📈 ADVANCED BB DEBUG"
    
    plt.figure(figsize=(15, 10))
    
    # 1. Equity Curve
    plt.subplot(2, 3, 1)
    plt.plot(tt, ev, 'b-', linewidth=2)
    plt.title(f"Equity Curve - Final: ${r['final_capital']:.0f}")
    plt.ylabel("Capital ($)")
    plt.grid(True, alpha=0.3)
    
    # 2. Drawdown
    plt.subplot(2, 3, 2)
    eq_array = np.array(ev)
    peak = np.maximum.accumulate(eq_array)
    dd = (eq_array - peak) / INITIAL_CAPITAL * 100
    plt.fill_between(tt, dd, 0, color='red', alpha=0.3)
    plt.plot(tt, dd, 'r-', linewidth=1)
    plt.title(f"Drawdown - Max: {r['maxdd']:.1f}%")
    plt.ylabel("DD (%)")
    plt.grid(True, alpha=0.3)
    
    # 3. Trade PnL Distribution
    plt.subplot(2, 3, 3)
    if len(r['trades']) > 0:
        plt.hist(r['trades']['pnl'], bins=min(20, len(r['trades'])), alpha=0.7, edgecolor='black')
        plt.title(f"Trade PnL - {len(r['trades'])} Trades")
        plt.xlabel("PnL ($)")
        plt.ylabel("Frequency")
        plt.axvline(0, color='red', linestyle='--', alpha=0.7)
        plt.grid(True, alpha=0.3)
    else:
        plt.text(0.5, 0.5, 'No Trades\nGenerated', ha='center', va='center', 
                transform=plt.gca().transAxes, fontsize=14)
        plt.title("No Trades")
    
    # 4. Performance Metrics
    plt.subplot(2, 3, 4)
    plt.axis('off')
    
    # Safe access to frequency data
    freq = r.get('frequency', {})
    trades_per_day = freq.get('trades_per_day', 0.0)
    trades_per_hour = freq.get('trades_per_hour', 0.0)
    
    bb_params = f"WF:{best['wf']} WS:{best['ws']} SF:{best['sf']:.1f} SS:{best['ss']:.1f}"
    strategy_label = "INVERTED DEBUG" if best.get('invert', False) else "NORMAL DEBUG"
    
    metrics_text = f"""
{strategy_label} ADVANCED BB

Parameters: {bb_params}
Stop: {best['stop']:.3f}% TP: {best['tp']:.3f}%

Performance:
  Profit Factor: {r['pf']:.2f}
  Win Rate: {r['winp']:.1f}%
  Fitness: {r['fitness']:.3f}
  
Trade Activity:
  Total Trades: {len(r['trades'])}
  Per Day: {trades_per_day:.2f}
  Per Hour: {trades_per_hour:.3f}

Risk Metrics:
  Max Drawdown: {r['maxdd']:.1f}%
  Total Return: {((r['final_capital']/INITIAL_CAPITAL-1)*100):+.2f}%
    """
    plt.text(0.05, 0.95, metrics_text, fontsize=9, verticalalignment='top', 
             transform=plt.gca().transAxes, fontfamily='monospace')
    
    # 5. Exit Reasons
    plt.subplot(2, 3, 5)
    if len(r['trades']) > 0:
        exit_counts = r['trades']['exit_reason'].value_counts()
        colors = ['lightgreen', 'lightcoral', 'lightblue', 'yellow'][:len(exit_counts)]
        plt.pie(exit_counts.values, labels=exit_counts.index, autopct='%1.1f%%', colors=colors)
        plt.title("Exit Reasons")
    else:
        plt.text(0.5, 0.5, 'No Trades', ha='center', va='center', fontsize=14)
        plt.title("No Exit Data")
    
    # 6. Simple Statistics
    plt.subplot(2, 3, 6)
    plt.axis('off')
    
    if len(r['trades']) > 0:
        wins = len(r['trades'][r['trades']['pnl'] > 0])
        losses = len(r['trades'][r['trades']['pnl'] <= 0])
        avg_win = r['trades'][r['trades']['pnl'] > 0]['pnl'].mean() if wins > 0 else 0
        avg_loss = r['trades'][r['trades']['pnl'] <= 0]['pnl'].mean() if losses > 0 else 0
        
        stats_text = f"""
DEBUG STATISTICS

Trade Summary:
  Winning Trades: {wins}
  Losing Trades: {losses}
  
Average Results:
  Avg Win: ${avg_win:.2f}
  Avg Loss: ${avg_loss:.2f}
  
Strategy Type:
  Advanced BB with
  Sequential Alerts
        """
    else:
        stats_text = f"""
DEBUG STATISTICS

No Trades Generated

Possible Issues:
  - Strategy too selective
  - Alert conditions not met
  - Parameter constraints
  
Check alert logic and
parameter ranges
        """
    
    plt.text(0.05, 0.95, stats_text, fontsize=9, verticalalignment='top', 
             transform=plt.gca().transAxes, fontfamily='monospace')
    
    plt.suptitle(f"{strategy_type} - DEBUG Performance Dashboard", fontsize=14, fontweight='bold')
    plt.tight_layout()
    plt.savefig(png_path, dpi=150, bbox_inches='tight')
    plt.close()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ Advanced optimization interrupted by user")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()