def grid_search_advanced_debug(df):
    """Fast grid search for debugging with COMPACT output"""
    total_combinations = len(GRID_WF) * len(GRID_WS) * len(GRID_SF) * len(GRID_SS) * len(GRID_STOP) * len(GRID_TP) * len(GRID_SPR) * len(GRID_SLP)
    if ENABLE_STRATEGY_INVERSION:
        total_combinations *= 2
    
    print(f"  🔍 Grid Search: {total_combinations} combinations")
    print(f"  📊 Filters: Momentum={ENABLE_MOMENTUM_FILTER}, AntiNoise={ENABLE_ANTI_NOISE}")
    print(f"  📋 Format: [wf,ws,sf,ss] → PnL(trades) | PF | Winner")
    print(f"  " + "="*60)
    
    best = None
    best_fitness = -math.inf
    tested = 0
    valid_results = 0
    
    # optimizer_advanced_debug.py - DEBUG Fast Optimizer for Advanced BB Strategy
import itertools
import random
import math
import numpy as np
from config_debug import *  # Use debug config
from backtest_advanced import backtest_bb_advanced_strategy

def evaluate_parameters_advanced_debug(df, params):
    """Evaluate a single parameter set for advanced BB strategy - DEBUG"""
    return backtest_bb_advanced_strategy(df, params['wf'], params['ws'], params['sf'], params['ss'], 
                                       params['stop'], params['tp'], params['spr'], params['slp'], 
                                       params.get('invert', False))

def test_strategy_inversion_advanced_debug(df, params):
    """Test both normal and inverted advanced strategy, return best - QUIET VERSION"""
    if not ENABLE_STRATEGY_INVERSION:
        result = evaluate_parameters_advanced_debug(df, params)
        result['inverted'] = False
        return result
    
    # Test normal advanced strategy
    normal_result = evaluate_parameters_advanced_debug(df, {**params, 'invert': False})
    normal_result['inverted'] = False
    
    # Test inverted advanced strategy  
    inverted_result = evaluate_parameters_advanced_debug(df, {**params, 'invert': True})
    inverted_result['inverted'] = True
    
    # Selection logic
    normal_pnl = normal_result.get('pnl', -999999)
    inverted_pnl = inverted_result.get('pnl', -999999)
    normal_fitness = normal_result.get('fitness', -999)
    inverted_fitness = inverted_result.get('fitness', -999)
    normal_trades = len(normal_result.get('trades', []))
    inverted_trades = len(inverted_result.get('trades', []))
    
    # COMPACT OUTPUT: Only show key results during search
    if VERBOSE_DURING_SEARCH:
        print(f"      N: ${normal_pnl:.0f}({normal_trades}t) | I: ${inverted_pnl:.0f}({inverted_trades}t)")
    
    # Simple selection: prefer profitable, then more trades, then higher fitness
    if normal_pnl > 0 and inverted_pnl <= 0:
        return normal_result
    elif inverted_pnl > 0 and normal_pnl <= 0:
        return inverted_result
    elif normal_trades > inverted_trades:
        return normal_result
    elif inverted_trades > normal_trades:
        return inverted_result
    elif normal_fitness > inverted_fitness:
        return normal_result
    else:
        return inverted_result

def grid_search_advanced_debug(df):
    """Fast grid search for debugging with relaxed parameters"""
    total_combinations = len(GRID_WF) * len(GRID_WS) * len(GRID_SF) * len(GRID_SS) * len(GRID_STOP) * len(GRID_TP) * len(GRID_SPR) * len(GRID_SLP)
    if ENABLE_STRATEGY_INVERSION:
        total_combinations *= 2
    
    print(f"  🔍 DEBUG Grid Search: {total_combinations} combinations")
    print(f"  📊 Using RELAXED filters: Momentum={ENABLE_MOMENTUM_FILTER}, AntiNoise={ENABLE_ANTI_NOISE}")
    best = None
    best_fitness = -math.inf
    tested = 0
    valid_results = 0
    
    for wf, ws, sf, ss, stop, tp, spr, slp in itertools.product(
        GRID_WF, GRID_WS, GRID_SF, GRID_SS, 
        GRID_STOP, GRID_TP, GRID_SPR, GRID_SLP):
        
        # Skip invalid parameter combinations
        if wf >= ws:
            continue
            
        params = {'wf': wf, 'ws': ws, 'sf': sf, 'ss': ss, 'stop': stop, 'tp': tp, 'spr': spr, 'slp': slp}
        r = test_strategy_inversion_advanced_debug(df, params)
        tested += 1
        
        if r['fitness'] > -999:
            valid_results += 1
        
        if tested % 5 == 0:  # More frequent updates
            print(f"    Progress: {tested}/{total_combinations}, valid: {valid_results}, best: {best_fitness:.1f}")
        
        if r['fitness'] > best_fitness:
            best_fitness = r['fitness']
            best = {**params, 'invert': r['inverted'], 'res': r}
            print(f"    🏆 New DEBUG best: fitness={best_fitness:.3f}, trades={len(r['trades'])}, PnL=${r['pnl']:.0f}")
    
    print(f"  ✅ DEBUG Grid complete: {tested} tested, {valid_results} valid")
    return best

