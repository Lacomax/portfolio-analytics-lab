#!/usr/bin/env python3
"""
TEST DE NUEVAS ESTRATEGIAS OPTIMIZADAS
=======================================
Prueba las estrategias recién implementadas con datos reales.

Priority order:
1. RSI + Bollinger Bands (más confiable, win rate 60-65%)
2. Linda Raschke MACD (industry standard)
3. MACD Triple (actualizado con 3-10-16)
"""

import pandas as pd
import numpy as np
from datetime import datetime

# Import strategies
from strategies.rsi_bollinger import RSIBollingerStrategy
from strategies.linda_raschke_macd import LindaRaschkeMACDStrategy
from strategies.macd_triple import MACDTripleStrategy

print("="*80)
print("🚀 TEST DE ESTRATEGIAS OPTIMIZADAS - Research 2024-2025")
print("="*80)

# Load data
print("\n📊 Cargando datos...")
try:
    # Read CSV with mixed date format
    df = pd.read_csv('OHLC_data.csv')

    # Filter out duplicate headers (rows that contain "Time" or "time" in first column)
    df = df[~df['time'].astype(str).str.match(r'^[Tt]ime$')]

    # Reset index after filtering
    df = df.reset_index(drop=True)

    print(f"✅ Datos cargados: {len(df)} barras")

    # Convert time column with proper format
    df['time'] = pd.to_datetime(df['time'], format='%Y/%m/%d %H:%M')
    print(f"   Período: {df['time'].min()} a {df['time'].max()}")

    # Calculate timeframe
    if len(df) > 1:
        time_diff = (df['time'].iloc[1] - df['time'].iloc[0])
        minutes = time_diff.total_seconds() / 60
        print(f"   Timeframe: ~{minutes:.0f} minutos")

    # Convert price columns to float
    df['open'] = pd.to_numeric(df['open'], errors='coerce')
    df['high'] = pd.to_numeric(df['high'], errors='coerce')
    df['low'] = pd.to_numeric(df['low'], errors='coerce')
    df['close'] = pd.to_numeric(df['close'], errors='coerce')

    # Drop any rows with NaN values
    df = df.dropna()

    # Reset index again after dropna to ensure consecutive indices
    df = df.reset_index(drop=True)

    # Add volume column if missing (required by some strategies)
    if 'volume' not in df.columns:
        print("   ⚠️ Columna 'volume' no encontrada - generando volumen sintético")
        # Generate synthetic volume based on price movement
        df['volume'] = np.abs(df['close'] - df['open']) * 100 + np.random.randint(100, 1000, len(df))

    print(f"   Columnas: {', '.join(df.columns)}")
    print(f"   Precio promedio: €{df['close'].mean():.2f}")
    print(f"   Rango: €{df['close'].min():.2f} - €{df['close'].max():.2f}")
    print(f"   Datos finales después de limpieza: {len(df)} barras")

except Exception as e:
    print(f"❌ Error cargando datos: {e}")
    import traceback
    traceback.print_exc()
    exit(1)

print("\n" + "="*80)
print("1️⃣  PRIORITY 1: RSI + BOLLINGER BANDS")
print("="*80)
print("📚 Research: Most reliable over 100 years data")
print("🎯 Expected Win Rate: 60-65%")
print("💰 Proven: €35k+ en DAX 2024\n")

