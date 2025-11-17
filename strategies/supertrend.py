#!/usr/bin/env python3
"""
SUPERTREND STRATEGY
===================
Indicador de seguimiento de tendencia que utiliza ATR (Average True Range)
para crear una línea dinámica de soporte/resistencia.

Cálculo de SuperTrend:
1. Calcular ATR
2. Calcular banda básica:
   - Upper Band = (High + Low) / 2 + (Multiplier * ATR)
   - Lower Band = (High + Low) / 2 - (Multiplier * ATR)
3. Calcular SuperTrend:
   - Si Close > SuperTrend anterior: SuperTrend = Lower Band
   - Si Close < SuperTrend anterior: SuperTrend = Upper Band

Señales:
- LONG: Precio cruza SuperTrend hacia arriba (cambio de bajista a alcista)
- SHORT: Precio cruza SuperTrend hacia abajo (cambio de alcista a bajista)
- HOLD: Precio se mantiene del mismo lado del SuperTrend

Ventajas:
- Muy visual y fácil de entender
- Excelente para seguir tendencias
- Reduce whipsaws con ATR dinámico
- Stop loss dinámico incorporado

Ideal para:
- Mercados con tendencias claras
- Timeframes de 5min a 1hora
- Trading de breakouts
"""

import pandas as pd
import numpy as np
from typing import Dict, Tuple


