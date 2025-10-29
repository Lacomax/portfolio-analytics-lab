# backtest_advanced.py - Professional Backtesting Engine for Advanced BB Strategy
import numpy as np
import pandas as pd
from datetime import datetime
from config import *
from signals_advanced import generate_bb_advanced_signals
from risk_management import calculate_adaptive_stops, calculate_position_size, calculate_quality_filter, calculate_volatility_filter, ExitManager
from metrics import calculate_enhanced_metrics, analyze_trade_frequency, fitness_score

def backtest_bb_advanced_strategy(df, wf, ws, sf, ss, stop_pct, tp_pct, spread, slippage, invert_strategy=False):
    """Main backtesting engine for Advanced Bollinger Bands strategy with sequential alerts"""
    
    # Check if verbose variables exist, otherwise use defaults
    verbose_backtest = globals().get('VERBOSE_BACKTEST', False)
    verbose_signals = globals().get('VERBOSE_SIGNALS', False)
    verbose_final = globals().get('VERBOSE_FINAL_RESULT', True)
    
    # Only show detailed info if verbose mode enabled
    if verbose_backtest:
        print(f"\n🚀 Starting advanced BB backtest...")
        print(f"   Parameters: wf={wf}, ws={ws}, sf={sf}, ss={ss}")
        print(f"   Risk: stop={stop_pct}%, tp={tp_pct}%")
        print(f"   Costs: spread={spread}, slippage={slippage}")
        print(f"   Strategy: {'INVERTED' if invert_strategy else 'NORMAL'}")
    
    # Generate advanced signals
    signals = generate_bb_advanced_signals(df, wf, ws, sf, ss, invert_strategy)
    
    # Calculate filters and risk parameters
    adaptive_stops, adaptive_tps = calculate_adaptive_stops(df, stop_pct, tp_pct)
    quality_filter = calculate_quality_filter(df)
    volatility_filter = calculate_volatility_filter(df)
    trade_filter = quality_filter & volatility_filter
    
    # Initialize trading state
    O, H, L, C, T = df.O.values, df.H.values, df.L.values, df.C.values, df.Datetime
    n = len(df)
    pos = 0
    entry_px = 0.0
    entry_i = 0
    cool = 0
    position_size = 1.0
    current_capital = INITIAL_CAPITAL
    
    trades = []
    eq = [current_capital]
    eq_t = [T.iloc[0]]
    pnl = 0.0
    
    exit_manager = ExitManager()
    
    def enter_long(i):
        return O[i+1] + spread/2 + slippage
    
    def enter_short(i):
        return O[i+1] - spread/2 - slippage
    
    # Trading loop
    i_start = max(ws, VOL_LOOKBACK if ENABLE_ADAPTIVE_STOPS else ws, MOMENTUM_WINDOW if ENABLE_MOMENTUM_FILTER else ws)
    i = i_start
    
    signal_count = 0
    entry_attempts = 0
    
    while i < n-1:
        last_bar = (i == n-2)
        
        # Entry logic
        if pos == 0 and cool == 0 and i >= i_start and trade_filter[i]:
            # Get signals safely
            long_signal = signals['long_signals'][i] if i < len(signals['long_signals']) else False
            short_signal = signals['short_signals'][i] if i < len(signals['short_signals']) else False
            
            entry_attempts += 1
            
            # Avoid conflicting signals
            if long_signal and not short_signal:
                pos = 1
                entry_px = enter_long(i)
                entry_i = i+1
                current_stop_pct = adaptive_stops[i] if ENABLE_ADAPTIVE_STOPS else stop_pct
                stop_price = entry_px * (1 - current_stop_pct/100)
                position_size = calculate_position_size(entry_px, stop_price, current_capital)
                exit_manager.reset()
                exit_manager.original_stop = stop_price
                exit_manager.trailing_stop = stop_price
                signal_count += 1
                if verbose_backtest:
                    print(f"   📈 LONG entry #{signal_count} at bar {i}: ${entry_px:.5f}, size={position_size:.2f}")
                
            elif short_signal and not long_signal:
                pos = -1
                entry_px = enter_short(i)
                entry_i = i+1
                current_stop_pct = adaptive_stops[i] if ENABLE_ADAPTIVE_STOPS else stop_pct
                stop_price = entry_px * (1 + current_stop_pct/100)
                position_size = calculate_position_size(entry_px, stop_price, current_capital)
                exit_manager.reset()
                exit_manager.original_stop = stop_price
                exit_manager.trailing_stop = stop_price
                signal_count += 1
                if verbose_backtest:
                    print(f"   📉 SHORT entry #{signal_count} at bar {i}: ${entry_px:.5f}, size={position_size:.2f}")
            
            if pos != 0:
                i += 1
                continue
        
        # Exit logic
        if pos != 0:
            current_stop_pct = adaptive_stops[entry_i-1] if ENABLE_ADAPTIVE_STOPS else stop_pct
            current_tp_pct = adaptive_tps[entry_i-1] if ENABLE_ADAPTIVE_STOPS else tp_pct
            
            base_stop = entry_px * (1 - current_stop_pct/100) if pos == 1 else entry_px * (1 + current_stop_pct/100)
            take = entry_px * (1 + current_tp_pct/100) if pos == 1 else entry_px * (1 - current_tp_pct/100)
            
            current_price = C[i+1] if i+1 < len(C) else C[i]
            final_stop = exit_manager.calculate_exit_levels(pos, entry_px, current_price, base_stop, take, spread, slippage)
            
            # Check exit conditions
            lo, hi = L[i+1], H[i+1]
            exit_reason = None
            px = None
            
            if pos == 1:  # Long position
                touched_stop = lo <= final_stop
                touched_tp = hi >= take
                
                if touched_stop and touched_tp:
                    px = final_stop
                    exit_reason = 'SL'
                elif touched_tp:
                    px = take
                    exit_reason = 'TP'
                elif touched_stop:
                    px = final_stop
                    exit_reason = 'SL'
                elif last_bar:
                    px = C[i+1] + spread/2 + slippage
                    exit_reason = 'EOD'
                
                if px is not None:
                    tpnl = (px - entry_px) * position_size
                    pnl += tpnl
                    current_capital += tpnl
                    result_emoji = "✅" if tpnl > 0 else "❌"
                    trades.append((T.iloc[entry_i], 'LONG', entry_px, T.iloc[i+1], px, tpnl, position_size, exit_reason))
                    eq.extend([eq[-1], eq[-1] + tpnl])
                    eq_t.extend([T.iloc[entry_i], T.iloc[i+1]])
                    if verbose_backtest:
                        print(f"   {result_emoji} LONG exit: ${px:.5f} -> PnL: ${tpnl:.2f} ({exit_reason})")
                    pos = 0
                    cool = COOLDOWN
                    
            else:  # Short position
                touched_stop = hi >= final_stop
                touched_tp = lo <= take
                
                if touched_stop and touched_tp:
                    px = final_stop
                    exit_reason = 'SL'
                elif touched_tp:
                    px = take
                    exit_reason = 'TP'
                elif touched_stop:
                    px = final_stop
                    exit_reason = 'SL'
                elif last_bar:
                    px = C[i+1] - spread/2 - slippage
                    exit_reason = 'EOD'
                
                if px is not None:
                    tpnl = (entry_px - px) * position_size
                    pnl += tpnl
                    current_capital += tpnl
                    result_emoji = "✅" if tpnl > 0 else "❌"
                    trades.append((T.iloc[entry_i], 'SHORT', entry_px, T.iloc[i+1], px, tpnl, position_size, exit_reason))
                    eq.extend([eq[-1], eq[-1] + tpnl])
                    eq_t.extend([T.iloc[entry_i], T.iloc[i+1]])
                    if verbose_backtest:
                        print(f"   {result_emoji} SHORT exit: ${px:.5f} -> PnL: ${tpnl:.2f} ({exit_reason})")
                    pos = 0
                    cool = COOLDOWN
        else:
            cool = max(0, cool - 1)
        
        i += 1
    
    # Only show detailed backtest results if verbose enabled
    if verbose_backtest:
        print(f"\n📊 Backtest completed:")
        print(f"   Entry attempts: {entry_attempts}")
        print(f"   Signals generated: {signal_count}")
        print(f"   Trades executed: {len(trades)}")
    
    # Calculate results
    if len(trades) == 0:
        if verbose_backtest:
            print("⚠️ No trades generated - strategy too restrictive or invalid parameters")
        return {
            'pf': 0.0, 'maxdd': 0.0, 'winp': 0.0, 'pnl': 0.0, 'fitness': -999,
            'trades': pd.DataFrame(columns=['entry_time','side','entry_px','exit_time','exit_px','pnl','size','exit_reason']),
            'eq': (eq_t, eq), 'enhanced': {}, 'final_capital': INITIAL_CAPITAL, 'frequency': {}, 
            'inverted': invert_strategy, 'strategy_type': 'ADVANCED_BB'
        }
    
    tr = pd.DataFrame(trades, columns=['entry_time','side','entry_px','exit_time','exit_px','pnl','size','exit_reason'])
    wins = tr[tr.pnl > 0]['pnl'].sum()
    losses = -tr[tr.pnl <= 0]['pnl'].sum()
    pf = wins / (losses + 1e-12)
    
    # Calculate maximum drawdown
    e = np.array(eq)
    peak = np.maximum.accumulate(e)
    dd = (e - peak)
    maxdd = -dd.min() if len(dd) else 0.0
    maxdd_pct = (maxdd / INITIAL_CAPITAL) * 100
    
    winp = (tr.pnl > 0).mean() * 100.0
    total_pnl = tr.pnl.sum()
    
    # Enhanced metrics
    enhanced = calculate_enhanced_metrics(tr)
    frequency = analyze_trade_frequency(df, tr)
    sharpe_ratio = enhanced.get('sharpe_ratio', 0)
    fitness = fitness_score(pf, maxdd_pct, winp, total_pnl, len(tr), sharpe_ratio)
    
    # Only show detailed results if verbose enabled  
    if verbose_backtest:
        print(f"📈 Results summary:")
        print(f"   Profit Factor: {pf:.2f}")
        print(f"   Max Drawdown: {maxdd_pct:.1f}%")
        print(f"   Win Rate: {winp:.1f}%")
        print(f"   Total PnL: ${total_pnl:.2f}")
        print(f"   Final Capital: ${current_capital:.2f}")
        print(f"   Fitness: {fitness:.3f}")
    
    return {
        'pf': pf, 'maxdd': maxdd_pct, 'winp': winp, 'pnl': total_pnl, 'fitness': fitness,
        'trades': tr, 'eq': (eq_t, eq), 'enhanced': enhanced, 'final_capital': current_capital,
        'frequency': frequency, 'inverted': invert_strategy, 'strategy_type': 'ADVANCED_BB',
        'debug_signals': signals.get('debug_info', {})
    }