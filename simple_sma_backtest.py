#!/usr/bin/env python3
"""
SIMPLE SMA CROSSOVER BACKTEST - Sin complicaciones
==================================================
Backtester ultra simple para verificar que la lógica básica funciona.
Solo SMA crossover, sin ensemble, sin ML, sin complicaciones.

Como experto en trading intradía:
- DAX tiene alta volatilidad intradía
- SMA crossover simple PUEDE funcionar en 1min/5min
- Necesitamos costos realistas (no excesivos)
- Stop loss y take profit conservadores
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime

# ============================================================================
# PARÁMETROS DE TRADING (Experto en DAX intradía)
# ============================================================================

# Costos realistas para DAX Futures
SPREAD_POINTS = 1.0        # 1 punto de spread (muy conservador)
COMMISSION_EUR = 2.0       # 2 EUR por contrato (roundtrip)
POINT_VALUE = 25           # 1 punto DAX = 25 EUR (FDAX)

# Capital
INITIAL_CAPITAL = 100000
CONTRACTS_PER_TRADE = 1    # 1 contrato por operación

# Risk management
STOP_LOSS_POINTS = 50      # 50 puntos = 1,250 EUR riesgo
TAKE_PROFIT_POINTS = 100   # 100 puntos = 2,500 EUR objetivo (R:R = 2:1)


# ============================================================================
# FUNCIONES AUXILIARES
# ============================================================================

def calculate_sma(prices, period):
    """Calcula SMA simple"""
    return prices.rolling(window=period).mean()


def backtest_sma_crossover(df, fast_period=10, slow_period=30,
                          stop_loss=50, take_profit=100, verbose=True):
    """
    Backtest de SMA crossover ultra simple

    REGLAS:
    - LONG cuando SMA rápida cruza por encima de SMA lenta
    - SHORT cuando SMA rápida cruza por debajo de SMA lenta
    - Stop loss y take profit fijos en puntos
    - Solo 1 posición a la vez
    """

    # Calcular SMAs
    df['sma_fast'] = calculate_sma(df['close'], fast_period)
    df['sma_slow'] = calculate_sma(df['close'], slow_period)

    # Señales de crossover
    df['signal'] = 0
    df['signal'] = np.where(df['sma_fast'] > df['sma_slow'], 1, -1)  # 1=LONG, -1=SHORT
    df['crossover'] = df['signal'].diff()  # Detectar cruces

    # Eliminar NaN
    df = df.dropna()

    # Backtesting
    capital = INITIAL_CAPITAL
    position = None  # {'side': 'LONG/SHORT', 'entry_price': X, 'entry_time': T}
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
            else:  # SHORT
                unrealized_pnl = (position['entry_price'] - current_price) * POINT_VALUE * CONTRACTS_PER_TRADE
            equity_curve.append(capital + unrealized_pnl)
        else:
            equity_curve.append(capital)

        # Gestión de posición abierta
        if position is not None:
            # Check stop loss y take profit
            entry_price = position['entry_price']
            side = position['side']

            exit_triggered = False
            exit_price = None
            exit_reason = None

            if side == 'LONG':
                # Stop loss: precio baja más de X puntos
                if current_price <= entry_price - stop_loss:
                    exit_price = entry_price - stop_loss
                    exit_reason = 'Stop Loss'
                    exit_triggered = True
                # Take profit: precio sube más de X puntos
                elif current_price >= entry_price + take_profit:
                    exit_price = entry_price + take_profit
                    exit_reason = 'Take Profit'
                    exit_triggered = True
                # Señal contraria: SMA cruce inverso
                elif row['crossover'] < 0:  # Cruce bajista
                    exit_price = current_price
                    exit_reason = 'Signal Exit'
                    exit_triggered = True

            else:  # SHORT
                # Stop loss: precio sube más de X puntos
                if current_price >= entry_price + stop_loss:
                    exit_price = entry_price + stop_loss
                    exit_reason = 'Stop Loss'
                    exit_triggered = True
                # Take profit: precio baja más de X puntos
                elif current_price <= entry_price - take_profit:
                    exit_price = entry_price - take_profit
                    exit_reason = 'Take Profit'
                    exit_triggered = True
                # Señal contraria: SMA cruce inverso
                elif row['crossover'] > 0:  # Cruce alcista
                    exit_price = current_price
                    exit_reason = 'Signal Exit'
                    exit_triggered = True

            if exit_triggered:
                # Calcular P&L
                if side == 'LONG':
                    pnl_points = exit_price - entry_price
                else:  # SHORT
                    pnl_points = entry_price - exit_price

                # Aplicar costos
                pnl_gross = pnl_points * POINT_VALUE * CONTRACTS_PER_TRADE
                costs = SPREAD_POINTS * POINT_VALUE * CONTRACTS_PER_TRADE + COMMISSION_EUR
                pnl_net = pnl_gross - costs

                # Registrar trade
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

                # Actualizar capital
                capital += pnl_net
                position = None

        # Buscar nueva entrada (solo si no hay posición)
        if position is None and row['crossover'] != 0:
            # Cruce alcista: LONG
            if row['crossover'] > 0:
                position = {
                    'side': 'LONG',
                    'entry_price': current_price,
                    'entry_time': current_time
                }
            # Cruce bajista: SHORT
            elif row['crossover'] < 0:
                position = {
                    'side': 'SHORT',
                    'entry_price': current_price,
                    'entry_time': current_time
                }

    # Cerrar última posición si está abierta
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
    trades_df = pd.DataFrame(trades)

    if len(trades) == 0:
        print("❌ No hay trades")
        return None

    total_pnl = capital - INITIAL_CAPITAL
    num_trades = len(trades)
    winning_trades = trades_df[trades_df['pnl_net'] > 0]
    losing_trades = trades_df[trades_df['pnl_net'] < 0]

    num_wins = len(winning_trades)
    num_losses = len(losing_trades)
    win_rate = (num_wins / num_trades * 100) if num_trades > 0 else 0

    avg_win = winning_trades['pnl_net'].mean() if num_wins > 0 else 0
    avg_loss = losing_trades['pnl_net'].mean() if num_losses > 0 else 0

    profit_factor = abs(winning_trades['pnl_net'].sum() / losing_trades['pnl_net'].sum()) if num_losses > 0 else 0

    total_return = (total_pnl / INITIAL_CAPITAL) * 100

    # Sharpe ratio simplificado
    returns = trades_df['pnl_net'] / INITIAL_CAPITAL
    sharpe = (returns.mean() / returns.std() * np.sqrt(252)) if returns.std() > 0 else 0

    # Max drawdown
    equity_series = pd.Series(equity_curve)
    running_max = equity_series.expanding().max()
    drawdown = (equity_series - running_max) / running_max
    max_drawdown = drawdown.min() * 100

    # Resultados
    results = {
        'fast_period': fast_period,
        'slow_period': slow_period,
        'stop_loss': stop_loss,
        'take_profit': take_profit,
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
        print(f"RESULTADOS BACKTEST SMA ({fast_period}/{slow_period})")
        print("="*70)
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

        # Análisis de costos
        total_costs = num_trades * (SPREAD_POINTS * POINT_VALUE + COMMISSION_EUR)
        print(f"\n💰 ANÁLISIS DE COSTOS:")
        print(f"   Spread por trade:    €{SPREAD_POINTS * POINT_VALUE:.2f}")
        print(f"   Comisión por trade:  €{COMMISSION_EUR:.2f}")
        print(f"   Costo total por trade: €{SPREAD_POINTS * POINT_VALUE + COMMISSION_EUR:.2f}")
        print(f"   Total costos ({num_trades} trades): €{total_costs:.2f}")
        print(f"   PnL bruto:           €{total_pnl + total_costs:.2f}")
        print(f"   PnL neto:            €{total_pnl:.2f}")

    return results


def optimize_sma_parameters(df):
    """Optimiza parámetros de SMA para encontrar la mejor configuración"""

    print("\n" + "="*70)
    print("🔍 OPTIMIZANDO PARÁMETROS SMA")
    print("="*70)
    print("Probando diferentes combinaciones de SMA rápida y lenta...")
    print("(Esto puede tomar 2-3 minutos)\n")

    # Rangos a probar
    fast_periods = [5, 10, 15, 20]
    slow_periods = [20, 30, 40, 50, 60]
    stop_losses = [30, 50, 70]
    take_profits = [60, 100, 140]

    best_result = None
    best_pnl = -float('inf')
    all_results = []

    total_tests = len(fast_periods) * len(slow_periods) * len(stop_losses) * len(take_profits)
    current_test = 0

    for fast in fast_periods:
        for slow in slow_periods:
            if fast >= slow:  # Fast debe ser menor que slow
                continue

            for sl in stop_losses:
                for tp in take_profits:
                    if tp <= sl:  # TP debe ser mayor que SL (R:R positivo)
                        continue

                    current_test += 1

                    # Ejecutar backtest silenciosamente
                    result = backtest_sma_crossover(df, fast, slow, sl, tp, verbose=False)

                    if result is not None:
                        all_results.append(result)

                        if result['total_pnl'] > best_pnl:
                            best_pnl = result['total_pnl']
                            best_result = result

                        # Progress
                        if current_test % 10 == 0:
                            print(f"   Progreso: {current_test}/{total_tests} "
                                  f"| Mejor PnL: €{best_pnl:,.2f} "
                                  f"(SMA {best_result['fast_period']}/{best_result['slow_period']})")

    print(f"\n✅ Optimización completada: {len(all_results)} configuraciones probadas")

    # Ordenar por PnL
    all_results.sort(key=lambda x: x['total_pnl'], reverse=True)

    # Mostrar top 5
    print("\n" + "="*70)
    print("🏆 TOP 5 MEJORES CONFIGURACIONES")
    print("="*70)

    for i, result in enumerate(all_results[:5], 1):
        print(f"\n#{i} - SMA {result['fast_period']}/{result['slow_period']} "
              f"| SL={result['stop_loss']} | TP={result['take_profit']}")
        print(f"   PnL: €{result['total_pnl']:,.2f} ({result['total_return']:.2f}%)")
        print(f"   Trades: {result['num_trades']} | Win Rate: {result['win_rate']:.1f}%")
        print(f"   Profit Factor: {result['profit_factor']:.2f} | Sharpe: {result['sharpe_ratio']:.2f}")

    return best_result, all_results


def plot_results(df, result):
    """Genera gráfico de resultados"""
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10))

    # Plot 1: Precio + SMAs
    ax1.plot(df['time'], df['close'], label='Precio DAX', alpha=0.7, linewidth=1)
    ax1.plot(df['time'], df['sma_fast'], label=f'SMA {result["fast_period"]}', alpha=0.8)
    ax1.plot(df['time'], df['sma_slow'], label=f'SMA {result["slow_period"]}', alpha=0.8)

    # Marcar entradas y salidas
    trades_df = result['trades']
    for _, trade in trades_df.iterrows():
        if trade['side'] == 'LONG':
            ax1.scatter(trade['entry_time'], trade['entry_price'],
                       color='green', marker='^', s=100, alpha=0.7, zorder=5)
            ax1.scatter(trade['exit_time'], trade['exit_price'],
                       color='red', marker='v', s=100, alpha=0.7, zorder=5)
        else:
            ax1.scatter(trade['entry_time'], trade['entry_price'],
                       color='red', marker='v', s=100, alpha=0.7, zorder=5)
            ax1.scatter(trade['exit_time'], trade['exit_price'],
                       color='green', marker='^', s=100, alpha=0.7, zorder=5)

    ax1.set_title(f'SMA Crossover Strategy - DAX 1min', fontsize=14, fontweight='bold')
    ax1.set_ylabel('Precio', fontsize=12)
    ax1.legend(loc='best')
    ax1.grid(True, alpha=0.3)

    # Plot 2: Equity curve
    ax2.plot(result['equity_curve'], linewidth=2, color='blue')
    ax2.axhline(y=INITIAL_CAPITAL, color='gray', linestyle='--', alpha=0.5, label='Capital Inicial')
    ax2.set_title('Equity Curve', fontsize=14, fontweight='bold')
    ax2.set_ylabel('Capital (€)', fontsize=12)
    ax2.set_xlabel('Barra', fontsize=12)
    ax2.legend(loc='best')
    ax2.grid(True, alpha=0.3)

    # Formatear eje Y con separador de miles
    ax2.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'€{x:,.0f}'))

    plt.tight_layout()
    plt.savefig('sma_backtest_results.png', dpi=150, bbox_inches='tight')
    print("\n📊 Gráfico guardado: sma_backtest_results.png")

    return fig


# ============================================================================
# MAIN
# ============================================================================

def main():
    print("\n" + "="*70)
    print("🚀 SIMPLE SMA CROSSOVER BACKTEST - DAX INTRADÍA")
    print("="*70)
    print("Sistema ultra simple para verificar lógica básica de trading")
    print("="*70)

    # Cargar datos
    print("\n📊 Cargando datos...")
    df = pd.read_csv('OHLC_data.csv')

    # Verificar columnas
    required_cols = ['time', 'open', 'high', 'low', 'close']
    if not all(col in df.columns for col in required_cols):
        print(f"❌ Error: Faltan columnas. Requeridas: {required_cols}")
        return

    # Convertir time a datetime (intentar con formato flexible)
    try:
        df['time'] = pd.to_datetime(df['time'], format='mixed', errors='coerce')
        # Eliminar filas con fechas inválidas
        df = df.dropna(subset=['time'])
    except (ValueError, TypeError):
        df['time'] = pd.to_datetime(df['time'], errors='coerce')
        df = df.dropna(subset=['time'])

    # Convertir columnas OHLC a float
    for col in ['open', 'high', 'low', 'close']:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    # Eliminar filas con precios inválidos
    df = df.dropna(subset=['open', 'high', 'low', 'close'])

    print(f"✅ Datos cargados: {len(df):,} barras")
    print(f"   Período: {df['time'].min()} a {df['time'].max()}")
    print(f"   Precio promedio: €{df['close'].mean():,.2f}")
    print(f"   Volatilidad diaria: {df['close'].std():.2f} puntos")

    # Menú
    print("\n" + "="*70)
    print("Opciones:")
    print("1. Test rápido con parámetros por defecto (SMA 10/30)")
    print("2. Optimización completa (probar múltiples parámetros)")
    print("="*70)

    choice = input("\nSelecciona opción (1 o 2): ").strip()

    if choice == '1':
        # Test rápido
        result = backtest_sma_crossover(df, fast_period=10, slow_period=30,
                                       stop_loss=50, take_profit=100)

        if result is not None:
            # Calcular SMAs para gráfico
            df['sma_fast'] = calculate_sma(df['close'], 10)
            df['sma_slow'] = calculate_sma(df['close'], 30)
            plot_results(df, result)

    elif choice == '2':
        # Optimización completa
        best_result, all_results = optimize_sma_parameters(df)

        if best_result is not None:
            print("\n" + "="*70)
            print("🏆 MEJOR RESULTADO ENCONTRADO")
            print("="*70)

            # Ejecutar backtest con mejores parámetros (verbose)
            result = backtest_sma_crossover(
                df,
                fast_period=best_result['fast_period'],
                slow_period=best_result['slow_period'],
                stop_loss=best_result['stop_loss'],
                take_profit=best_result['take_profit'],
                verbose=True
            )

            # Calcular SMAs para gráfico
            df['sma_fast'] = calculate_sma(df['close'], best_result['fast_period'])
            df['sma_slow'] = calculate_sma(df['close'], best_result['slow_period'])
            plot_results(df, result)

    else:
        print("❌ Opción inválida")


if __name__ == "__main__":
    main()
