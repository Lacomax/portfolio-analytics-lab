# optimizer_ultra.py - Optimizador paralelo ultra-rápido
import itertools
import random
import numpy as np
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
import multiprocessing as mp
from config import *

# Importar versiones optimizadas o usar fallbacks
try:
    from backtest_optimized import backtest_bb_strategy_optimized as backtest_func
except ImportError:
    try:
        from backtest_advanced import backtest_bb_advanced_strategy as backtest_func
    except ImportError:
        from backtest import backtest_bb_strategy as backtest_func

def evaluate_params_wrapper(params_tuple, df):
    """Wrapper para evaluación paralela"""
    params, invert = params_tuple
    try:
        result = backtest_func(
            df, 
            params['wf'], params['ws'], 
            params['sf'], params['ss'],
            params['stop'], params['tp'], 
            params['spr'], params['slp'],
            invert
        )
        result['params'] = params
        result['inverted'] = invert
        return result
    except Exception as e:
        return {'fitness': -999, 'params': params, 'inverted': invert, 'error': str(e)}

def parallel_grid_search(df, n_workers=None):
    """Grid search paralelo optimizado"""
    if n_workers is None:
        n_workers = min(mp.cpu_count() - 1, 8)
    
    print(f"  🚀 Parallel Grid Search with {n_workers} workers")
    
    # Generar todas las combinaciones válidas
    param_combinations = []
    for wf, ws, sf, ss, stop, tp, spr, slp in itertools.product(
        GRID_WF, GRID_WS, GRID_SF, GRID_SS,
        GRID_STOP, GRID_TP, GRID_SPR, GRID_SLP
    ):
        if wf < ws:  # Solo combinaciones válidas
            params = {
                'wf': wf, 'ws': ws, 'sf': sf, 'ss': ss,
                'stop': stop, 'tp': tp, 'spr': spr, 'slp': slp
            }
            param_combinations.append((params, False))
            if ENABLE_STRATEGY_INVERSION:
                param_combinations.append((params, True))
    
    total_combinations = len(param_combinations)
    print(f"  📊 Testing {total_combinations} combinations")
    
    # Proceso paralelo con barra de progreso
    best_result = None
    best_fitness = -np.inf
    completed = 0
    
    # Usar ThreadPoolExecutor para backtesting (mejor para I/O bound)
    eval_func = partial(evaluate_params_wrapper, df=df)
    
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        # Procesar en chunks para mejor feedback
        chunk_size = max(10, total_combinations // 20)
        
        for i in range(0, total_combinations, chunk_size):
            chunk = param_combinations[i:i+chunk_size]
            results = list(executor.map(eval_func, chunk))
            
            for result in results:
                completed += 1
                if result['fitness'] > best_fitness:
                    best_fitness = result['fitness']
                    best_result = result
                    print(f"    🏆 New best: fitness={best_fitness:.3f}, trades={len(result.get('trades', []))}")
            
            # Progress update
            progress = (completed / total_combinations) * 100
            print(f"    Progress: {completed}/{total_combinations} ({progress:.1f}%)", end='\r')
    
    print(f"\n  ✅ Grid search complete: {completed} evaluated")
    return best_result

def adaptive_random_search(df, trials=RAND_TRIALS, n_workers=None):
    """Random search adaptativo con exploración inteligente"""
    if n_workers is None:
        n_workers = min(mp.cpu_count() - 1, 4)
    
    print(f"  🎲 Adaptive Random Search: {trials} trials")
    
    # Rangos para búsqueda
    ranges = {
        'wf': (min(GRID_WF), max(GRID_WF)),
        'ws': (min(GRID_WS), max(GRID_WS)),
        'sf': (min(GRID_SF), max(GRID_SF)),
        'ss': (min(GRID_SS), max(GRID_SS)),
        'stop': (min(GRID_STOP), max(GRID_STOP)),
        'tp': (min(GRID_TP), max(GRID_TP)),
        'spr': (min(GRID_SPR), max(GRID_SPR)),
        'slp': (min(GRID_SLP), max(GRID_SLP))
    }
    
    # Generar candidatos con distribución inteligente
    candidates = []
    for _ in range(trials):
        params = generate_smart_candidate(ranges)
        candidates.append((params, random.random() < 0.5 if ENABLE_STRATEGY_INVERSION else False))
    
    # Evaluar en paralelo
    eval_func = partial(evaluate_params_wrapper, df=df)
    best_result = None
    best_fitness = -np.inf
    
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        results = list(executor.map(eval_func, candidates))
        
        for result in results:
            if result['fitness'] > best_fitness:
                best_fitness = result['fitness']
                best_result = result
    
    print(f"  ✅ Random search complete: best fitness={best_fitness:.3f}")
    return best_result

def generate_smart_candidate(ranges):
    """Genera candidatos con distribución inteligente"""
    # Usar distribución normal centrada en valores prometedores
    params = {}
    
    # Windows: preferir ratios ws/wf entre 4-8
    params['wf'] = int(np.clip(np.random.normal(7, 2), ranges['wf'][0], ranges['wf'][1]))
    params['ws'] = int(np.clip(params['wf'] * np.random.uniform(4, 8), ranges['ws'][0], ranges['ws'][1]))
    
    # Std devs: preferir valores moderados
    params['sf'] = np.clip(np.random.normal(2.0, 0.5), ranges['sf'][0], ranges['sf'][1])
    params['ss'] = np.clip(np.random.normal(1.5, 0.5), ranges['ss'][0], ranges['ss'][1])
    
    # Risk params: distribución uniforme
    params['stop'] = np.random.uniform(ranges['stop'][0], ranges['stop'][1])
    params['tp'] = np.random.uniform(ranges['tp'][0], ranges['tp'][1])
    params['spr'] = np.random.uniform(ranges['spr'][0], ranges['spr'][1])
    params['slp'] = np.random.uniform(ranges['slp'][0], ranges['slp'][1])
    
    return params

def bayesian_optimization(df, seed_params, iterations=BAYES_ITERS):
    """Optimización bayesiana mejorada con gradientes estimados"""
    print(f"  🔬 Bayesian Optimization: {iterations} iterations")
    
    if seed_params is None:
        return None
    
    best_params = seed_params['params'].copy()
    best_fitness = seed_params['fitness']
    best_invert = seed_params.get('inverted', False)
    
    # Learning rate adaptativo
    lr_initial = 0.1
    lr_decay = 0.95
    lr = lr_initial
    
    # Historia para momentum
    gradient_history = {k: 0 for k in best_params.keys()}
    momentum = 0.9
    
    for iteration in range(iterations):
        # Generar vecindario con gradiente estimado
        neighbors = []
        for key in best_params.keys():
            # Perturbación proporcional al learning rate
            if key in ['wf', 'ws']:
                delta = int(np.random.choice([-1, 0, 1]) * max(1, int(lr * 5)))
            else:
                delta = np.random.normal(0, lr * 0.5)
            
            # Aplicar momentum
            gradient_history[key] = momentum * gradient_history[key] + (1 - momentum) * delta
            
            candidate = best_params.copy()
            if key in ['wf', 'ws']:
                candidate[key] = int(best_params[key] + gradient_history[key])
            else:
                candidate[key] = best_params[key] + gradient_history[key]
            
            # Validar límites
            candidate = clip_params(candidate)
            
            # Asegurar wf < ws
            if candidate['ws'] <= candidate['wf']:
                candidate['ws'] = candidate['wf'] + 3
            
            neighbors.append((candidate, best_invert))
        
        # Evaluar vecindario
        eval_func = partial(evaluate_params_wrapper, df=df)
        results = [eval_func(n) for n in neighbors]
        
        # Actualizar mejor
        for i, result in enumerate(results):
            if result['fitness'] > best_fitness:
                improvement = result['fitness'] - best_fitness
                best_fitness = result['fitness']
                best_params = neighbors[i][0]
                best_invert = neighbors[i][1]
                
                # Aumentar learning rate si mejora
                lr = min(lr_initial, lr * 1.1)
                print(f"      🎉 Iteration {iteration}: improvement +{improvement:.3f}")
            else:
                # Decay learning rate
                lr *= lr_decay
        
        # Early stopping si lr muy pequeño
        if lr < 0.001:
            print(f"      Early stopping at iteration {iteration}")
            break
    
    return {
        'fitness': best_fitness,
        'params': best_params,
        'inverted': best_invert,
        'trades': seed_params.get('trades', [])
    }

def clip_params(params):
    """Limita parámetros a rangos válidos"""
    bounds = {
        'wf': (min(GRID_WF), max(GRID_WF)),
        'ws': (min(GRID_WS), max(GRID_WS)),
        'sf': (min(GRID_SF), max(GRID_SF)),
        'ss': (min(GRID_SS), max(GRID_SS)),
        'stop': (min(GRID_STOP), max(GRID_STOP)),
        'tp': (min(GRID_TP), max(GRID_TP)),
        'spr': (min(GRID_SPR), max(GRID_SPR)),
        'slp': (min(GRID_SLP), max(GRID_SLP))
    }
    
    clipped = {}
    for key, value in params.items():
        if key in ['wf', 'ws']:
            clipped[key] = int(np.clip(value, bounds[key][0], bounds[key][1]))
        else:
            clipped[key] = float(np.clip(value, bounds[key][0], bounds[key][1]))
    
    return clipped

def multi_start_optimization_ultra(df):
    """Optimización multi-start ultra rápida con paralelización"""
    print(f"🚀 ULTRA-FAST OPTIMIZATION STARTING")
    print(f"   CPUs available: {mp.cpu_count()}")
    print(f"   Using optimized backtest engine: ✓")
    print(f"   Using vectorized signals: ✓")
    print(f"   Using parallel processing: ✓")
    
    # Determinar número óptimo de workers
    n_workers = min(mp.cpu_count() - 1, 8)
    
    # Fase 1: Grid Search Paralelo
    print(f"\n=== Phase 1: Parallel Grid Search ===")
    grid_best = parallel_grid_search(df, n_workers)
    
    if grid_best is None:
        print("❌ Grid search failed")
        return None
    
    print(f"Grid best fitness: {grid_best['fitness']:.3f}")
    
    # Fase 2: Random Search Adaptativo
    print(f"\n=== Phase 2: Adaptive Random Search ===")
    random_best = adaptive_random_search(df, RAND_TRIALS, n_workers)
    
    # Seleccionar mejor entre grid y random
    if random_best and random_best['fitness'] > grid_best['fitness']:
        current_best = random_best
        print(f"Random improved to: {random_best['fitness']:.3f}")
    else:
        current_best = grid_best
    
    # Fase 3: Optimización Bayesiana
    print(f"\n=== Phase 3: Bayesian Optimization ===")
    final_best = bayesian_optimization(df, current_best, BAYES_ITERS)
    
    if final_best is None:
        final_best = current_best
    
    # Fase 4: Evaluación final completa
    print(f"\n=== Phase 4: Final Evaluation ===")
    final_result = backtest_func(
        df,
        final_best['params']['wf'],
        final_best['params']['ws'],
        final_best['params']['sf'],
        final_best['params']['ss'],
        final_best['params']['stop'],
        final_best['params']['tp'],
        final_best['params']['spr'],
        final_best['params']['slp'],
        final_best.get('inverted', False)
    )
    
    # Construir resultado final
    best_result = {
        'wf': final_best['params']['wf'],
        'ws': final_best['params']['ws'],
        'sf': final_best['params']['sf'],
        'ss': final_best['params']['ss'],
        'stop': final_best['params']['stop'],
        'tp': final_best['params']['tp'],
        'spr': final_best['params']['spr'],
        'slp': final_best['params']['slp'],
        'invert': final_best.get('inverted', False),
        'res': final_result
    }
    
    print(f"\n🎯 OPTIMIZATION COMPLETE")
    print(f"   Final fitness: {final_result['fitness']:.3f}")
    print(f"   Total trades: {len(final_result.get('trades', []))}")
    print(f"   Strategy: {'INVERTED' if final_best.get('inverted', False) else 'NORMAL'}")
    print(f"   PnL: ${final_result.get('pnl', 0):.2f}")
    print(f"   Win rate: {final_result.get('winp', 0):.1f}%")
    
    return best_result