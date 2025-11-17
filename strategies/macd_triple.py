#!/usr/bin/env python3
"""
MACD TRIPLE STRATEGY (LINDA RASCHKE OPTIMIZED)
===============================================
Combina tres indicadores poderosos con parámetros optimizados para intraday DAX:
1. MACD (Linda Raschke 3-10-16) - Momentum y cruces más sensibles
2. RSI - Sobrecompra/sobreventa
3. Stochastic - Confirmación adicional

Esta estrategia busca convergencia de señales para alta probabilidad.

PARÁMETROS OPTIMIZADOS (basado en research 2024-2025):
- MACD: 3-10-16 (Linda Raschke) en lugar de estándar 12-26-9
  * Más sensible para intraday
  * Detecta cambios más rápido
  * Reduce falsas señales
- Stochastic: 20/80 thresholds (más conservador que 30/70)

Lógica LONG:
- MACD cruza hacia arriba la línea de señal
- RSI < 55 (no sobrecomprado)
- Stochastic < 20 (zona de sobreventa conservadora)
- Precio por encima de EMA 50

Lógica SHORT:
- MACD cruza hacia abajo la línea de señal
- RSI > 45 (no sobrevendido)
- Stochastic > 80 (zona de sobrecompra conservadora)
- Precio por debajo de EMA 50

Fuentes:
- Linda Raschke MACD settings (industry standard for intraday)
- 2024-2025 DAX trading research
"""

import pandas as pd
import numpy as np
from typing import Dict, Tuple


