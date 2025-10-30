#!/usr/bin/env python3
"""
SCRIPT DE OPTIMIZACIÓN RÁPIDA
==============================
Ejecuta optimización automática de parámetros de forma simple

Uso:
    python run_optimization.py              # Optimización híbrida (recomendado)
    python run_optimization.py --quick      # Optimización rápida (5-10 min)
    python run_optimization.py --thorough   # Optimización exhaustiva (30-60 min)
"""

import sys
import argparse
from datetime import datetime
from optimizer_engine import HybridOptimizer, ParameterSpace
from tradebot_consolidated import TradingConfig


def ultra_quick_optimization(csv_path: str = 'OHLC_data.csv', capital: float = 100000):
    """
    Optimización ultra rápida (~2-3 minutos)
    - Grid Search: 5 combinaciones
    - Random Search: 10 iteraciones
    - Solo para testing rápido
    """
    print("⚡⚡ MODO ULTRA RÁPIDO - Test en ~2-3 minutos")
    print("⚠️ Resultados preliminares - usa --quick o modo estándar para mejores resultados")

    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = ParameterSpace()
    param_space.test_inversion = False

    optimizer = HybridOptimizer(config, param_space)
    optimizer.load_data()

    print("\n🔍 Fase 1/2: Grid Search mínimo...")
    grid_results = optimizer.grid_search(max_combinations=5)

    print("\n🎲 Fase 2/2: Random Search mínimo...")
    random_results = optimizer.random_search(n_iterations=10)

    all_results = grid_results + random_results
    optimizer.all_results = all_results

    if len(all_results) > 0:
        optimizer.best_result = max(all_results, key=lambda x: x.fitness_score)
        normal_results = [r for r in all_results if not r.is_inverted]
        if len(normal_results) > 0:
            optimizer.worst_result = min(normal_results, key=lambda x: x.fitness_score)
            print("\n🔄 Probando inversión del peor...")
            optimizer.worst_inverted_result = optimizer._evaluate_parameters(
                optimizer.worst_result.parameters, test_inverted=True
            )
            if optimizer.worst_inverted_result.fitness_score > optimizer.best_result.fitness_score:
                optimizer.best_result = optimizer.worst_inverted_result

    return optimizer


def quick_optimization(csv_path: str = 'OHLC_data.csv', capital: float = 100000):
    """
    Optimización rápida (~5-10 minutos)
    - Grid Search limitado: 15 combinaciones (solo normales)
    - Random Search: 25 iteraciones (solo normales)
    - NO prueba inversiones durante búsqueda (para velocidad)
    - Solo compara mejor vs peor invertido al final
    """
    print("⚡ MODO RÁPIDO - Optimización en ~5-10 minutos")
    print("📊 Total: ~40 backtests (velocidad optimizada)")

    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = ParameterSpace()
    param_space.test_inversion = False  # NO probar inversiones durante búsqueda

    optimizer = HybridOptimizer(config, param_space)
    optimizer.load_data()

    # Grid Search limitado
    print("\n🔍 Fase 1/2: Grid Search limitado (solo normales)...")
    grid_results = optimizer.grid_search(max_combinations=15)

    # Random Search
    print("\n🎲 Fase 2/2: Random Search (solo normales)...")
    random_results = optimizer.random_search(n_iterations=25)

    # Combinar todos los resultados
    all_results = grid_results + random_results
    optimizer.all_results = all_results

    # Encontrar mejor de TODOS y peor de los NORMALES (no invertidos)
    if len(all_results) > 0:
        # Mejor de TODOS (normal o invertido)
        optimizer.best_result = max(all_results, key=lambda x: x.fitness_score)

        # Peor de los NORMALES solamente (para evitar doble inversión)
        normal_results = [r for r in all_results if not r.is_inverted]
        if len(normal_results) > 0:
            optimizer.worst_result = min(normal_results, key=lambda x: x.fitness_score)

            # COMPARAR: Mejor (de todos) vs Peor normal invertido
            print("\n" + "="*70)
            print("🔄 PROBANDO INVERSIÓN DEL PEOR RESULTADO NORMAL")
            print("="*70)
            print(f"🏆 Mejor de todos:       PnL={optimizer.best_result.pnl:>12,.2f} (invertido={optimizer.best_result.is_inverted})")
            print(f"💀 Peor normal:          PnL={optimizer.worst_result.pnl:>12,.2f}")
            print(f"\n🔬 Invirtiendo el peor resultado normal...")

            # Evaluar peor invertido
            optimizer.worst_inverted_result = optimizer._evaluate_parameters(
                optimizer.worst_result.parameters,
                test_inverted=True
            )

            print(f"✅ Peor normal invertido: PnL={optimizer.worst_inverted_result.pnl:>12,.2f}")

            # Comparar
            if optimizer.worst_inverted_result.fitness_score > optimizer.best_result.fitness_score:
                print(f"\n🎉 ¡EUREKA! El PEOR invertido supera al MEJOR de todos")
                print(f"   Diferencia: +€{optimizer.worst_inverted_result.pnl - optimizer.best_result.pnl:,.2f}")
                optimizer.best_result = optimizer.worst_inverted_result
            else:
                print(f"\n✅ El mejor de todos sigue siendo mejor")
                print(f"   Diferencia: +€{optimizer.best_result.pnl - optimizer.worst_inverted_result.pnl:,.2f}")
        else:
            print("\n⚠️ No hay resultados normales (todos ya invertidos), saltando comparación")

    return optimizer