def random_search_advanced_debug(df, trials=RAND_TRIALS):
    """Fast random search for debugging with relaxed parameters"""
    print(f"  🎲 DEBUG Random Search: {trials} trials")
    best = None
    best_fitness = -math.inf
    valid_results = 0
    
    ranges = {
        'wf': (min(GRID_WF), max(GRID_WF)),
        'ws': (min(GRID_WS), max(GRID_WS)),
        'sf': (min(GRID_SF), max(GRID_SF)),
        'ss': (min(GRID_SS), max(GRID_SS)),
        'stop': (min(GRID_STOP), max(GRID_STOP)),
        'tp': (min(GRID_TP), max(GRID_TP)),
        'spr': (min(GRID_SPR), max(GRID_SPR)),
        'slp': (min(GRID_SLP), max(GRID_SLP)),
    }
    
    for i in range(trials):
        params = {
            'wf': int(random.uniform(*ranges['wf'])),
            'ws': int(random.uniform(*ranges['ws'])),
            'sf': random.uniform(*ranges['sf']),
            'ss': random.uniform(*ranges['ss']),
            'stop': random.uniform(*ranges['stop']),
            'tp': random.uniform(*ranges['tp']),
            'spr': random.uniform(*ranges['spr']),
            'slp': random.uniform(*ranges['slp'])
        }
        
        # Ensure ws > wf
        if params['ws'] <= params['wf']:
            params['ws'] = params['wf'] + random.randint(5, 15)
            params['ws'] = min(params['ws'], ranges['ws'][1])
        
        r = test_strategy_inversion_advanced_debug(df, params)
        
        if r['fitness'] > -999:
            valid_results += 1
            if r['fitness'] > best_fitness:
                best_fitness = r['fitness']
                best = {**params, 'invert': r['inverted'], 'res': r}
                print(f"    🎯 New random best: fitness={best_fitness:.3f}, trades={len(r['trades'])}")
    
    print(f"  ✅ DEBUG Random complete: {valid_results}/{trials} valid")
    return best

def local_optimization_advanced_debug(df, seed_best, iters=BAYES_ITERS):
    """Fast local optimization for debugging"""
    print(f"  🔬 DEBUG Local Optimization: {iters} iterations")
    
    if seed_best is None:
        print("    ⚠️ No seed for local optimization")
        return None
        
    best = seed_best.copy()
    improvements = 0
    
    # Very small search radius for debugging
    rad = {
        'wf': 1,
        'ws': 3,
        'sf': 0.1,
        'ss': 0.1,
        'stop': 0.1,
        'tp': 0.2,
        'spr': 0.01,
        'slp': 0.01
    }
    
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
    
    for t in range(iters):
        # Generate candidate parameters
        candidate = {}
        for k in rad.keys():
            noise = (random.random() * 2 - 1) * rad[k]
            candidate[k] = best[k] + noise
        
        # Apply bounds
        for k in ['wf', 'ws']:
            candidate[k] = int(np.clip(candidate[k], bounds[k][0], bounds[k][1]))
        for k in ['sf', 'ss', 'stop', 'tp', 'spr', 'slp']:
            candidate[k] = float(np.clip(candidate[k], bounds[k][0], bounds[k][1]))
        
        if candidate['ws'] <= candidate['wf']:
            candidate['ws'] = candidate['wf'] + 3
        
        r = test_strategy_inversion_advanced_debug(df, candidate)
        
        if r['fitness'] > best['res']['fitness']:
            improvement = r['fitness'] - best['res']['fitness']
            best = {**candidate, 'invert': r['inverted'], 'res': r}
            improvements += 1
            print(f"      🎉 Improvement: +{improvement:.3f} (trades: {len(r['trades'])})")
    
    print(f"  ✅ DEBUG Local complete: {improvements} improvements")
    return best

def multi_start_optimization_advanced_debug(df):
    """DEBUG Multi-start optimization - much faster with relaxed filters"""
    print(f"🚀 DEBUG Advanced BB Optimization (RELAXED FILTERS)")
    print(f"   Momentum Filter: {ENABLE_MOMENTUM_FILTER}")
    print(f"   Anti-Noise Filter: {ENABLE_ANTI_NOISE}")
    print(f"   Min Trades Required: {MIN_TRADES_REQUIRED}")
    
    # Grid search
    print(f"\n=== DEBUG Grid Search (Relaxed) ===")
    gbest = grid_search_advanced_debug(df)
    
    if gbest is None:
        print("❌ DEBUG Grid search failed")
        return None
    
    best_overall = gbest
    best_fitness = gbest['res']['fitness']
    
    print(f"DEBUG Grid best: fitness={best_fitness:.3f}, trades={len(gbest['res']['trades'])}")
    
    # Single random + local search
    for run in range(MULTI_START_RUNS):
        print(f"\n=== DEBUG Random Start {run+1}/{MULTI_START_RUNS} ===")
        
        rbest = random_search_advanced_debug(df, RAND_TRIALS)
        
        if rbest is not None and rbest['res']['fitness'] > -999:
            rbest = local_optimization_advanced_debug(df, rbest)
            
            if rbest is not None and rbest['res']['fitness'] > best_fitness:
                improvement = rbest['res']['fitness'] - best_fitness
                best_fitness = rbest['res']['fitness']
                best_overall = rbest
                print(f"🏆 DEBUG New global best: {best_fitness:.3f} (+{improvement:.3f})")
    
    if best_overall is None:
        print("❌ DEBUG All optimization failed")
        return None
        
    print(f"\n🎯 DEBUG Advanced BB Summary (RELAXED):")
    print(f"   Final fitness: {best_overall['res']['fitness']:.3f}")
    print(f"   Total trades: {len(best_overall['res']['trades'])}")
    print(f"   Strategy: {'INVERTED' if best_overall.get('invert', False) else 'NORMAL'}")
    print(f"   Parameters: wf={best_overall['wf']}, ws={best_overall['ws']}, sf={best_overall['sf']:.1f}, ss={best_overall['ss']:.1f}")
    
    return best_overall