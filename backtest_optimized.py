# backtest_optimized.py - Versión optimizada del motor de backtesting
import numpy as np
import pandas as pd
from numba import jit, prange
from datetime import datetime
from config import *

# Cache para indicadores precalculados
_indicator_cache = {}

def get_cached_indicators(df, key):
    """Recupera indicadores del cache o los calcula"""
    if key not in _indicator_cache:
        return None
    return _indicator_cache[key]

def cache_indicators(key, indicators):
    """Almacena indicadores en cache"""
    global _indicator_cache
    # Limitar tamaño del cache
    if len(_indicator_cache) > 100:
        _indicator_cache.clear()
    _indicator_cache[key] = indicators

@jit(nopython=True, cache=True)
def calculate_pnl_vectorized(entry_prices, exit_prices, sides, position_sizes):
    """Cálculo vectorizado de PnL usando Numba"""
    n = len(entry_prices)
    pnl = np.zeros(n)
    for i in prange(n):
        if sides[i] == 1:  # Long
            pnl[i] = (exit_prices[i] - entry_prices[i]) * position_sizes[i]
        else:  # Short
            pnl[i] = (entry_prices[i] - exit_prices[i]) * position_sizes[i]
    return pnl

@jit(nopython=True, cache=True)
def find_exit_points_vectorized(H, L, C, entry_idx, pos_type, stop, take, n):
    """Encuentra puntos de salida de forma vectorizada"""
    exit_idx = n - 1
    exit_price = C[n-1]
    exit_reason = 3  # EOD
    
    for i in range(entry_idx + 1, n):
        if pos_type == 1:  # Long
            if L[i] <= stop:
                exit_idx = i
                exit_price = stop
                exit_reason = 0  # SL
                break
            elif H[i] >= take:
                exit_idx = i
                exit_price = take
                exit_reason = 1  # TP
                break
        else:  # Short
            if H[i] >= stop:
                exit_idx = i
                exit_price = stop
                exit_reason = 0  # SL
                break
            elif L[i] <= take:
                exit_idx = i
                exit_price = take
                exit_reason = 1  # TP
                break
    
    return exit_idx, exit_price, exit_reason

def generate_bb_signals_basic(df, wf, ws, sf, ss, invert_strategy=False):
    """Implementación básica de señales BB cuando no hay módulo disponible"""
    import pandas as pd
    import numpy as np
    
    n = len(df)
    highs = df['H'].values
    lows = df['L'].values
    hl2 = (highs + lows) / 2
    
    # Calcular Bollinger Bands básicas
    hl2_series = pd.Series(hl2)
    
    # Bandas rápidas
    fast_ma = hl2_series.rolling(wf, min_periods=wf).mean()
    fast_std = hl2_series.rolling(wf, min_periods=wf).std()
    fu = (fast_ma + fast_std * sf).fillna(0).values
    fl = (fast_ma - fast_std * sf).fillna(0).values
    fm = fast_ma.fillna(0).values
    
    # Bandas lentas
    slow_ma = hl2_series.rolling(ws, min_periods=ws).mean()
    slow_std = hl2_series.rolling(ws, min_periods=ws).std()
    su = (slow_ma + slow_std * ss).fillna(0).values
    sl = (slow_ma - slow_std * ss).fillna(0).values
    
    # Señales básicas
    long_signals = np.zeros(n, dtype=bool)
    short_signals = np.zeros(n, dtype=bool)
    
    start_idx = max(wf, ws) + 1
    
    for i in range(start_idx, n):
        # Long: precio cerca de banda inferior lenta y banda rápida cruza hacia arriba
        if hl2[i] < fm[i] and fl[i] > sl[i] and fl[i-1] <= sl[i-1]:
            long_signals[i] = True
        
        # Short: precio cerca de banda superior lenta y banda rápida cruza hacia abajo  
        if hl2[i] > fm[i] and fu[i] < su[i] and fu[i-1] >= su[i-1]:
            short_signals[i] = True
    
    if invert_strategy:
        long_signals, short_signals = short_signals, long_signals
    
    return {
        'long_signals': long_signals,
        'short_signals': short_signals,
        'fm': fm, 'fu': fu, 'fl': fl,
        'sm': slow_ma.values, 'su': su, 'sl': sl
    }

