#!/usr/bin/env python3
"""
OPTIMIZADOR FDAX - SOLO ESTRATEGIAS DE TENDENCIA
=================================================
Optimización específica para FDAX usando únicamente estrategias de seguimiento de tendencia.

Estrategias incluidas:
- Momentum Breakout (señales cuando el precio rompe con fuerza)
- SMA Crossover (cruces de medias móviles)

Estrategias EXCLUIDAS (mean-reversion):
- Bollinger Bands
- Mean Reversion
- VWAP Reversion

Uso:
    python optimize_fdax_trend.py ultra      # 3 min, 15 backtests
    python optimize_fdax_trend.py quick      # 10 min, 40 backtests
    python optimize_fdax_trend.py standard   # 20 min, 150+ backtests
"""

import sys
import numpy as np
import pandas as pd
from datetime import datetime
from optimizer_engine import HybridOptimizer, ParameterSpace, OptimizationResult
from tradebot_consolidated import TradingConfig, DataLoader, StrategyManager, BacktestEngine


class TrendOnlyParameterSpace(ParameterSpace):
    """
    Espacio de parámetros específico para estrategias de tendencia.
    Ajustado específicamente para FDAX (DAX Futures).
    """
    def __init__(self):
        super().__init__()

        # SMA Crossover - optimizado para DAX
        self.sma_fast = (5, 15, 5)      # Fast SMA: 5, 10, 15
        self.sma_slow = (20, 50, 10)    # Slow SMA: 20, 30, 40, 50

        # Momentum - sensible para FDAX
        self.momentum_period = (10, 30, 10)  # Periodo de momentum
        self.momentum_threshold = (0.5, 2.0, 0.5)  # Threshold en %

        # Risk Management - ajustado para volatilidad DAX
        self.stop_loss_atr_multiplier = (1.0, 3.0, 0.5)
        self.take_profit_atr_multiplier = (1.5, 4.0, 0.5)

        # Thresholds más agresivos para tendencia
        self.confidence_threshold = (0.2, 0.4, 0.05)  # Más bajo para capturar tendencias
        self.ensemble_threshold = (0.15, 0.35, 0.05)

        # Probar inversión
        self.test_inversion = True


