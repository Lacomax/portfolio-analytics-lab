#!/usr/bin/env python3
"""
OPTIMIZADOR EXHAUSTIVO - Grid Search Multi-Estrategia
======================================================
Prueba múltiples combinaciones de parámetros para encontrar la configuración óptima.

Optimiza:
- Stop Loss y Take Profit (ATR multiplicadores)
- Parámetros de indicadores técnicos
- Todas las estrategias simultáneamente

Métodos:
1. Grid Search: Prueba todas las combinaciones
2. Random Search: Prueba N combinaciones aleatorias (más rápido)

Uso:
    python optimize_all_parameters.py --method grid --max-combinations 100
    python optimize_all_parameters.py --method random --n-trials 50
"""

import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Tuple
import itertools
from tqdm import tqdm
import json

# Import strategies
from strategies.rsi_bollinger import RSIBollingerStrategy
from strategies.linda_raschke_macd import LindaRaschkeMACDStrategy
from strategies.macd_triple import MACDTripleStrategy

# Import backtest engine
from backtest_optimized_strategies import SimpleBacktest


class ParameterOptimizer:
    """Optimizador de parámetros multi-estrategia"""

    def __init__(self, df: pd.DataFrame):
        self.df = df
        self.results = []

    def optimize_rsi_bollinger(self,
                               sl_tp_configs: List[Tuple],
                               max_combinations: int = 50) -> List[Dict]:
        """
        Optimiza RSI + Bollinger Bands

        Parámetros a optimizar:
        - rsi_oversold: 25-40
        - rsi_overbought: 60-75
        - bb_std: 1.5-2.5
        - SL/TP multiplicadores
        """
        print("\n" + "="*80)
        print("🔧 OPTIMIZANDO: RSI + Bollinger Bands")
        print("="*80)

        # Parameter grid
        param_grid = {
            'rsi_oversold': [25, 27, 30, 32, 35],
            'rsi_overbought': [65, 68, 70, 73, 75],
            'bb_std': [1.5, 1.8, 2.0, 2.2, 2.5],
        }

        # Generate all combinations
        param_combinations = list(itertools.product(
            param_grid['rsi_oversold'],
            param_grid['rsi_overbought'],
            param_grid['bb_std']
        ))

        # Limit combinations if too many
        if len(param_combinations) > max_combinations:
            print(f"⚠️ Demasiadas combinaciones ({len(param_combinations)}), limitando a {max_combinations}")
            np.random.shuffle(param_combinations)
            param_combinations = param_combinations[:max_combinations]

        results = []

        # Test each combination
        total_tests = len(param_combinations) * len(sl_tp_configs)
        with tqdm(total=total_tests, desc="RSI+BB Optimization") as pbar:
            for oversold, overbought, bb_std in param_combinations:
                # Skip invalid combinations
                if oversold >= overbought:
                    pbar.update(len(sl_tp_configs))
                    continue

                # Test each SL/TP config
                for sl_mult, tp_mult in sl_tp_configs:
                    try:
                        # Create strategy
                        strategy = RSIBollingerStrategy(
                            rsi_oversold=oversold,
                            rsi_overbought=overbought,
                            bb_std=bb_std
                        )

                        # Generate signals
                        df_signals = strategy.generate_signals(self.df)

                        # Run backtest
                        backtester = SimpleBacktest(
                            initial_capital=100000,
                            stop_loss_atr_mult=sl_mult,
                            take_profit_atr_mult=tp_mult
                        )

                        result = backtester.run_backtest(
                            self.df,
                            df_signals['signal_rsi_bb'],
                            "RSI+BB"
                        )

                        # Store result
                        results.append({
                            'strategy': 'RSI + Bollinger Bands',
                            'rsi_oversold': oversold,
                            'rsi_overbought': overbought,
                            'bb_std': bb_std,
                            'sl_mult': sl_mult,
                            'tp_mult': tp_mult,
                            'trades': result['metrics']['num_trades'],
                            'win_rate': result['metrics']['win_rate'],
                            'total_return': result['metrics']['total_return'],
                            'sharpe': result['metrics']['sharpe_ratio'],
                            'max_dd': result['metrics']['max_drawdown'],
                            'profit_factor': result['metrics']['profit_factor'],
                            'final_capital': result['metrics']['final_capital']
                        })

                    except Exception as e:
                        pass  # Skip failed combinations

                    pbar.update(1)

        return results

    def optimize_macd_triple(self,
                            sl_tp_configs: List[Tuple],
                            max_combinations: int = 50) -> List[Dict]:
        """
        Optimiza MACD Triple

        Parámetros a optimizar:
        - rsi_long_threshold: 50-65
        - rsi_short_threshold: 35-50
        - stoch_long_threshold: 20-40
        - stoch_short_threshold: 60-80
        - SL/TP multiplicadores
        """
        print("\n" + "="*80)
        print("🔧 OPTIMIZANDO: MACD Triple")
        print("="*80)

        # Parameter grid (más amplio para generar más señales)
        param_grid = {
            'rsi_long_threshold': [50, 55, 60, 65],
            'rsi_short_threshold': [35, 40, 45, 50],
            'stoch_long_threshold': [20, 25, 30, 35, 40],
            'stoch_short_threshold': [60, 65, 70, 75, 80],
        }

        # Generate combinations
        param_combinations = list(itertools.product(
            param_grid['rsi_long_threshold'],
            param_grid['rsi_short_threshold'],
            param_grid['stoch_long_threshold'],
            param_grid['stoch_short_threshold']
        ))

        # Limit combinations
        if len(param_combinations) > max_combinations:
            print(f"⚠️ Limitando a {max_combinations} combinaciones")
            np.random.shuffle(param_combinations)
            param_combinations = param_combinations[:max_combinations]

        results = []

        total_tests = len(param_combinations) * len(sl_tp_configs)
        with tqdm(total=total_tests, desc="MACD Triple Optimization") as pbar:
            for rsi_long, rsi_short, stoch_long, stoch_short in param_combinations:
                # Skip invalid combinations
                if rsi_long <= rsi_short or stoch_long >= stoch_short:
                    pbar.update(len(sl_tp_configs))
                    continue

                # Test each SL/TP config
                for sl_mult, tp_mult in sl_tp_configs:
                    try:
                        strategy = MACDTripleStrategy(
                            macd_fast=3,
                            macd_slow=10,
                            macd_signal=16,
                            rsi_long_threshold=rsi_long,
                            rsi_short_threshold=rsi_short,
                            stoch_long_threshold=stoch_long,
                            stoch_short_threshold=stoch_short
                        )

                        df_signals = strategy.generate_signals(self.df)

                        backtester = SimpleBacktest(
                            initial_capital=100000,
                            stop_loss_atr_mult=sl_mult,
                            take_profit_atr_mult=tp_mult
                        )

                        result = backtester.run_backtest(
                            self.df,
                            df_signals['signal_macd_triple'],
                            "MACD Triple"
                        )

                        results.append({
                            'strategy': 'MACD Triple',
                            'rsi_long_threshold': rsi_long,
                            'rsi_short_threshold': rsi_short,
                            'stoch_long_threshold': stoch_long,
                            'stoch_short_threshold': stoch_short,
                            'sl_mult': sl_mult,
                            'tp_mult': tp_mult,
                            'trades': result['metrics']['num_trades'],
                            'win_rate': result['metrics']['win_rate'],
                            'total_return': result['metrics']['total_return'],
                            'sharpe': result['metrics']['sharpe_ratio'],
                            'max_dd': result['metrics']['max_drawdown'],
                            'profit_factor': result['metrics']['profit_factor'],
                            'final_capital': result['metrics']['final_capital']
                        })

                    except Exception as e:
                        pass

                    pbar.update(1)

        return results

    def optimize_linda_raschke(self,
                               sl_tp_configs: List[Tuple],
                               max_combinations: int = 30) -> List[Dict]:
        """
        Optimiza Linda Raschke MACD

        Parámetros a optimizar:
        - use_trend_filter: True/False
        - trend_filter_period: 30-100
        - histogram_acceleration: True/False
        - SL/TP multiplicadores
        """
        print("\n" + "="*80)
        print("🔧 OPTIMIZANDO: Linda Raschke MACD")
        print("="*80)

        # Parameter grid
        param_grid = {
            'use_trend_filter': [True, False],
            'trend_filter_period': [30, 50, 75, 100],
            'histogram_acceleration': [True, False],
        }

        param_combinations = list(itertools.product(
            param_grid['use_trend_filter'],
            param_grid['trend_filter_period'],
            param_grid['histogram_acceleration']
        ))

        results = []

        total_tests = len(param_combinations) * len(sl_tp_configs)
        with tqdm(total=total_tests, desc="Linda Raschke Optimization") as pbar:
            for use_filter, filter_period, use_accel in param_combinations:
                for sl_mult, tp_mult in sl_tp_configs:
                    try:
                        strategy = LindaRaschkeMACDStrategy(
                            macd_fast=3,
                            macd_slow=10,
                            macd_signal=16,
                            use_sma=True,
                            use_trend_filter=use_filter,
                            trend_filter_period=filter_period,
                            histogram_acceleration=use_accel
                        )

                        df_signals = strategy.generate_signals(self.df)

                        backtester = SimpleBacktest(
                            initial_capital=100000,
                            stop_loss_atr_mult=sl_mult,
                            take_profit_atr_mult=tp_mult
                        )

                        result = backtester.run_backtest(
                            self.df,
                            df_signals['signal_lr_macd'],
                            "Linda Raschke"
                        )

                        results.append({
                            'strategy': 'Linda Raschke MACD',
                            'use_trend_filter': use_filter,
                            'trend_filter_period': filter_period,
                            'histogram_acceleration': use_accel,
                            'sl_mult': sl_mult,
                            'tp_mult': tp_mult,
                            'trades': result['metrics']['num_trades'],
                            'win_rate': result['metrics']['win_rate'],
                            'total_return': result['metrics']['total_return'],
                            'sharpe': result['metrics']['sharpe_ratio'],
                            'max_dd': result['metrics']['max_drawdown'],
                            'profit_factor': result['metrics']['profit_factor'],
                            'final_capital': result['metrics']['final_capital']
                        })

                    except Exception as e:
                        pass

                    pbar.update(1)

        return results


