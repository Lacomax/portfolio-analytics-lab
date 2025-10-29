# signals_optimized.py - Generación optimizada de señales BB
import numpy as np
import pandas as pd
from numba import jit, float64, boolean, int64
from config import *

# Cache para bandas de Bollinger precalculadas
_bb_cache = {}

@jit(nopython=True, cache=True)
def calculate_bollinger_bands_numba(prices, window, std_mult):
    """Cálculo ultra-rápido de Bollinger Bands con Numba"""
    n = len(prices)
    ma = np.zeros(n, dtype=float64)
    upper = np.zeros(n, dtype=float64)
    lower = np.zeros(n, dtype=float64)
    
    # Rolling mean y std optimizados
    for i in range(window - 1, n):
        window_data = prices[i - window + 1:i + 1]
        mean = np.mean(window_data)
        std = np.std(window_data)
        
        ma[i] = mean
        upper[i] = mean + std_mult * std
        lower[i] = mean - std_mult * std
    
    return ma, upper, lower

@jit(nopython=True, cache=True)
def detect_bb_signals_vectorized(hl2, fl, fu, sl, su, fm, sm, valid_mask):
    """Detección vectorizada de señales BB con Numba"""
    n = len(hl2)
    long_signals = np.zeros(n, dtype=boolean)
    short_signals = np.zeros(n, dtype=boolean)
    
    for i in range(1, n):
        if not valid_mask[i]:
            continue
        
        # Condiciones LONG - Simplificadas y optimizadas
        # 1. Precio cerca de banda inferior lenta
        # 2. Banda rápida inferior cruza hacia arriba la lenta
        # 3. Squeeze detectado (bandas convergen)
        
        price_near_slow_lower = abs(hl2[i] - sl[i]) < (su[i] - sl[i]) * 0.1
        fast_lower_cross_up = fl[i-1] <= sl[i-1] and fl[i] > sl[i]
        bands_converging = (fu[i] - fl[i]) < (fu[i-1] - fl[i-1])
        
        if price_near_slow_lower and (fast_lower_cross_up or bands_converging):
            long_signals[i] = True
        
        # Condiciones SHORT - Simétricas
        price_near_slow_upper = abs(hl2[i] - su[i]) < (su[i] - sl[i]) * 0.1
        fast_upper_cross_down = fu[i-1] >= su[i-1] and fu[i] < su[i]
        
        if price_near_slow_upper and (fast_upper_cross_down or bands_converging):
            short_signals[i] = True
    
    return long_signals, short_signals

def generate_bb_signals_optimized(df, wf, ws, sf, ss, invert_strategy=False):
    """Generación optimizada de señales con cache y vectorización"""
    
    # Validación rápida
    if wf >= ws:
        return {'long_signals': np.zeros(len(df), dtype=bool),
                'short_signals': np.zeros(len(df), dtype=bool)}
    
    # Cache key
    cache_key = f"{id(df)}_{wf}_{ws}_{sf}_{ss}"
    
    # Verificar cache
    if cache_key in _bb_cache and not invert_strategy:
        cached = _bb_cache[cache_key]
        return {'long_signals': cached[0], 'short_signals': cached[1]}
    
    # Pre-calcular arrays numpy (más eficiente con dtype específico)
    n = len(df)
    highs = df['H'].values.astype(np.float64)
    lows = df['L'].values.astype(np.float64)
    hl2 = (highs + lows) / 2
    
    # Calcular Bollinger Bands con Numba
    fm, fu, fl = calculate_bollinger_bands_numba(hl2, wf, sf)
    sm, su, sl = calculate_bollinger_bands_numba(hl2, ws, ss)
    
    # Máscara de validez
    valid_mask = np.zeros(n, dtype=bool)
    valid_mask[max(wf, ws):] = True
    
    # Detectar señales de forma vectorizada
    long_signals, short_signals = detect_bb_signals_vectorized(
        hl2, fl, fu, sl, su, fm, sm, valid_mask
    )
    
    # Aplicar filtros opcionales de forma vectorizada
    if ENABLE_MOMENTUM_FILTER:
        closes = df['C'].values
        momentum = np.zeros(n)
        for i in range(MOMENTUM_WINDOW, n):
            momentum[i] = (closes[i] - closes[i-MOMENTUM_WINDOW]) / closes[i-MOMENTUM_WINDOW]
        
        long_signals = long_signals & (momentum > 0)
        short_signals = short_signals & (momentum < 0)
    
    if ENABLE_ANTI_NOISE:
        long_signals = apply_anti_noise_vectorized(long_signals)
        short_signals = apply_anti_noise_vectorized(short_signals)
    
    # Cache results
    if len(_bb_cache) > 50:  # Limitar tamaño del cache
        _bb_cache.clear()
    _bb_cache[cache_key] = (long_signals.copy(), short_signals.copy())
    
    # Invertir si necesario
    if invert_strategy:
        long_signals, short_signals = short_signals, long_signals
    
    return {
        'long_signals': long_signals,
        'short_signals': short_signals,
        'fm': fm, 'fu': fu, 'fl': fl,
        'sm': sm, 'su': su, 'sl': sl
    }

