#!/usr/bin/env python3
"""
ADX TREND STRATEGY
==================
Utiliza el ADX (Average Directional Index) para identificar tendencias fuertes.

Componentes:
1. ADX - Fuerza de la tendencia (0-100)
2. +DI (Plus Directional Indicator) - Dirección alcista
3. -DI (Minus Directional Indicator) - Dirección bajista

Interpretación ADX:
- ADX < 20: Sin tendencia, mercado lateral
- ADX 20-25: Tendencia débil
- ADX 25-50: Tendencia fuerte
- ADX > 50: Tendencia muy fuerte
- ADX > 75: Tendencia extremadamente fuerte

Señales LONG:
- ADX > 25 (tendencia fuerte)
- +DI > -DI (dirección alcista)
- +DI cruza -DI hacia arriba (señal de entrada)
- Precio > EMA 50 (filtro adicional)

Señales SHORT:
- ADX > 25 (tendencia fuerte)
- -DI > +DI (dirección bajista)
- -DI cruza +DI hacia arriba (señal de entrada)
- Precio < EMA 50 (filtro adicional)

Esta estrategia es excelente para:
- Evitar operar en mercados laterales
- Capturar tendencias fuertes
- Filtrar señales de baja calidad
"""

import pandas as pd
import numpy as np
from typing import Dict, Tuple


