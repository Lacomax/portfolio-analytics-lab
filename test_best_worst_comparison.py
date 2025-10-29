#!/usr/bin/env python3
"""
Test script para verificar la comparación Mejor vs Peor Invertido
"""

from optimizer_engine import HybridOptimizer, ParameterSpace
from tradebot_consolidated import TradingConfig

def test_comparison():
    """Prueba rápida de comparación"""
    print("="*70)
    print("TEST: Comparación Mejor Normal vs Peor Invertido")
    print("="*70)

    # Configuración
    config = TradingConfig(
        csv_path='OHLC_data.csv',
        initial_capital=100000,
        verbose=False
    )

    # Espacio de parámetros limitado para prueba rápida
    param_space = ParameterSpace()

    # Crear optimizador
    optimizer = HybridOptimizer(config, param_space)

    # Cargar datos
    optimizer.load_data()

    # Probar solo 10 configuraciones aleatorias
    print("\n🔬 Probando 10 configuraciones aleatorias...")
    results = optimizer.random_search(n_iterations=10)

    # Guardar resultados
    optimizer.all_results = results

    # Encontrar mejor y peor
    if len(results) > 0:
        optimizer.best_result = max(results, key=lambda x: x.fitness_score)
        optimizer.worst_result = min(results, key=lambda x: x.fitness_score)

        print(f"\n📊 RESULTADOS INICIALES:")
        print(f"   🏆 Mejor: PnL={optimizer.best_result.pnl:.2f}")
        print(f"   💀 Peor:  PnL={optimizer.worst_result.pnl:.2f}")

        # Probar peor invertido
        print(f"\n🔄 Invirtiendo el peor resultado...")
        optimizer.worst_inverted_result = optimizer._evaluate_parameters(
            optimizer.worst_result.parameters,
            test_inverted=True
        )

        print(f"   🔄 Peor invertido: PnL={optimizer.worst_inverted_result.pnl:.2f}")

        # Comparar
        print(f"\n📊 COMPARACIÓN:")
        print(f"   Mejor normal:      {optimizer.best_result.pnl:>12,.2f} (fitness={optimizer.best_result.fitness_score:>8.2f})")
        print(f"   Peor invertido:    {optimizer.worst_inverted_result.pnl:>12,.2f} (fitness={optimizer.worst_inverted_result.fitness_score:>8.2f})")

        if optimizer.worst_inverted_result.fitness_score > optimizer.best_result.fitness_score:
            print(f"\n   🎉 ¡El PEOR INVERTIDO gana!")
            print(f"   Diferencia: +€{optimizer.worst_inverted_result.pnl - optimizer.best_result.pnl:,.2f}")
            optimizer.best_result = optimizer.worst_inverted_result
        else:
            print(f"\n   ✅ El mejor normal sigue siendo mejor")
            print(f"   Diferencia: +€{optimizer.best_result.pnl - optimizer.worst_inverted_result.pnl:,.2f}")

    # Mostrar resumen final
    optimizer.print_final_summary()

    print("\n✅ Test completado!")

if __name__ == "__main__":
    test_comparison()
