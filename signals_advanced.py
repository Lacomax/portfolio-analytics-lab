# signals_advanced.py - Sistema de Alertas Secuenciales para Bollinger Bands
import numpy as np
import pandas as pd
from config import *

def generate_bb_advanced_signals(df, wf, ws, sf, ss, invert_strategy=False):
    """
    Estrategia avanzada de BB con sistema de alertas secuenciales
    
    ESTRATEGIA SHORT:
    - Alerta1: fl pasa de <su a >su (expansión de bandas)
    - Alerta2: fu>hl2>fm>fl>su (precio entre bandas rápidas, arriba de media)
    - Alerta3: precio cruza fm hacia abajo -> SEÑAL SHORT
    - Cancelación: hl2>fu o fl<su
    
    ESTRATEGIA LONG (simétrica):
    - Alerta1: fu pasa de <sl a >sl 
    - Alerta2: sl<fu<hl2<fm<fl<su (precio entre bandas rápidas, abajo de media)
    - Alerta3: precio cruza fm hacia arriba -> SEÑAL LONG
    - Cancelación: hl2<fl o fu<sl
    """
    
    try:
        # Validate parameters
        if wf >= ws:
            raise ValueError(f"Fast window ({wf}) must be smaller than slow window ({ws})")
        
        # Check if verbose variables exist at the very beginning
        verbose_signals = globals().get('VERBOSE_SIGNALS', False)
        verbose_final = globals().get('VERBOSE_FINAL_RESULT', True)
        
        closes = df['C'].values
        highs = df['H'].values  
        lows = df['L'].values
        hl2 = (highs + lows) / 2
        
        # Vectorized BB calculation
        hl2_series = pd.Series(hl2)
        
        fast_ma = hl2_series.rolling(wf, min_periods=wf).mean()
        fast_std = hl2_series.rolling(wf, min_periods=wf).std()
        slow_ma = hl2_series.rolling(ws, min_periods=ws).mean()
        slow_std = hl2_series.rolling(ws, min_periods=ws).std()
        
        # Calculate bands and fill NaN
        fm = fast_ma.fillna(0).values  # Fast middle (media rápida)
        fl = (fast_ma - fast_std * sf).fillna(0).values  # Fast lower
        fu = (fast_ma + fast_std * sf).fillna(0).values  # Fast upper
        sl = (slow_ma - slow_std * ss).fillna(0).values  # Slow lower  
        su = (slow_ma + slow_std * ss).fillna(0).values  # Slow upper
        
        # Valid mask
        valid_mask = (~np.isnan(fast_ma.values)) & (~np.isnan(slow_ma.values))
        n = len(hl2)
        
        # Initialize signal arrays and state tracking
        long_signals = np.zeros(n, dtype=bool)
        short_signals = np.zeros(n, dtype=bool)
        
        # Alert states
        long_alert1 = np.zeros(n, dtype=bool)  # fu crosses above sl
        long_alert2 = np.zeros(n, dtype=bool)  # positioning
        short_alert1 = np.zeros(n, dtype=bool)  # fl crosses above su
        short_alert2 = np.zeros(n, dtype=bool)  # positioning
        
        if not np.any(valid_mask):
            print("⚠️ Warning: No valid BB calculations possible")
            return _empty_advanced_signals(n)
        
        # State tracking variables
        long_alerts_active = False
        short_alerts_active = False
        long_alert1_triggered = False
        long_alert2_triggered = False
        short_alert1_triggered = False
        short_alert2_triggered = False
        
        print(f"🔍 Generating advanced BB signals for {n} bars...")
        print(f"   Fast: {wf} periods, Slow: {ws} periods")
        print(f"   Fast std: {sf}, Slow std: {ss}")
        
        # Process each bar starting from when BB is valid
        start_idx = max(ws, wf) + 1  # Need previous bar for transitions
        
        # Debug counters
        debug_counts = {
            'long_alert1': 0, 'long_alert2': 0, 'long_signals': 0,
            'short_alert1': 0, 'short_alert2': 0, 'short_signals': 0,
            'long_cancellations': 0, 'short_cancellations': 0
        }
        
        for i in range(start_idx, n):
            if not valid_mask[i]:
                continue
                
            # Current and previous values
            curr_hl2 = hl2[i]
            prev_hl2 = hl2[i-1] if i > 0 else curr_hl2
            
            curr_fm = fm[i]
            curr_fl = fl[i]
            curr_fu = fu[i]
            curr_sl = sl[i]
            curr_su = su[i]
            
            prev_fl = fl[i-1] if i > 0 else curr_fl
            prev_fu = fu[i-1] if i > 0 else curr_fu
            prev_su = su[i-1] if i > 0 else curr_su
            prev_sl = sl[i-1] if i > 0 else curr_sl
            prev_fm = fm[i-1] if i > 0 else curr_fm
            
            # =========================
            # LONG STRATEGY LOGIC
            # =========================
            
            # Check for LONG cancellation conditions first
            long_cancel_condition1 = curr_hl2 < curr_fl  # hl2 < fl
            long_cancel_condition2 = curr_fu < curr_sl   # fu < sl
            
            if long_alerts_active and (long_cancel_condition1 or long_cancel_condition2):
                long_alerts_active = False
                long_alert1_triggered = False
                long_alert2_triggered = False
                debug_counts['long_cancellations'] += 1
                if i < 50:  # Debug only first 50 bars
                    cancel_reason = "hl2<fl" if long_cancel_condition1 else "fu<sl"
                    print(f"   Bar {i}: LONG cancelled ({cancel_reason})")
            
            # LONG Alert 1: fu crosses from <sl to >sl (band expansion)
            if not long_alerts_active:
                if prev_fu <= prev_sl and curr_fu > curr_sl:  # Changed to <= for better detection
                    long_alert1_triggered = True
                    long_alerts_active = True
                    long_alert1[i] = True
                    debug_counts['long_alert1'] += 1
                    if i < 50:
                        print(f"   Bar {i}: LONG Alert1 - fu({curr_fu:.5f}) > sl({curr_sl:.5f})")
            
            # LONG Alert 2: sl < fu < hl2 < fm < fl < su (positioning) - FIXED ORDER
            if long_alerts_active and long_alert1_triggered:
                # Simplified condition - price between bands, below fast middle
                long_positioning = (curr_sl < curr_fu and curr_fu < curr_hl2 and curr_hl2 < curr_fm and curr_fm < curr_fl and curr_fl < curr_su)
                if long_positioning:
                    if not long_alert2_triggered:
                        debug_counts['long_alert2'] += 1
                        if i < 50:
                            print(f"   Bar {i}: LONG Alert2 - Positioning OK")
                    long_alert2_triggered = True
                    long_alert2[i] = True
            
            # LONG Alert 3: Price crosses fm upward (entry signal)
            if long_alerts_active and long_alert1_triggered and long_alert2_triggered:
                if prev_hl2 <= prev_fm and curr_hl2 > curr_fm:  # Cross up through fm
                    long_signals[i] = True
                    long_alerts_active = False  # Reset after signal
                    long_alert1_triggered = False
                    long_alert2_triggered = False
                    debug_counts['long_signals'] += 1
                    if i < 50:
                        print(f"   Bar {i}: 🟢 LONG SIGNAL - hl2({curr_hl2:.5f}) > fm({curr_fm:.5f})")
            
            # =========================
            # SHORT STRATEGY LOGIC  
            # =========================
            
            # Check for SHORT cancellation conditions first
            short_cancel_condition1 = curr_hl2 > curr_fu  # hl2 > fu
            short_cancel_condition2 = curr_fl < curr_su   # fl < su
            
            if short_alerts_active and (short_cancel_condition1 or short_cancel_condition2):
                short_alerts_active = False
                short_alert1_triggered = False
                short_alert2_triggered = False
                debug_counts['short_cancellations'] += 1
                if i < 50:
                    cancel_reason = "hl2>fu" if short_cancel_condition1 else "fl<su"
                    print(f"   Bar {i}: SHORT cancelled ({cancel_reason})")
            
            # SHORT Alert 1: fl crosses from <su to >su (band expansion)
            if not short_alerts_active:
                if prev_fl <= prev_su and curr_fl > curr_su:  # Changed to <= for better detection
                    short_alert1_triggered = True
                    short_alerts_active = True
                    short_alert1[i] = True
                    debug_counts['short_alert1'] += 1
                    if i < 50:
                        print(f"   Bar {i}: SHORT Alert1 - fl({curr_fl:.5f}) > su({curr_su:.5f})")
            
            # SHORT Alert 2: fu > hl2 > fm > fl > su (positioning) - VERIFIED ORDER
            if short_alerts_active and short_alert1_triggered:
                # Price between bands, above fast middle
                short_positioning = (curr_fu > curr_hl2 and curr_hl2 > curr_fm and curr_fm > curr_fl and curr_fl > curr_su)
                if short_positioning:
                    if not short_alert2_triggered:
                        debug_counts['short_alert2'] += 1
                        if i < 50:
                            print(f"   Bar {i}: SHORT Alert2 - Positioning OK")
                    short_alert2_triggered = True
                    short_alert2[i] = True
            
            # SHORT Alert 3: Price crosses fm downward (entry signal)
            if short_alerts_active and short_alert1_triggered and short_alert2_triggered:
                if prev_hl2 >= prev_fm and curr_hl2 < curr_fm:  # Cross down through fm
                    short_signals[i] = True
                    short_alerts_active = False  # Reset after signal
                    short_alert1_triggered = False
                    short_alert2_triggered = False
                    debug_counts['short_signals'] += 1
                    if i < 50:
                        print(f"   Bar {i}: 🔴 SHORT SIGNAL - hl2({curr_hl2:.5f}) < fm({curr_fm:.5f})")
        
        # Apply additional filters
        if ENABLE_MOMENTUM_FILTER:
            momentum = pd.Series(closes).pct_change(MOMENTUM_WINDOW).fillna(0).values
            long_signals = long_signals & (momentum > 0)
            short_signals = short_signals & (momentum < 0)
            if verbose_signals:
                print(f"   Applied momentum filter - remaining signals: L={np.sum(long_signals)}, S={np.sum(short_signals)}")
        
        if ENABLE_ANTI_NOISE:
            long_signals = _apply_anti_noise_advanced(long_signals)
            short_signals = _apply_anti_noise_advanced(short_signals)
            if verbose_signals:
                print(f"   Applied anti-noise filter - remaining signals: L={np.sum(long_signals)}, S={np.sum(short_signals)}")
        
        # Apply strategy inversion if requested
        if invert_strategy:
            long_signals, short_signals = short_signals.copy(), long_signals.copy()
            if verbose_signals:
                print(f"   🔄 Strategy INVERTED - Final signals: L={np.sum(long_signals)}, S={np.sum(short_signals)}")
        
        total_signals = np.sum(long_signals) + np.sum(short_signals)
        valid_signals = np.sum(valid_mask)
        
        # Only show detailed results if verbose or if this is the final result
        if verbose_signals or verbose_final:
            print(f"✅ Advanced BB signals generated:")
            print(f"   Long signals: {np.sum(long_signals)}")
            print(f"   Short signals: {np.sum(short_signals)}")
            print(f"   Total signals: {total_signals}")
            print(f"   Valid bars: {valid_signals}/{n}")
            
            print(f"📊 Debug Statistics:")
            for key, count in debug_counts.items():
                print(f"   {key}: {count}")
            
            # Check for balance issues
            if total_signals > 0:
                long_pct = (np.sum(long_signals) / total_signals) * 100
                short_pct = (np.sum(short_signals) / total_signals) * 100
                print(f"   Signal balance: LONG {long_pct:.1f}% | SHORT {short_pct:.1f}%")
                
                if long_pct < 10 or short_pct < 10:
                    print(f"   ⚠️ Unbalanced signals detected!")
        
        return {
            'long_signals': long_signals,
            'short_signals': short_signals,
            'valid_signals': valid_signals,
            'total_signals': n,
            'debug_info': {
                'long_alert1': long_alert1,
                'long_alert2': long_alert2,
                'short_alert1': short_alert1,
                'short_alert2': short_alert2,
                'debug_counts': debug_counts,
                'bands': {
                    'fm': fm, 'fl': fl, 'fu': fu,
                    'sl': sl, 'su': su
                }
            }
        }
        
    except Exception as e:
        print(f"❌ Advanced signal generation error: {e}")
        import traceback
        traceback.print_exc()
        return _empty_advanced_signals(len(df))

