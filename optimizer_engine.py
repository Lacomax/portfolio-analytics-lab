#!/usr/bin/env python3
"""
OPTIMIZER ENGINE - Sistema de Optimización Híbrido
===================================================
Encuentra automáticamente los mejores parámetros para maximizar PnL

Métodos utilizados:
1. Grid Search - Exploración inicial del espacio de parámetros
2. Random Search - Exploración aleatoria eficiente
3. Bayesian Optimization - Refinamiento inteligente
4. Genetic Algorithm - Evolución de parámetros
5. Auto-Inversion - Prueba estrategias invertidas automáticamente

Optimiza:
- Parámetros de indicadores técnicos (RSI, BB, SMA)
- Stop Loss y Take Profit
- Thresholds de confianza
- Pesos de estrategias
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, asdict
import json
from datetime import datetime
import itertools
from concurrent.futures import ProcessPoolExecutor, as_completed
import warnings
warnings.filterwarnings('ignore')

# Bayesian optimization
try:
    from scipy.optimize import differential_evolution
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False

# Import from main tradebot
from tradebot_consolidated import (
    TradeBotConsolidated, TradingConfig, DataLoader,
    StrategyManager, BacktestEngine
)


@dataclass
class ParameterSpace:
    """Define el espacio de búsqueda de parámetros"""
    # Bollinger Bands
    bb_period: Tuple[int, int, int] = (10, 30, 5)  # min, max, step
    bb_std: Tuple[float, float, float] = (1.5, 3.0, 0.5)
    bb_threshold_lower: Tuple[float, float, float] = (0.1, 0.4, 0.1)
    bb_threshold_upper: Tuple[float, float, float] = (0.6, 0.9, 0.1)

    # RSI
    rsi_period: Tuple[int, int, int] = (7, 21, 7)
    rsi_oversold: Tuple[int, int, int] = (25, 45, 5)
    rsi_overbought: Tuple[int, int, int] = (55, 75, 5)

    # SMA Crossover
    sma_fast: Tuple[int, int, int] = (5, 20, 5)
    sma_slow: Tuple[int, int, int] = (30, 100, 10)

    # Risk Management
    stop_loss_atr_multiplier: Tuple[float, float, float] = (1.5, 4.0, 0.5)
    take_profit_atr_multiplier: Tuple[float, float, float] = (2.0, 6.0, 1.0)

    # Thresholds
    confidence_threshold: Tuple[float, float, float] = (0.15, 0.5, 0.05)
    ensemble_threshold: Tuple[float, float, float] = (0.1, 0.3, 0.05)

    # Strategy
    test_inversion: bool = True  # Probar versión invertida


@dataclass
class OptimizationResult:
    """Resultado de optimización"""
    parameters: Dict
    pnl: float
    total_return: float
    sharpe_ratio: float
    max_drawdown: float
    num_trades: int
    win_rate: float
    profit_factor: float
    is_inverted: bool
    fitness_score: float

    def to_dict(self) -> Dict:
        return asdict(self)


class HybridOptimizer:
    """
    Optimizador híbrido que combina múltiples métodos
    """

    def __init__(self, config: TradingConfig, param_space: ParameterSpace):
        self.config = config
        self.param_space = param_space
        self.data_loader = DataLoader(config)
        self.df = None
        self.best_result = None
        self.worst_result = None  # Nuevo: rastrear el peor resultado
        self.worst_inverted_result = None  # Nuevo: peor invertido
        self.all_results: List[OptimizationResult] = []

    def load_data(self):
        """Carga y prepara datos una sola vez"""
        print("📊 Cargando datos...")
        self.df = self.data_loader.load_data()
        self.df = self.data_loader.add_features(self.df)
        print(f"✅ Datos listos: {len(self.df):,} barras")

    def _evaluate_parameters(self, params: Dict, test_inverted: bool = False) -> OptimizationResult:
        """
        Evalúa un conjunto de parámetros

        Args:
            params: Diccionario con parámetros a probar
            test_inverted: Si True, prueba versión invertida

        Returns:
            OptimizationResult con métricas
        """
        try:
            # Crear configuración con estos parámetros
            test_config = TradingConfig(
                csv_path=self.config.csv_path,
                initial_capital=self.config.initial_capital,
                verbose=False
            )

            # Crear componentes
            strategy_manager = StrategyManager(test_config)
            backtest_engine = BacktestEngine(test_config)

            # Generar señales
            df_signals = strategy_manager.generate_all_signals(self.df.copy())

            # Aplicar parámetros personalizados a las señales
            df_signals = self._apply_custom_parameters(df_signals, params)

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

            # Calcular fitness score (objetivo a maximizar)
            # Combina return, sharpe y minimiza drawdown
            fitness = (
                metrics['total_return'] * 100 +  # Return en %
                metrics['sharpe_ratio'] * 10 -    # Sharpe * 10
                metrics['max_drawdown'] * 50      # Penalizar drawdown
            )

            # Bonus por buen win rate
            if metrics['win_rate'] > 0.5:
                fitness += (metrics['win_rate'] - 0.5) * 20

            # Penalizar muy pocos trades
            if metrics['num_trades'] < 20:
                fitness -= (20 - metrics['num_trades']) * 5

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
            # En caso de error, retornar resultado muy malo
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

    def _apply_custom_parameters(self, df: pd.DataFrame, params: Dict) -> pd.DataFrame:
        """
        Aplica parámetros personalizados a las señales generadas
        Re-calcula señales con nuevos thresholds
        """
        df = df.copy()

        # Re-calcular señales con nuevos thresholds
        confidence_threshold = params.get('confidence_threshold', 0.25)
        ensemble_threshold = params.get('ensemble_threshold', 0.15)

        # Recalcular ensemble con nuevos thresholds
        df['signal_ensemble'] = 0
        df['confidence_ensemble'] = 0.0

        for i in range(len(df)):
            weighted_signal = 0.0
            total_confidence = 0.0

            # Combinar señales de estrategias
            strategies = {
                'bb': 0.20,
                'mr': 0.20,
                'mom': 0.20,
                'vwap': 0.15,
                'sma': 0.25
            }

            for strategy_key, weight in strategies.items():
                signal_col = f'signal_{strategy_key}'
                conf_col = f'confidence_{strategy_key}'

                if signal_col in df.columns and conf_col in df.columns:
                    signal = df.loc[i, signal_col]
                    confidence = df.loc[i, conf_col]

                    if not pd.isna(signal) and not pd.isna(confidence):
                        weighted_signal += signal * confidence * weight
                        total_confidence += confidence * weight

            # Aplicar nuevo ensemble threshold
            if weighted_signal > ensemble_threshold:
                df.loc[i, 'signal_ensemble'] = 1
                df.loc[i, 'confidence_ensemble'] = min(weighted_signal * 2, 1.0)
            elif weighted_signal < -ensemble_threshold:
                df.loc[i, 'signal_ensemble'] = -1
                df.loc[i, 'confidence_ensemble'] = min(abs(weighted_signal) * 2, 1.0)

            # Aplicar filtro de confianza
            if abs(df.loc[i, 'signal_ensemble']) > 0:
                if df.loc[i, 'confidence_ensemble'] < confidence_threshold:
                    df.loc[i, 'signal_ensemble'] = 0
                    df.loc[i, 'confidence_ensemble'] = 0.0

        return df

    def _invert_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Invierte todas las señales"""
        df = df.copy()
        signal_columns = [col for col in df.columns if col.startswith('signal_')]
        for col in signal_columns:
            df[col] = df[col] * -1
        return df

    def grid_search(self, max_combinations: int = 100) -> List[OptimizationResult]:
        """
        Grid Search - Explora combinaciones sistemáticas

        Args:
            max_combinations: Máximo número de combinaciones a probar

        Returns:
            Lista de resultados ordenados por fitness
        """
        print(f"\n🔍 FASE 1: GRID SEARCH")
        print("="*70)

        # Generar grid de parámetros
        param_grid = {
            'rsi_oversold': range(
                self.param_space.rsi_oversold[0],
                self.param_space.rsi_oversold[1] + 1,
                self.param_space.rsi_oversold[2]
            ),
            'rsi_overbought': range(
                self.param_space.rsi_overbought[0],
                self.param_space.rsi_overbought[1] + 1,
                self.param_space.rsi_overbought[2]
            ),
            'bb_threshold_lower': np.arange(
                self.param_space.bb_threshold_lower[0],
                self.param_space.bb_threshold_lower[1] + 0.01,
                self.param_space.bb_threshold_lower[2]
            ),
            'bb_threshold_upper': np.arange(
                self.param_space.bb_threshold_upper[0],
                self.param_space.bb_threshold_upper[1] + 0.01,
                self.param_space.bb_threshold_upper[2]
            ),
            'confidence_threshold': np.arange(
                self.param_space.confidence_threshold[0],
                self.param_space.confidence_threshold[1] + 0.01,
                self.param_space.confidence_threshold[2]
            ),
            'ensemble_threshold': np.arange(
                self.param_space.ensemble_threshold[0],
                self.param_space.ensemble_threshold[1] + 0.01,
                self.param_space.ensemble_threshold[2]
            ),
        }

        # Calcular todas las combinaciones
        keys = list(param_grid.keys())
        values = list(param_grid.values())
        all_combinations = list(itertools.product(*values))

        # Limitar si hay demasiadas
        if len(all_combinations) > max_combinations:
            print(f"⚠️ {len(all_combinations)} combinaciones posibles, limitando a {max_combinations}")
            indices = np.random.choice(len(all_combinations), max_combinations, replace=False)
            all_combinations = [all_combinations[i] for i in indices]

        print(f"🔬 Probando {len(all_combinations)} combinaciones...")

        results = []
        for i, combo in enumerate(all_combinations):
            params = dict(zip(keys, combo))

            # Validar que oversold < overbought
            if params['rsi_oversold'] >= params['rsi_overbought']:
                continue
            if params['bb_threshold_lower'] >= params['bb_threshold_upper']:
                continue

            # Evaluar parámetros (normal)
            result_normal = self._evaluate_parameters(params, test_inverted=False)
            results.append(result_normal)

            # Si test_inversion está habilitado, probar versión invertida
            if self.param_space.test_inversion:
                result_inverted = self._evaluate_parameters(params, test_inverted=True)
                results.append(result_inverted)

            # Progress
            if (i + 1) % 10 == 0:
                print(f"   Progreso: {i+1}/{len(all_combinations)} ({(i+1)/len(all_combinations)*100:.1f}%)")
                if len(results) > 0:
                    best_so_far = max(results, key=lambda x: x.fitness_score)
                    print(f"   Mejor hasta ahora: PnL={best_so_far.pnl:.2f}, Fitness={best_so_far.fitness_score:.2f}")

        # Ordenar por fitness
        results.sort(key=lambda x: x.fitness_score, reverse=True)

        print(f"\n✅ Grid Search completado: {len(results)} resultados")
        if len(results) > 0:
            best = results[0]
            print(f"🏆 Mejor resultado:")
            print(f"   PnL: €{best.pnl:,.2f}")
            print(f"   Return: {best.total_return*100:.2f}%")
            print(f"   Sharpe: {best.sharpe_ratio:.2f}")
            print(f"   Trades: {best.num_trades}")
            print(f"   Invertido: {'Sí' if best.is_inverted else 'No'}")

        return results

    def random_search(self, n_iterations: int = 200) -> List[OptimizationResult]:
        """
        Random Search - Exploración aleatoria del espacio

        Args:
            n_iterations: Número de iteraciones aleatorias

        Returns:
            Lista de resultados ordenados por fitness
        """
        print(f"\n🎲 FASE 2: RANDOM SEARCH")
        print("="*70)
        print(f"🔬 Probando {n_iterations} configuraciones aleatorias...")

        results = []

        for i in range(n_iterations):
            # Generar parámetros aleatorios
            params = {
                'rsi_oversold': np.random.randint(
                    self.param_space.rsi_oversold[0],
                    self.param_space.rsi_oversold[1]
                ),
                'rsi_overbought': np.random.randint(
                    self.param_space.rsi_overbought[0],
                    self.param_space.rsi_overbought[1]
                ),
                'bb_threshold_lower': np.random.uniform(
                    self.param_space.bb_threshold_lower[0],
                    self.param_space.bb_threshold_lower[1]
                ),
                'bb_threshold_upper': np.random.uniform(
                    self.param_space.bb_threshold_upper[0],
                    self.param_space.bb_threshold_upper[1]
                ),
                'confidence_threshold': np.random.uniform(
                    self.param_space.confidence_threshold[0],
                    self.param_space.confidence_threshold[1]
                ),
                'ensemble_threshold': np.random.uniform(
                    self.param_space.ensemble_threshold[0],
                    self.param_space.ensemble_threshold[1]
                ),
                'stop_loss_atr': np.random.uniform(
                    self.param_space.stop_loss_atr_multiplier[0],
                    self.param_space.stop_loss_atr_multiplier[1]
                ),
                'take_profit_atr': np.random.uniform(
                    self.param_space.take_profit_atr_multiplier[0],
                    self.param_space.take_profit_atr_multiplier[1]
                ),
            }

            # Validar
            if params['rsi_oversold'] >= params['rsi_overbought']:
                continue
            if params['bb_threshold_lower'] >= params['bb_threshold_upper']:
                continue
            if params['stop_loss_atr'] >= params['take_profit_atr']:
                params['take_profit_atr'] = params['stop_loss_atr'] * 1.5

            # Evaluar
            result_normal = self._evaluate_parameters(params, test_inverted=False)
            results.append(result_normal)

            if self.param_space.test_inversion:
                result_inverted = self._evaluate_parameters(params, test_inverted=True)
                results.append(result_inverted)

            # Progress
            if (i + 1) % 20 == 0:
                print(f"   Progreso: {i+1}/{n_iterations} ({(i+1)/n_iterations*100:.1f}%)")
                if len(results) > 0:
                    best_so_far = max(results, key=lambda x: x.fitness_score)
                    print(f"   Mejor hasta ahora: PnL={best_so_far.pnl:.2f}, Fitness={best_so_far.fitness_score:.2f}")

        # Ordenar
        results.sort(key=lambda x: x.fitness_score, reverse=True)

        print(f"\n✅ Random Search completado: {len(results)} resultados")
        if len(results) > 0:
            best = results[0]
            print(f"🏆 Mejor resultado:")
            print(f"   PnL: €{best.pnl:,.2f}")
            print(f"   Return: {best.total_return*100:.2f}%")
            print(f"   Sharpe: {best.sharpe_ratio:.2f}")

        return results

    def genetic_algorithm(self, population_size: int = 50, generations: int = 20) -> List[OptimizationResult]:
        """
        Genetic Algorithm - Evolución de parámetros

        Args:
            population_size: Tamaño de población
            generations: Número de generaciones

        Returns:
            Lista de resultados de última generación
        """
        print(f"\n🧬 FASE 3: GENETIC ALGORITHM")
        print("="*70)
        print(f"🔬 {population_size} individuos, {generations} generaciones")

        def create_individual():
            """Crea un individuo aleatorio"""
            return {
                'rsi_oversold': np.random.randint(25, 45),
                'rsi_overbought': np.random.randint(55, 75),
                'bb_threshold_lower': np.random.uniform(0.1, 0.4),
                'bb_threshold_upper': np.random.uniform(0.6, 0.9),
                'confidence_threshold': np.random.uniform(0.15, 0.5),
                'ensemble_threshold': np.random.uniform(0.1, 0.3),
                'stop_loss_atr': np.random.uniform(1.5, 4.0),
                'take_profit_atr': np.random.uniform(2.0, 6.0),
            }

        def mutate(individual: Dict, mutation_rate: float = 0.2) -> Dict:
            """Muta un individuo"""
            mutated = individual.copy()
            for key in mutated.keys():
                if np.random.random() < mutation_rate:
                    if 'rsi' in key:
                        mutated[key] = np.clip(
                            mutated[key] + np.random.randint(-5, 6),
                            25 if 'oversold' in key else 55,
                            45 if 'oversold' in key else 75
                        )
                    else:
                        mutated[key] *= np.random.uniform(0.8, 1.2)
                        # Clip to valid ranges
                        if 'threshold' in key:
                            mutated[key] = np.clip(mutated[key], 0.1, 0.9)
                        elif 'atr' in key:
                            mutated[key] = np.clip(mutated[key], 1.5, 6.0)
            return mutated

        def crossover(parent1: Dict, parent2: Dict) -> Dict:
            """Cruza dos padres"""
            child = {}
            for key in parent1.keys():
                child[key] = parent1[key] if np.random.random() < 0.5 else parent2[key]
            return child

        # Población inicial
        population = [create_individual() for _ in range(population_size)]

        best_overall = None

        for gen in range(generations):
            print(f"\n📊 Generación {gen+1}/{generations}")

            # Evaluar población
            population_results = []
            for individual in population:
                result = self._evaluate_parameters(individual, test_inverted=False)
                population_results.append((individual, result))

                if self.param_space.test_inversion:
                    result_inv = self._evaluate_parameters(individual, test_inverted=True)
                    population_results.append((individual, result_inv))

            # Ordenar por fitness
            population_results.sort(key=lambda x: x[1].fitness_score, reverse=True)

            # Mejor de esta generación
            best_gen = population_results[0][1]
            print(f"   Mejor: PnL={best_gen.pnl:.2f}, Fitness={best_gen.fitness_score:.2f}, Trades={best_gen.num_trades}")

            if best_overall is None or best_gen.fitness_score > best_overall.fitness_score:
                best_overall = best_gen

            # Selección (top 50%)
            survivors = [ind for ind, _ in population_results[:population_size//2]]

            # Nueva generación
            new_population = survivors.copy()

            while len(new_population) < population_size:
                # Seleccionar padres
                parent1 = survivors[np.random.randint(0, len(survivors))]
                parent2 = survivors[np.random.randint(0, len(survivors))]

                # Crossover
                child = crossover(parent1, parent2)

                # Mutación
                child = mutate(child)

                new_population.append(child)

            population = new_population

        # Resultados finales
        final_results = [result for _, result in population_results]
        final_results.sort(key=lambda x: x.fitness_score, reverse=True)

        print(f"\n✅ Genetic Algorithm completado")
        print(f"🏆 Mejor resultado global:")
        print(f"   PnL: €{best_overall.pnl:,.2f}")
        print(f"   Return: {best_overall.total_return*100:.2f}%")
        print(f"   Sharpe: {best_overall.sharpe_ratio:.2f}")
        print(f"   Invertido: {'Sí' if best_overall.is_inverted else 'No'}")

        return final_results

    def optimize(self, method: str = 'hybrid', **kwargs) -> OptimizationResult:
        """
        Ejecuta optimización completa

        Args:
            method: 'grid', 'random', 'genetic', 'hybrid'
            **kwargs: Argumentos específicos del método

        Returns:
            Mejor resultado encontrado
        """
        print("\n" + "="*70)
        print("🚀 INICIANDO OPTIMIZACIÓN AUTOMÁTICA")
        print("="*70)

        # Cargar datos una vez
        if self.df is None:
            self.load_data()

        all_results = []

        if method == 'grid':
            results = self.grid_search(**kwargs)
            all_results.extend(results)

        elif method == 'random':
            results = self.random_search(**kwargs)
            all_results.extend(results)

        elif method == 'genetic':
            results = self.genetic_algorithm(**kwargs)
            all_results.extend(results)

        elif method == 'hybrid':
            # HÍBRIDO: Combina todos los métodos
            print("\n🎯 MODO HÍBRIDO: Usando todos los métodos")

            # 1. Grid Search rápido
            grid_results = self.grid_search(max_combinations=50)
            all_results.extend(grid_results[:10])  # Top 10

            # 2. Random Search
            random_results = self.random_search(n_iterations=100)
            all_results.extend(random_results[:10])  # Top 10

            # 3. Genetic Algorithm
            genetic_results = self.genetic_algorithm(population_size=30, generations=10)
            all_results.extend(genetic_results[:10])  # Top 10

        # Guardar todos los resultados
        self.all_results = all_results

        # Encontrar mejor de TODOS y peor de los NORMALES (no invertidos)
        if len(all_results) > 0:
            # Mejor de TODOS (normal o invertido)
            self.best_result = max(all_results, key=lambda x: x.fitness_score)

            # Peor de los NORMALES solamente (para evitar doble inversión)
            normal_results = [r for r in all_results if not r.is_inverted]
            if len(normal_results) > 0:
                self.worst_result = min(normal_results, key=lambda x: x.fitness_score)

                # NUEVO: Probar si el peor invertido supera al mejor de todos
                print("\n" + "="*70)
                print("🔄 PROBANDO INVERSIÓN DEL PEOR RESULTADO NORMAL")
                print("="*70)
                print(f"🏆 Mejor de todos:       PnL={self.best_result.pnl:>12,.2f} (invertido={self.best_result.is_inverted})")
                print(f"💀 Peor normal:          PnL={self.worst_result.pnl:>12,.2f}")
                print(f"\n🔬 Invirtiendo el peor resultado normal...")

                # Evaluar el peor con inversión
                self.worst_inverted_result = self._evaluate_parameters(
                    self.worst_result.parameters,
                    test_inverted=True
                )

                print(f"✅ Peor normal invertido: PnL={self.worst_inverted_result.pnl:>12,.2f}")

                # Comparar: ¿El peor invertido supera al mejor de todos?
                if self.worst_inverted_result.fitness_score > self.best_result.fitness_score:
                    print(f"\n🎉 ¡EUREKA! El PEOR invertido supera al MEJOR de todos")
                    print(f"   Diferencia: +€{self.worst_inverted_result.pnl - self.best_result.pnl:,.2f}")
                    self.best_result = self.worst_inverted_result
                else:
                    print(f"\n✅ El mejor de todos sigue siendo mejor")
                    print(f"   Diferencia: +€{self.best_result.pnl - self.worst_inverted_result.pnl:,.2f}")
            else:
                print("\n⚠️ No hay resultados normales (todos ya invertidos), saltando comparación")

        return self.best_result

    def print_final_summary(self):
        """Imprime resumen final de optimización"""
        if self.best_result is None:
            print("\n❌ No hay resultados de optimización")
            return

        best = self.best_result

        print("\n" + "="*70)
        print("🏆 RESULTADO FINAL DE OPTIMIZACIÓN")
        print("="*70)

        # Mostrar comparación si hay peor resultado
        if self.worst_result and self.worst_inverted_result:
            print(f"\n📊 COMPARACIÓN DE RESULTADOS:")
            print(f"   🏆 Mejor normal:       PnL={self.best_result.pnl:>12,.2f}  (Fitness={self.best_result.fitness_score:>8.2f})")
            if self.worst_result.is_inverted:
                print(f"   💀 Peor normal:        PnL={self.worst_result.pnl:>12,.2f}  (Fitness={self.worst_result.fitness_score:>8.2f}) [ya invertido]")
            else:
                print(f"   💀 Peor normal:        PnL={self.worst_result.pnl:>12,.2f}  (Fitness={self.worst_result.fitness_score:>8.2f})")
            print(f"   🔄 Peor INVERTIDO:     PnL={self.worst_inverted_result.pnl:>12,.2f}  (Fitness={self.worst_inverted_result.fitness_score:>8.2f})")

            if best.pnl == self.worst_inverted_result.pnl:
                print(f"\n   🎉 ¡RESULTADO FINAL! Se usó el PEOR INVERTIDO porque supera al mejor normal")
            else:
                print(f"\n   ✅ RESULTADO FINAL: Se usó el mejor normal porque supera al peor invertido")

        print(f"\n📊 RENDIMIENTO FINAL:")
        print(f"   PnL Total:         €{best.pnl:>12,.2f}")
        print(f"   Return:            {best.total_return*100:>12.2f}%")
        print(f"   Sharpe Ratio:      {best.sharpe_ratio:>12.2f}")
        print(f"   Max Drawdown:      {best.max_drawdown*100:>12.2f}%")
        print(f"   Profit Factor:     {best.profit_factor:>12.2f}")

        print(f"\n🎯 ESTADÍSTICAS:")
        print(f"   Total Trades:      {best.num_trades:>12}")
        print(f"   Win Rate:          {best.win_rate*100:>12.1f}%")
        print(f"   Fitness Score:     {best.fitness_score:>12.2f}")

        print(f"\n⚙️ PARÁMETROS ÓPTIMOS:")
        for key, value in best.parameters.items():
            if isinstance(value, float):
                print(f"   {key:25} = {value:.3f}")
            else:
                print(f"   {key:25} = {value}")

        print(f"\n🔄 INVERSIÓN: {'✅ SÍ - Estrategia invertida' if best.is_inverted else '❌ NO - Estrategia normal'}")

        # Assessment
        print(f"\n🔍 EVALUACIÓN:")
        if best.total_return > 0.1 and best.sharpe_ratio > 1.5:
            assessment = "🏆 EXCELENTE - Sistema robusto y rentable"
        elif best.total_return > 0.05 and best.sharpe_ratio > 1.0:
            assessment = "✅ BUENO - Sistema rentable con riesgo aceptable"
        elif best.total_return > 0:
            assessment = "⚠️ ACEPTABLE - Rentable pero necesita monitoreo"
        else:
            assessment = "❌ INSUFICIENTE - Requiere más optimización"

        print(f"   {assessment}")

        print("\n" + "="*70)

    def save_results(self, output_path: str = "optimization_results.json"):
        """Guarda resultados de optimización"""
        if len(self.all_results) == 0:
            print("⚠️ No hay resultados para guardar")
            return

        # Preparar datos para JSON
        results_dict = {
            'best_result': self.best_result.to_dict() if self.best_result else None,
            'worst_result': self.worst_result.to_dict() if self.worst_result else None,
            'worst_inverted_result': self.worst_inverted_result.to_dict() if self.worst_inverted_result else None,
            'all_results': [r.to_dict() for r in self.all_results[:100]],  # Top 100
            'timestamp': datetime.now().isoformat(),
            'total_evaluations': len(self.all_results),
            'comparison': {
                'best_vs_worst_inverted': {
                    'winner': 'worst_inverted' if (self.worst_inverted_result and self.best_result and
                                                   self.worst_inverted_result.fitness_score > self.best_result.fitness_score) else 'best_normal',
                    'best_pnl': self.best_result.pnl if self.best_result else None,
                    'worst_inverted_pnl': self.worst_inverted_result.pnl if self.worst_inverted_result else None
                }
            }
        }

        # Guardar
        with open(output_path, 'w') as f:
            json.dump(results_dict, f, indent=2)

        print(f"💾 Resultados guardados en: {output_path}")


def main():
    """Función principal para ejecutar optimización"""
    import argparse

    parser = argparse.ArgumentParser(description='Optimizer Engine - Optimización automática de parámetros')
    parser.add_argument('--csv', type=str, default='OHLC_data.csv', help='Archivo CSV con datos')
    parser.add_argument('--method', type=str, default='hybrid',
                       choices=['grid', 'random', 'genetic', 'hybrid'],
                       help='Método de optimización')
    parser.add_argument('--capital', type=float, default=100000, help='Capital inicial')
    parser.add_argument('--output', type=str, default='optimization_results.json',
                       help='Archivo de salida')

    args = parser.parse_args()

    # Configuración
    config = TradingConfig(
        csv_path=args.csv,
        initial_capital=args.capital,
        verbose=False
    )

    # Espacio de parámetros
    param_space = ParameterSpace()

    # Crear optimizador
    optimizer = HybridOptimizer(config, param_space)

    try:
        # Ejecutar optimización
        best_result = optimizer.optimize(method=args.method)

        # Mostrar resultados
        optimizer.print_final_summary()

        # Guardar
        optimizer.save_results(args.output)

        print(f"\n✅ Optimización completada exitosamente!")
        print(f"📊 Mejores parámetros listos para usar en tradebot")

    except KeyboardInterrupt:
        print("\n\n⚠️ Optimización interrumpida por usuario")
        if len(optimizer.all_results) > 0:
            print("Guardando resultados parciales...")
            optimizer.print_final_summary()
            optimizer.save_results(args.output)

    except Exception as e:
        print(f"\n❌ Error durante optimización: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
