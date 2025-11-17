#!/usr/bin/env python3
"""
BACKTEST COMPLETO - Estrategias Optimizadas
============================================
Backtesting con cálculo de PnL, métricas y análisis de trades

Estrategias disponibles:
1. RSI + Bollinger Bands (Priority 1)
2. Linda Raschke MACD
3. MACD Triple (Actualizado)
"""

import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List

# Import strategies
from strategies.rsi_bollinger import RSIBollingerStrategy
from strategies.linda_raschke_macd import LindaRaschkeMACDStrategy
from strategies.macd_triple import MACDTripleStrategy


class SimpleBacktest:
    """Backtester simple pero completo"""

    def __init__(self,
                 initial_capital: float = 100000,
                 risk_per_trade: float = 0.02,
                 atr_period: int = 14,
                 stop_loss_atr_mult: float = 2.0,
                 take_profit_atr_mult: float = 3.0,
                 contract_value: float = 25.0):
        """
        Args:
            initial_capital: Capital inicial en EUR
            risk_per_trade: Riesgo por trade (% del capital)
            atr_period: Período para calcular ATR
            stop_loss_atr_mult: Multiplicador ATR para stop loss
            take_profit_atr_mult: Multiplicador ATR para take profit
            contract_value: Valor de 1 punto (25 EUR para FDAX)
        """
        self.initial_capital = initial_capital
        self.risk_per_trade = risk_per_trade
        self.atr_period = atr_period
        self.stop_loss_atr_mult = stop_loss_atr_mult
        self.take_profit_atr_mult = take_profit_atr_mult
        self.contract_value = contract_value

    def calculate_atr(self, df: pd.DataFrame) -> pd.Series:
        """Calcula Average True Range"""
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())

        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(window=self.atr_period).mean()
        return atr

    def run_backtest(self, df: pd.DataFrame, signals: pd.Series, strategy_name: str) -> Dict:
        """
        Ejecuta backtest completo

        Args:
            df: DataFrame con OHLC data
            signals: Serie con señales (1=LONG, -1=SHORT, 0=NEUTRAL)
            strategy_name: Nombre de la estrategia

        Returns:
            Dict con resultados y métricas
        """
        # Calculate ATR
        df = df.copy()
        df['atr'] = self.calculate_atr(df)

        # Initialize
        capital = self.initial_capital
        position = 0  # 0=no position, 1=LONG, -1=SHORT
        entry_price = 0
        entry_idx = 0
        stop_loss = 0
        take_profit = 0

        trades = []
        equity_curve = [capital]
        max_equity = capital
        max_drawdown = 0

        # Simulate trading
        for i in range(len(df)):
            signal = signals.iloc[i]
            price = df['close'].iloc[i]
            atr = df['atr'].iloc[i]

            # Check if we have a position
            if position != 0:
                # Check stop loss or take profit
                hit_sl = False
                hit_tp = False

                if position == 1:  # LONG
                    if df['low'].iloc[i] <= stop_loss:
                        hit_sl = True
                        exit_price = stop_loss
                    elif df['high'].iloc[i] >= take_profit:
                        hit_tp = True
                        exit_price = take_profit
                elif position == -1:  # SHORT
                    if df['high'].iloc[i] >= stop_loss:
                        hit_sl = True
                        exit_price = stop_loss
                    elif df['low'].iloc[i] <= take_profit:
                        hit_tp = True
                        exit_price = take_profit

                # Exit position if hit SL or TP
                if hit_sl or hit_tp:
                    # Calculate PnL
                    if position == 1:
                        pnl_points = exit_price - entry_price
                    else:
                        pnl_points = entry_price - exit_price

                    pnl_eur = pnl_points * self.contract_value
                    capital += pnl_eur

                    # Record trade
                    trades.append({
                        'entry_time': df['time'].iloc[entry_idx],
                        'exit_time': df['time'].iloc[i],
                        'direction': 'LONG' if position == 1 else 'SHORT',
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'exit_reason': 'STOP_LOSS' if hit_sl else 'TAKE_PROFIT',
                        'pnl_points': pnl_points,
                        'pnl_eur': pnl_eur,
                        'capital': capital
                    })

                    # Reset position
                    position = 0

                    # Update equity curve
                    equity_curve.append(capital)

                    # Update drawdown
                    if capital > max_equity:
                        max_equity = capital
                    else:
                        drawdown = (max_equity - capital) / max_equity
                        if drawdown > max_drawdown:
                            max_drawdown = drawdown

            # Check for new entry signal
            if position == 0 and signal != 0 and not pd.isna(atr):
                # Enter position
                position = signal
                entry_price = price
                entry_idx = i

                # Calculate stop loss and take profit
                if position == 1:  # LONG
                    stop_loss = entry_price - (atr * self.stop_loss_atr_mult)
                    take_profit = entry_price + (atr * self.take_profit_atr_mult)
                else:  # SHORT
                    stop_loss = entry_price + (atr * self.stop_loss_atr_mult)
                    take_profit = entry_price - (atr * self.take_profit_atr_mult)

        # Close any open position at the end
        if position != 0:
            exit_price = df['close'].iloc[-1]

            if position == 1:
                pnl_points = exit_price - entry_price
            else:
                pnl_points = entry_price - exit_price

            pnl_eur = pnl_points * self.contract_value
            capital += pnl_eur

            trades.append({
                'entry_time': df['time'].iloc[entry_idx],
                'exit_time': df['time'].iloc[-1],
                'direction': 'LONG' if position == 1 else 'SHORT',
                'entry_price': entry_price,
                'exit_price': exit_price,
                'exit_reason': 'END_OF_DATA',
                'pnl_points': pnl_points,
                'pnl_eur': pnl_eur,
                'capital': capital
            })

            equity_curve.append(capital)

        # Calculate metrics
        trades_df = pd.DataFrame(trades)

        if len(trades_df) == 0:
            return {
                'strategy': strategy_name,
                'trades': trades_df,
                'equity_curve': equity_curve,
                'metrics': {
                    'num_trades': 0,
                    'final_capital': capital,
                    'total_return': 0,
                    'win_rate': 0,
                    'profit_factor': 0,
                    'sharpe_ratio': 0,
                    'max_drawdown': 0
                }
            }

        winning_trades = trades_df[trades_df['pnl_eur'] > 0]
        losing_trades = trades_df[trades_df['pnl_eur'] <= 0]

        win_rate = len(winning_trades) / len(trades_df) if len(trades_df) > 0 else 0

        gross_profit = winning_trades['pnl_eur'].sum() if len(winning_trades) > 0 else 0
        gross_loss = abs(losing_trades['pnl_eur'].sum()) if len(losing_trades) > 0 else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        total_return = (capital - self.initial_capital) / self.initial_capital

        # Calculate Sharpe Ratio
        returns = trades_df['pnl_eur'] / self.initial_capital
        sharpe_ratio = (returns.mean() / returns.std()) * np.sqrt(252) if returns.std() > 0 else 0

        metrics = {
            'num_trades': len(trades_df),
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'final_capital': capital,
            'total_return': total_return,
            'total_pnl': capital - self.initial_capital,
            'win_rate': win_rate,
            'avg_win': winning_trades['pnl_eur'].mean() if len(winning_trades) > 0 else 0,
            'avg_loss': losing_trades['pnl_eur'].mean() if len(losing_trades) > 0 else 0,
            'profit_factor': profit_factor,
            'sharpe_ratio': sharpe_ratio,
            'max_drawdown': max_drawdown,
            'gross_profit': gross_profit,
            'gross_loss': gross_loss
        }

        return {
            'strategy': strategy_name,
            'trades': trades_df,
            'equity_curve': equity_curve,
            'metrics': metrics
        }


