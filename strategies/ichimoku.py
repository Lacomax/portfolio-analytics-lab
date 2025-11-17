#!/usr/bin/env python3
"""
ICHIMOKU CLOUD STRATEGY
========================
Sistema completo de trading japonés Ichimoku Kinko Hyo ("gráfico de equilibrio de un vistazo")

Componentes:
1. Tenkan-sen (Línea de Conversión) - Media de 9 períodos
2. Kijun-sen (Línea Base) - Media de 26 períodos
3. Senkou Span A (Leading Span A) - Media de Tenkan y Kijun, desplazada 26 adelante
4. Senkou Span B (Leading Span B) - Media de 52 períodos, desplazada 26 adelante
5. Chikou Span (Lagging Span) - Precio de cierre, desplazado 26 atrás

Kumo (La Nube) = Espacio entre Senkou Span A y B

Señales LONG:
- Precio > Kumo (nube)
- Tenkan > Kijun
- Chikou > precio de hace 26 períodos
- Tenkan cruza Kijun hacia arriba (señal fuerte)

Señales SHORT:
- Precio < Kumo (nube)
- Tenkan < Kijun
- Chikou < precio de hace 26 períodos
- Tenkan cruza Kijun hacia abajo (señal fuerte)
"""

import pandas as pd
import numpy as np
from typing import Dict, Tuple


