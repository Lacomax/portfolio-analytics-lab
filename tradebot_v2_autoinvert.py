#!/usr/bin/env python3
"""
TRADEBOT V2 - CON AUTO-INVERSIÓN INTELIGENTE
=============================================
Si una estrategia pierde dinero, invierte automáticamente las señales (LONG↔SHORT)

Concepto: Si una estrategia consistentemente pierde dinero, significa que está haciendo
lo opuesto a lo correcto. Invertir las señales puede convertir pérdidas en ganancias.
"""

import sys
import pandas as pd
import numpy as np

# Import from original file
from tradebot_consolidated import (
    TradeBotConsolidated, TradingConfig, SignalType
)


class AutoInvertTradingBot(TradeBotConsolidated):
    """
    TradeBot con capacidad de auto-inversión de estrategias
    """

    def __init__(self, config: TradingConfig):
        super().__init__(config)
        self.should_invert = False
        self.original_result = None
        self.inverted_result = None

    def run_backtest_with_autoinvert(self):
        """
        Ejecuta backtest con auto-inversión inteligente

        Proceso:
        1. Ejecutar backtest normal
        2. Si PnL < 0, invertir señales y re-ejecutar
        3. Quedarse con el mejor resultado
        """
        print("\n🔄 Ejecutando modo BACKTEST CON AUTO-INVERSIÓN...")

        # Cargar datos
        df = self.data_loader.load_data()
        df = self.data_loader.add_features(df)

        # ===== PASO 1: Backtest Normal =====
        print("\n📊 FASE 1: Probando estrategia NORMAL...")
        df_signals = self.strategy_manager.generate_all_signals(df)

        normal_result = self.backtest_engine.run_backtest(df_signals)
        normal_metrics = normal_result['metrics']

        print(f"   ✅ Resultado NORMAL:")
        print(f"      Return: {normal_metrics['total_return_pct']:.2f}%")
        print(f"      Trades: {normal_metrics['num_trades']}")
        print(f"      Win Rate: {normal_metrics['win_rate']:.1%}")
        print(f"      PnL: €{normal_metrics['final_capital'] - self.config.initial_capital:,.2f}")

        # ===== PASO 2: Invertir si es negativo =====
        if normal_metrics['total_return'] < 0:
            print(f"\n🔄 FASE 2: Estrategia pierde dinero ({normal_metrics['total_return_pct']:.2f}%)")
            print(f"   🔃 INVIRTIENDO SEÑALES (LONG↔SHORT)...")

            # Invertir todas las señales
            df_inverted = self._invert_signals(df_signals)

            # Re-ejecutar backtest con señales invertidas
            inverted_result = self.backtest_engine.run_backtest(df_inverted)
            inverted_metrics = inverted_result['metrics']

            print(f"   ✅ Resultado INVERTIDO:")
            print(f"      Return: {inverted_metrics['total_return_pct']:.2f}%")
            print(f"      Trades: {inverted_metrics['num_trades']}")
            print(f"      Win Rate: {inverted_metrics['win_rate']:.1%}")
            print(f"      PnL: €{inverted_metrics['final_capital'] - self.config.initial_capital:,.2f}")

            # Decidir cuál usar
            if inverted_metrics['total_return'] > normal_metrics['total_return']:
                print(f"\n🏆 DECISIÓN: Usar estrategia INVERTIDA")
                print(f"   Mejora: {inverted_metrics['total_return_pct'] - normal_metrics['total_return_pct']:+.2f}%")
                self.should_invert = True
                best_result = inverted_result
                best_metrics = inverted_metrics
            else:
                print(f"\n⚠️ NOTA: Inversión no mejora resultados significativamente")
                print(f"   Mantener estrategia NORMAL")
                self.should_invert = False
                best_result = normal_result
                best_metrics = normal_metrics
        else:
            print(f"\n✅ Estrategia NORMAL es rentable ({normal_metrics['total_return_pct']:.2f}%)")
            print(f"   No se requiere inversión")
            self.should_invert = False
            best_result = normal_result
            best_metrics = normal_metrics

        # ===== RESUMEN FINAL =====
        self._print_final_summary(best_result, best_metrics)

        # Guardar resultados
        if self.config.save_results:
            self.visualizer.create_dashboard(best_result, df_signals)
            self._save_results(best_result, df_signals)

        return best_result

    def _invert_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Invierte todas las señales de trading

        LONG (1) → SHORT (-1)
        SHORT (-1) → LONG (1)
        NEUTRAL (0) → NEUTRAL (0)
        """
        df_inverted = df.copy()

        # Lista de columnas de señales
        signal_columns = [col for col in df.columns if col.startswith('signal_')]

        for col in signal_columns:
            # Invertir señal (multiplicar por -1)
            df_inverted[col] = df[col] * -1

        return df_inverted

    def _print_final_summary(self, result, metrics):
        """Imprime resumen final con información de inversión"""
        print("\n" + "="*70)
        print("RESUMEN FINAL DE BACKTEST CON AUTO-INVERSIÓN")
        print("="*70)

        mode = "🔃 ESTRATEGIA INVERTIDA" if self.should_invert else "📈 ESTRATEGIA NORMAL"
        print(f"\n🎯 MODO SELECCIONADO: {mode}")

        if self.should_invert:
            print(f"\n💡 EXPLICACIÓN:")
            print(f"   La estrategia original hacía lo opuesto a lo correcto.")
            print(f"   Al invertir señales (LONG↔SHORT), se convierte en rentable.")
            print(f"   Esto es común en estrategias contrarian que necesitan inversión.")

        print(f"\n📊 RENDIMIENTO:")
        print(f"   Retorno Total:     {metrics['total_return_pct']:>10.2f}%")
        print(f"   Capital Inicial:   €{self.config.initial_capital:>10,.0f}")
        print(f"   Capital Final:     €{metrics['final_capital']:>10,.0f}")
        print(f"   P&L Neto:          €{metrics['final_capital'] - self.config.initial_capital:>10,.2f}")

        print(f"\n📈 MÉTRICAS DE RIESGO:")
        print(f"   Sharpe Ratio:      {metrics['sharpe_ratio']:>10.2f}")
        print(f"   Max Drawdown:      {metrics['max_drawdown']*100:>10.2f}%")
        print(f"   Profit Factor:     {metrics['profit_factor']:>10.2f}")

        print(f"\n🎯 ESTADÍSTICAS DE TRADES:")
        print(f"   Total Trades:      {metrics['num_trades']:>10}")
        print(f"   Win Rate:          {metrics['win_rate']*100:>10.1f}%")
        print(f"   Avg Win:           €{metrics['avg_win']:>10.2f}")
        print(f"   Avg Loss:          €{metrics['avg_loss']:>10.2f}")

        # Assessment
        print(f"\n🔍 EVALUACIÓN:")
        if metrics['sharpe_ratio'] > 1.5 and metrics['max_drawdown'] < 0.15:
            assessment = "🏆 EXCELENTE - Sistema robusto con buen risk/reward"
        elif metrics['sharpe_ratio'] > 1.0 and metrics['total_return'] > 0.1:
            assessment = "✅ BUENO - Sistema prometedor, considerar optimización"
        elif metrics['total_return'] > 0:
            assessment = "⚠️ ACEPTABLE - Rentable pero necesita mejoras"
        else:
            assessment = "❌ POBRE - Incluso con inversión, requiere más ajustes"

        print(f"   {assessment}")
        print("\n" + "="*70)

    def run_predict_with_autoinvert(self):
        """
        Modo predict que usa inversión si está configurado
        """
        print("\n🎯 Ejecutando modo PREDICT...")

        # Cargar datos
        df = self.data_loader.load_data()
        df = self.data_loader.add_features(df)

        # Generar señales
        df_signals = self.strategy_manager.generate_all_signals(df)

        # Invertir si es necesario
        if self.should_invert:
            print("🔃 Aplicando inversión de señales...")
            df_signals = self._invert_signals(df_signals)

        # Obtener última señal
        last_idx = len(df_signals) - 1
        last_row = df_signals.iloc[last_idx]

        signal = last_row.get('signal_ensemble', 0)
        confidence = last_row.get('confidence_ensemble', 0.0)

        # Determinar tipo de señal
        if signal > 0 and confidence >= 0.25:
            signal_type = SignalType.LONG
        elif signal < 0 and confidence >= 0.25:
            signal_type = SignalType.SHORT
        else:
            signal_type = SignalType.NEUTRAL

        # Calcular SL/TP
        current_price = last_row['close']
        atr = last_row.get('atr_14', current_price * 0.02)

        if signal_type == SignalType.LONG:
            stop_loss = current_price - (2 * atr)
            take_profit = current_price + (3 * atr)
        elif signal_type == SignalType.SHORT:
            stop_loss = current_price + (2 * atr)
            take_profit = current_price - (3 * atr)
        else:
            stop_loss = None
            take_profit = None

        # Imprimir resultado
        self._print_prediction(last_row, signal_type, confidence, stop_loss, take_profit)

    def _print_prediction(self, row, signal_type, confidence, stop_loss, take_profit):
        """Imprime predicción con información de inversión"""
        print("\n" + "="*70)
        print("ANÁLISIS DEL MERCADO ACTUAL")
        if self.should_invert:
            print("(USANDO ESTRATEGIA INVERTIDA)")
        print("="*70)

        print(f"\n⏰ Timestamp:        {row['time']}")
        print(f"💰 Precio Actual:    €{row['close']:,.2f}")

        signal_emoji = {
            SignalType.LONG: "📈 LONG",
            SignalType.SHORT: "📉 SHORT",
            SignalType.NEUTRAL: "➖ NEUTRAL"
        }

        signal_str = signal_emoji.get(signal_type, "❓")
        confidence_pct = confidence * 100

        if confidence_pct >= 70:
            confidence_label = "🟢 ALTA"
        elif confidence_pct >= 50:
            confidence_label = "🟡 MEDIA"
        else:
            confidence_label = "🔴 BAJA"

        print(f"\n🎯 RECOMENDACIÓN:     {signal_str}")
        print(f"📊 Confianza:         {confidence_pct:.1f}% - {confidence_label}")

        if signal_type != SignalType.NEUTRAL:
            print(f"\n💵 Precio Entrada:    €{row['close']:,.2f}")
            if stop_loss:
                risk = abs(row['close'] - stop_loss)
                risk_pct = (risk / row['close']) * 100
                print(f"🛑 Stop Loss:         €{stop_loss:,.2f} (-{risk_pct:.2f}%)")
            if take_profit:
                reward = abs(take_profit - row['close'])
                reward_pct = (reward / row['close']) * 100
                print(f"🎯 Take Profit:       €{take_profit:,.2f} (+{reward_pct:.2f}%)")

                if stop_loss:
                    rr_ratio = reward / risk
                    print(f"⚖️ Risk/Reward:        1:{rr_ratio:.2f}")

        print("\n" + "="*70)
        if self.should_invert:
            print("💡 Nota: Señales invertidas - estrategia contrarian activa")
        print("="*70)


def main():
    """Main con soporte para auto-inversión"""
    import argparse

    parser = argparse.ArgumentParser(description='TradeBot V2 con Auto-Inversión')
    parser.add_argument('--mode', type=str, default='backtest',
                       choices=['backtest', 'predict'],
                       help='Modo de operación')
    parser.add_argument('--csv', type=str, default='OHLC_data.csv',
                       help='Ruta al CSV')
    parser.add_argument('--capital', type=float, default=100000,
                       help='Capital inicial')

    args = parser.parse_args()

    # Configuración
    config = TradingConfig(
        csv_path=args.csv,
        initial_capital=args.capital,
        verbose=True
    )

    # Crear bot con auto-inversión
    bot = AutoInvertTradingBot(config)

    try:
        if args.mode == 'backtest':
            result = bot.run_backtest_with_autoinvert()

        elif args.mode == 'predict':
            # Primero ejecutar backtest para determinar si invertir
            print("🔍 Analizando histórico para determinar inversión...")
            bot.run_backtest_with_autoinvert()
            print("\n" + "="*70)

            # Luego predecir
            bot.run_predict_with_autoinvert()

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