def _apply_anti_noise_advanced(signals):
    """Remove signals that are too close together"""
    if not np.any(signals):
        return signals
    
    signal_indices = np.where(signals)[0]
    filtered_signals = np.zeros_like(signals)
    
    if len(signal_indices) == 0:
        return filtered_signals
    
    # Keep first signal
    filtered_signals[signal_indices[0]] = True
    last_signal_idx = signal_indices[0]
    
    # Filter subsequent signals - more restrictive for advanced strategy
    min_distance = max(2, int(MOMENTUM_WINDOW * 0.8))  # Slightly more restrictive
    
    for idx in signal_indices[1:]:
        if idx - last_signal_idx >= min_distance:
            filtered_signals[idx] = True
            last_signal_idx = idx
    
    return filtered_signals

def _empty_advanced_signals(n):
    """Return empty signals structure"""
    return {
        'long_signals': np.zeros(n, dtype=bool),
        'short_signals': np.zeros(n, dtype=bool),
        'valid_signals': 0,
        'total_signals': n,
        'debug_info': {
            'long_alert1': np.zeros(n, dtype=bool),
            'long_alert2': np.zeros(n, dtype=bool),
            'short_alert1': np.zeros(n, dtype=bool),
            'short_alert2': np.zeros(n, dtype=bool),
            'bands': {
                'fm': np.zeros(n), 'fl': np.zeros(n), 'fu': np.zeros(n),
                'sl': np.zeros(n), 'su': np.zeros(n)
            }
        }
    }