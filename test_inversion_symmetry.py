#!/usr/bin/env python3
"""
Test de simetría de inversión después del fix de slippage
"""

from tradebot_consolidated import TradeBotConsolidated, TradingConfig
import pandas as pd

def test_inversion_symmetry():
    """Prueba que la inversión sea más simétrica después del fix"""

    print("="*70)
    print("🔬 TEST DE SIMETRÍA DE INVERSIÓN")
    print("="*70)

    # Configuración
    config = TradingConfig(
        csv_path='OHLC_data.csv',
        initial_capital=100000,
        verbose=False
    )

    # Crear bot
    bot = TradeBotConsolidated(config)

    # Cargar datos
    print("\n📊 Cargando datos...")
    df = bot.data_loader.load_data()
    df = bot.data_loader.add_features(df)

    # Generar señales
    print("📈 Generando señales...")
    df_signals = bot.strategy_manager.generate_all_signals(df)

    # Test 1: Estrategia normal
    print("\n1️⃣ Backtest NORMAL:")
    result_normal = bot.backtest_engine.run_backtest(
        df_signals,
        signal_column='signal_ensemble',
        confidence_column='confidence_ensemble'
    )
    pnl_normal = result_normal['metrics']['final_capital'] - config.initial_capital
    trades_normal = result_normal['metrics']['num_trades']
    print(f"   PnL:    €{pnl_normal:>12,.2f}")
    print(f"   Trades: {trades_normal:>12}")

    # Test 2: Estrategia invertida
    print("\n2️⃣ Backtest INVERTIDO:")
    df_inverted = df_signals.copy()
    signal_columns = [col for col in df_inverted.columns if col.startswith('signal_')]
    for col in signal_columns:
        df_inverted[col] = df_inverted[col] * -1

    result_inverted = bot.backtest_engine.run_backtest(
        df_inverted,
        signal_column='signal_ensemble',
        confidence_column='confidence_ensemble'
    )
    pnl_inverted = result_inverted['metrics']['final_capital'] - config.initial_capital
    trades_inverted = result_inverted['metrics']['num_trades']
    print(f"   PnL:    €{pnl_inverted:>12,.2f}")
    print(f"   Trades: {trades_inverted:>12}")

    # Análisis de simetría
    print("\n" + "="*70)
    print("📊 ANÁLISIS DE SIMETRÍA")
    print("="*70)

    sum_pnl = pnl_normal + pnl_inverted
    symmetry_pct = (abs(sum_pnl) / max(abs(pnl_normal), abs(pnl_inverted))) * 100 if max(abs(pnl_normal), abs(pnl_inverted)) > 0 else 0

    print(f"\nPnL Normal:    €{pnl_normal:>12,.2f}")
    print(f"PnL Invertido: €{pnl_inverted:>12,.2f}")
    print(f"Suma:          €{sum_pnl:>12,.2f}")
    print(f"\n📏 Error de simetría: {symmetry_pct:.2f}%")

    if symmetry_pct < 5:
        print("✅ EXCELENTE: Inversión casi perfectamente simétrica (<5%)")
    elif symmetry_pct < 15:
        print("✅ BUENO: Inversión razonablemente simétrica (<15%)")
    elif symmetry_pct < 30:
        print("⚠️ ACEPTABLE: Algo de asimetría pero tolerable (<30%)")
    else:
        print("❌ PROBLEMA: Inversión muy asimétrica (>30%)")

    print(f"\n💡 INTERPRETACIÓN:")
    print(f"   - Simetría perfecta: suma = €0.00")
    print(f"   - Asimetría indica: costos, slippage, o drift del mercado")
    print(f"   - Error típico esperado: 5-20% (por comisiones y spread)")

    # ¿Cuál es mejor?
    print(f"\n🏆 MEJOR ESTRATEGIA:")
    if pnl_normal > pnl_inverted:
        print(f"   NORMAL con €{pnl_normal:,.2f}")
        print(f"   Ventaja: €{pnl_normal - pnl_inverted:,.2f}")
    elif pnl_inverted > pnl_normal:
        print(f"   INVERTIDA con €{pnl_inverted:,.2f}")
        print(f"   Ventaja: €{pnl_inverted - pnl_normal:,.2f}")
    else:
        print(f"   EMPATE perfecto")

    print("\n" + "="*70)

if __name__ == "__main__":
    test_inversion_symmetry()