def print_results(results: Dict):
    """Imprime resultados del backtest"""
    metrics = results['metrics']
    trades_df = results['trades']

    print("\n" + "="*80)
    print(f"📊 RESULTADOS: {results['strategy']}")
    print("="*80)

    print(f"\n💰 PERFORMANCE FINANCIERA:")
    print(f"   Capital Inicial:     €{100000:>15,.2f}")
    print(f"   Capital Final:       €{metrics['final_capital']:>15,.2f}")
    print(f"   PnL Total:           €{metrics['total_pnl']:>15,.2f}")
    print(f"   Retorno Total:       {metrics['total_return']*100:>15.2f}%")

    print(f"\n📈 MÉTRICAS DE RIESGO:")
    print(f"   Sharpe Ratio:        {metrics['sharpe_ratio']:>15.2f}")
    print(f"   Max Drawdown:        {metrics['max_drawdown']*100:>15.2f}%")
    print(f"   Profit Factor:       {metrics['profit_factor']:>15.2f}")

    print(f"\n🎯 ESTADÍSTICAS DE TRADING:")
    print(f"   Trades Totales:      {metrics['num_trades']:>15}")
    print(f"   Trades Ganadores:    {metrics['winning_trades']:>15}")
    print(f"   Trades Perdedores:   {metrics['losing_trades']:>15}")
    print(f"   Win Rate:            {metrics['win_rate']*100:>15.1f}%")
    print(f"   Ganancia Promedio:   €{metrics['avg_win']:>15,.2f}")
    print(f"   Pérdida Promedio:    €{metrics['avg_loss']:>15,.2f}")

    print(f"\n💵 PROFIT & LOSS:")
    print(f"   Ganancia Bruta:      €{metrics['gross_profit']:>15,.2f}")
    print(f"   Pérdida Bruta:       €{metrics['gross_loss']:>15,.2f}")

    # Show last 5 trades
    if len(trades_df) > 0:
        print(f"\n📋 ÚLTIMOS 5 TRADES:")
        print("-" * 80)
        for idx, trade in trades_df.tail(5).iterrows():
            pnl_emoji = "✅" if trade['pnl_eur'] > 0 else "❌"
            print(f"   {pnl_emoji} {trade['direction']:5s} | Entry: €{trade['entry_price']:>8.2f} | "
                  f"Exit: €{trade['exit_price']:>8.2f} | "
                  f"PnL: €{trade['pnl_eur']:>8,.2f} | {trade['exit_reason']}")