class ADXTrendStrategy:
    """
    Estrategia ADX Trend - Identificación de tendencias fuertes

    Ideal para:
    - Mercados con tendencias claras
    - Evitar whipsaws en laterales
    - Timeframes de 5min a 1hora
    """

    def __init__(self,
                 adx_period: int = 14,
                 di_period: int = 14,
                 adx_threshold: int = 25,
                 ema_filter_period: int = 50,
                 use_ema_filter: bool = True):
        """
        Inicializa estrategia ADX Trend

        Args:
            adx_period: Período para calcular ADX
            di_period: Período para +DI y -DI
            adx_threshold: Threshold para considerar tendencia fuerte (típicamente 20-30)
            ema_filter_period: Período EMA para filtro de tendencia
            use_ema_filter: Si True, usa EMA como filtro adicional
        """
        self.adx_period = adx_period
        self.di_period = di_period
        self.adx_threshold = adx_threshold
        self.ema_filter_period = ema_filter_period
        self.use_ema_filter = use_ema_filter

        self.name = "ADX_Trend"

    def calculate_atr(self, df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Calcula Average True Range"""
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())

        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(period).mean()
        return atr

    def calculate_adx_components(self, df: pd.DataFrame) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """
        Calcula ADX, +DI y -DI

        Returns:
            (adx, plus_di, minus_di)
        """
        df = df.copy()

        # Calcular movimientos direccionales
        high_diff = df['high'].diff()
        low_diff = -df['low'].diff()

        # +DM (Plus Directional Movement)
        plus_dm = pd.Series([0.0] * len(df), index=df.index)
        minus_dm = pd.Series([0.0] * len(df), index=df.index)

        for i in range(1, len(df)):
            hd = high_diff.iloc[i]
            ld = low_diff.iloc[i]

            if hd > ld and hd > 0:
                plus_dm.iloc[i] = hd
            elif ld > hd and ld > 0:
                minus_dm.iloc[i] = ld

        # Suavizar DM usando EMA
        plus_dm_smooth = plus_dm.ewm(span=self.di_period, adjust=False).mean()
        minus_dm_smooth = minus_dm.ewm(span=self.di_period, adjust=False).mean()

        # Calcular ATR
        atr = self.calculate_atr(df, self.di_period)

        # Calcular +DI y -DI
        plus_di = 100 * (plus_dm_smooth / atr)
        minus_di = 100 * (minus_dm_smooth / atr)

        # Calcular DX (Directional Index)
        dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)
        dx = dx.replace([np.inf, -np.inf], 0).fillna(0)

        # Calcular ADX (suavizado de DX)
        adx = dx.ewm(span=self.adx_period, adjust=False).mean()

        return adx, plus_di, minus_di

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Genera señales de trading basadas en ADX

        Args:
            df: DataFrame con OHLC data

        Returns:
            DataFrame con señales ADX
        """
        df = df.copy()

        # Inicializar columnas de señales
        df['signal_adx'] = 0
        df['confidence_adx'] = 0.0

        # Calcular ADX y DI
        df['adx'], df['plus_di'], df['minus_di'] = self.calculate_adx_components(df)

        # EMA filter (opcional)
        if self.use_ema_filter:
            df['ema_filter'] = df['close'].ewm(span=self.ema_filter_period, adjust=False).mean()

        # Detectar cruces de +DI y -DI
        df['di_cross_up'] = ((df['plus_di'] > df['minus_di']) &
                             (df['plus_di'].shift(1) <= df['minus_di'].shift(1)))
        df['di_cross_down'] = ((df['plus_di'] < df['minus_di']) &
                               (df['plus_di'].shift(1) >= df['minus_di'].shift(1)))

        # Generar señales
        for i in range(max(self.adx_period, self.ema_filter_period) + 1, len(df)):
            # Saltar si faltan datos
            if pd.isna(df.loc[i, 'adx']) or pd.isna(df.loc[i, 'plus_di']) or pd.isna(df.loc[i, 'minus_di']):
                continue

            adx = df.loc[i, 'adx']
            plus_di = df.loc[i, 'plus_di']
            minus_di = df.loc[i, 'minus_di']
            price = df.loc[i, 'close']

            # Verificar filtro EMA
            ema_filter_long = True
            ema_filter_short = True
            if self.use_ema_filter and not pd.isna(df.loc[i, 'ema_filter']):
                ema = df.loc[i, 'ema_filter']
                ema_filter_long = price > ema
                ema_filter_short = price < ema

            # === SEÑAL LONG ===
            # Condiciones:
            # 1. ADX > threshold (tendencia fuerte)
            # 2. +DI > -DI (dirección alcista)
            # 3. Opcionalmente: cruce de +DI sobre -DI
            # 4. Opcionalmente: precio > EMA

            trend_strong = adx > self.adx_threshold
            direction_bullish = plus_di > minus_di
            di_cross_bullish = df.loc[i, 'di_cross_up']

            if trend_strong and direction_bullish and ema_filter_long:
                df.loc[i, 'signal_adx'] = 1

                # Calcular confianza basada en:
                # - Fuerza del ADX
                # - Separación entre +DI y -DI
                # - Si hay cruce de DI

                # Normalizar ADX (0-100 -> 0-1)
                adx_strength = min(adx / 75, 1.0)  # 75 es muy fuerte

                # Separación DI
                di_separation = abs(plus_di - minus_di)
                di_strength = min(di_separation / 50, 1.0)  # 50 es separación muy grande

                # Bonus por cruce
                cross_bonus = 0.2 if di_cross_bullish else 0

                confidence = (0.4 * adx_strength + 0.4 * di_strength + cross_bonus)
                df.loc[i, 'confidence_adx'] = min(max(confidence, 0.3), 0.95)

            # === SEÑAL SHORT ===
            # Condiciones:
            # 1. ADX > threshold (tendencia fuerte)
            # 2. -DI > +DI (dirección bajista)
            # 3. Opcionalmente: cruce de -DI sobre +DI
            # 4. Opcionalmente: precio < EMA

            direction_bearish = minus_di > plus_di
            di_cross_bearish = df.loc[i, 'di_cross_down']

            if trend_strong and direction_bearish and ema_filter_short:
                df.loc[i, 'signal_adx'] = -1

                # Calcular confianza
                adx_strength = min(adx / 75, 1.0)
                di_separation = abs(plus_di - minus_di)
                di_strength = min(di_separation / 50, 1.0)
                cross_bonus = 0.2 if di_cross_bearish else 0

                confidence = (0.4 * adx_strength + 0.4 * di_strength + cross_bonus)
                df.loc[i, 'confidence_adx'] = min(max(confidence, 0.3), 0.95)

        return df

    def get_current_signal(self, df: pd.DataFrame) -> Dict:
        """
        Obtiene la señal actual de ADX

        Returns:
            Dict con información de la señal
        """
        if len(df) == 0:
            return {'signal': 0, 'confidence': 0.0, 'reason': 'No data'}

        df_with_signals = self.generate_signals(df)
        last_idx = len(df_with_signals) - 1

        signal = df_with_signals.loc[last_idx, 'signal_adx']
        confidence = df_with_signals.loc[last_idx, 'confidence_adx']

        adx = df_with_signals.loc[last_idx, 'adx']
        plus_di = df_with_signals.loc[last_idx, 'plus_di']
        minus_di = df_with_signals.loc[last_idx, 'minus_di']

        # Interpretar fuerza de la tendencia
        if adx < 20:
            trend_strength = "NO TREND (lateral)"
        elif adx < 25:
            trend_strength = "WEAK trend"
        elif adx < 50:
            trend_strength = "STRONG trend"
        elif adx < 75:
            trend_strength = "VERY STRONG trend"
        else:
            trend_strength = "EXTREMELY STRONG trend"

        # Generar razón
        if signal == 1:
            reason = f"ADX LONG - {trend_strength}, +DI={plus_di:.1f} > -DI={minus_di:.1f}"
        elif signal == -1:
            reason = f"ADX SHORT - {trend_strength}, -DI={minus_di:.1f} > +DI={plus_di:.1f}"
        else:
            if adx < self.adx_threshold:
                reason = f"No signal - ADX too low ({adx:.1f} < {self.adx_threshold}), market is lateral"
            else:
                reason = f"No signal - {trend_strength}, waiting for DI cross"

        return {
            'signal': signal,
            'confidence': confidence,
            'reason': reason,
            'adx': adx,
            'plus_di': plus_di,
            'minus_di': minus_di,
            'trend_strength': trend_strength
        }

    def __repr__(self):
        return f"ADXTrendStrategy(ADX_period={self.adx_period}, threshold={self.adx_threshold})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    print("="*70)
    print("ADX TREND STRATEGY - Test")
    print("="*70)

    # Generar datos de prueba con tendencia fuerte
    import pandas as pd
    import numpy as np

    np.random.seed(42)
    n = 500

    # Tendencia fuerte alcista
    trend = np.linspace(18000, 18800, n)
    noise = np.random.normal(0, 20, n)
    prices = trend + noise

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='1min'),
        'open': prices,
        'high': prices + np.abs(np.random.normal(0, 15, n)),
        'low': prices - np.abs(np.random.normal(0, 15, n)),
        'close': prices + np.random.normal(0, 10, n),
        'volume': np.random.randint(100, 1000, n)
    })

    # Crear estrategia
    strategy = ADXTrendStrategy()

    # Generar señales
    df_with_signals = strategy.generate_signals(df)

    # Contar señales
    long_signals = (df_with_signals['signal_adx'] == 1).sum()
    short_signals = (df_with_signals['signal_adx'] == -1).sum()

    print(f"\n📊 Señales generadas:")
    print(f"   LONG:  {long_signals}")
    print(f"   SHORT: {short_signals}")
    print(f"   Total: {long_signals + short_signals}")

    # Mostrar estadísticas de ADX
    avg_adx = df_with_signals['adx'].mean()
    max_adx = df_with_signals['adx'].max()
    print(f"\n📈 Estadísticas ADX:")
    print(f"   Average: {avg_adx:.1f}")
    print(f"   Maximum: {max_adx:.1f}")

    # Obtener señal actual
    current_signal = strategy.get_current_signal(df)
    print(f"\n🎯 Señal actual:")
    print(f"   Signal: {current_signal['signal']}")
    print(f"   Confidence: {current_signal['confidence']:.2%}")
    print(f"   Reason: {current_signal['reason']}")
    print(f"   ADX: {current_signal['adx']:.1f}")
    print(f"   +DI: {current_signal['plus_di']:.1f}")
    print(f"   -DI: {current_signal['minus_di']:.1f}")
    print(f"   Trend Strength: {current_signal['trend_strength']}")

    print("\n✅ Test completado")
    print("="*70)