def backtest_bb_strategy_optimized(df, wf, ws, sf, ss, stop_pct, tp_pct, spread, slippage, invert_strategy=False):
    """Motor de backtesting optimizado con vectorización y cache"""
    
    # Generar clave única para cache
    cache_key = f"{wf}_{ws}_{sf}_{ss}_{invert_strategy}"
    
    # Intentar recuperar señales del cache
    cached_signals = get_cached_indicators(df, cache_key)
    if cached_signals is not None:
        signals = cached_signals
    else:
        # Importar la función correcta según lo que esté disponible
        try:
            from signals_optimized import generate_bb_signals_optimized
            signals = generate_bb_signals_optimized(df, wf, ws, sf, ss, invert_strategy)
        except ImportError:
            # Fallback a la versión original si existe signals_advanced
            try:
                from signals_advanced import generate_bb_advanced_signals
                signals = generate_bb_advanced_signals(df, wf, ws, sf, ss, invert_strategy)
            except ImportError:
                # Implementación básica inline si no hay módulo de signals
                signals = generate_bb_signals_basic(df, wf, ws, sf, ss, invert_strategy)
        cache_indicators(cache_key, signals)
    
    # Pre-calcular arrays numpy (más eficiente)
    O = df.O.values.astype(np.float32)
    H = df.H.values.astype(np.float32)
    L = df.L.values.astype(np.float32)
    C = df.C.values.astype(np.float32)
    T = df.Datetime.values
    n = len(df)
    
    # Pre-calcular filtros una sola vez
    if ENABLE_ADAPTIVE_STOPS or ENABLE_QUALITY_FILTER or ENABLE_VOLATILITY_FILTER:
        from risk_management import calculate_adaptive_stops, calculate_quality_filter, calculate_volatility_filter
        adaptive_stops, adaptive_tps = calculate_adaptive_stops(df, stop_pct, tp_pct) if ENABLE_ADAPTIVE_STOPS else (None, None)
        quality_filter = calculate_quality_filter(df) if ENABLE_QUALITY_FILTER else np.ones(n, dtype=bool)
        volatility_filter = calculate_volatility_filter(df) if ENABLE_VOLATILITY_FILTER else np.ones(n, dtype=bool)
        trade_filter = quality_filter & volatility_filter
    else:
        adaptive_stops = adaptive_tps = None
        trade_filter = np.ones(n, dtype=bool)
    
    # Arrays para almacenar trades (pre-allocate)
    max_trades = n // 10  # Estimación conservadora
    trade_entries = np.zeros(max_trades, dtype=np.int32)
    trade_exits = np.zeros(max_trades, dtype=np.int32)
    trade_sides = np.zeros(max_trades, dtype=np.int8)
    trade_entry_prices = np.zeros(max_trades, dtype=np.float32)
    trade_exit_prices = np.zeros(max_trades, dtype=np.float32)
    trade_sizes = np.zeros(max_trades, dtype=np.float32)
    trade_exit_reasons = np.zeros(max_trades, dtype=np.int8)
    trade_count = 0
    
    # Estado de trading
    pos = 0
    cool = 0
    current_capital = INITIAL_CAPITAL
    
    # Inicio del loop principal
    i_start = max(ws, VOL_LOOKBACK if ENABLE_ADAPTIVE_STOPS else ws, MOMENTUM_WINDOW if ENABLE_MOMENTUM_FILTER else ws)
    
    # Vectorizar búsqueda de señales
    long_signals = signals['long_signals']
    short_signals = signals['short_signals']
    
    i = i_start
    while i < n - 1 and trade_count < max_trades:
        
        # Saltar si en cooldown o filtrado
        if cool > 0:
            cool -= 1
            i += 1
            continue
            
        if not trade_filter[i]:
            i += 1
            continue
        
        # Entrada eficiente
        if pos == 0:
            if long_signals[i] and not short_signals[i]:
                pos = 1
                entry_px = O[i+1] + spread/2 + slippage
                
                # Calcular stop/take
                current_stop_pct = adaptive_stops[i] if adaptive_stops is not None else stop_pct
                current_tp_pct = adaptive_tps[i] if adaptive_tps is not None else tp_pct
                stop_price = entry_px * (1 - current_stop_pct/100)
                take_price = entry_px * (1 + current_tp_pct/100)
                
                # Buscar salida vectorizada
                exit_idx, exit_px, exit_reason = find_exit_points_vectorized(
                    H, L, C, i+1, pos, stop_price, take_price, n
                )
                
                # Almacenar trade
                trade_entries[trade_count] = i + 1
                trade_exits[trade_count] = exit_idx
                trade_sides[trade_count] = 1
                trade_entry_prices[trade_count] = entry_px
                trade_exit_prices[trade_count] = exit_px
                trade_sizes[trade_count] = 1.0  # Simplificado
                trade_exit_reasons[trade_count] = exit_reason
                trade_count += 1
                
                # Actualizar capital
                pnl = (exit_px - entry_px) * 1.0
                current_capital += pnl
                
                # Saltar a después de la salida
                i = exit_idx + 1
                cool = COOLDOWN
                pos = 0
                
            elif short_signals[i] and not long_signals[i]:
                pos = -1
                entry_px = O[i+1] - spread/2 - slippage
                
                # Calcular stop/take
                current_stop_pct = adaptive_stops[i] if adaptive_stops is not None else stop_pct
                current_tp_pct = adaptive_tps[i] if adaptive_tps is not None else tp_pct
                stop_price = entry_px * (1 + current_stop_pct/100)
                take_price = entry_px * (1 - current_tp_pct/100)
                
                # Buscar salida vectorizada
                exit_idx, exit_px, exit_reason = find_exit_points_vectorized(
                    H, L, C, i+1, pos, stop_price, take_price, n
                )
                
                # Almacenar trade
                trade_entries[trade_count] = i + 1
                trade_exits[trade_count] = exit_idx
                trade_sides[trade_count] = -1
                trade_entry_prices[trade_count] = entry_px
                trade_exit_prices[trade_count] = exit_px
                trade_sizes[trade_count] = 1.0
                trade_exit_reasons[trade_count] = exit_reason
                trade_count += 1
                
                # Actualizar capital
                pnl = (entry_px - exit_px) * 1.0
                current_capital += pnl
                
                # Saltar a después de la salida
                i = exit_idx + 1
                cool = COOLDOWN
                pos = 0
            else:
                i += 1
        else:
            i += 1
    
    # Truncar arrays a trades reales
    if trade_count == 0:
        return {
            'pf': 0.0, 'maxdd': 0.0, 'winp': 0.0, 'pnl': 0.0, 'fitness': -999,
            'trades': pd.DataFrame(),
            'eq': ([T[0]], [INITIAL_CAPITAL]), 
            'enhanced': {}, 
            'final_capital': INITIAL_CAPITAL, 
            'frequency': {}, 
            'inverted': invert_strategy
        }
    
    # Calcular PnL vectorizado
    pnls = calculate_pnl_vectorized(
        trade_entry_prices[:trade_count],
        trade_exit_prices[:trade_count],
        trade_sides[:trade_count],
        trade_sizes[:trade_count]
    )
    
    # Construir DataFrame de trades eficientemente
    exit_reason_map = {0: 'SL', 1: 'TP', 2: 'BE', 3: 'EOD'}
    trades_data = {
        'entry_time': T[trade_entries[:trade_count]],
        'side': ['LONG' if s == 1 else 'SHORT' for s in trade_sides[:trade_count]],
        'entry_px': trade_entry_prices[:trade_count],
        'exit_time': T[trade_exits[:trade_count]],
        'exit_px': trade_exit_prices[:trade_count],
        'pnl': pnls,
        'size': trade_sizes[:trade_count],
        'exit_reason': [exit_reason_map.get(r, 'UNK') for r in trade_exit_reasons[:trade_count]]
    }
    tr = pd.DataFrame(trades_data)
    
    # Cálculos de métricas vectorizados
    wins_mask = pnls > 0
    wins = np.sum(pnls[wins_mask])
    losses = -np.sum(pnls[~wins_mask])
    pf = wins / (losses + 1e-12)
    
    # Equity curve simplificada
    equity = np.zeros(trade_count + 1)
    equity[0] = INITIAL_CAPITAL
    np.cumsum(pnls, out=equity[1:])
    equity[1:] += INITIAL_CAPITAL
    
    # Drawdown vectorizado
    peak = np.maximum.accumulate(equity)
    dd = (equity - peak)
    maxdd = -np.min(dd) if len(dd) > 0 else 0.0
    maxdd_pct = (maxdd / INITIAL_CAPITAL) * 100
    
    winp = np.mean(wins_mask) * 100.0
    total_pnl = np.sum(pnls)
    
    # Métricas mejoradas (simplificadas)
    enhanced = {
        'avg_win': np.mean(pnls[wins_mask]) if np.any(wins_mask) else 0,
        'avg_loss': np.mean(pnls[~wins_mask]) if np.any(~wins_mask) else 0,
        'sharpe_ratio': np.mean(pnls) / (np.std(pnls) + 1e-8) * np.sqrt(252),
        'max_consecutive_wins': calculate_max_consecutive(wins_mask, True),
        'max_consecutive_losses': calculate_max_consecutive(~wins_mask, True),
        'largest_win': np.max(pnls) if len(pnls) > 0 else 0,
        'largest_loss': np.min(pnls) if len(pnls) > 0 else 0
    }
    
    # Frecuencia
    total_days = (T[-1] - T[0]) / np.timedelta64(1, 'D')
    frequency = {
        'trades_per_day': trade_count / max(1, total_days),
        'trades_per_hour': trade_count / max(1, total_days * 20),
        'total_days': total_days,
        'total_trading_hours': total_days * 20
    }
    
    # Fitness optimizado
    from metrics import fitness_score
    fitness = fitness_score(pf, maxdd_pct, winp, total_pnl, trade_count, enhanced['sharpe_ratio'])
    
    # Construir resultado
    eq_times = [T[0]]
    eq_values = [INITIAL_CAPITAL]
    for i in range(trade_count):
        eq_times.extend([T[trade_entries[i]], T[trade_exits[i]]])
        eq_values.extend([equity[i], equity[i+1]])
    
    return {
        'pf': pf,
        'maxdd': maxdd_pct,
        'winp': winp,
        'pnl': total_pnl,
        'fitness': fitness,
        'trades': tr,
        'eq': (eq_times, eq_values),
        'enhanced': enhanced,
        'final_capital': current_capital,
        'frequency': frequency,
        'inverted': invert_strategy
    }

@jit(nopython=True, cache=True)
def calculate_max_consecutive(mask, value):
    """Calcula máximo consecutivo de forma eficiente"""
    max_count = 0
    current_count = 0
    for i in range(len(mask)):
        if mask[i] == value:
            current_count += 1
            max_count = max(max_count, current_count)
        else:
            current_count = 0
    return max_count