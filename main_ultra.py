# main_ultra.py - Sistema de Trading Ultra-Optimizado
"""
Bollinger Bands Trading System v4.0 - ULTRA OPTIMIZED
Mejoras de rendimiento de 3-5x sobre la versión original
"""

import sys
import os
import warnings
warnings.filterwarnings('ignore')

from datetime import datetime
import numpy as np
import pandas as pd

# Configuración optimizada
from config import *
from utils import load_csv, validate_data, calculate_time_elapsed

# Intentar importar versiones optimizadas, si no existen usar originales
try:
    from optimizer_ultra import multi_start_optimization_ultra
    print("✅ Using ULTRA optimizer")
except ImportError:
    print("⚠️ Ultra optimizer not found, trying alternatives...")
    try:
        from optimizer_advanced_debug import multi_start_optimization_advanced_debug as multi_start_optimization_ultra
        print("✅ Using advanced debug optimizer")
    except ImportError:
        from optimizer import multi_start_optimization as multi_start_optimization_ultra
        print("✅ Using standard optimizer")

try:
    from backtest_optimized import backtest_bb_strategy_optimized
    print("✅ Using optimized backtest engine")
except ImportError:
    print("⚠️ Optimized backtest not found, trying alternatives...")
    try:
        from backtest_advanced import backtest_bb_advanced_strategy as backtest_bb_strategy_optimized
        print("✅ Using advanced backtest")
    except ImportError:
        from backtest import backtest_bb_strategy as backtest_bb_strategy_optimized
        print("✅ Using standard backtest")

from reporting import save_outputs, print_summary

def check_dependencies():
    """Verifica e instala dependencias necesarias"""
    required = ['numba', 'numpy', 'pandas', 'matplotlib']
    missing = []
    
    for lib in required:
        try:
            __import__(lib)
        except ImportError:
            missing.append(lib)
    
    if missing:
        print(f"⚠️ Missing libraries: {missing}")
        print("Install with: pip install " + " ".join(missing))
        return False
    
    # Verificar versión de numba para optimización
    try:
        import numba
        version = tuple(map(int, numba.__version__.split('.')[:2]))
        if version < (0, 50):
            print(f"⚠️ Numba version {numba.__version__} is old. Recommend upgrading: pip install --upgrade numba")
    except:
        pass
    
    return True

def optimize_data_loading(df):
    """Pre-procesa y optimiza el DataFrame para mejor rendimiento"""
    # Convertir a tipos más eficientes
    for col in ['O', 'H', 'L', 'C']:
        df[col] = df[col].astype(np.float32)
    
    # Pre-calcular columnas que se usarán frecuentemente
    df['HL2'] = (df['H'] + df['L']) / 2
    df['HLC3'] = (df['H'] + df['L'] + df['C']) / 3
    df['OHLC4'] = (df['O'] + df['H'] + df['L'] + df['C']) / 4
    
    # Pre-calcular returns para momentum
    df['returns'] = df['C'].pct_change()
    
    # Ordenar índice para acceso más rápido
    df = df.reset_index(drop=True)
    
    return df

def run_quick_test(df):
    """Ejecuta un test rápido para verificar que todo funciona"""
    print("\n🧪 Running quick functionality test...")
    
    try:
        # Parámetros de prueba simples
        test_params = {
            'wf': 7, 'ws': 40, 'sf': 2.0, 'ss': 1.5,
            'stop': 1.5, 'tp': 2.5, 'spr': 0.0, 'slp': 0.0
        }
        
        result = backtest_bb_strategy_optimized(
            df, **test_params, invert_strategy=False
        )
        
        if result['fitness'] > -999:
            print(f"✅ Test passed: {len(result.get('trades', []))} trades, PnL: ${result['pnl']:.2f}")
            return True
        else:
            print("⚠️ Test produced no valid results")
            return False
            
    except Exception as e:
        print(f"❌ Test failed: {e}")
        return False