class TrendOnlyOptimizer(HybridOptimizer):
    """
    Optimizador especializado en estrategias de tendencia únicamente.
    """

    def __init__(self, config: TradingConfig, param_space: ParameterSpace):
        super().__init__(config, param_space)

    def _evaluate_parameters(self, params: dict, test_inverted: bool = False) -> OptimizationResult:
        """
        Evalúa parámetros usando SOLO estrategias de tendencia.
        """
        try:
            # Crear configuración con estrategias de tendencia únicamente
            test_config = TradingConfig(
                csv_path=self.config.csv_path,
                initial_capital=self.config.initial_capital,
                verbose=False,
                # DESHABILITAR estrategias mean-reversion
                enable_bollinger_bands=False,
                enable_mean_reversion=False,
                enable_vwap=False,  # VWAP es mean-reversion
                # HABILITAR solo estrategias de tendencia
                enable_momentum=True,
                enable_sma_crossover=True,
                enable_ensemble=True
            )

            # Crear componentes
            strategy_manager = StrategyManager(test_config)
            backtest_engine = BacktestEngine(test_config)

            # Generar señales
            df_signals = strategy_manager.generate_all_signals(self.df.copy())

            # Aplicar parámetros personalizados
            df_signals = self._apply_trend_parameters(df_signals, params)

            # Invertir señales si es necesario
            if test_inverted:
                df_signals = self._invert_signals(df_signals)

            # Ejecutar backtest
            result = backtest_engine.run_backtest(
                df_signals,
                signal_column='signal_ensemble',
                confidence_column='confidence_ensemble'
            )

            metrics = result['metrics']

            # Fitness score ajustado para tendencias
            # Prioriza: Profit Factor, Sharpe, Win Rate
            fitness = (
                metrics['total_return'] * 100 +       # Return en %
                metrics['sharpe_ratio'] * 15 +        # Sharpe más importante
                metrics['profit_factor'] * 10 -       # Profit factor importante
                metrics['max_drawdown'] * 40          # Penalizar drawdown
            )

            # Bonus por buen profit factor (>1.5)
            if metrics['profit_factor'] > 1.5:
                fitness += (metrics['profit_factor'] - 1.5) * 20

            # Bonus por win rate decente
            if metrics['win_rate'] > 0.45:
                fitness += (metrics['win_rate'] - 0.45) * 30

            # Penalizar muy pocos trades (estrategias de tendencia necesitan trades)
            if metrics['num_trades'] < 30:
                fitness -= (30 - metrics['num_trades']) * 3

            return OptimizationResult(
                parameters=params,
                pnl=metrics['final_capital'] - self.config.initial_capital,
                total_return=metrics['total_return'],
                sharpe_ratio=metrics['sharpe_ratio'],
                max_drawdown=metrics['max_drawdown'],
                num_trades=metrics['num_trades'],
                win_rate=metrics['win_rate'],
                profit_factor=metrics['profit_factor'],
                is_inverted=test_inverted,
                fitness_score=fitness
            )

        except Exception as e:
            print(f"⚠️ Error evaluando parámetros: {e}")
            return OptimizationResult(
                parameters=params,
                pnl=-999999,
                total_return=-10,
                sharpe_ratio=-10,
                max_drawdown=1.0,
                num_trades=0,
                win_rate=0,
                profit_factor=0,
                is_inverted=test_inverted,
                fitness_score=-999999
            )

    def _apply_trend_parameters(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """
        Aplica parámetros personalizados para estrategias de tendencia.
        """
        df = df.copy()

        confidence_threshold = params.get('confidence_threshold', 0.25)
        ensemble_threshold = params.get('ensemble_threshold', 0.2)

        # Recalcular ensemble con SOLO estrategias de tendencia
        df['signal_ensemble'] = 0
        df['confidence_ensemble'] = 0.0

        # SOLO usar estrategias de tendencia
        trend_strategies = {
            'mom': 0.50,   # Momentum 50% (principal)
            'sma': 0.50,   # SMA Crossover 50% (principal)
        }

        for i in range(len(df)):
            weighted_signal = 0.0
            total_confidence = 0.0

            for strategy_key, weight in trend_strategies.items():
                signal_col = f'signal_{strategy_key}'
                conf_col = f'confidence_{strategy_key}'

                if signal_col in df.columns and conf_col in df.columns:
                    signal = df.loc[i, signal_col]
                    confidence = df.loc[i, conf_col]

                    if not pd.isna(signal) and not pd.isna(confidence):
                        weighted_signal += signal * confidence * weight
                        total_confidence += confidence * weight

            # Aplicar ensemble threshold
            if weighted_signal > ensemble_threshold:
                df.loc[i, 'signal_ensemble'] = 1
                df.loc[i, 'confidence_ensemble'] = min(weighted_signal * 2, 1.0)
            elif weighted_signal < -ensemble_threshold:
                df.loc[i, 'signal_ensemble'] = -1
                df.loc[i, 'confidence_ensemble'] = min(abs(weighted_signal) * 2, 1.0)

            # Filtro de confianza
            if abs(df.loc[i, 'signal_ensemble']) > 0:
                if df.loc[i, 'confidence_ensemble'] < confidence_threshold:
                    df.loc[i, 'signal_ensemble'] = 0
                    df.loc[i, 'confidence_ensemble'] = 0.0

        return df


def ultra_mode(csv_path='OHLC_data.csv', capital=100000):
    """
    Modo ULTRA - 3 minutos, 15 backtests
    Para testing rápido y validación inicial.
    """
    print("⚡⚡ MODO ULTRA - Optimización en ~3 minutos")
    print("📊 ~15 backtests (solo estrategias de tendencia)")
    print("⚠️  Resultados preliminares - usa 'quick' o 'standard' para mejores resultados")
    print("="*70)

    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = TrendOnlyParameterSpace()
    param_space.test_inversion = False  # No invertir en ultra para velocidad

    optimizer = TrendOnlyOptimizer(config, param_space)
    optimizer.load_data()

    print("\n🔍 Grid Search mínimo...")
    grid_results = optimizer.grid_search(max_combinations=8)

    print("\n🎲 Random Search mínimo...")
    random_results = optimizer.random_search(n_iterations=7)

    all_results = grid_results + random_results
    optimizer.all_results = all_results

    if len(all_results) > 0:
        optimizer.best_result = max(all_results, key=lambda x: x.fitness_score)

        # Probar inversión del mejor resultado
        print("\n🔄 Probando inversión del mejor resultado...")
        best_inverted = optimizer._evaluate_parameters(
            optimizer.best_result.parameters,
            test_inverted=True
        )

        if best_inverted.fitness_score > optimizer.best_result.fitness_score:
            print(f"✅ Inversión mejora resultado: +€{best_inverted.pnl - optimizer.best_result.pnl:,.2f}")
            optimizer.best_result = best_inverted

    return optimizer


def quick_mode(csv_path='OHLC_data.csv', capital=100000):
    """
    Modo QUICK - 10 minutos, 40 backtests
    Balance entre velocidad y calidad de resultados.
    """
    print("⚡ MODO QUICK - Optimización en ~10 minutos")
    print("📊 ~40 backtests (solo estrategias de tendencia)")
    print("="*70)

    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = TrendOnlyParameterSpace()
    param_space.test_inversion = False

    optimizer = TrendOnlyOptimizer(config, param_space)
    optimizer.load_data()

    print("\n🔍 Fase 1/2: Grid Search...")
    grid_results = optimizer.grid_search(max_combinations=20)

    print("\n🎲 Fase 2/2: Random Search...")
    random_results = optimizer.random_search(n_iterations=20)

    all_results = grid_results + random_results
    optimizer.all_results = all_results

    if len(all_results) > 0:
        optimizer.best_result = max(all_results, key=lambda x: x.fitness_score)
        normal_results = [r for r in all_results if not r.is_inverted]

        if len(normal_results) > 0:
            optimizer.worst_result = min(normal_results, key=lambda x: x.fitness_score)

            print("\n" + "="*70)
            print("🔄 COMPARACIÓN: Mejor vs Peor Invertido")
            print("="*70)
            print(f"🏆 Mejor:  PnL={optimizer.best_result.pnl:>10,.2f}")
            print(f"💀 Peor:   PnL={optimizer.worst_result.pnl:>10,.2f}")

            worst_inverted = optimizer._evaluate_parameters(
                optimizer.worst_result.parameters,
                test_inverted=True
            )
            optimizer.worst_inverted_result = worst_inverted

            print(f"🔄 Peor invertido: PnL={worst_inverted.pnl:>10,.2f}")

            if worst_inverted.fitness_score > optimizer.best_result.fitness_score:
                print(f"\n🎉 ¡EUREKA! Peor invertido supera al mejor: +€{worst_inverted.pnl - optimizer.best_result.pnl:,.2f}")
                optimizer.best_result = worst_inverted
            else:
                print(f"\n✅ Mejor sigue siendo mejor: +€{optimizer.best_result.pnl - worst_inverted.pnl:,.2f}")

    return optimizer


def standard_mode(csv_path='OHLC_data.csv', capital=100000):
    """
    Modo STANDARD - 20 minutos, 150+ backtests
    Exploración más completa del espacio de parámetros.
    """
    print("🎯 MODO STANDARD - Optimización en ~20 minutos")
    print("📊 ~150+ backtests (solo estrategias de tendencia)")
    print("="*70)

    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = TrendOnlyParameterSpace()

    optimizer = TrendOnlyOptimizer(config, param_space)
    optimizer.load_data()

    print("\n🔍 Fase 1/3: Grid Search...")
    grid_results = optimizer.grid_search(max_combinations=50)

    print("\n🎲 Fase 2/3: Random Search...")
    random_results = optimizer.random_search(n_iterations=50)

    print("\n🧬 Fase 3/3: Genetic Algorithm...")
    genetic_results = optimizer.genetic_algorithm(population_size=20, generations=5)

    all_results = grid_results + random_results + genetic_results
    optimizer.all_results = all_results

    if len(all_results) > 0:
        optimizer.best_result = max(all_results, key=lambda x: x.fitness_score)
        normal_results = [r for r in all_results if not r.is_inverted]

        if len(normal_results) > 0:
            optimizer.worst_result = min(normal_results, key=lambda x: x.fitness_score)

            print("\n" + "="*70)
            print("🔄 COMPARACIÓN FINAL: Mejor vs Peor Invertido")
            print("="*70)
            print(f"🏆 Mejor:  PnL={optimizer.best_result.pnl:>10,.2f} (fitness={optimizer.best_result.fitness_score:.2f})")
            print(f"💀 Peor:   PnL={optimizer.worst_result.pnl:>10,.2f} (fitness={optimizer.worst_result.fitness_score:.2f})")

            worst_inverted = optimizer._evaluate_parameters(
                optimizer.worst_result.parameters,
                test_inverted=True
            )
            optimizer.worst_inverted_result = worst_inverted

            print(f"🔄 Peor invertido: PnL={worst_inverted.pnl:>10,.2f} (fitness={worst_inverted.fitness_score:.2f})")

            if worst_inverted.fitness_score > optimizer.best_result.fitness_score:
                print(f"\n🎉 ¡EUREKA! Peor invertido GANA: +€{worst_inverted.pnl - optimizer.best_result.pnl:,.2f}")
                optimizer.best_result = worst_inverted
            else:
                print(f"\n✅ Mejor se mantiene: +€{optimizer.best_result.pnl - worst_inverted.pnl:,.2f}")

    return optimizer


def main():
    """Función principal"""
    if len(sys.argv) < 2:
        print("Uso: python optimize_fdax_trend.py [ultra|quick|standard]")
        print("\nModos disponibles:")
        print("  ultra    - 3 min, 15 backtests (testing rápido)")
        print("  quick    - 10 min, 40 backtests (iteraciones rápidas)")
        print("  standard - 20 min, 150+ backtests (exploración completa)")
        sys.exit(1)

    mode = sys.argv[1].lower()

    # Usar archivo de datos por defecto
    csv_path = 'OHLC_data.csv'
    if not os.path.exists(csv_path):
        print(f"❌ Error: No se encontró archivo de datos CSV: {csv_path}")
        sys.exit(1)

    print("\n" + "="*70)
    print("🚀 OPTIMIZADOR FDAX - SOLO ESTRATEGIAS DE TENDENCIA")
    print("="*70)
    print(f"📊 Datos: {csv_path}")
    print(f"💰 Capital: €100,000")
    print(f"📈 Estrategias: Momentum + SMA Crossover (sin mean-reversion)")
    print(f"⏰ Inicio: {datetime.now().strftime('%H:%M:%S')}")
    print("="*70)

    start_time = datetime.now()

    try:
        if mode == 'ultra':
            optimizer = ultra_mode(csv_path)
        elif mode == 'quick':
            optimizer = quick_mode(csv_path)
        elif mode == 'standard':
            optimizer = standard_mode(csv_path)
        else:
            print(f"❌ Modo desconocido: {mode}")
            print("Usa: ultra, quick, o standard")
            sys.exit(1)

        end_time = datetime.now()
        elapsed = (end_time - start_time).total_seconds()

        # Mostrar resumen
        optimizer.print_final_summary()

        # Guardar resultados
        output_file = f'fdax_trend_optimization_{mode}.json'
        optimizer.save_results(output_file)

        print(f"\n⏱️ Tiempo total: {elapsed/60:.1f} minutos")
        print(f"💾 Resultados guardados: {output_file}")

        # Evaluación específica
        if optimizer.best_result:
            best = optimizer.best_result
            print(f"\n🎯 EVALUACIÓN FDAX TREND:")

            if best.pnl > 0 and best.profit_factor > 1.3:
                print("   🏆 EXCELENTE - Estrategia de tendencia rentable")
            elif best.pnl > -1000 and best.win_rate > 0.40:
                print("   ⚠️  Cerca de rentabilidad - prueba modo 'quick' o 'standard'")
            else:
                print("   ❌ Necesita más optimización - prueba modo 'standard'")

        print("\n✅ ¡Optimización completada!")

    except KeyboardInterrupt:
        print("\n\n⚠️ Optimización interrumpida por usuario")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    import os
    main()