def print_top_results(results: List[Dict], top_n: int = 10, sort_by: str = 'sharpe'):
    """Imprime los mejores resultados"""
    if len(results) == 0:
        print("⚠️ No hay resultados para mostrar")
        return

    df_results = pd.DataFrame(results)

    # Filter: mínimo 30 trades y win rate > 40%
    df_filtered = df_results[
        (df_results['trades'] >= 30) &
        (df_results['win_rate'] >= 0.40) &
        (df_results['max_dd'] < 0.25)
    ]

    if len(df_filtered) == 0:
        print("⚠️ No hay resultados que cumplan los criterios mínimos")
        print("   (trades >= 30, win_rate >= 40%, max_dd < 25%)")
        print("\n📊 Mostrando todos los resultados sin filtrar:")
        df_filtered = df_results

    # Sort
    df_sorted = df_filtered.sort_values(by=sort_by, ascending=False).head(top_n)

    print("\n" + "="*80)
    print(f"🏆 TOP {top_n} RESULTADOS (ordenados por {sort_by.upper()})")
    print("="*80)

    for i, row in df_sorted.iterrows():
        print(f"\n{'-'*80}")
        print(f"Rank #{len(df_sorted) - list(df_sorted.index).index(i)}")
        print(f"Estrategia: {row['strategy']}")
        print(f"\n📊 Métricas:")
        print(f"   Return:         {row['total_return']*100:>6.2f}%")
        print(f"   Sharpe:         {row['sharpe']:>6.2f}")
        print(f"   Win Rate:       {row['win_rate']*100:>6.1f}%")
        print(f"   Trades:         {row['trades']:>6.0f}")
        print(f"   Max Drawdown:   {row['max_dd']*100:>6.1f}%")
        print(f"   Profit Factor:  {row['profit_factor']:>6.2f}")
        print(f"   Final Capital:  €{row['final_capital']:>12,.2f}")

        print(f"\n🔧 Parámetros:")
        print(f"   Stop Loss:      {row['sl_mult']}x ATR")
        print(f"   Take Profit:    {row['tp_mult']}x ATR")

        # Strategy-specific parameters
        if row['strategy'] == 'RSI + Bollinger Bands':
            print(f"   RSI Oversold:   {row['rsi_oversold']}")
            print(f"   RSI Overbought: {row['rsi_overbought']}")
            print(f"   BB Std Dev:     {row['bb_std']}")
        elif row['strategy'] == 'MACD Triple':
            print(f"   RSI Long:       {row['rsi_long_threshold']}")
            print(f"   RSI Short:      {row['rsi_short_threshold']}")
            print(f"   Stoch Long:     {row['stoch_long_threshold']}")
            print(f"   Stoch Short:    {row['stoch_short_threshold']}")
        elif row['strategy'] == 'Linda Raschke MACD':
            print(f"   Trend Filter:   {row['use_trend_filter']}")
            print(f"   Filter Period:  {row['trend_filter_period']}")
            print(f"   Acceleration:   {row['histogram_acceleration']}")