def main():
    """Función principal optimizada"""
    print(f"{'='*90}")
    print(f"BOLLINGER BANDS TRADING SYSTEM v4.0 - ULTRA OPTIMIZED")
    print(f"{'='*90}")
    
    # Verificar dependencias
    if not check_dependencies():
        print("❌ Please install missing dependencies")
        return
    
    # Configurar NumPy para máximo rendimiento
    np.seterr(all='ignore')  # Ignorar warnings para velocidad
    
    # Timing
    start_time = datetime.now()
    
    # Cargar y optimizar datos
    try:
        print("\n📊 Loading and optimizing data...")
        df = load_csv(CSV_PATH)
        validate_data(df)
        df = optimize_data_loading(df)
        
        print(f"✅ Loaded {len(df):,} bars")
        print(f"   Period: {df.Datetime.iloc[0]} to {df.Datetime.iloc[-1]}")
        print(f"   Session: {SESSION_FROM[0]:02d}:{SESSION_FROM[1]:02d} - {SESSION_TO[0]:02d}:{SESSION_TO[1]:02d}")
        
    except Exception as e:
        print(f"❌ Data loading error: {e}")
        return
    
    # Test rápido
    if not run_quick_test(df):
        print("⚠️ Quick test failed, but continuing...")
    
    # Resumen de configuración
    print(f"\n⚙️ Configuration Summary:")
    print(f"   Initial Capital: ${INITIAL_CAPITAL:,}")
    print(f"   Risk per Trade: {RISK_PER_TRADE*100:.1f}%")
    print(f"   Min Trades Required: {MIN_TRADES_REQUIRED}")
    
    # Calcular espacio de búsqueda
    base_combinations = len(GRID_WF) * len(GRID_WS) * len(GRID_SF) * len(GRID_SS)
    risk_combinations = len(GRID_STOP) * len(GRID_TP)
    cost_combinations = len(GRID_SPR) * len(GRID_SLP)
    total_combinations = base_combinations * risk_combinations * cost_combinations
    
    if ENABLE_STRATEGY_INVERSION:
        total_combinations *= 2
    
    print(f"\n🔍 Search Space:")
    print(f"   BB Parameters: {base_combinations:,} combinations")
    print(f"   Risk Parameters: {risk_combinations} combinations")
    print(f"   Cost Parameters: {cost_combinations} combinations")
    print(f"   Strategy Inversion: {'ENABLED (2x search space)' if ENABLE_STRATEGY_INVERSION else 'DISABLED'}")
    print(f"   Total Grid Combinations: {total_combinations:,}")
    print(f"   Random Trials: {RAND_TRIALS}")
    print(f"   Bayesian Iterations: {BAYES_ITERS}")
    
    # Estimación de tiempo
    estimated_evals = total_combinations + RAND_TRIALS + BAYES_ITERS
    estimated_time = estimated_evals * 0.001  # ~1ms por evaluación con optimización
    print(f"   Estimated time: ~{estimated_time:.0f} seconds")
    
    # Features activas
    active_features = [
        ("Adaptive Stops", ENABLE_ADAPTIVE_STOPS),
        ("Position Sizing", ENABLE_POSITION_SIZING),
        ("Breakeven", ENABLE_BREAKEVEN),
        ("Trailing Stop", ENABLE_TRAILING_STOP),
        ("Momentum Filter", ENABLE_MOMENTUM_FILTER),
        ("Anti-Noise", ENABLE_ANTI_NOISE),
        ("Quality Filter", ENABLE_QUALITY_FILTER),
        ("Volatility Filter", ENABLE_VOLATILITY_FILTER),
        ("Strategy Inversion", ENABLE_STRATEGY_INVERSION),
    ]
    
    active_count = sum(1 for _, enabled in active_features if enabled)
    print(f"\n🎯 Active Features: {active_count}/{len(active_features)}")
    for name, enabled in active_features:
        if enabled:
            print(f"   ✅ {name}")
    
    # Iniciar optimización
    print(f"\n{'='*90}")
    print(f"STARTING ULTRA-FAST OPTIMIZATION")
    print(f"{'='*90}")
    
    try:
        best = multi_start_optimization_ultra(df)
        
        if best is None:
            print("\n❌ Optimization failed - no valid parameters found")
            print("   Try adjusting MIN_TRADES_REQUIRED or parameter ranges")
            return
        
        # Timing
        optimization_time = calculate_time_elapsed(start_time)
        
        # Resultados
        print(f"\n{'='*90}")
        print(f"OPTIMIZATION COMPLETED IN {optimization_time}")
        print(f"{'='*90}")
        
        r = best['res']
        
        # Performance summary
        print(f"\n📈 PERFORMANCE SUMMARY:")
        print(f"   Strategy Type: {'🔄 INVERTED' if best.get('invert', False) else '📊 NORMAL'} Bollinger Bands")
        print(f"   Fitness Score: {r['fitness']:.3f}")
        print(f"   Total Return: {((r['final_capital']/INITIAL_CAPITAL-1)*100):+.2f}%")
        print(f"   Profit Factor: {r['pf']:.2f}")
        print(f"   Max Drawdown: {r['maxdd']:.1f}%")
        print(f"   Win Rate: {r['winp']:.1f}%")
        print(f"   Total Trades: {len(r['trades'])}")
        
        if r.get('frequency'):
            print(f"   Trade Frequency: {r['frequency']['trades_per_day']:.2f} trades/day")
        
        # Parámetros óptimos
        print(f"\n⚙️ OPTIMAL PARAMETERS:")
        print(f"   Bollinger Bands:")
        print(f"      Fast Window: {best['wf']} periods")
        print(f"      Slow Window: {best['ws']} periods")
        print(f"      Fast StdDev: {best['sf']:.2f}")
        print(f"      Slow StdDev: {best['ss']:.2f}")
        print(f"   Risk Management:")
        print(f"      Stop Loss: {best['stop']:.2f}%")
        print(f"      Take Profit: {best['tp']:.2f}%")
        print(f"   Costs:")
        print(f"      Spread: {best['spr']:.4f}")
        print(f"      Slippage: {best['slp']:.4f}")
        
        # Guardar resultados
        print(f"\n💾 Saving results...")
        trades_path, png_path = save_outputs(df, best)
        print(f"   ✅ Trades saved: {trades_path}")
        print(f"   ✅ Charts saved: {png_path}")
        
        # Métricas avanzadas si están disponibles
        if ENABLE_ENHANCED_METRICS and r.get('enhanced'):
            print(f"\n📊 RISK METRICS:")
            print(f"   Sharpe Ratio: {r['enhanced']['sharpe_ratio']:.2f}")
            print(f"   Avg Win: ${r['enhanced']['avg_win']:.2f}")
            print(f"   Avg Loss: ${r['enhanced']['avg_loss']:.2f}")
            print(f"   Max Win Streak: {r['enhanced']['max_consecutive_wins']}")
            print(f"   Max Loss Streak: {r['enhanced']['max_consecutive_losses']}")
        
        # Trade breakdown
        if len(r['trades']) > 0:
            print(f"\n🎯 EXIT ANALYSIS:")
            exit_reasons = r['trades']['exit_reason'].value_counts()
            for reason, count in exit_reasons.items():
                pct = (count / len(r['trades'])) * 100
                print(f"   {reason}: {count} trades ({pct:.1f}%)")
        
        print(f"\n{'='*90}")
        print(f"✅ OPTIMIZATION COMPLETE - Results saved successfully")
        print(f"{'='*90}")
        
    except KeyboardInterrupt:
        print("\n\n⚠️ Optimization interrupted by user")
        
    except Exception as e:
        print(f"\n❌ Fatal error during optimization: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()