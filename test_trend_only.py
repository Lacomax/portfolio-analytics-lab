#!/usr/bin/env python3
"""
Test solo con estrategias de TENDENCIA (sin mean reversion)
Para FDAX que es tendencial
"""

from tradebot_consolidated import TradeBotConsolidated, TradingConfig

def test_trend_only():
    """Prueba solo estrategias de tendencia"""

    print("="*70)
    print("🔬 TEST: Solo Estrategias de TENDENCIA (no mean reversion)")
    print("="*70)

    config = TradingConfig(
        csv_path='OHLC_data.csv',
        initial_capital=100000,
        verbose=False,
        # DESACTIVAR mean reversion
        enable_bollinger_bands=False,  # Mean reversion
        enable_mean_reversion=False,   # Mean reversion
        enable_vwap=False,              # Mean reversion
        enable_gap_trading=False,       # No útil en 5min
        # ACTIVAR tendencia
        enable_momentum=True,           # Tendencia
        enable_sma_crossover=True       # Tendencia
    )

    bot = TradeBotConsolidated(config)

    print("\n📊 Estrategias ACTIVAS:")
    print("   ✅ Momentum (tendencia)")
    print("   ✅ SMA Crossover (tendencia)")
    print("\n📊 Estrategias DESACTIVADAS:")
    print("   ❌ Bollinger Bands (mean reversion)")
    print("   ❌ RSI Mean Reversion")
    print("   ❌ VWAP (mean reversion)")
    print("   ❌ Gap Trading")

    print("\n📊 Cargando datos...")
    df = bot.data_loader.load_data()
    df = bot.data_loader.add_features(df)

    print("📈 Generando señales...")
    df_signals = bot.strategy_manager.generate_all_signals(df)

    # Verificar señales
    signal_columns = [col for col in df_signals.columns if col.startswith('signal_')]
    print(f"\n✅ Señales generadas:")
    for col in sorted(signal_columns):
        num_signals = (df_signals[col] != 0).sum()
        print(f"   {col:20} → {num_signals:>6} señales")

    # Backtest
    print(f"\n🔬 Ejecutando backtest...")
    result = bot.backtest_engine.run_backtest(
        df_signals,
        signal_column='signal_ensemble',
        confidence_column='confidence_ensemble'
    )

    pnl = result['metrics']['final_capital'] - config.initial_capital
    trades = result['metrics']['num_trades']
    win_rate = result['metrics']['win_rate']
    sharpe = result['metrics']['sharpe_ratio']
    profit_factor = result['metrics']['profit_factor']

    print(f"\n📊 RESULTADOS (Solo Tendencia):")
    print(f"   PnL:           €{pnl:>12,.2f}")
    print(f"   Trades:        {trades:>12}")
    print(f"   Win Rate:      {win_rate*100:>11.1f}%")
    print(f"   Sharpe:        {sharpe:>12.2f}")
    print(f"   Profit Factor: {profit_factor:>12.2f}")

    if pnl > 0:
        print(f"\n   🎉 ¡RENTABLE! Las estrategias de tendencia funcionan para DAX")
        return True
    elif pnl > -2000:
        print(f"\n   ⚠️  Mejor que antes, pero necesita optimización")
        return True
    else:
        print(f"\n   ❌ Aún no rentable")
        return False

if __name__ == "__main__":
    success = test_trend_only()
    exit(0 if success else 1)