def standard_optimization(csv_path: str = 'OHLC_data.csv', capital: float = 100000):
    """
    Optimización estándar (~15-20 minutos)
    - Grid Search: 50 combinaciones
    - Random Search: 100 iteraciones
    - Genetic Algorithm: 30 individuos, 10 generaciones
    """
    print("🎯 MODO ESTÁNDAR - Optimización en ~15-20 minutos")

    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = ParameterSpace()

    optimizer = HybridOptimizer(config, param_space)
    best_result = optimizer.optimize(method='hybrid')

    return optimizer


def thorough_optimization(csv_path: str = 'OHLC_data.csv', capital: float = 100000):
    """
    Optimización exhaustiva (~30-60 minutos)
    - Grid Search: 100 combinaciones
    - Random Search: 200 iteraciones
    - Genetic Algorithm: 50 individuos, 20 generaciones
    """
    print("🔬 MODO EXHAUSTIVO - Optimización en ~30-60 minutos")

    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = ParameterSpace()

    optimizer = HybridOptimizer(config, param_space)
    optimizer.load_data()

    print("\n🔍 Fase 1/3: Grid Search extenso...")
    grid_results = optimizer.grid_search(max_combinations=100)

    print("\n🎲 Fase 2/3: Random Search extenso...")
    random_results = optimizer.random_search(n_iterations=200)

    print("\n🧬 Fase 3/3: Genetic Algorithm...")
    genetic_results = optimizer.genetic_algorithm(population_size=50, generations=20)

    # Combinar todos los resultados
    all_results = grid_results + random_results + genetic_results
    optimizer.all_results = all_results

    # Encontrar mejor de TODOS y peor de los NORMALES (no invertidos)
    if len(all_results) > 0:
        # Mejor de TODOS (normal o invertido)
        optimizer.best_result = max(all_results, key=lambda x: x.fitness_score)

        # Peor de los NORMALES solamente (para evitar doble inversión)
        normal_results = [r for r in all_results if not r.is_inverted]
        if len(normal_results) > 0:
            optimizer.worst_result = min(normal_results, key=lambda x: x.fitness_score)

            # COMPARAR: Mejor (de todos) vs Peor normal invertido
            print("\n" + "="*70)
            print("🔄 PROBANDO INVERSIÓN DEL PEOR RESULTADO NORMAL")
            print("="*70)
            print(f"🏆 Mejor de todos:       PnL={optimizer.best_result.pnl:>12,.2f} (invertido={optimizer.best_result.is_inverted})")
            print(f"💀 Peor normal:          PnL={optimizer.worst_result.pnl:>12,.2f}")
            print(f"\n🔬 Invirtiendo el peor resultado normal...")

            # Evaluar peor invertido
            optimizer.worst_inverted_result = optimizer._evaluate_parameters(
                optimizer.worst_result.parameters,
                test_inverted=True
            )

            print(f"✅ Peor normal invertido: PnL={optimizer.worst_inverted_result.pnl:>12,.2f}")

            # Comparar
            if optimizer.worst_inverted_result.fitness_score > optimizer.best_result.fitness_score:
                print(f"\n🎉 ¡EUREKA! El PEOR invertido supera al MEJOR de todos")
                print(f"   Diferencia: +€{optimizer.worst_inverted_result.pnl - optimizer.best_result.pnl:,.2f}")
                optimizer.best_result = optimizer.worst_inverted_result
            else:
                print(f"\n✅ El mejor de todos sigue siendo mejor")
                print(f"   Diferencia: +€{optimizer.best_result.pnl - optimizer.worst_inverted_result.pnl:,.2f}")
        else:
            print("\n⚠️ No hay resultados normales (todos ya invertidos), saltando comparación")

    return optimizer


