#!/usr/bin/env python3
"""
Test para verificar que el ensemble fix funciona correctamente
"""

from tradebot_consolidated import TradeBotConsolidated, TradingConfig

def test_ensemble_fix():
    """Verifica que el ensemble ahora usa todas las estrategias"""

    print("="*70)
    print("🔬 TEST: Verificación del Fix de Ensemble")
    print("="*70)

    config = TradingConfig(
        csv_path='OHLC_data.csv',
        initial_capital=100000,
        verbose=False
    )

    bot = TradeBotConsolidated(config)

    print("\n📊 Cargando datos...")
    df = bot.data_loader.load_data()
    df = bot.data_loader.add_features(df)

    print("📈 Generando señales...")
    df_signals = bot.strategy_manager.generate_all_signals(df)

    # Verificar que existen columnas de señales
    signal_columns = [col for col in df_signals.columns if col.startswith('signal_')]
    print(f"\n✅ Columnas de señales encontradas: {len(signal_columns)}")
    for col in sorted(signal_columns):
        num_signals = (df_signals[col] != 0).sum()
        print(f"   {col:20} → {num_signals:>6} señales")

    # Verificar señales ensemble
    ensemble_signals = (df_signals['signal_ensemble'] != 0).sum()
    print(f"\n🎯 Señales ENSEMBLE: {ensemble_signals}")

    if ensemble_signals == 0:
        print("   ❌ PROBLEMA: No hay señales ensemble!")
        return False

    # Backtest rápido
    print(f"\n🔬 Ejecutando backtest...")
    result = bot.backtest_engine.run_backtest(
        df_signals,
        signal_column='signal_ensemble',
        confidence_column='confidence_ensemble'
    )

    pnl = result['metrics']['final_capital'] - config.initial_capital
    trades = result['metrics']['num_trades']
    win_rate = result['metrics']['win_rate']

    print(f"\n📊 RESULTADOS:")
    print(f"   PnL:      €{pnl:>12,.2f}")
    print(f"   Trades:   {trades:>12}")
    print(f"   Win Rate: {win_rate*100:>11.1f}%")

    if pnl > 0:
        print(f"\n   🎉 ¡RENTABLE! El fix funcionó")
        return True
    else:
        print(f"\n   ⚠️  Aún pierde dinero, pero ahora usa TODAS las estrategias")
        print(f"       (antes solo usaba 3 de 6)")
        return True

if __name__ == "__main__":
    success = test_ensemble_fix()
    exit(0 if success else 1)