class IchimokuStrategy:
    """
    Estrategia Ichimoku Cloud - Sistema completo de trading japonés

    Ideal para:
    - Identificar tendencias fuertes
    - Niveles de soporte/resistencia dinámicos
    - Timeframes de 5min a 1hora
    """

    def __init__(self,
                 tenkan_period: int = 9,
                 kijun_period: int = 26,
                 senkou_b_period: int = 52,
                 displacement: int = 26):
        """
        Inicializa estrategia Ichimoku

        Args:
            tenkan_period: Período para Tenkan-sen (línea de conversión)
            kijun_period: Período para Kijun-sen (línea base)
            senkou_b_period: Período para Senkou Span B
            displacement: Desplazamiento para Senkou Spans y Chikou
        """
        self.tenkan_period = tenkan_period
        self.kijun_period = kijun_period
        self.senkou_b_period = senkou_b_period
        self.displacement = displacement

        self.name = "Ichimoku"

    def calculate_ichimoku_components(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Calcula todos los componentes de Ichimoku

        Args:
            df: DataFrame con OHLC data

        Returns:
            DataFrame con componentes de Ichimoku añadidos
        """
        df = df.copy()

        # 1. Tenkan-sen (Línea de Conversión)
        # (highest high + lowest low) / 2 en período de 9
        high_tenkan = df['high'].rolling(window=self.tenkan_period).max()
        low_tenkan = df['low'].rolling(window=self.tenkan_period).min()
        df['tenkan_sen'] = (high_tenkan + low_tenkan) / 2

        # 2. Kijun-sen (Línea Base)
        # (highest high + lowest low) / 2 en período de 26
        high_kijun = df['high'].rolling(window=self.kijun_period).max()
        low_kijun = df['low'].rolling(window=self.kijun_period).min()
        df['kijun_sen'] = (high_kijun + low_kijun) / 2

        # 3. Senkou Span A (Leading Span A)
        # (Tenkan + Kijun) / 2, desplazado 26 adelante
        df['senkou_span_a'] = ((df['tenkan_sen'] + df['kijun_sen']) / 2).shift(self.displacement)

        # 4. Senkou Span B (Leading Span B)
        # (highest high + lowest low) / 2 en 52 períodos, desplazado 26 adelante
        high_senkou = df['high'].rolling(window=self.senkou_b_period).max()
        low_senkou = df['low'].rolling(window=self.senkou_b_period).min()
        df['senkou_span_b'] = ((high_senkou + low_senkou) / 2).shift(self.displacement)

        # 5. Chikou Span (Lagging Span)
        # Precio de cierre, desplazado 26 atrás
        df['chikou_span'] = df['close'].shift(-self.displacement)

        # Calcular Kumo (la nube)
        df['kumo_top'] = df[['senkou_span_a', 'senkou_span_b']].max(axis=1)
        df['kumo_bottom'] = df[['senkou_span_a', 'senkou_span_b']].min(axis=1)

        # Identificar color de la nube
        df['kumo_bullish'] = (df['senkou_span_a'] > df['senkou_span_b']).astype(int)

        return df

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Genera señales de trading basadas en Ichimoku

        Args:
            df: DataFrame con OHLC data

        Returns:
            DataFrame con señales de Ichimoku
        """
        df = df.copy()

        # Inicializar columnas de señales
        df['signal_ichimoku'] = 0
        df['confidence_ichimoku'] = 0.0

        # Calcular componentes de Ichimoku
        df = self.calculate_ichimoku_components(df)

        # Detectar cruces de Tenkan/Kijun
        df['tk_cross_up'] = ((df['tenkan_sen'] > df['kijun_sen']) &
                             (df['tenkan_sen'].shift(1) <= df['kijun_sen'].shift(1)))
        df['tk_cross_down'] = ((df['tenkan_sen'] < df['kijun_sen']) &
                               (df['tenkan_sen'].shift(1) >= df['kijun_sen'].shift(1)))

        # Generar señales
        for i in range(self.senkou_b_period + self.displacement, len(df)):
            # Saltar si faltan datos
            if (pd.isna(df.loc[i, 'tenkan_sen']) or
                pd.isna(df.loc[i, 'kijun_sen']) or
                pd.isna(df.loc[i, 'kumo_top'])):
                continue

            price = df.loc[i, 'close']
            tenkan = df.loc[i, 'tenkan_sen']
            kijun = df.loc[i, 'kijun_sen']
            kumo_top = df.loc[i, 'kumo_top']
            kumo_bottom = df.loc[i, 'kumo_bottom']

            # Chikou (si está disponible)
            chikou_idx = i - self.displacement
            if chikou_idx >= 0 and chikou_idx < len(df):
                chikou = df.loc[chikou_idx, 'close']
                chikou_price = df.loc[i, 'close']
            else:
                chikou = None
                chikou_price = None

            # === SEÑAL LONG ===
            # Condiciones (al menos 3 de 4):
            # 1. Precio > Kumo (encima de la nube)
            # 2. Tenkan > Kijun (línea de conversión sobre línea base)
            # 3. Chikou > precio de hace 26 períodos
            # 4. Kumo es alcista (Senkou A > Senkou B)

            conditions_long = []

            # 1. Precio sobre la nube
            price_above_kumo = price > kumo_top
            conditions_long.append(price_above_kumo)

            # 2. Tenkan sobre Kijun
            tenkan_above_kijun = tenkan > kijun
            conditions_long.append(tenkan_above_kijun)

            # 3. Chikou sobre precio de hace 26
            if chikou is not None and chikou_price is not None:
                chikou_bullish = chikou > chikou_price
                conditions_long.append(chikou_bullish)

            # 4. Kumo alcista
            kumo_is_bullish = df.loc[i, 'kumo_bullish'] == 1
            conditions_long.append(kumo_is_bullish)

            # Señal fuerte si hay cruce de Tenkan/Kijun
            tk_cross_bullish = df.loc[i, 'tk_cross_up']

            # Generar señal LONG si al menos 3 condiciones se cumplen
            conditions_met = sum(conditions_long)

            if conditions_met >= 3 or (tk_cross_bullish and conditions_met >= 2):
                df.loc[i, 'signal_ichimoku'] = 1

                # Confianza basada en número de condiciones cumplidas
                base_confidence = conditions_met / 4.0
                cross_bonus = 0.2 if tk_cross_bullish else 0
                distance_from_kumo = (price - kumo_top) / kumo_top if kumo_top > 0 else 0
                distance_bonus = min(abs(distance_from_kumo) * 10, 0.2)

                confidence = min(base_confidence + cross_bonus + distance_bonus, 0.95)
                df.loc[i, 'confidence_ichimoku'] = max(confidence, 0.3)

            # === SEÑAL SHORT ===
            # Condiciones (al menos 3 de 4):
            # 1. Precio < Kumo (debajo de la nube)
            # 2. Tenkan < Kijun
            # 3. Chikou < precio de hace 26 períodos
            # 4. Kumo es bajista (Senkou A < Senkou B)

            conditions_short = []

            # 1. Precio debajo de la nube
            price_below_kumo = price < kumo_bottom
            conditions_short.append(price_below_kumo)

            # 2. Tenkan debajo de Kijun
            tenkan_below_kijun = tenkan < kijun
            conditions_short.append(tenkan_below_kijun)

            # 3. Chikou debajo de precio de hace 26
            if chikou is not None and chikou_price is not None:
                chikou_bearish = chikou < chikou_price
                conditions_short.append(chikou_bearish)

            # 4. Kumo bajista
            kumo_is_bearish = df.loc[i, 'kumo_bullish'] == 0
            conditions_short.append(kumo_is_bearish)

            # Señal fuerte si hay cruce de Tenkan/Kijun
            tk_cross_bearish = df.loc[i, 'tk_cross_down']

            # Generar señal SHORT si al menos 3 condiciones se cumplen
            conditions_met = sum(conditions_short)

            if conditions_met >= 3 or (tk_cross_bearish and conditions_met >= 2):
                df.loc[i, 'signal_ichimoku'] = -1

                # Confianza basada en número de condiciones cumplidas
                base_confidence = conditions_met / 4.0
                cross_bonus = 0.2 if tk_cross_bearish else 0
                distance_from_kumo = (kumo_bottom - price) / kumo_bottom if kumo_bottom > 0 else 0
                distance_bonus = min(abs(distance_from_kumo) * 10, 0.2)

                confidence = min(base_confidence + cross_bonus + distance_bonus, 0.95)
                df.loc[i, 'confidence_ichimoku'] = max(confidence, 0.3)

        return df

    def get_current_signal(self, df: pd.DataFrame) -> Dict:
        """
        Obtiene la señal actual de Ichimoku

        Returns:
            Dict con información de la señal
        """
        if len(df) == 0:
            return {'signal': 0, 'confidence': 0.0, 'reason': 'No data'}

        df_with_signals = self.generate_signals(df)
        last_idx = len(df_with_signals) - 1

        signal = df_with_signals.loc[last_idx, 'signal_ichimoku']
        confidence = df_with_signals.loc[last_idx, 'confidence_ichimoku']

        # Información adicional
        price = df_with_signals.loc[last_idx, 'close']
        tenkan = df_with_signals.loc[last_idx, 'tenkan_sen']
        kijun = df_with_signals.loc[last_idx, 'kijun_sen']
        kumo_top = df_with_signals.loc[last_idx, 'kumo_top']
        kumo_bottom = df_with_signals.loc[last_idx, 'kumo_bottom']

        # Determinar posición respecto a la nube
        if pd.notna(kumo_top) and pd.notna(kumo_bottom):
            if price > kumo_top:
                cloud_position = "ABOVE cloud (bullish)"
            elif price < kumo_bottom:
                cloud_position = "BELOW cloud (bearish)"
            else:
                cloud_position = "INSIDE cloud (neutral)"
        else:
            cloud_position = "Unknown"

        # Generar razón
        if signal == 1:
            reason = f"Ichimoku LONG - {cloud_position}, TK cross: {df_with_signals.loc[last_idx, 'tk_cross_up']}"
        elif signal == -1:
            reason = f"Ichimoku SHORT - {cloud_position}, TK cross: {df_with_signals.loc[last_idx, 'tk_cross_down']}"
        else:
            reason = f"No signal - {cloud_position}"

        return {
            'signal': signal,
            'confidence': confidence,
            'reason': reason,
            'price': price,
            'tenkan_sen': tenkan,
            'kijun_sen': kijun,
            'kumo_top': kumo_top,
            'kumo_bottom': kumo_bottom,
            'cloud_position': cloud_position
        }

    def __repr__(self):
        return f"IchimokuStrategy(Tenkan={self.tenkan_period}, Kijun={self.kijun_period}, Senkou_B={self.senkou_b_period})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    print("="*70)
    print("ICHIMOKU CLOUD STRATEGY - Test")
    print("="*70)

    # Generar datos de prueba con tendencia
    import pandas as pd
    import numpy as np

    np.random.seed(42)
    n = 300

    # Tendencia alcista
    trend = np.linspace(18000, 18800, n)
    noise = np.random.normal(0, 30, n)
    prices = trend + noise

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='5min'),
        'open': prices,
        'high': prices + np.abs(np.random.normal(0, 15, n)),
        'low': prices - np.abs(np.random.normal(0, 15, n)),
        'close': prices + np.random.normal(0, 10, n),
        'volume': np.random.randint(100, 1000, n)
    })

    # Crear estrategia
    strategy = IchimokuStrategy()

    # Generar señales
    df_with_signals = strategy.generate_signals(df)

    # Contar señales
    long_signals = (df_with_signals['signal_ichimoku'] == 1).sum()
    short_signals = (df_with_signals['signal_ichimoku'] == -1).sum()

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
    print(f"   Price: {current_signal['price']:.2f}")
    print(f"   Tenkan-sen: {current_signal['tenkan_sen']:.2f}")
    print(f"   Kijun-sen: {current_signal['kijun_sen']:.2f}")
    print(f"   Cloud Position: {current_signal['cloud_position']}")

    print("\n✅ Test completado")
    print("="*70)