# ==============================================================================
# MAIN
# ==============================================================================

if __name__ == "__main__":
    print("="*80)
    print("🚀 BACKTEST COMPLETO - Estrategias Optimizadas")
    print("="*80)

    # Load data
    print("\n📊 Cargando datos...")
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

    # Add volume if missing
    if 'volume' not in df.columns:
        df['volume'] = np.abs(df['close'] - df['open']) * 100 + np.random.randint(100, 1000, len(df))

    print(f"✅ Datos: {len(df)} barras desde {df['time'].min()} a {df['time'].max()}")

    # Create backtest engine
    backtester = SimpleBacktest(
        initial_capital=100000,
        risk_per_trade=0.02,
        stop_loss_atr_mult=2.0,
        take_profit_atr_mult=3.0
    )

    # Test each strategy
    all_results = []

    # 1. RSI + Bollinger Bands
    print("\n" + "="*80)
    print("1️⃣  Testing: RSI + Bollinger Bands (Priority 1)")
    print("="*80)

    strategy1 = RSIBollingerStrategy()
    df_signals1 = strategy1.generate_signals(df)
    results1 = backtester.run_backtest(df, df_signals1['signal_rsi_bb'], "RSI + Bollinger Bands")
    print_results(results1)
    all_results.append(results1)

    # 2. Linda Raschke MACD
    print("\n" + "="*80)
    print("2️⃣  Testing: Linda Raschke MACD")
    print("="*80)

    strategy2 = LindaRaschkeMACDStrategy()
    df_signals2 = strategy2.generate_signals(df)
    results2 = backtester.run_backtest(df, df_signals2['signal_lr_macd'], "Linda Raschke MACD")
    print_results(results2)
    all_results.append(results2)

    # 3. MACD Triple
    print("\n" + "="*80)
    print("3️⃣  Testing: MACD Triple (Actualizado)")
    print("="*80)

    strategy3 = MACDTripleStrategy()
    df_signals3 = strategy3.generate_signals(df)
    results3 = backtester.run_backtest(df, df_signals3['signal_macd_triple'], "MACD Triple")
    print_results(results3)
    all_results.append(results3)

    # Comparison
    print("\n" + "="*80)
    print("📊 COMPARACIÓN FINAL")
    print("="*80)

    comparison = []
    for res in all_results:
        comparison.append({
            'Strategy': res['strategy'],
            'Trades': res['metrics']['num_trades'],
            'Win Rate': f"{res['metrics']['win_rate']*100:.1f}%",
            'Total PnL': f"€{res['metrics']['total_pnl']:,.0f}",
            'Return': f"{res['metrics']['total_return']*100:.1f}%",
            'Sharpe': f"{res['metrics']['sharpe_ratio']:.2f}",
            'Max DD': f"{res['metrics']['max_drawdown']*100:.1f}%"
        })

    comp_df = pd.DataFrame(comparison)
    print("\n" + comp_df.to_string(index=False))

    # Ranking
    print("\n🏆 RANKING POR RETORNO:")
    sorted_results = sorted(all_results, key=lambda x: x['metrics']['total_return'], reverse=True)
    for i, res in enumerate(sorted_results, 1):
        metrics = res['metrics']
        print(f"   {i}. {res['strategy']:30s} - Return: {metrics['total_return']*100:>6.1f}% | "
              f"Sharpe: {metrics['sharpe_ratio']:>5.2f} | Trades: {metrics['num_trades']:>3}")

    print("\n" + "="*80)
    print("✅ BACKTEST COMPLETADO")
    print("="*80)
    print("\n💡 PRÓXIMOS PASOS:")
    print("   1. Revisar trades individuales de la mejor estrategia")
    print("   2. Optimizar parámetros si es necesario")
    print("   3. Walk-forward validation")
    print("   4. Paper trading con Interactive Brokers")
    print("="*80)
