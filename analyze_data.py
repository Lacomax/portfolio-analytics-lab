#!/usr/bin/env python3
"""
Script de análisis de datos para entender por qué no se generan señales
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

# Cargar datos
print("Cargando datos...")
df = pd.read_csv('OHLC_data.csv')

# Detectar columnas
col_map = {}
for col in df.columns:
    lower = col.lower().strip()
    if lower in ['t', 'time', 'datetime', 'date', 'timestamp']:
        col_map[col] = 'time'
    elif lower in ['o', 'open']:
        col_map[col] = 'open'
    elif lower in ['h', 'high']:
        col_map[col] = 'high'
    elif lower in ['l', 'low']:
        col_map[col] = 'low'
    elif lower in ['c', 'close']:
        col_map[col] = 'close'

df = df.rename(columns=col_map)

# Convertir a numérico
for col in ['open', 'high', 'low', 'close']:
    df[col] = pd.to_numeric(df[col], errors='coerce')

df['time'] = pd.to_datetime(df['time'], errors='coerce')
df = df.dropna()
df = df.sort_values('time').reset_index(drop=True)

print(f"\n✅ Datos cargados: {len(df)} barras")
print(f"   Período: {df['time'].iloc[0]} a {df['time'].iloc[-1]}")

# Análisis básico
df['returns'] = df['close'].pct_change()
df['range'] = (df['high'] - df['low']) / df['close']

print(f"\n📊 ESTADÍSTICAS BÁSICAS:")
print(f"   Precio min: €{df['close'].min():.2f}")
print(f"   Precio max: €{df['close'].max():.2f}")
print(f"   Precio medio: €{df['close'].mean():.2f}")
print(f"   Precio actual: €{df['close'].iloc[-1]:.2f}")

print(f"\n📈 VOLATILIDAD:")
print(f"   Return std (diario): {df['returns'].std() * np.sqrt(288):.2%}")  # 288 = barras de 5min en un día
print(f"   Return std (por barra): {df['returns'].std():.4%}")
print(f"   Range medio: {df['range'].mean():.2%}")

# Calcular indicadores simples
df['sma_20'] = df['close'].rolling(20).mean()
df['sma_50'] = df['close'].rolling(50).mean()
df['rsi_14'] = 50  # Placeholder

# RSI real
def calculate_rsi(prices, period=14):
    deltas = prices.diff()
    gains = deltas.where(deltas > 0, 0).rolling(period).mean()
    losses = -deltas.where(deltas < 0, 0).rolling(period).mean()
    rs = gains / losses.replace(0, 0.0001)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)

df['rsi_14'] = calculate_rsi(df['close'])

print(f"\n🎯 INDICADORES ACTUALES:")
print(f"   SMA 20: €{df['sma_20'].iloc[-1]:.2f}")
print(f"   SMA 50: €{df['sma_50'].iloc[-1]:.2f}")
print(f"   RSI 14: {df['rsi_14'].iloc[-1]:.1f}")
print(f"   Precio vs SMA20: {((df['close'].iloc[-1] / df['sma_20'].iloc[-1]) - 1) * 100:+.2f}%")
print(f"   Precio vs SMA50: {((df['close'].iloc[-1] / df['sma_50'].iloc[-1]) - 1) * 100:+.2f}%")

# Análisis de condiciones para señales
df['bb_middle'] = df['close'].rolling(20).mean()
df['bb_std'] = df['close'].rolling(20).std()
df['bb_upper'] = df['bb_middle'] + 2 * df['bb_std']
df['bb_lower'] = df['bb_middle'] - 2 * df['bb_std']
df['bb_position'] = (df['close'] - df['bb_lower']) / (df['bb_upper'] - df['bb_lower'])

print(f"\n📉 BOLLINGER BANDS (últimas 100 barras):")
oversold = (df['bb_position'].tail(100) < 0.1).sum()
overbought = (df['bb_position'].tail(100) > 0.9).sum()
print(f"   Oversold (<0.1): {oversold} barras")
print(f"   Overbought (>0.9): {overbought} barras")
print(f"   BB Position actual: {df['bb_position'].iloc[-1]:.2f}")

print(f"\n📊 RSI (últimas 100 barras):")
rsi_oversold = (df['rsi_14'].tail(100) < 30).sum()
rsi_overbought = (df['rsi_14'].tail(100) > 70).sum()
print(f"   RSI < 30: {rsi_oversold} barras")
print(f"   RSI > 70: {rsi_overbought} barras")
print(f"   RSI 30-35: {((df['rsi_14'].tail(100) >= 30) & (df['rsi_14'].tail(100) < 35)).sum()} barras")
print(f"   RSI 65-70: {((df['rsi_14'].tail(100) >= 65) & (df['rsi_14'].tail(100) <= 70)).sum()} barras")

# Test de estrategia simple
print(f"\n🧪 SIMULACIÓN DE SEÑALES CON THRESHOLDS RELAJADOS:")
print(f"\n   Estrategia 1: RSI Extremo (RSI<35 o RSI>65)")
signals_rsi = ((df['rsi_14'] < 35) | (df['rsi_14'] > 65)).sum()
print(f"   Señales generadas: {signals_rsi} ({signals_rsi/len(df)*100:.1f}%)")

print(f"\n   Estrategia 2: BB Mean Reversion (BB<0.2 o BB>0.8)")
signals_bb = ((df['bb_position'] < 0.2) | (df['bb_position'] > 0.8)).sum()
print(f"   Señales generadas: {signals_bb} ({signals_bb/len(df)*100:.1f}%)")

print(f"\n   Estrategia 3: Precio vs SMA (desviación >0.5%)")
df['sma_deviation'] = (df['close'] - df['sma_20']) / df['sma_20']
signals_sma = (df['sma_deviation'].abs() > 0.005).sum()
print(f"   Señales generadas: {signals_sma} ({signals_sma/len(df)*100:.1f}%)")

# Análisis de momentum
df['momentum_5'] = df['close'].pct_change(5)
df['momentum_20'] = df['close'].pct_change(20)

print(f"\n📈 MOMENTUM:")
print(f"   Momentum 5 bars: {df['momentum_5'].iloc[-1]:.2%}")
print(f"   Momentum 20 bars: {df['momentum_20'].iloc[-1]:.2%}")
print(f"   Momentum positivo (5): {(df['momentum_5'] > 0.001).sum()} barras")
print(f"   Momentum negativo (5): {(df['momentum_5'] < -0.001).sum()} barras")

# Distribución de returns
print(f"\n📊 DISTRIBUCIÓN DE RETURNS:")
print(f"   Mean return: {df['returns'].mean():.6f} ({df['returns'].mean() * 288 * 250:.2%} anualizado)")
print(f"   Std return: {df['returns'].std():.6f}")
print(f"   Returns > +0.1%: {(df['returns'] > 0.001).sum()}")
print(f"   Returns < -0.1%: {(df['returns'] < -0.001).sum()}")

print(f"\n💡 RECOMENDACIONES:")
if signals_rsi < 100:
    print(f"   ⚠️ Muy pocas señales RSI - bajar threshold a RSI<40 o RSI>60")
if signals_bb < 100:
    print(f"   ⚠️ Muy pocas señales BB - bajar threshold a BB<0.3 o BB>0.7")
if df['returns'].std() < 0.001:
    print(f"   ⚠️ Baja volatilidad - considerar estrategias de momentum")
else:
    print(f"   ✅ Volatilidad adecuada para mean reversion")

print(f"\n🎯 THRESHOLDS ÓPTIMOS SUGERIDOS:")
print(f"   RSI: 40/60 (actualmente usa 30/70)")
print(f"   BB Position: 0.25/0.75 (actualmente usa 0.1/0.9)")
print(f"   SMA Deviation: 0.3% (actualmente usa 1%)")
print(f"   Confidence threshold: 0.3 (actualmente usa 0.5)")