try:
    strategy1 = RSIBollingerStrategy(
        rsi_period=14,
        rsi_oversold=30,
        rsi_overbought=70,
        bb_period=20,
        bb_std=2.0
    )

    print("Generando señales...")
    df_signals1 = strategy1.generate_signals(df)

    # Count signals
    long_signals = (df_signals1['signal_rsi_bb'] == 1).sum()
    short_signals = (df_signals1['signal_rsi_bb'] == -1).sum()
    total_signals = long_signals + short_signals

    print(f"\n📈 RESULTADOS:")
    print(f"   Señales LONG:  {long_signals}")
    print(f"   Señales SHORT: {short_signals}")
    print(f"   TOTAL:         {total_signals}")

    if total_signals > 0:
        print(f"   Ratio L/S:     {long_signals/short_signals:.2f}" if short_signals > 0 else "   Ratio L/S:     ∞ (solo LONGs)")

        # Show confidence stats
        avg_confidence = df_signals1[df_signals1['signal_rsi_bb'] != 0]['confidence_rsi_bb'].mean()
        print(f"   Confianza promedio: {avg_confidence:.2%}")

        # Show last signal
        last_signal = strategy1.get_current_signal(df)
        print(f"\n🎯 ÚLTIMA SEÑAL:")
        print(f"   Signal: {'LONG' if last_signal['signal'] == 1 else 'SHORT' if last_signal['signal'] == -1 else 'NEUTRAL'}")
        print(f"   Confidence: {last_signal['confidence']:.2%}")
        print(f"   Price: €{last_signal['price']:.2f}")
        print(f"   RSI: {last_signal['rsi']:.1f}")
        print(f"   BB Position: {last_signal['bb_position']:.2%}")
        print(f"   Reason: {last_signal['reason']}")

        # Analyze signal distribution
        signals_with_conf = df_signals1[df_signals1['signal_rsi_bb'] != 0]
        if len(signals_with_conf) > 0:
            high_conf = (signals_with_conf['confidence_rsi_bb'] > 0.7).sum()
            med_conf = ((signals_with_conf['confidence_rsi_bb'] >= 0.5) &
                       (signals_with_conf['confidence_rsi_bb'] <= 0.7)).sum()
            low_conf = (signals_with_conf['confidence_rsi_bb'] < 0.5).sum()

            print(f"\n📊 DISTRIBUCIÓN DE CONFIANZA:")
            print(f"   Alta (>70%):    {high_conf} señales ({high_conf/total_signals*100:.1f}%)")
            print(f"   Media (50-70%): {med_conf} señales ({med_conf/total_signals*100:.1f}%)")
            print(f"   Baja (<50%):    {low_conf} señales ({low_conf/total_signals*100:.1f}%)")
    else:
        print("   ⚠️ No se generaron señales con estos datos")

    print("\n✅ RSI + Bollinger Bands: TEST COMPLETADO")