class SuperTrendStrategy:
    """
    Estrategia SuperTrend - Seguimiento de tendencia con ATR

    Ideal para:
    - Capturar tendencias fuertes
    - Stop loss dinámico
    - Reducir señales falsas en laterales
    """

    def __init__(self,
                 atr_period: int = 10,
                 atr_multiplier: float = 3.0,
                 use_ema_filter: bool = False,
                 ema_period: int = 200):
        """
        Inicializa estrategia SuperTrend

        Args:
            atr_period: Período para calcular ATR
            atr_multiplier: Multiplicador de ATR para bandas (típicamente 2.0-4.0)
            use_ema_filter: Si True, solo opera en dirección de EMA de largo plazo
            ema_period: Período EMA para filtro (solo si use_ema_filter=True)
        """
        self.atr_period = atr_period
        self.atr_multiplier = atr_multiplier
        self.use_ema_filter = use_ema_filter
        self.ema_period = ema_period

        self.name = "SuperTrend"

    def calculate_atr(self, df: pd.DataFrame) -> pd.Series:
        """Calcula Average True Range"""
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())

        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(window=self.atr_period).mean()
        return atr

    def calculate_supertrend(self, df: pd.DataFrame) -> Tuple[pd.Series, pd.Series]:
        """
        Calcula SuperTrend

        Returns:
            (supertrend, trend_direction)
            - supertrend: Valor de la línea SuperTrend
            - trend_direction: 1 = alcista, -1 = bajista
        """
        df = df.copy()

        # Calcular ATR
        atr = self.calculate_atr(df)

        # Calcular precio medio (HL2)
        hl2 = (df['high'] + df['low']) / 2

        # Calcular bandas básicas
        upper_band = hl2 + (self.atr_multiplier * atr)
        lower_band = hl2 - (self.atr_multiplier * atr)

        # Inicializar SuperTrend y dirección
        supertrend = pd.Series([0.0] * len(df), index=df.index)
        direction = pd.Series([1] * len(df), index=df.index)  # 1 = up, -1 = down

        # Calcular SuperTrend iterativamente
        for i in range(self.atr_period, len(df)):
            # Si estamos en tendencia alcista
            if direction.iloc[i-1] == 1:
                # Lower band no puede bajar
                current_lower = max(lower_band.iloc[i], lower_band.iloc[i-1] if i > 0 else lower_band.iloc[i])
                supertrend.iloc[i] = current_lower

                # Cambiar a bajista si precio cierra debajo de SuperTrend
                if df['close'].iloc[i] <= supertrend.iloc[i]:
                    direction.iloc[i] = -1
                    supertrend.iloc[i] = upper_band.iloc[i]
                else:
                    direction.iloc[i] = 1

            # Si estamos en tendencia bajista
            else:
                # Upper band no puede subir
                current_upper = min(upper_band.iloc[i], upper_band.iloc[i-1] if i > 0 else upper_band.iloc[i])
                supertrend.iloc[i] = current_upper

                # Cambiar a alcista si precio cierra arriba de SuperTrend
                if df['close'].iloc[i] >= supertrend.iloc[i]:
                    direction.iloc[i] = 1
                    supertrend.iloc[i] = lower_band.iloc[i]
                else:
                    direction.iloc[i] = -1

        return supertrend, direction

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Genera señales de trading basadas en SuperTrend

        Args:
            df: DataFrame con OHLC data

        Returns:
            DataFrame con señales SuperTrend
        """
        df = df.copy()

        # Inicializar columnas de señales
        df['signal_supertrend'] = 0
        df['confidence_supertrend'] = 0.0

        # Calcular SuperTrend
        df['supertrend'], df['trend_direction'] = self.calculate_supertrend(df)

        # EMA filter (opcional)
        if self.use_ema_filter:
            df['ema_long'] = df['close'].ewm(span=self.ema_period, adjust=False).mean()

        # Detectar cambios de tendencia (cruces)
        df['trend_changed'] = df['trend_direction'].diff() != 0

        # Generar señales
        for i in range(self.atr_period + 1, len(df)):
            # Saltar si faltan datos
            if pd.isna(df.loc[i, 'supertrend']) or pd.isna(df.loc[i, 'trend_direction']):
                continue

            price = df.loc[i, 'close']
            supertrend_value = df.loc[i, 'supertrend']
            trend_dir = df.loc[i, 'trend_direction']
            trend_changed = df.loc[i, 'trend_changed']

            # Verificar filtro EMA
            ema_filter_ok = True
            if self.use_ema_filter and not pd.isna(df.loc[i, 'ema_long']):
                ema = df.loc[i, 'ema_long']
                # Solo operar en dirección de la EMA larga
                if trend_dir == 1:  # Señal alcista
                    ema_filter_ok = price > ema
                elif trend_dir == -1:  # Señal bajista
                    ema_filter_ok = price < ema

            # === SEÑAL LONG ===
            # Cuando SuperTrend cambia de bajista a alcista
            if trend_dir == 1 and trend_changed and ema_filter_ok:
                df.loc[i, 'signal_supertrend'] = 1

                # Calcular confianza basada en:
                # - Distancia del precio al SuperTrend
                # - Momentum reciente

                distance = abs(price - supertrend_value) / supertrend_value
                distance_confidence = min(distance * 100, 0.3)  # Más cerca = más confianza

                # Momentum reciente (últimos 10 períodos)
                recent_momentum = (df['close'].iloc[i] - df['close'].iloc[i-10]) / df['close'].iloc[i-10]
                momentum_confidence = min(abs(recent_momentum) * 10, 0.4)

                base_confidence = 0.5  # Base por cambio de tendencia
                confidence = base_confidence + distance_confidence + momentum_confidence

                df.loc[i, 'confidence_supertrend'] = min(max(confidence, 0.4), 0.95)

            # === SEÑAL SHORT ===
            # Cuando SuperTrend cambia de alcista a bajista
            elif trend_dir == -1 and trend_changed and ema_filter_ok:
                df.loc[i, 'signal_supertrend'] = -1

                # Calcular confianza
                distance = abs(price - supertrend_value) / supertrend_value
                distance_confidence = min(distance * 100, 0.3)

                recent_momentum = (df['close'].iloc[i] - df['close'].iloc[i-10]) / df['close'].iloc[i-10]
                momentum_confidence = min(abs(recent_momentum) * 10, 0.4)

                base_confidence = 0.5
                confidence = base_confidence + distance_confidence + momentum_confidence

                df.loc[i, 'confidence_supertrend'] = min(max(confidence, 0.4), 0.95)

            # === MANTENER POSICIÓN (opcional - generar señal de continuación) ===
            # Si ya estamos en tendencia y queremos mantener
            # (esto es útil para estrategias de trailing stop)
            elif not trend_changed:
                # Mantener señal anterior pero con confianza reducida
                if trend_dir == 1 and ema_filter_ok:
                    df.loc[i, 'signal_supertrend'] = 1
                    df.loc[i, 'confidence_supertrend'] = 0.3  # Confianza baja para continuación
                elif trend_dir == -1 and ema_filter_ok:
                    df.loc[i, 'signal_supertrend'] = -1
                    df.loc[i, 'confidence_supertrend'] = 0.3

        return df

    def get_current_signal(self, df: pd.DataFrame) -> Dict:
        """
        Obtiene la señal actual de SuperTrend

        Returns:
            Dict con información de la señal
        """
        if len(df) == 0:
            return {'signal': 0, 'confidence': 0.0, 'reason': 'No data'}

        df_with_signals = self.generate_signals(df)
        last_idx = len(df_with_signals) - 1

        signal = df_with_signals.loc[last_idx, 'signal_supertrend']
        confidence = df_with_signals.loc[last_idx, 'confidence_supertrend']

        price = df_with_signals.loc[last_idx, 'close']
        supertrend_value = df_with_signals.loc[last_idx, 'supertrend']
        trend_dir = df_with_signals.loc[last_idx, 'trend_direction']
        trend_changed = df_with_signals.loc[last_idx, 'trend_changed']

        # Determinar estado
        if trend_dir == 1:
            trend_state = "BULLISH (price above SuperTrend)"
        else:
            trend_state = "BEARISH (price below SuperTrend)"

        # Calcular distancia al SuperTrend (actúa como stop loss dinámico)
        distance_to_st = abs(price - supertrend_value)
        distance_pct = (distance_to_st / price) * 100

        # Generar razón
        if signal == 1 and trend_changed:
            reason = f"SuperTrend LONG - Trend reversal to bullish, ST={supertrend_value:.2f}"
        elif signal == -1 and trend_changed:
            reason = f"SuperTrend SHORT - Trend reversal to bearish, ST={supertrend_value:.2f}"
        elif signal == 1:
            reason = f"SuperTrend HOLD LONG - {trend_state}, distance to ST: {distance_pct:.2f}%"
        elif signal == -1:
            reason = f"SuperTrend HOLD SHORT - {trend_state}, distance to ST: {distance_pct:.2f}%"
        else:
            reason = f"No signal - {trend_state}"

        return {
            'signal': signal,
            'confidence': confidence,
            'reason': reason,
            'price': price,
            'supertrend': supertrend_value,
            'trend_direction': 'BULLISH' if trend_dir == 1 else 'BEARISH',
            'trend_changed': trend_changed,
            'distance_to_st': distance_to_st,
            'distance_pct': distance_pct
        }

    def __repr__(self):
        return f"SuperTrendStrategy(ATR_period={self.atr_period}, multiplier={self.atr_multiplier})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    print("="*70)
    print("SUPERTREND STRATEGY - Test")
    print("="*70)

    # Generar datos de prueba con cambios de tendencia
    import pandas as pd
    import numpy as np

    np.random.seed(42)
    n = 500

    # Crear tendencias alternadas
    prices = []
    base = 18000
    for i in range(n):
        if i < 150:
            # Tendencia alcista
            base += np.random.normal(2, 10)
        elif i < 300:
            # Tendencia bajista
            base += np.random.normal(-2, 10)
        else:
            # Tendencia alcista nuevamente
            base += np.random.normal(1.5, 10)
        prices.append(base)

    prices = np.array(prices)

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='5min'),
        'open': prices,
        'high': prices + np.abs(np.random.normal(0, 15, n)),
        'low': prices - np.abs(np.random.normal(0, 15, n)),
        'close': prices + np.random.normal(0, 10, n),
        'volume': np.random.randint(100, 1000, n)
    })

    # Crear estrategia
    strategy = SuperTrendStrategy(atr_period=10, atr_multiplier=3.0)

    # Generar señales
    df_with_signals = strategy.generate_signals(df)

    # Contar cambios de tendencia
    trend_changes = df_with_signals['trend_changed'].sum()
    long_signals = ((df_with_signals['signal_supertrend'] == 1) &
                    (df_with_signals['trend_changed'] == True)).sum()
    short_signals = ((df_with_signals['signal_supertrend'] == -1) &
                     (df_with_signals['trend_changed'] == True)).sum()

    print(f"\n📊 Señales generadas:")
    print(f"   Trend changes: {trend_changes}")
    print(f"   LONG entries:  {long_signals}")
    print(f"   SHORT entries: {short_signals}")

    # Obtener señal actual
    current_signal = strategy.get_current_signal(df)
    print(f"\n🎯 Señal actual:")
    print(f"   Signal: {current_signal['signal']}")
    print(f"   Confidence: {current_signal['confidence']:.2%}")
    print(f"   Reason: {current_signal['reason']}")
    print(f"   Price: {current_signal['price']:.2f}")
    print(f"   SuperTrend: {current_signal['supertrend']:.2f}")
    print(f"   Trend: {current_signal['trend_direction']}")
    print(f"   Distance to ST: {current_signal['distance_pct']:.2f}%")

    print("\n✅ Test completado")
    print("="*70)
