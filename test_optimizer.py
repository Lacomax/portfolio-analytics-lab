#!/usr/bin/env python3
"""
Test rápido del optimizador - Solo 5 iteraciones para verificar que funciona
"""

from optimizer_engine import HybridOptimizer, ParameterSpace
from tradebot_consolidated import TradingConfig

print("🧪 TEST RÁPIDO DEL OPTIMIZADOR")
print("="*70)

config = TradingConfig(csv_path='OHLC_data.csv', initial_capital=100000, verbose=False)
param_space = ParameterSpace()

optimizer = HybridOptimizer(config, param_space)
optimizer.load_data()

print("\n🔍 Probando 5 configuraciones aleatorias...")
results = optimizer.random_search(n_iterations=5)

if len(results) > 0:
    best = results[0]
    print(f"\n✅ TEST EXITOSO!")
    print(f"   Mejor de 5 pruebas:")
    print(f"   PnL: €{best.pnl:,.2f}")
    print(f"   Return: {best.total_return*100:.2f}%")
    print(f"   Trades: {best.num_trades}")
    print(f"   Win Rate: {best.win_rate*100:.1f}%")
    print(f"   Invertido: {'Sí' if best.is_inverted else 'No'}")

    print(f"\n🚀 El optimizador funciona correctamente!")
    print(f"   Ahora puedes ejecutar:")
    print(f"   python run_optimization.py --quick    # ~5-10 min")
    print(f"   python run_optimization.py            # ~15-20 min (recomendado)")
else:
    print("\n❌ TEST FALLÓ - No se generaron resultados")