def main():
    parser = argparse.ArgumentParser(
        description='Optimización automática de parámetros del tradebot',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python run_optimization.py                      # Optimización estándar (recomendado)
  python run_optimization.py --ultra              # Ultra rápida (2-3 min, 15 backtests)
  python run_optimization.py --quick              # Rápida (5-10 min, 40 backtests)
  python run_optimization.py --thorough           # Exhaustiva (30-60 min, 400+ backtests)
  python run_optimization.py --csv mi_data.csv    # Con datos custom

Velocidades (FDAX 1min/5min con 14k barras):
  --ultra:    2-3 minutos  (testing rápido, resultados preliminares)
  --quick:    5-10 minutos (bueno para iteraciones rápidas)
  estándar:   15-20 minutos (recomendado para uso normal)
  --thorough: 30-60 minutos (mejor exploración del espacio)
        """
    )

    parser.add_argument('--ultra', action='store_true',
                       help='Optimización ultra rápida (~2-3 min, 15 backtests, testing)')
    parser.add_argument('--quick', action='store_true',
                       help='Optimización rápida (~5-10 min, 40 backtests)')
    parser.add_argument('--thorough', action='store_true',
                       help='Optimización exhaustiva (~30-60 min, 400+ backtests)')
    parser.add_argument('--csv', type=str, default='OHLC_data.csv',
                       help='Archivo CSV con datos OHLC')
    parser.add_argument('--capital', type=float, default=100000,
                       help='Capital inicial')
    parser.add_argument('--output', type=str, default='optimization_results.json',
                       help='Archivo de salida')

    args = parser.parse_args()

    # Determinar modo
    if args.ultra:
        mode = 'ultra'
    elif args.quick:
        mode = 'quick'
    elif args.thorough:
        mode = 'thorough'
    else:
        mode = 'standard'

    print("="*70)
    print("🚀 OPTIMIZACIÓN AUTOMÁTICA DE PARÁMETROS")
    print("="*70)
    print(f"📊 Datos: {args.csv}")
    print(f"💰 Capital: €{args.capital:,.0f}")
    print(f"⚙️ Modo: {mode.upper()}")
    print(f"⏰ Inicio: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*70)

    try:
        start_time = datetime.now()

        # Ejecutar optimización según modo
        if mode == 'ultra':
            optimizer = ultra_quick_optimization(args.csv, args.capital)
        elif mode == 'quick':
            optimizer = quick_optimization(args.csv, args.capital)
        elif mode == 'thorough':
            optimizer = thorough_optimization(args.csv, args.capital)
        else:
            optimizer = standard_optimization(args.csv, args.capital)

        end_time = datetime.now()
        elapsed = (end_time - start_time).total_seconds()

        # Mostrar resultados
        optimizer.print_final_summary()

        # Guardar
        optimizer.save_results(args.output)

        print(f"\n⏱️ Tiempo total: {elapsed/60:.1f} minutos")
        print(f"\n✅ ¡Optimización completada!")
        print(f"\n📝 PRÓXIMOS PASOS:")
        print(f"   1. Revisa los parámetros óptimos arriba")
        print(f"   2. Usa estos parámetros en tu tradebot")
        print(f"   3. Ejecuta backtesting de validación")
        print(f"   4. Considera paper trading antes de live")

    except KeyboardInterrupt:
        print("\n\n⚠️ Optimización interrumpida por usuario (Ctrl+C)")
        sys.exit(1)

    except Exception as e:
        print(f"\n❌ Error durante optimización: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