class MACDTripleStrategy:
    """
    Estrategia MACD Triple - Combinación de MACD + RSI + Stochastic

    Esta estrategia es ideal para:
    - Mercados con tendencia clara
    - Timeframes de 1min a 15min
    - Alta volatilidad intradía
    """

    def __init__(self,
                 macd_fast: int = 3,          # Linda Raschke optimized (was 12)
                 macd_slow: int = 10,         # Linda Raschke optimized (was 26)
                 macd_signal: int = 16,       # Linda Raschke optimized (was 9)
                 rsi_period: int = 14,
                 rsi_long_threshold: int = 55,
                 rsi_short_threshold: int = 45,
                 stoch_period: int = 14,
                 stoch_smooth_k: int = 3,
                 stoch_smooth_d: int = 3,
                 stoch_long_threshold: int = 20,    # More conservative (was 40)
                 stoch_short_threshold: int = 80,   # More conservative (was 60)
                 ema_filter_period: int = 50):
        """
        Inicializa la estrategia MACD Triple con parámetros optimizados Linda Raschke

        Args:
            macd_fast: Período EMA rápida para MACD (default: 3, Linda Raschke)
            macd_slow: Período EMA lenta para MACD (default: 10, Linda Raschke)
            macd_signal: Período de línea de señal (default: 16, Linda Raschke)
            rsi_period: Período para RSI (default: 14)
            rsi_long_threshold: RSI debe estar debajo para LONG (default: 55)
            rsi_short_threshold: RSI debe estar arriba para SHORT (default: 45)
            stoch_period: Período para Stochastic (default: 14)
            stoch_smooth_k: Suavizado de %K (default: 3)
            stoch_smooth_d: Suavizado de %D (default: 3)
            stoch_long_threshold: Stochastic debajo para LONG (default: 20, conservador)
            stoch_short_threshold: Stochastic arriba para SHORT (default: 80, conservador)
            ema_filter_period: EMA para filtro de tendencia (default: 50)

        Nota: Parámetros basados en research 2024-2025 y Linda Raschke settings
        """
        self.macd_fast = macd_fast
        self.macd_slow = macd_slow
        self.macd_signal = macd_signal
        self.rsi_period = rsi_period
        self.rsi_long_threshold = rsi_long_threshold
        self.rsi_short_threshold = rsi_short_threshold
        self.stoch_period = stoch_period
        self.stoch_smooth_k = stoch_smooth_k
        self.stoch_smooth_d = stoch_smooth_d
        self.stoch_long_threshold = stoch_long_threshold
        self.stoch_short_threshold = stoch_short_threshold
        self.ema_filter_period = ema_filter_period

        self.name = "MACD_Triple"

    def calculate_macd(self, prices: pd.Series) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Calcula MACD, señal e histograma"""
        ema_fast = prices.ewm(span=self.macd_fast, adjust=False).mean()
        ema_slow = prices.ewm(span=self.macd_slow, adjust=False).mean()

        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=self.macd_signal, adjust=False).mean()
        histogram = macd_line - signal_line

        return macd_line, signal_line, histogram

    def calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        """Calcula RSI"""
        deltas = prices.diff()
        gains = deltas.where(deltas > 0, 0).rolling(period).mean()
        losses = -deltas.where(deltas < 0, 0).rolling(period).mean()

        rs = gains / losses.replace(0, 0.0001)
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50)

    def calculate_stochastic(self, df: pd.DataFrame) -> Tuple[pd.Series, pd.Series]:
        """
        Calcula Stochastic Oscillator

        Returns:
            %K, %D
        """
        # Calcular %K raw
        lowest_low = df['low'].rolling(window=self.stoch_period).min()
        highest_high = df['high'].rolling(window=self.stoch_period).max()

        k_raw = 100 * (df['close'] - lowest_low) / (highest_high - lowest_low)

        # Suavizar %K
        k_smooth = k_raw.rolling(window=self.stoch_smooth_k).mean()

        # Calcular %D (promedio de %K)
        d_smooth = k_smooth.rolling(window=self.stoch_smooth_d).mean()

        return k_smooth, d_smooth

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Genera señales de trading basadas en MACD + RSI + Stochastic

        Args:
            df: DataFrame con columnas ['time', 'open', 'high', 'low', 'close', 'volume']

        Returns:
            DataFrame con columnas adicionales de señales
        """
        df = df.copy()

        # Inicializar columnas de señales
        df['signal_macd_triple'] = 0
        df['confidence_macd_triple'] = 0.0

        # Calcular indicadores
        df['macd'], df['macd_signal'], df['macd_hist'] = self.calculate_macd(df['close'])
        df['rsi'] = self.calculate_rsi(df['close'], self.rsi_period)
        df['stoch_k'], df['stoch_d'] = self.calculate_stochastic(df)
        df['ema_filter'] = df['close'].ewm(span=self.ema_filter_period, adjust=False).mean()

        # Detectar cruces de MACD
        df['macd_cross_up'] = ((df['macd'] > df['macd_signal']) &
                                (df['macd'].shift(1) <= df['macd_signal'].shift(1)))
        df['macd_cross_down'] = ((df['macd'] < df['macd_signal']) &
                                  (df['macd'].shift(1) >= df['macd_signal'].shift(1)))

        # Detectar cruces de Stochastic
        df['stoch_cross_up'] = ((df['stoch_k'] > df['stoch_d']) &
                                 (df['stoch_k'].shift(1) <= df['stoch_d'].shift(1)))
        df['stoch_cross_down'] = ((df['stoch_k'] < df['stoch_d']) &
                                   (df['stoch_k'].shift(1) >= df['stoch_d'].shift(1)))

        # Generar señales
        for i in range(self.ema_filter_period, len(df)):
            # Saltar si faltan datos
            if pd.isna(df.loc[i, 'macd']) or pd.isna(df.loc[i, 'rsi']) or pd.isna(df.loc[i, 'stoch_k']):
                continue

            price = df.loc[i, 'close']
            ema = df.loc[i, 'ema_filter']
            macd = df.loc[i, 'macd']
            macd_sig = df.loc[i, 'macd_signal']
            rsi = df.loc[i, 'rsi']
            stoch_k = df.loc[i, 'stoch_k']
            stoch_d = df.loc[i, 'stoch_d']

            # === SEÑAL LONG ===
            # Condiciones:
            # 1. MACD cruza hacia arriba o MACD > señal
            # 2. RSI < threshold (no sobrecomprado)
            # 3. Stochastic < threshold (zona baja)
            # 4. Precio > EMA (filtro de tendencia)

            macd_bullish = df.loc[i, 'macd_cross_up'] or (macd > macd_sig and df.loc[i, 'macd_hist'] > 0)
            rsi_ok_long = rsi < self.rsi_long_threshold
            stoch_ok_long = stoch_k < self.stoch_long_threshold
            trend_filter_long = price > ema

            if macd_bullish and rsi_ok_long and stoch_ok_long and trend_filter_long:
                df.loc[i, 'signal_macd_triple'] = 1

                # Calcular confianza basada en convergencia
                # Más confianza si todos los indicadores están muy alineados
                macd_strength = min(abs(macd - macd_sig) / abs(macd_sig + 0.0001), 1.0)
                rsi_strength = (self.rsi_long_threshold - rsi) / self.rsi_long_threshold
                stoch_strength = (self.stoch_long_threshold - stoch_k) / self.stoch_long_threshold

                confidence = (0.4 * macd_strength + 0.3 * rsi_strength + 0.3 * stoch_strength)
                df.loc[i, 'confidence_macd_triple'] = min(max(confidence, 0.3), 0.95)

            # === SEÑAL SHORT ===
            # Condiciones:
            # 1. MACD cruza hacia abajo o MACD < señal
            # 2. RSI > threshold (no sobrevendido)
            # 3. Stochastic > threshold (zona alta)
            # 4. Precio < EMA (filtro de tendencia)

            macd_bearish = df.loc[i, 'macd_cross_down'] or (macd < macd_sig and df.loc[i, 'macd_hist'] < 0)
            rsi_ok_short = rsi > self.rsi_short_threshold
            stoch_ok_short = stoch_k > self.stoch_short_threshold
            trend_filter_short = price < ema

            if macd_bearish and rsi_ok_short and stoch_ok_short and trend_filter_short:
                df.loc[i, 'signal_macd_triple'] = -1

                # Calcular confianza
                macd_strength = min(abs(macd - macd_sig) / abs(macd_sig + 0.0001), 1.0)
                rsi_strength = (rsi - self.rsi_short_threshold) / (100 - self.rsi_short_threshold)
                stoch_strength = (stoch_k - self.stoch_short_threshold) / (100 - self.stoch_short_threshold)

                confidence = (0.4 * macd_strength + 0.3 * rsi_strength + 0.3 * stoch_strength)
                df.loc[i, 'confidence_macd_triple'] = min(max(confidence, 0.3), 0.95)

        return df

    def get_current_signal(self, df: pd.DataFrame) -> Dict:
        """
        Obtiene la señal actual (última barra)

        Returns:
            Dict con información de la señal
        """
        if len(df) == 0:
            return {'signal': 0, 'confidence': 0.0, 'reason': 'No data'}

        df_with_signals = self.generate_signals(df)
        last_idx = len(df_with_signals) - 1

        signal = df_with_signals.loc[last_idx, 'signal_macd_triple']
        confidence = df_with_signals.loc[last_idx, 'confidence_macd_triple']

        # Generar razón
        if signal == 1:
            reason = f"MACD Triple LONG - MACD bullish, RSI={df_with_signals.loc[last_idx, 'rsi']:.1f}, Stoch={df_with_signals.loc[last_idx, 'stoch_k']:.1f}"
        elif signal == -1:
            reason = f"MACD Triple SHORT - MACD bearish, RSI={df_with_signals.loc[last_idx, 'rsi']:.1f}, Stoch={df_with_signals.loc[last_idx, 'stoch_k']:.1f}"
        else:
            reason = "No signal - waiting for convergence"

        return {
            'signal': signal,
            'confidence': confidence,
            'reason': reason,
            'macd': df_with_signals.loc[last_idx, 'macd'],
            'macd_signal': df_with_signals.loc[last_idx, 'macd_signal'],
            'rsi': df_with_signals.loc[last_idx, 'rsi'],
            'stoch_k': df_with_signals.loc[last_idx, 'stoch_k'],
            'stoch_d': df_with_signals.loc[last_idx, 'stoch_d']
        }

    def __repr__(self):
        return f"MACDTripleStrategy(MACD={self.macd_fast}/{self.macd_slow}/{self.macd_signal}, RSI={self.rsi_period}, Stoch={self.stoch_period})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    print("="*70)
    print("MACD TRIPLE STRATEGY - Test")
    print("="*70)

    # Generar datos de prueba
    import pandas as pd
    import numpy as np

    np.random.seed(42)
    n = 1000

    # Simular precios con tendencia
    trend = np.linspace(18000, 18500, n)
    noise = np.random.normal(0, 50, n)
    prices = trend + noise

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='1min'),
        'open': prices,
        'high': prices + np.abs(np.random.normal(0, 20, n)),
        'low': prices - np.abs(np.random.normal(0, 20, n)),
        'close': prices + np.random.normal(0, 10, n),
        'volume': np.random.randint(100, 1000, n)
    })

    # Crear estrategia
    strategy = MACDTripleStrategy()

    # Generar señales
    df_with_signals = strategy.generate_signals(df)

    # Contar señales
    long_signals = (df_with_signals['signal_macd_triple'] == 1).sum()
    short_signals = (df_with_signals['signal_macd_triple'] == -1).sum()

    print(f"\n📊 Señales generadas:")
    print(f"   LONG:  {long_signals}")
    print(f"   SHORT: {short_signals}")
    print(f"   Total: {long_signals + short_signals}")

    # Obtener señal actual
    current_signal = strategy.get_current_signal(df)
    print(f"\n🎯 Señal actual:")
    print(f"   Signal: {current_signal['signal']}")
    print(f"   Confidence: {current_signal['confidence']:.2%}")
    print(f"   Reason: {current_signal['reason']}")
    print(f"   MACD: {current_signal['macd']:.2f}")
    print(f"   RSI: {current_signal['rsi']:.1f}")
    print(f"   Stoch K: {current_signal['stoch_k']:.1f}")

    print("\n✅ Test completado")
    print("="*70)