# ==============================================================================
# MAIN
# ==============================================================================

if __name__ == "__main__":
    print("="*80)
    print("🚀 OPTIMIZADOR EXHAUSTIVO - Multi-Estrategia")
    print("="*80)
    print("\n⚠️ Este proceso puede tardar varios minutos...")
    print("   Se probarán cientos de combinaciones de parámetros\n")

    # Load data
    print("📊 Cargando datos...")
    df = pd.read_csv('OHLC_data.csv')

    # Clean data
    df = df[~df['time'].astype(str).str.match(r'^[Tt]ime$')]
    df = df.reset_index(drop=True)
    df['time'] = pd.to_datetime(df['time'], format='%Y/%m/%d %H:%M')
    df['open'] = pd.to_numeric(df['open'], errors='coerce')
    df['high'] = pd.to_numeric(df['high'], errors='coerce')
    df['low'] = pd.to_numeric(df['low'], errors='coerce')
    df['close'] = pd.to_numeric(df['close'], errors='coerce')
    df = df.dropna().reset_index(drop=True)

    if 'volume' not in df.columns:
        df['volume'] = np.abs(df['close'] - df['open']) * 100 + np.random.randint(100, 1000, len(df))

    print(f"✅ Datos: {len(df)} barras desde {df['time'].min()} a {df['time'].max()}")

    # Define Stop Loss / Take Profit configurations to test
    print("\n🎯 Configuraciones SL/TP a probar:")
    sl_tp_configs = [
        (2.0, 3.0),  # Actual (tight)
        (2.5, 3.5),  # Medium
        (3.0, 4.0),  # Loose
        (2.5, 4.0),  # Asymmetric 1
        (3.0, 5.0),  # Asymmetric 2
    ]

    for sl, tp in sl_tp_configs:
        print(f"   - SL: {sl}x ATR, TP: {tp}x ATR")

    # Create optimizer
    optimizer = ParameterOptimizer(df)

    # Optimize each strategy
    all_results = []

    # 1. RSI + Bollinger Bands
    print("\n" + "="*80)
    print("1️⃣  RSI + BOLLINGER BANDS")
    print("="*80)
    rsi_bb_results = optimizer.optimize_rsi_bollinger(
        sl_tp_configs=sl_tp_configs,
        max_combinations=50  # Adjust for speed
    )
    all_results.extend(rsi_bb_results)
    print(f"✅ Completado: {len(rsi_bb_results)} configuraciones probadas")

    # 2. MACD Triple
    print("\n" + "="*80)
    print("2️⃣  MACD TRIPLE")
    print("="*80)
    macd_triple_results = optimizer.optimize_macd_triple(
        sl_tp_configs=sl_tp_configs,
        max_combinations=50
    )
    all_results.extend(macd_triple_results)
    print(f"✅ Completado: {len(macd_triple_results)} configuraciones probadas")

    # 3. Linda Raschke MACD
    print("\n" + "="*80)
    print("3️⃣  LINDA RASCHKE MACD")
    print("="*80)
    lr_results = optimizer.optimize_linda_raschke(
        sl_tp_configs=sl_tp_configs,
        max_combinations=30
    )
    all_results.extend(lr_results)
    print(f"✅ Completado: {len(lr_results)} configuraciones probadas")

    # Print results
    print("\n" + "="*80)
    print("📊 RESULTADOS FINALES")
    print("="*80)
    print(f"\nTotal de configuraciones probadas: {len(all_results)}")

    # Top by Sharpe Ratio
    print_top_results(all_results, top_n=10, sort_by='sharpe')

    # Top by Return
    print("\n" + "="*80)
    print("💰 TOP 5 POR RETORNO")
    print("="*80)
    print_top_results(all_results, top_n=5, sort_by='total_return')

    # Save results to JSON
    output_file = f"optimization_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(output_file, 'w') as f:
        json.dump(all_results, f, indent=2)

    print(f"\n💾 Resultados guardados en: {output_file}")

    print("\n" + "="*80)
    print("✅ OPTIMIZACIÓN COMPLETADA")
    print("="*80)
    print("\n💡 PRÓXIMOS PASOS:")
    print("   1. Revisar los parámetros del top 1-3")
    print("   2. Actualizar config.yaml con los mejores parámetros")
    print("   3. Re-ejecutar backtest con parámetros optimizados")
    print("   4. Walk-forward validation")
    print("   5. Paper trading")
    print("="*80)