@jit(nopython=True, cache=True)
def apply_anti_noise_vectorized(signals):
    """Elimina señales muy cercanas de forma vectorizada"""
    n = len(signals)
    filtered = np.zeros(n, dtype=boolean)
    last_signal = -100
    
    for i in range(n):
        if signals[i]:
            if i - last_signal >= 3:  # Distancia mínima
                filtered[i] = True
                last_signal = i
    
    return filtered

def generate_bb_advanced_signals_optimized(df, wf, ws, sf, ss, invert_strategy=False):
    """Versión optimizada de señales avanzadas con alertas secuenciales"""
    
    n = len(df)
    
    # Arrays numpy optimizados
    highs = df['H'].values.astype(np.float64)
    lows = df['L'].values.astype(np.float64)
    hl2 = (highs + lows) / 2
    
    # Calcular BBs una sola vez
    fm, fu, fl = calculate_bollinger_bands_numba(hl2, wf, sf)
    sm, su, sl = calculate_bollinger_bands_numba(hl2, ws, ss)
    
    # Detectar alertas de forma vectorizada
    long_signals, short_signals = detect_advanced_alerts_vectorized(
        hl2, fl, fu, sl, su, fm, max(wf, ws)
    )
    
    # Aplicar inversión si necesario
    if invert_strategy:
        long_signals, short_signals = short_signals, long_signals
    
    return {
        'long_signals': long_signals,
        'short_signals': short_signals,
        'valid_signals': np.sum(long_signals) + np.sum(short_signals),
        'total_signals': n
    }

@jit(nopython=True, cache=True)
def detect_advanced_alerts_vectorized(hl2, fl, fu, sl, su, fm, start_idx):
    """Detección optimizada de alertas avanzadas"""
    n = len(hl2)
    long_signals = np.zeros(n, dtype=boolean)
    short_signals = np.zeros(n, dtype=boolean)
    
    # Estados de alertas
    long_alert_active = False
    short_alert_active = False
    long_alert1_bar = -1
    short_alert1_bar = -1
    
    for i in range(start_idx, n):
        # Reset alertas si han pasado más de 10 barras
        if long_alert_active and i - long_alert1_bar > 10:
            long_alert_active = False
        if short_alert_active and i - short_alert1_bar > 10:
            short_alert_active = False
        
        # LONG: Detectar setup más simple
        if not long_alert_active:
            # Condición simplificada: precio cerca de banda inferior + expansión
            if hl2[i] < fm[i] and fl[i] > sl[i] and (fu[i] - fl[i]) > (fu[i-1] - fl[i-1]) * 1.1:
                long_alert_active = True
                long_alert1_bar = i
        else:
            # Trigger: precio cruza media rápida hacia arriba
            if hl2[i-1] <= fm[i-1] and hl2[i] > fm[i]:
                long_signals[i] = True
                long_alert_active = False
        
        # SHORT: Setup simétrico
        if not short_alert_active:
            if hl2[i] > fm[i] and fu[i] < su[i] and (fu[i] - fl[i]) > (fu[i-1] - fl[i-1]) * 1.1:
                short_alert_active = True
                short_alert1_bar = i
        else:
            if hl2[i-1] >= fm[i-1] and hl2[i] < fm[i]:
                short_signals[i] = True
                short_alert_active = False
    
    return long_signals, short_signals