except Exception as e:
    print(f"❌ Error en RSI + Bollinger Bands: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "="*80)
print("2️⃣  LINDA RASCHKE MACD (3-10-16)")
print("="*80)
print("📚 Industry Standard para intraday")
print("🎯 Expected Win Rate: 55-60%")
print("⚡ Más rápida que MACD estándar\n")

try:
    strategy2 = LindaRaschkeMACDStrategy(
        macd_fast=3,
        macd_slow=10,
        macd_signal=16,
        use_sma=True
    )

    print("Generando señales...")
    df_signals2 = strategy2.generate_signals(df)

    # Count signals
    long_signals = (df_signals2['signal_lr_macd'] == 1).sum()
    short_signals = (df_signals2['signal_lr_macd'] == -1).sum()
    total_signals = long_signals + short_signals

    print(f"\n📈 RESULTADOS:")
    print(f"   Señales LONG:  {long_signals}")
    print(f"   Señales SHORT: {short_signals}")
    print(f"   TOTAL:         {total_signals}")

    if total_signals > 0:
        print(f"   Ratio L/S:     {long_signals/short_signals:.2f}" if short_signals > 0 else "   Ratio L/S:     ∞ (solo LONGs)")

        avg_confidence = df_signals2[df_signals2['signal_lr_macd'] != 0]['confidence_lr_macd'].mean()
        print(f"   Confianza promedio: {avg_confidence:.2%}")

        # Show last signal
        last_signal = strategy2.get_current_signal(df)
        print(f"\n🎯 ÚLTIMA SEÑAL:")
        print(f"   Signal: {'LONG' if last_signal['signal'] == 1 else 'SHORT' if last_signal['signal'] == -1 else 'NEUTRAL'}")
        print(f"   Confidence: {last_signal['confidence']:.2%}")
        print(f"   MACD: {last_signal['macd']:.4f}")
        print(f"   Signal Line: {last_signal['macd_signal']:.4f}")
        print(f"   Histogram: {last_signal['histogram']:.4f}")
        print(f"   Reason: {last_signal['reason']}")

        # Count crossovers
        crossovers = (df_signals2['macd_cross_up'] | df_signals2['macd_cross_down']).sum()
        print(f"\n📊 ESTADÍSTICAS:")
        print(f"   Cruces MACD totales: {crossovers}")
        print(f"   Señales generadas: {total_signals} ({total_signals/crossovers*100:.1f}% de cruces)")
    else:
        print("   ⚠️ No se generaron señales con estos datos")

    print("\n✅ Linda Raschke MACD: TEST COMPLETADO")

except Exception as e:
    print(f"❌ Error en Linda Raschke MACD: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "="*80)
print("3️⃣  MACD TRIPLE (Actualizado 3-10-16)")
print("="*80)
print("📚 Convergencia de 3 indicadores")
print("🔧 Actualizado con parámetros Linda Raschke\n")

try:
    strategy3 = MACDTripleStrategy(
        macd_fast=3,
        macd_slow=10,
        macd_signal=16,
        stoch_long_threshold=20,
        stoch_short_threshold=80
    )

    print("Generando señales...")
    df_signals3 = strategy3.generate_signals(df)

    # Count signals
    long_signals = (df_signals3['signal_macd_triple'] == 1).sum()
    short_signals = (df_signals3['signal_macd_triple'] == -1).sum()
    total_signals = long_signals + short_signals

    print(f"\n📈 RESULTADOS:")
    print(f"   Señales LONG:  {long_signals}")
    print(f"   Señales SHORT: {short_signals}")
    print(f"   TOTAL:         {total_signals}")

    if total_signals > 0:
        print(f"   Ratio L/S:     {long_signals/short_signals:.2f}" if short_signals > 0 else "   Ratio L/S:     ∞ (solo LONGs)")

        avg_confidence = df_signals3[df_signals3['signal_macd_triple'] != 0]['confidence_macd_triple'].mean()
        print(f"   Confianza promedio: {avg_confidence:.2%}")

        # Show last signal
        last_signal = strategy3.get_current_signal(df)
        print(f"\n🎯 ÚLTIMA SEÑAL:")
        print(f"   Signal: {'LONG' if last_signal['signal'] == 1 else 'SHORT' if last_signal['signal'] == -1 else 'NEUTRAL'}")
        print(f"   Confidence: {last_signal['confidence']:.2%}")
        print(f"   Reason: {last_signal['reason']}")

        print(f"\n📊 CONVERGENCIA:")
        print(f"   MACD: {last_signal['macd']:.2f}")
        print(f"   RSI: {last_signal['rsi']:.1f}")
        print(f"   Stochastic K: {last_signal['stoch_k']:.1f}")
    else:
        print("   ⚠️ No se generaron señales con estos datos")

    print("\n✅ MACD Triple: TEST COMPLETADO")

except Exception as e:
    print(f"❌ Error en MACD Triple: {e}")
    import traceback
    traceback.print_exc()

# COMPARISON
print("\n" + "="*80)
print("📊 COMPARACIÓN DE ESTRATEGIAS")
print("="*80)

try:
    results = []

    # RSI + Bollinger
    rsi_bb_signals = (df_signals1['signal_rsi_bb'] != 0).sum()
    rsi_bb_conf = df_signals1[df_signals1['signal_rsi_bb'] != 0]['confidence_rsi_bb'].mean()
    results.append(("RSI + Bollinger Bands", rsi_bb_signals, rsi_bb_conf))

    # Linda Raschke
    lr_signals = (df_signals2['signal_lr_macd'] != 0).sum()
    lr_conf = df_signals2[df_signals2['signal_lr_macd'] != 0]['confidence_lr_macd'].mean()
    results.append(("Linda Raschke MACD", lr_signals, lr_conf))

    # MACD Triple
    mt_signals = (df_signals3['signal_macd_triple'] != 0).sum()
    mt_conf = df_signals3[df_signals3['signal_macd_triple'] != 0]['confidence_macd_triple'].mean()
    results.append(("MACD Triple", mt_signals, mt_conf))

    # Sort by signals
    results.sort(key=lambda x: x[1], reverse=True)

    print("\nRanking por número de señales:")
    for i, (name, signals, conf) in enumerate(results, 1):
        print(f"{i}. {name:25s} - {signals:3d} señales (conf: {conf:.2%})")

    # Sort by confidence
    results.sort(key=lambda x: x[2], reverse=True)

    print("\nRanking por confianza promedio:")
    for i, (name, signals, conf) in enumerate(results, 1):
        print(f"{i}. {name:25s} - {conf:.2%} (señales: {signals})")

    print("\n💡 RECOMENDACIÓN:")
    best_strategy = results[0][0]
    print(f"   La estrategia con mayor confianza es: {best_strategy}")
    print(f"   Próximo paso: Backtest completo con métricas de rentabilidad")

except Exception as e:
    print(f"❌ Error en comparación: {e}")

print("\n" + "="*80)
print("✅ TEST COMPLETADO")
print("="*80)

print("\n📝 PRÓXIMOS PASOS:")
print("   1. Ejecutar backtest completo con cálculo de PnL")
print("   2. Optimizar parámetros con: python examples/example_2_optimization.py")
print("   3. Walk-forward validation")
print("   4. Paper trading con Interactive Brokers")
print("\n   Ver: OPTIMIZATION_SUMMARY_2024.md para detalles completos")
print("="*80)
