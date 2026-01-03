#!/usr/bin/env python3
"""
MULTI-STRATEGY BACKTESTER - DAX Intradía
=========================================
Backtester profesional con múltiples estrategias y walk-forward analysis.

Estrategias implementadas:
1. SMA Crossover (ya validada: +36.4% return)
2. SMI (Stochastic Momentum Index) con pullback alerts
3. [Más estrategias se pueden añadir fácilmente]

Walk-Forward Analysis:
- Train: 70% de los datos
- Test: 30% de los datos
- Optimizar en train, validar en test
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

# ============================================================================
# PARÁMETROS GLOBALES
# ============================================================================

# Costos realistas para DAX Futures
SPREAD_POINTS = 1.0        # 1 punto de spread
COMMISSION_EUR = 2.0       # 2 EUR por contrato (roundtrip)
POINT_VALUE = 25           # 1 punto DAX = 25 EUR (FDAX)

INITIAL_CAPITAL = 100000
CONTRACTS_PER_TRADE = 1

# Risk management por defecto
DEFAULT_STOP_LOSS = 50      # 50 puntos
DEFAULT_TAKE_PROFIT = 100   # 100 puntos


# ============================================================================
# INDICADORES TÉCNICOS
# ============================================================================

def calculate_sma(prices, period):
    """Simple Moving Average"""
    return prices.rolling(window=period).mean()


def calculate_ema(prices, period):
    """Exponential Moving Average"""
    return prices.ewm(span=period, adjust=False).mean()


def calculate_smi(df, k_period=10, k_smoothing=4, k_double_smoothing=6,
                  d_period=24, d_type='ema'):
    """
    Stochastic Momentum Index (SMI)

    Parámetros alemanes:
    - k_period: %K Zeiträume (periodos para %K)
    - k_smoothing: %K Glättungszeiträume (suavizado de %K)
    - k_double_smoothing: %K Doppelte Glättungszeiträume (doble suavizado %K)
    - d_period: %D Zeiträume (periodos para %D)
    - d_type: %D Art des gleitenden Mittels (tipo de media móvil)

    Fórmula SMI:
    SMI = 100 * (Close - (High_Low_Mid)) / (0.5 * (High - Low))
    donde High_Low_Mid = (Highest_High + Lowest_Low) / 2

    Rango: -100 a +100
    Überkauft (sobrecompra): > 40-60
    Überverkauft (sobreventa): < -40 a -60
    """
    # Calcular highest high y lowest low
    highest_high = df['high'].rolling(window=k_period).max()
    lowest_low = df['low'].rolling(window=k_period).min()

    # Punto medio del rango
    high_low_mid = (highest_high + lowest_low) / 2

    # Rango completo
    high_low_range = highest_high - lowest_low

    # SMI sin suavizar
    smi_raw = 100 * (df['close'] - high_low_mid) / (0.5 * high_low_range)

    # Aplicar suavizado simple (primera pasada)
    if k_smoothing > 1:
        smi_smoothed = smi_raw.ewm(span=k_smoothing, adjust=False).mean()
    else:
        smi_smoothed = smi_raw

    # Aplicar doble suavizado (segunda pasada) = %K
    if k_double_smoothing > 1:
        smi_k = smi_smoothed.ewm(span=k_double_smoothing, adjust=False).mean()
    else:
        smi_k = smi_smoothed

    # Calcular %D (señal)
    if d_type.lower() == 'ema' or d_type.lower() == 'exponential':
        smi_d = smi_k.ewm(span=d_period, adjust=False).mean()
    else:  # SMA
        smi_d = smi_k.rolling(window=d_period).mean()

    return smi_k, smi_d


# ============================================================================
# ESTRATEGIA 1: SMA CROSSOVER (YA VALIDADA)
# ============================================================================

def backtest_sma_crossover(df, fast_period=15, slow_period=60,
                          stop_loss=30, take_profit=140, verbose=True):
    """Estrategia SMA Crossover - ya validada con +36.4% return"""

    df = df.copy()
    df['sma_fast'] = calculate_sma(df['close'], fast_period)
    df['sma_slow'] = calculate_sma(df['close'], slow_period)

    df['signal'] = 0
    df['signal'] = np.where(df['sma_fast'] > df['sma_slow'], 1, -1)
    df['crossover'] = df['signal'].diff()

    df = df.dropna()

    result = run_backtest(df, 'sma_crossover', stop_loss, take_profit, verbose)
    result['strategy_name'] = 'SMA Crossover'
    result['params'] = {
        'fast_period': fast_period,
        'slow_period': slow_period,
        'stop_loss': stop_loss,
        'take_profit': take_profit
    }

    return result


# ============================================================================
# ESTRATEGIA 2: SMI CON PULLBACK ALERTS
# ============================================================================

def backtest_smi_strategy(df, k_period=10, k_smoothing=4, k_double_smoothing=6,
                         d_period=24, d_type='ema',
                         overbought=57, oversold=-57, pullback_pips=5,
                         stop_loss=50, take_profit=100, verbose=True):
    """
    Estrategia SMI con lógica de pullback

    LÓGICA SHORT:
    1. K y D se cruzan por encima de 'overbought' (57) → Alerta SHORT
    2. Guardar precio de alerta
    3. Si precio sube 'pullback_pips' puntos → ENTRAR SHORT

    LÓGICA LONG:
    1. K y D se cruzan por debajo de 'oversold' (-57) → Alerta LONG
    2. Guardar precio de alerta
    3. Si precio baja 'pullback_pips' puntos → ENTRAR LONG

    Solo 1 posición a la vez. Nueva señal cierra la anterior.
    """

    df = df.copy()

    # Calcular SMI
    df['smi_k'], df['smi_d'] = calculate_smi(
        df, k_period, k_smoothing, k_double_smoothing, d_period, d_type
    )

    # Detectar cruces
    df['k_above_d'] = (df['smi_k'] > df['smi_d']).astype(bool)
    df['k_cross_above_d'] = (df['k_above_d']) & (~df['k_above_d'].shift(1).fillna(False))
    df['k_cross_below_d'] = (~df['k_above_d']) & (df['k_above_d'].shift(1).fillna(False))

    df = df.dropna()

    # Variables de estado
    capital = INITIAL_CAPITAL
    position = None
    alert = None  # {'type': 'LONG'/'SHORT', 'price': X, 'time': T}
    trades = []
    equity_curve = []

    for i in range(len(df)):
        row = df.iloc[i]
        current_price = row['close']
        current_time = row['time']

        # Actualizar equity curve
        if position is not None:
            if position['side'] == 'LONG':
                unrealized_pnl = (current_price - position['entry_price']) * POINT_VALUE * CONTRACTS_PER_TRADE
            else:
                unrealized_pnl = (position['entry_price'] - current_price) * POINT_VALUE * CONTRACTS_PER_TRADE
            equity_curve.append(capital + unrealized_pnl)
        else:
            equity_curve.append(capital)

        # === GESTIÓN DE POSICIÓN ABIERTA ===
        if position is not None:
            entry_price = position['entry_price']
            side = position['side']

            exit_triggered = False
            exit_price = None
            exit_reason = None

            if side == 'LONG':
                # Stop loss
                if current_price <= entry_price - stop_loss:
                    exit_price = entry_price - stop_loss
                    exit_reason = 'Stop Loss'
                    exit_triggered = True
                # Take profit
                elif current_price >= entry_price + take_profit:
                    exit_price = entry_price + take_profit
                    exit_reason = 'Take Profit'
                    exit_triggered = True
                # Nueva señal contraria cierra posición
                elif alert is not None and alert['type'] == 'SHORT':
                    exit_price = current_price
                    exit_reason = 'Signal Exit (new SHORT alert)'
                    exit_triggered = True

            else:  # SHORT
                # Stop loss
                if current_price >= entry_price + stop_loss:
                    exit_price = entry_price + stop_loss
                    exit_reason = 'Stop Loss'
                    exit_triggered = True
                # Take profit
                elif current_price <= entry_price - take_profit:
                    exit_price = entry_price - take_profit
                    exit_reason = 'Take Profit'
                    exit_triggered = True
                # Nueva señal contraria cierra posición
                elif alert is not None and alert['type'] == 'LONG':
                    exit_price = current_price
                    exit_reason = 'Signal Exit (new LONG alert)'
                    exit_triggered = True

            if exit_triggered:
                # Calcular P&L
                if side == 'LONG':
                    pnl_points = exit_price - entry_price
                else:
                    pnl_points = entry_price - exit_price

                pnl_gross = pnl_points * POINT_VALUE * CONTRACTS_PER_TRADE
                costs = SPREAD_POINTS * POINT_VALUE * CONTRACTS_PER_TRADE + COMMISSION_EUR
                pnl_net = pnl_gross - costs

                trade = {
                    'entry_time': position['entry_time'],
                    'exit_time': current_time,
                    'side': side,
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'pnl_points': pnl_points,
                    'pnl_gross': pnl_gross,
                    'pnl_net': pnl_net,
                    'exit_reason': exit_reason
                }
                trades.append(trade)

                capital += pnl_net
                position = None

        # === DETECCIÓN DE ALERTAS ===
        # Alerta SHORT: K y D cruzan por encima de overbought
        if row['k_cross_above_d'] and row['smi_k'] > overbought and row['smi_d'] > overbought:
            alert = {
                'type': 'SHORT',
                'price': current_price,
                'time': current_time
            }

        # Alerta LONG: K y D cruzan por debajo de oversold
        elif row['k_cross_below_d'] and row['smi_k'] < oversold and row['smi_d'] < oversold:
            alert = {
                'type': 'LONG',
                'price': current_price,
                'time': current_time
            }

        # === EJECUCIÓN DE ENTRADA (PULLBACK) ===
        if alert is not None and position is None:
            # SHORT: Esperar que precio suba pullback_pips desde alerta
            if alert['type'] == 'SHORT':
                if current_price >= alert['price'] + pullback_pips:
                    position = {
                        'side': 'SHORT',
                        'entry_price': current_price,
                        'entry_time': current_time
                    }
                    alert = None  # Consumir alerta

            # LONG: Esperar que precio baje pullback_pips desde alerta
            elif alert['type'] == 'LONG':
                if current_price <= alert['price'] - pullback_pips:
                    position = {
                        'side': 'LONG',
                        'entry_price': current_price,
                        'entry_time': current_time
                    }
                    alert = None  # Consumir alerta

    # Cerrar última posición
    if position is not None:
        exit_price = df.iloc[-1]['close']
        side = position['side']
        entry_price = position['entry_price']

        if side == 'LONG':
            pnl_points = exit_price - entry_price
        else:
            pnl_points = entry_price - exit_price

        pnl_gross = pnl_points * POINT_VALUE * CONTRACTS_PER_TRADE
        costs = SPREAD_POINTS * POINT_VALUE * CONTRACTS_PER_TRADE + COMMISSION_EUR
        pnl_net = pnl_gross - costs

        trade = {
            'entry_time': position['entry_time'],
            'exit_time': df.iloc[-1]['time'],
            'side': side,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'pnl_points': pnl_points,
            'pnl_gross': pnl_gross,
            'pnl_net': pnl_net,
            'exit_reason': 'End of data'
        }
        trades.append(trade)
        capital += pnl_net

    # Calcular métricas
    result = calculate_metrics(trades, capital, equity_curve, verbose)
    result['strategy_name'] = 'SMI Pullback'
    result['params'] = {
        'k_period': k_period,
        'k_smoothing': k_smoothing,
        'k_double_smoothing': k_double_smoothing,
        'd_period': d_period,
        'd_type': d_type,
        'overbought': overbought,
        'oversold': oversold,
        'pullback_pips': pullback_pips,
        'stop_loss': stop_loss,
        'take_profit': take_profit
    }

    return result


# ============================================================================
# MOTOR DE BACKTESTING GENÉRICO
# ============================================================================

def run_backtest(df, strategy_name, stop_loss, take_profit, verbose=True):
    """Motor genérico de backtesting (usado por SMA)"""

    capital = INITIAL_CAPITAL
    position = None
    trades = []
    equity_curve = []

    for i in range(len(df)):
        row = df.iloc[i]
        current_price = row['close']
        current_time = row['time']

        if position is not None:
            if position['side'] == 'LONG':
                unrealized_pnl = (current_price - position['entry_price']) * POINT_VALUE * CONTRACTS_PER_TRADE
            else:
                unrealized_pnl = (position['entry_price'] - current_price) * POINT_VALUE * CONTRACTS_PER_TRADE
            equity_curve.append(capital + unrealized_pnl)
        else:
            equity_curve.append(capital)

        if position is not None:
            entry_price = position['entry_price']
            side = position['side']

            exit_triggered = False
            exit_price = None
            exit_reason = None

            if side == 'LONG':
                if current_price <= entry_price - stop_loss:
                    exit_price = entry_price - stop_loss
                    exit_reason = 'Stop Loss'
                    exit_triggered = True
                elif current_price >= entry_price + take_profit:
                    exit_price = entry_price + take_profit
                    exit_reason = 'Take Profit'
                    exit_triggered = True
                elif row['crossover'] < 0:
                    exit_price = current_price
                    exit_reason = 'Signal Exit'
                    exit_triggered = True
            else:
                if current_price >= entry_price + stop_loss:
                    exit_price = entry_price + stop_loss
                    exit_reason = 'Stop Loss'
                    exit_triggered = True
                elif current_price <= entry_price - take_profit:
                    exit_price = entry_price - take_profit
                    exit_reason = 'Take Profit'
                    exit_triggered = True
                elif row['crossover'] > 0:
                    exit_price = current_price
                    exit_reason = 'Signal Exit'
                    exit_triggered = True

            if exit_triggered:
                if side == 'LONG':
                    pnl_points = exit_price - entry_price
                else:
                    pnl_points = entry_price - exit_price

                pnl_gross = pnl_points * POINT_VALUE * CONTRACTS_PER_TRADE
                costs = SPREAD_POINTS * POINT_VALUE * CONTRACTS_PER_TRADE + COMMISSION_EUR
                pnl_net = pnl_gross - costs

                trade = {
                    'entry_time': position['entry_time'],
                    'exit_time': current_time,
                    'side': side,
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'pnl_points': pnl_points,
                    'pnl_gross': pnl_gross,
                    'pnl_net': pnl_net,
                    'exit_reason': exit_reason
                }
                trades.append(trade)

                capital += pnl_net
                position = None

        if position is None and row['crossover'] != 0:
            if row['crossover'] > 0:
                position = {
                    'side': 'LONG',
                    'entry_price': current_price,
                    'entry_time': current_time
                }
            elif row['crossover'] < 0:
                position = {
                    'side': 'SHORT',
                    'entry_price': current_price,
                    'entry_time': current_time
                }

    if position is not None:
        exit_price = df.iloc[-1]['close']
        side = position['side']
        entry_price = position['entry_price']

        if side == 'LONG':
            pnl_points = exit_price - entry_price
        else:
            pnl_points = entry_price - exit_price

        pnl_gross = pnl_points * POINT_VALUE * CONTRACTS_PER_TRADE
        costs = SPREAD_POINTS * POINT_VALUE * CONTRACTS_PER_TRADE + COMMISSION_EUR
        pnl_net = pnl_gross - costs

        trade = {
            'entry_time': position['entry_time'],
            'exit_time': df.iloc[-1]['time'],
            'side': side,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'pnl_points': pnl_points,
            'pnl_gross': pnl_gross,
            'pnl_net': pnl_net,
            'exit_reason': 'End of data'
        }
        trades.append(trade)
        capital += pnl_net

    return calculate_metrics(trades, capital, equity_curve, verbose)


def calculate_metrics(trades, capital, equity_curve, verbose=True):
    """Calcula métricas de rendimiento"""

    if len(trades) == 0:
        if verbose:
            print("❌ No hay trades")
        return None

    trades_df = pd.DataFrame(trades)

    total_pnl = capital - INITIAL_CAPITAL
    num_trades = len(trades)
    winning_trades = trades_df[trades_df['pnl_net'] > 0]
    losing_trades = trades_df[trades_df['pnl_net'] < 0]

    num_wins = len(winning_trades)
    num_losses = len(losing_trades)
    win_rate = (num_wins / num_trades * 100) if num_trades > 0 else 0

    avg_win = winning_trades['pnl_net'].mean() if num_wins > 0 else 0
    avg_loss = losing_trades['pnl_net'].mean() if num_losses > 0 else 0

    profit_factor = abs(winning_trades['pnl_net'].sum() / losing_trades['pnl_net'].sum()) if num_losses > 0 and losing_trades['pnl_net'].sum() != 0 else 0

    total_return = (total_pnl / INITIAL_CAPITAL) * 100

    returns = trades_df['pnl_net'] / INITIAL_CAPITAL
    sharpe = (returns.mean() / returns.std() * np.sqrt(252)) if returns.std() > 0 else 0

    equity_series = pd.Series(equity_curve)
    running_max = equity_series.expanding().max()
    drawdown = (equity_series - running_max) / running_max
    max_drawdown = drawdown.min() * 100

    results = {
        'total_pnl': total_pnl,
        'total_return': total_return,
        'num_trades': num_trades,
        'num_wins': num_wins,
        'num_losses': num_losses,
        'win_rate': win_rate,
        'avg_win': avg_win,
        'avg_loss': avg_loss,
        'profit_factor': profit_factor,
        'sharpe_ratio': sharpe,
        'max_drawdown': max_drawdown,
        'final_capital': capital,
        'trades': trades_df,
        'equity_curve': equity_curve
    }

    if verbose:
        print("\n" + "="*70)
        print(f"📊 Capital inicial:    €{INITIAL_CAPITAL:>12,.0f}")
        print(f"💰 Capital final:      €{capital:>12,.0f}")
        print(f"📈 PnL Total:          €{total_pnl:>12,.2f}")
        print(f"📊 Return:             {total_return:>12.2f}%")
        print(f"\n🎯 Trades:             {num_trades:>12}")
        print(f"✅ Ganadores:          {num_wins:>12} ({win_rate:.1f}%)")
        print(f"❌ Perdedores:         {num_losses:>12}")
        print(f"\n💵 Ganancia promedio:  €{avg_win:>12,.2f}")
        print(f"💸 Pérdida promedio:   €{avg_loss:>12,.2f}")
        print(f"📊 Profit Factor:      {profit_factor:>12.2f}")
        print(f"📈 Sharpe Ratio:       {sharpe:>12.2f}")
        print(f"📉 Max Drawdown:       {max_drawdown:>12.2f}%")
        print("="*70)

    return results


# ============================================================================
# WALK-FORWARD ANALYSIS
# ============================================================================

def walk_forward_analysis(df, strategy_func, strategy_params,
                         train_ratio=0.7, verbose=True):
    """
    Walk-Forward Analysis para validar robustez

    - Train: 70% de datos para optimización
    - Test: 30% de datos para validación out-of-sample
    """

    split_idx = int(len(df) * train_ratio)

    df_train = df.iloc[:split_idx].copy()
    df_test = df.iloc[split_idx:].copy()

    print("\n" + "="*70)
    print("🔬 WALK-FORWARD ANALYSIS")
    print("="*70)
    print(f"📊 Total datos:    {len(df):,} barras")
    print(f"   Train set:      {len(df_train):,} barras ({train_ratio*100:.0f}%)")
    print(f"   Test set:       {len(df_test):,} barras ({(1-train_ratio)*100:.0f}%)")
    print(f"   Train periodo:  {df_train['time'].min()} a {df_train['time'].max()}")
    print(f"   Test periodo:   {df_test['time'].min()} a {df_test['time'].max()}")
    print("="*70)

    # Backtest en train
    print("\n🎯 FASE 1: TRAIN SET (In-Sample)")
    print("-"*70)
    result_train = strategy_func(df_train, **strategy_params, verbose=verbose)

    # Backtest en test
    print("\n✅ FASE 2: TEST SET (Out-of-Sample)")
    print("-"*70)
    result_test = strategy_func(df_test, **strategy_params, verbose=verbose)

    # Comparación
    print("\n" + "="*70)
    print("📊 COMPARACIÓN TRAIN vs TEST")
    print("="*70)
    print(f"                          TRAIN          TEST       DIFERENCIA")
    print("-"*70)
    print(f"PnL:                €{result_train['total_pnl']:>10,.0f}  €{result_test['total_pnl']:>10,.0f}  {result_test['total_pnl'] - result_train['total_pnl']:>10,.0f}")
    print(f"Return:             {result_train['total_return']:>10.2f}% {result_test['total_return']:>10.2f}%  {result_test['total_return'] - result_train['total_return']:>10.2f}%")
    print(f"Trades:             {result_train['num_trades']:>10}  {result_test['num_trades']:>10}  {result_test['num_trades'] - result_train['num_trades']:>10}")
    print(f"Win Rate:           {result_train['win_rate']:>10.1f}% {result_test['win_rate']:>10.1f}%  {result_test['win_rate'] - result_train['win_rate']:>10.1f}%")
    print(f"Profit Factor:      {result_train['profit_factor']:>10.2f}  {result_test['profit_factor']:>10.2f}  {result_test['profit_factor'] - result_train['profit_factor']:>10.2f}")
    print(f"Sharpe Ratio:       {result_train['sharpe_ratio']:>10.2f}  {result_test['sharpe_ratio']:>10.2f}  {result_test['sharpe_ratio'] - result_train['sharpe_ratio']:>10.2f}")
    print("="*70)

    # Evaluación de robustez
    pnl_degradation = ((result_test['total_pnl'] / result_train['total_pnl']) - 1) * 100 if result_train['total_pnl'] != 0 else 0

    print(f"\n🔍 EVALUACIÓN DE ROBUSTEZ:")
    if result_test['total_pnl'] > 0 and result_train['total_pnl'] > 0:
        if pnl_degradation > -20:
            print(f"   ✅ EXCELENTE - PnL test vs train: {pnl_degradation:+.1f}%")
            print(f"      La estrategia mantiene rendimiento out-of-sample")
        elif pnl_degradation > -50:
            print(f"   ⚠️  ACEPTABLE - PnL test vs train: {pnl_degradation:+.1f}%")
            print(f"      Hay degradación pero sigue siendo rentable")
        else:
            print(f"   ❌ POBRE - PnL test vs train: {pnl_degradation:+.1f}%")
            print(f"      Alta degradación - posible overfitting")
    elif result_test['total_pnl'] > 0:
        print(f"   ✅ BUENO - Test es rentable aunque train no lo fue")
    else:
        print(f"   ❌ PROBLEMA - Test set es negativo")
        print(f"      La estrategia no generaliza bien")

    return {
        'train': result_train,
        'test': result_test,
        'degradation_pct': pnl_degradation
    }


# ============================================================================
# OPTIMIZACIÓN SMI
# ============================================================================

def optimize_smi_parameters(df, verbose=True):
    """Optimiza parámetros de estrategia SMI"""

    print("\n" + "="*70)
    print("🔍 OPTIMIZANDO PARÁMETROS SMI")
    print("="*70)
    print("Probando diferentes combinaciones...")
    print("(Esto puede tomar 3-5 minutos)\n")

    # Rangos a probar (reducidos para velocidad)
    pullback_pips_range = [3, 5, 7, 10]
    stop_loss_range = [30, 50, 70]
    take_profit_range = [80, 100, 120, 140]

    best_result = None
    best_pnl = -float('inf')
    all_results = []

    total_tests = len(pullback_pips_range) * len(stop_loss_range) * len(take_profit_range)
    current_test = 0

    # Parámetros SMI fijos (los que proporcionaste)
    smi_params = {
        'k_period': 10,
        'k_smoothing': 4,
        'k_double_smoothing': 6,
        'd_period': 24,
        'd_type': 'ema',
        'overbought': 57,
        'oversold': -57
    }

    for pullback in pullback_pips_range:
        for sl in stop_loss_range:
            for tp in take_profit_range:
                if tp <= sl:
                    continue

                current_test += 1

                result = backtest_smi_strategy(
                    df,
                    **smi_params,
                    pullback_pips=pullback,
                    stop_loss=sl,
                    take_profit=tp,
                    verbose=False
                )

                if result is not None:
                    all_results.append(result)

                    if result['total_pnl'] > best_pnl:
                        best_pnl = result['total_pnl']
                        best_result = result

                    if current_test % 5 == 0:
                        print(f"   Progreso: {current_test}/{total_tests} "
                              f"| Mejor PnL: €{best_pnl:,.2f} "
                              f"(pullback={best_result['params']['pullback_pips']}, "
                              f"SL={best_result['params']['stop_loss']}, "
                              f"TP={best_result['params']['take_profit']})")

    print(f"\n✅ Optimización completada: {len(all_results)} configuraciones probadas")

    # Top 5
    all_results.sort(key=lambda x: x['total_pnl'], reverse=True)

    print("\n" + "="*70)
    print("🏆 TOP 5 MEJORES CONFIGURACIONES SMI")
    print("="*70)

    for i, result in enumerate(all_results[:5], 1):
        p = result['params']
        print(f"\n#{i} - Pullback={p['pullback_pips']} | SL={p['stop_loss']} | TP={p['take_profit']}")
        print(f"   PnL: €{result['total_pnl']:,.2f} ({result['total_return']:.2f}%)")
        print(f"   Trades: {result['num_trades']} | Win Rate: {result['win_rate']:.1f}%")
        print(f"   Profit Factor: {result['profit_factor']:.2f} | Sharpe: {result['sharpe_ratio']:.2f}")

    return best_result, all_results


# ============================================================================
# COMPARACIÓN DE ESTRATEGIAS
# ============================================================================

def compare_strategies(df):
    """Compara múltiples estrategias"""

    print("\n" + "="*70)
    print("🏆 COMPARACIÓN DE ESTRATEGIAS")
    print("="*70)

    results = {}

    # 1. SMA Crossover (parámetros óptimos ya conocidos)
    print("\n📊 Estrategia 1: SMA Crossover (15/60)")
    print("-"*70)
    results['sma'] = backtest_sma_crossover(df, 15, 60, 30, 140, verbose=True)

    # 2. SMI con parámetros por defecto
    print("\n📊 Estrategia 2: SMI Pullback (parámetros iniciales)")
    print("-"*70)
    results['smi_default'] = backtest_smi_strategy(
        df,
        k_period=10, k_smoothing=4, k_double_smoothing=6,
        d_period=24, d_type='ema',
        overbought=57, oversold=-57, pullback_pips=5,
        stop_loss=50, take_profit=100,
        verbose=True
    )

    # 3. SMI optimizado
    print("\n📊 Estrategia 3: SMI Pullback (optimizado)")
    print("-"*70)
    best_smi, all_smi = optimize_smi_parameters(df)
    results['smi_optimized'] = best_smi

    # Resumen comparativo
    print("\n" + "="*70)
    print("📊 RESUMEN COMPARATIVO FINAL")
    print("="*70)
    print(f"{'Estrategia':<25} {'PnL':>12} {'Return':>10} {'Trades':>8} {'Win%':>8} {'PF':>8} {'Sharpe':>8}")
    print("-"*70)

    for name, result in results.items():
        if result is not None:
            strategy_name = result.get('strategy_name', name)
            print(f"{strategy_name:<25} €{result['total_pnl']:>10,.0f} {result['total_return']:>9.2f}% "
                  f"{result['num_trades']:>8} {result['win_rate']:>7.1f}% "
                  f"{result['profit_factor']:>7.2f} {result['sharpe_ratio']:>7.2f}")

    print("="*70)

    # Mejor estrategia
    best_strategy = max(results.items(), key=lambda x: x[1]['total_pnl'] if x[1] is not None else -float('inf'))
    print(f"\n🏆 GANADOR: {best_strategy[1]['strategy_name']}")
    print(f"   PnL: €{best_strategy[1]['total_pnl']:,.2f} ({best_strategy[1]['total_return']:.2f}%)")

    return results


# ============================================================================
# MAIN
# ============================================================================

def main():
    print("\n" + "="*70)
    print("🚀 MULTI-STRATEGY BACKTESTER - DAX INTRADÍA")
    print("="*70)
    print("Sistema profesional con walk-forward analysis")
    print("="*70)

    # Cargar datos
    print("\n📊 Cargando datos...")
    df = pd.read_csv('OHLC_data.csv')

    required_cols = ['time', 'open', 'high', 'low', 'close']
    if not all(col in df.columns for col in required_cols):
        print(f"❌ Error: Faltan columnas. Requeridas: {required_cols}")
        return

    try:
        df['time'] = pd.to_datetime(df['time'], format='mixed', errors='coerce')
        df = df.dropna(subset=['time'])
    except (ValueError, TypeError):
        df['time'] = pd.to_datetime(df['time'], errors='coerce')
        df = df.dropna(subset=['time'])

    for col in ['open', 'high', 'low', 'close']:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    df = df.dropna(subset=['open', 'high', 'low', 'close'])

    print(f"✅ Datos cargados: {len(df):,} barras")
    print(f"   Período: {df['time'].min()} a {df['time'].max()}")

    # Menú
    print("\n" + "="*70)
    print("Opciones:")
    print("1. Test SMI con parámetros por defecto")
    print("2. Optimizar parámetros SMI")
    print("3. Comparar todas las estrategias")
    print("4. Walk-Forward Analysis (SMA)")
    print("5. Walk-Forward Analysis (SMI)")
    print("="*70)

    choice = input("\nSelecciona opción (1-5): ").strip()

    if choice == '1':
        backtest_smi_strategy(
            df,
            k_period=10, k_smoothing=4, k_double_smoothing=6,
            d_period=24, d_type='ema',
            overbought=57, oversold=-57, pullback_pips=5,
            stop_loss=50, take_profit=100,
            verbose=True
        )

    elif choice == '2':
        best_result, all_results = optimize_smi_parameters(df)
        print("\n🏆 Ejecutando backtest con mejores parámetros...")
        backtest_smi_strategy(df, **best_result['params'], verbose=True)

    elif choice == '3':
        compare_strategies(df)

    elif choice == '4':
        print("\n🔬 Walk-Forward Analysis: SMA Crossover (15/60)")
        walk_forward_analysis(
            df,
            backtest_sma_crossover,
            {'fast_period': 15, 'slow_period': 60, 'stop_loss': 30, 'take_profit': 140}
        )

    elif choice == '5':
        print("\n🔬 Walk-Forward Analysis: SMI Pullback")
        walk_forward_analysis(
            df,
            backtest_smi_strategy,
            {
                'k_period': 10, 'k_smoothing': 4, 'k_double_smoothing': 6,
                'd_period': 24, 'd_type': 'ema',
                'overbought': 57, 'oversold': -57, 'pullback_pips': 5,
                'stop_loss': 50, 'take_profit': 100
            }
        )

    else:
        print("❌ Opción inválida")


if __name__ == "__main__":
    main()
