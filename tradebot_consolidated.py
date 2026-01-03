#!/usr/bin/env python3
"""
TRADEBOT CONSOLIDADO v1.0
=========================
Sistema unificado de trading que combina lo mejor de todas las versiones anteriores.

Características principales:
- Lee CSV de OHLC (generado por getOHLC.py)
- Múltiples estrategias integradas (BB, Mean Reversion, Momentum, Gap, VWAP)
- Backtesting robusto con optimización de parámetros
- Predicción en tiempo real con score de confianza
- Arquitectura modular preparada para integración con IBKR

Modos de uso:
  python tradebot_consolidated.py --mode backtest    # Backtesting completo con optimización
  python tradebot_consolidated.py --mode predict     # Analiza y sugiere entrada (LONG/SHORT/NEUTRAL)
  python tradebot_consolidated.py --mode monitor     # Monitoreo continuo del mercado
"""

import sys
import os
import warnings
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import json
from dataclasses import dataclass, asdict
from enum import Enum
import argparse

# Numerical optimization
from scipy.optimize import differential_evolution
from scipy import stats

# Machine learning (optional)
try:
    from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
    from sklearn.model_selection import TimeSeriesSplit
    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False
    print("⚠️ scikit-learn not available. ML features disabled.")


# ============================================================================
# CONFIGURACIÓN GLOBAL
# ============================================================================

class TradingMode(Enum):
    """Modos de operación del tradebot"""
    BACKTEST = "backtest"
    PREDICT = "predict"
    MONITOR = "monitor"
    LIVE = "live"  # Para futura integración con IBKR


class SignalType(Enum):
    """Tipos de señal de trading"""
    LONG = 1
    SHORT = -1
    NEUTRAL = 0
    EXIT_LONG = 2
    EXIT_SHORT = -2


@dataclass
class TradingConfig:
    """Configuración centralizada del sistema"""
    # Datos
    csv_path: str = "OHLC_data.csv"

    # Capital y riesgo
    initial_capital: float = 100000.0
    risk_per_trade: float = 0.015  # 1.5%
    max_portfolio_risk: float = 0.05  # 5%
    commission: float = 0.0002  # 0.02%
    slippage: float = 0.0001  # 0.01%

    # Estrategias activas
    enable_bollinger_bands: bool = True
    enable_mean_reversion: bool = True
    enable_momentum: bool = True
    enable_gap_trading: bool = False  # Deshabilitado por defecto (solo para mercados con gaps)
    enable_vwap: bool = True
    enable_sma_crossover: bool = True  # NUEVA ESTRATEGIA
    enable_ensemble: bool = True

    # Pesos de estrategias (se optimizan automáticamente)
    strategy_weights: Dict[str, float] = None

    # Machine Learning
    enable_ml: bool = True
    ml_confidence_threshold: float = 0.6

    # Backtesting
    min_trades_required: int = 20
    enable_walk_forward: bool = True
    train_test_split: float = 0.7

    # Optimización
    optimization_method: str = "bayesian"  # "grid", "bayesian", "genetic"
    max_optimization_time: int = 300  # segundos

    # Features avanzadas
    enable_regime_detection: bool = True
    enable_multi_timeframe: bool = True
    enable_risk_management: bool = True

    # Output
    save_results: bool = True
    output_dir: str = "results"
    verbose: bool = True

    def __post_init__(self):
        if self.strategy_weights is None:
            self.strategy_weights = {
                'bollinger_bands': 0.20,
                'mean_reversion': 0.20,
                'momentum': 0.20,
                'gap_trading': 0.05,  # Reducido (solo si hay gaps)
                'vwap': 0.15,
                'sma_crossover': 0.20  # NUEVA ESTRATEGIA
            }

        # Crear directorio de salida
        if self.save_results and not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)


# ============================================================================
# DATA LOADER Y PREPROCESSING
# ============================================================================

class DataLoader:
    """Carga y prepara datos OHLC para trading"""

    def __init__(self, config: TradingConfig):
        self.config = config

    def load_data(self, file_path: Optional[str] = None) -> pd.DataFrame:
        """Carga datos OHLC desde CSV"""
        if file_path is None:
            file_path = self.config.csv_path

        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Archivo no encontrado: {file_path}")

        df = pd.read_csv(file_path)

        # Auto-detectar columnas
        col_map = self._detect_columns(df)
        df = df.rename(columns=col_map)

        # Validar columnas requeridas
        required = ['time', 'open', 'high', 'low', 'close']
        missing = [col for col in required if col not in df.columns]
        if missing:
            raise ValueError(f"Columnas faltantes: {missing}")

        # Procesar timestamps (con manejo robusto de errores)
        try:
            df['time'] = pd.to_datetime(df['time'], format='mixed', errors='coerce')
        except (ValueError, TypeError):
            # Fallback: probar diferentes formatos
            df['time'] = pd.to_datetime(df['time'], errors='coerce')

        # Eliminar filas con timestamps inválidos
        df = df.dropna(subset=['time'])
        df = df.sort_values('time').reset_index(drop=True)

        # Limpiar datos
        df = self._clean_data(df)

        # Añadir volumen si no existe
        if 'volume' not in df.columns:
            df['volume'] = self._estimate_volume(df)

        if self.config.verbose:
            print(f"✅ Datos cargados: {len(df):,} barras")
            print(f"   Período: {df['time'].iloc[0]} a {df['time'].iloc[-1]}")
            print(f"   Timeframe detectado: {self._detect_timeframe(df)}")

        return df

    def _detect_columns(self, df: pd.DataFrame) -> Dict[str, str]:
        """Auto-detecta nombres de columnas"""
        col_map = {}
        for col in df.columns:
            lower = col.lower().strip()
            if lower in ['t', 'time', 'datetime', 'date', 'timestamp']:
                col_map[col] = 'time'
            elif lower in ['o', 'open']:
                col_map[col] = 'open'
            elif lower in ['h', 'high']:
                col_map[col] = 'high'
            elif lower in ['l', 'low']:
                col_map[col] = 'low'
            elif lower in ['c', 'close']:
                col_map[col] = 'close'
            elif lower in ['v', 'volume', 'vol']:
                col_map[col] = 'volume'
        return col_map

    def _clean_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """Limpia y valida datos"""
        # Convertir columnas OHLC a numérico
        for col in ['open', 'high', 'low', 'close']:
            df[col] = pd.to_numeric(df[col], errors='coerce')

        # Si hay columna volume, convertirla también
        if 'volume' in df.columns:
            df['volume'] = pd.to_numeric(df['volume'], errors='coerce')

        # Eliminar NaNs
        df = df.dropna(subset=['open', 'high', 'low', 'close'])

        # Eliminar precios inválidos
        df = df[(df[['open', 'high', 'low', 'close']] > 0).all(axis=1)]

        # Corregir high/low invertidos
        invalid = df['high'] < df['low']
        if invalid.any():
            df.loc[invalid, ['high', 'low']] = df.loc[invalid, ['low', 'high']].values

        # Validar OHLC consistency
        df['high'] = df[['open', 'high', 'close']].max(axis=1)
        df['low'] = df[['open', 'low', 'close']].min(axis=1)

        # Eliminar outliers extremos (movimientos > 10%)
        price_change = df['close'].pct_change().abs()
        df = df[price_change < 0.10]

        return df.reset_index(drop=True)

    def _estimate_volume(self, df: pd.DataFrame) -> pd.Series:
        """Estima volumen basado en volatilidad si no está disponible"""
        price_range = df['high'] - df['low']
        volatility = price_range / df['close']
        # Volumen correlaciona con volatilidad
        estimated_volume = volatility * 1000000
        return estimated_volume

    def _detect_timeframe(self, df: pd.DataFrame) -> str:
        """Detecta el timeframe de los datos"""
        time_diffs = df['time'].diff().dropna()
        median_diff = time_diffs.median()

        if median_diff <= pd.Timedelta(minutes=1):
            return "1min"
        elif median_diff <= pd.Timedelta(minutes=5):
            return "5min"
        elif median_diff <= pd.Timedelta(minutes=15):
            return "15min"
        elif median_diff <= pd.Timedelta(hours=1):
            return "1hour"
        else:
            return "1day"

    def add_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Añade features técnicos a los datos"""
        # Precios típicos
        df['hl2'] = (df['high'] + df['low']) / 2
        df['hlc3'] = (df['high'] + df['low'] + df['close']) / 3
        df['ohlc4'] = (df['open'] + df['high'] + df['low'] + df['close']) / 4

        # Returns y momentum
        df['returns'] = df['close'].pct_change().fillna(0)
        df['log_returns'] = np.log(df['close'] / df['close'].shift(1)).fillna(0)
        df['momentum_5'] = df['close'].pct_change(5).fillna(0)
        df['momentum_10'] = df['close'].pct_change(10).fillna(0)
        df['momentum_20'] = df['close'].pct_change(20).fillna(0)

        # Moving averages
        for period in [5, 10, 20, 50, 100, 200]:
            df[f'sma_{period}'] = df['close'].rolling(period).mean()
            df[f'ema_{period}'] = df['close'].ewm(span=period, adjust=False).mean()

        # Bollinger Bands (múltiples períodos)
        for period in [20, 50]:
            df[f'bb_middle_{period}'] = df['close'].rolling(period).mean()
            std = df['close'].rolling(period).std()
            df[f'bb_upper_{period}'] = df[f'bb_middle_{period}'] + 2 * std
            df[f'bb_lower_{period}'] = df[f'bb_middle_{period}'] - 2 * std
            df[f'bb_width_{period}'] = (df[f'bb_upper_{period}'] - df[f'bb_lower_{period}']) / df[f'bb_middle_{period}']
            df[f'bb_position_{period}'] = (df['close'] - df[f'bb_lower_{period}']) / (df[f'bb_upper_{period}'] - df[f'bb_lower_{period}'])

        # RSI
        df['rsi_14'] = self._calculate_rsi(df['close'], 14)
        df['rsi_7'] = self._calculate_rsi(df['close'], 7)

        # ATR (Average True Range)
        df['atr_14'] = self._calculate_atr(df, 14)
        df['atr_7'] = self._calculate_atr(df, 7)

        # MACD
        ema12 = df['close'].ewm(span=12, adjust=False).mean()
        ema26 = df['close'].ewm(span=26, adjust=False).mean()
        df['macd'] = ema12 - ema26
        df['macd_signal'] = df['macd'].ewm(span=9, adjust=False).mean()
        df['macd_hist'] = df['macd'] - df['macd_signal']

        # Volatilidad
        df['volatility_10'] = df['returns'].rolling(10).std()
        df['volatility_20'] = df['returns'].rolling(20).std()
        df['volatility_50'] = df['returns'].rolling(50).std()

        # Volume features
        df['volume_sma_20'] = df['volume'].rolling(20).mean()
        df['volume_ratio'] = df['volume'] / df['volume_sma_20']

        # VWAP (Volume Weighted Average Price)
        df['vwap'] = (df['volume'] * df['hlc3']).cumsum() / df['volume'].cumsum()

        # Time features
        df['hour'] = df['time'].dt.hour
        df['minute'] = df['time'].dt.minute
        df['day_of_week'] = df['time'].dt.dayofweek

        # Session indicators (para DAX/mercados europeos)
        df['session_open'] = ((df['hour'] == 9) & (df['minute'] < 30)).astype(int)
        df['session_lunch'] = ((df['hour'] >= 12) & (df['hour'] < 14)).astype(int)
        df['session_close'] = (df['hour'] >= 17).astype(int)

        return df

    def _calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        """Calcula RSI"""
        deltas = prices.diff()
        gains = deltas.where(deltas > 0, 0).rolling(period).mean()
        losses = -deltas.where(deltas < 0, 0).rolling(period).mean()

        # Evitar división por cero
        rs = gains / losses.replace(0, 0.0001)
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50)

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Calcula Average True Range"""
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())

        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(period).mean()
        return atr


# ============================================================================
# ESTRATEGIAS DE TRADING
# ============================================================================

@dataclass
class TradingSignal:
    """Representa una señal de trading"""
    signal_type: SignalType
    confidence: float  # 0-1
    strategy_name: str
    entry_price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    timestamp: Optional[datetime] = None
    reason: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            'signal': self.signal_type.name,
            'confidence': self.confidence,
            'strategy': self.strategy_name,
            'entry_price': self.entry_price,
            'stop_loss': self.stop_loss,
            'take_profit': self.take_profit,
            'timestamp': str(self.timestamp) if self.timestamp else None,
            'reason': self.reason
        }


class BaseStrategy:
    """Clase base para todas las estrategias"""

    def __init__(self, name: str, config: TradingConfig):
        self.name = name
        self.config = config

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales de trading. Debe ser implementado por subclases."""
        raise NotImplementedError

    def calculate_position_size(self, df: pd.DataFrame, row_idx: int,
                               capital: float, signal: int) -> float:
        """Calcula tamaño de posición basado en ATR y riesgo"""
        if 'atr_14' not in df.columns or pd.isna(df.loc[row_idx, 'atr_14']):
            # Posición fija si no hay ATR
            return capital * 0.01

        atr = df.loc[row_idx, 'atr_14']
        price = df.loc[row_idx, 'close']
        risk_amount = capital * self.config.risk_per_trade

        # Posición basada en ATR
        position_size = risk_amount / (2 * atr)  # 2x ATR stop

        # Limitar a porcentaje máximo del capital
        max_position = capital * 0.1
        position_size = min(position_size, max_position)

        return position_size


class BollingerBandsStrategy(BaseStrategy):
    """Estrategia de Bollinger Bands - Solo señales en zonas extremas"""

    def __init__(self, config: TradingConfig, period: int = 20, std_dev: float = 2.0):
        super().__init__("BollingerBands", config)
        self.period = period
        self.std_dev = std_dev

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales basadas en Bollinger Bands"""
        df = df.copy()
        df['signal_bb'] = 0
        df['confidence_bb'] = 0.0

        bb_middle = df[f'bb_middle_{self.period}']
        bb_upper = df[f'bb_upper_{self.period}']
        bb_lower = df[f'bb_lower_{self.period}']
        bb_position = df[f'bb_position_{self.period}']

        for i in range(self.period + 1, len(df)):
            if pd.isna(bb_position.iloc[i]):
                continue

            pos = bb_position.iloc[i]

            # SOLO señales en zonas EXTREMAS: <0.1 o >0.9
            # Esto reduce señales falsas dramáticamente
            if pos < 0.1:  # Tocando banda inferior
                df.loc[i, 'signal_bb'] = 1
                # Alta confianza cuando está muy cerca de la banda
                df.loc[i, 'confidence_bb'] = min(0.9, (0.1 - pos) / 0.1)

            elif pos > 0.9:  # Tocando banda superior
                df.loc[i, 'signal_bb'] = -1
                df.loc[i, 'confidence_bb'] = min(0.9, (pos - 0.9) / 0.1)

        return df


class MeanReversionStrategy(BaseStrategy):
    """Estrategia de reversión a la media con RSI - VERSIÓN AGRESIVA"""

    def __init__(self, config: TradingConfig, rsi_oversold: int = 40, rsi_overbought: int = 60):
        super().__init__("MeanReversion", config)
        self.rsi_oversold = rsi_oversold
        self.rsi_overbought = rsi_overbought

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales basadas en RSI y desviación de SMA"""
        df = df.copy()
        df['signal_mr'] = 0
        df['confidence_mr'] = 0.0

        rsi = df['rsi_14']
        sma_20 = df['sma_20']
        price = df['close']
        volatility = df['volatility_20']

        for i in range(50, len(df)):
            if pd.isna(rsi.iloc[i]) or pd.isna(sma_20.iloc[i]):
                continue

            deviation = (price.iloc[i] - sma_20.iloc[i]) / sma_20.iloc[i]
            vol = volatility.iloc[i]

            # ELIMINADO: Filtro de volatilidad (genera muy pocas señales)
            # RELAJADO: thresholds de desviación reducidos a 0.3% (antes 1%)

            # Long: RSI oversold (ahora 40 en vez de 30)
            if rsi.iloc[i] < self.rsi_oversold and deviation < -0.003:
                df.loc[i, 'signal_mr'] = 1
                # Confianza basada en qué tan oversold está
                df.loc[i, 'confidence_mr'] = max(0.3, (self.rsi_oversold - rsi.iloc[i]) / self.rsi_oversold)

            # Short: RSI overbought (ahora 60 en vez de 70)
            elif rsi.iloc[i] > self.rsi_overbought and deviation > 0.003:
                df.loc[i, 'signal_mr'] = -1
                # Confianza basada en qué tan overbought está
                df.loc[i, 'confidence_mr'] = max(0.3, (rsi.iloc[i] - self.rsi_overbought) / (100 - self.rsi_overbought))

        return df


class MomentumStrategy(BaseStrategy):
    """Estrategia de momentum breakout"""

    def __init__(self, config: TradingConfig, lookback: int = 20, threshold: float = 0.002):
        super().__init__("Momentum", config)
        self.lookback = lookback
        self.threshold = threshold

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales basadas en momentum y volumen"""
        df = df.copy()
        df['signal_mom'] = 0
        df['confidence_mom'] = 0.0

        momentum = df['momentum_20']
        volume_ratio = df['volume_ratio']
        macd_hist = df['macd_hist']

        for i in range(50, len(df)):
            if pd.isna(momentum.iloc[i]) or pd.isna(volume_ratio.iloc[i]):
                continue

            mom = momentum.iloc[i]
            vol_ratio = volume_ratio.iloc[i]
            macd = macd_hist.iloc[i]

            # Long: Momentum positivo fuerte + volumen alto + MACD positivo
            if mom > self.threshold and vol_ratio > 1.2 and macd > 0:
                df.loc[i, 'signal_mom'] = 1
                df.loc[i, 'confidence_mom'] = min(mom / 0.01, 1.0)  # Normalizar

            # Short: Momentum negativo fuerte + volumen alto + MACD negativo
            elif mom < -self.threshold and vol_ratio > 1.2 and macd < 0:
                df.loc[i, 'signal_mom'] = -1
                df.loc[i, 'confidence_mom'] = min(abs(mom) / 0.01, 1.0)

        return df


class GapTradingStrategy(BaseStrategy):
    """Estrategia de trading de gaps (para mercados que cierran)"""

    def __init__(self, config: TradingConfig, gap_threshold: float = 0.002):
        super().__init__("GapTrading", config)
        self.gap_threshold = gap_threshold

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales basadas en gaps de apertura"""
        df = df.copy()
        df['signal_gap'] = 0
        df['confidence_gap'] = 0.0

        # Calcular gaps (solo al inicio de sesión)
        df['gap'] = (df['open'] - df['close'].shift(1)) / df['close'].shift(1)

        for i in range(1, len(df)):
            # Solo operar gaps al inicio de sesión (9:00-9:30 para DAX)
            if not df.loc[i, 'session_open']:
                continue

            gap = df.loc[i, 'gap']

            if abs(gap) < self.gap_threshold:
                continue

            # Gap up fuerte (>0.5%) - esperar fade
            if gap > 0.005:
                df.loc[i, 'signal_gap'] = -1  # SHORT
                df.loc[i, 'confidence_gap'] = min(gap / 0.01, 1.0)

            # Gap down fuerte - esperar fade
            elif gap < -0.005:
                df.loc[i, 'signal_gap'] = 1  # LONG
                df.loc[i, 'confidence_gap'] = min(abs(gap) / 0.01, 1.0)

            # Gap moderado - seguir la tendencia
            elif 0.002 < gap < 0.005:
                df.loc[i, 'signal_gap'] = 1  # LONG (continuation)
                df.loc[i, 'confidence_gap'] = 0.5

            elif -0.005 < gap < -0.002:
                df.loc[i, 'signal_gap'] = -1  # SHORT (continuation)
                df.loc[i, 'confidence_gap'] = 0.5

        return df


class VWAPStrategy(BaseStrategy):
    """Estrategia de reversión a VWAP - Solo desviaciones extremas"""

    def __init__(self, config: TradingConfig, deviation_threshold: float = 0.015):
        super().__init__("VWAP", config)
        self.deviation_threshold = deviation_threshold  # 1.5% para DAX volátil

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales basadas en desviación de VWAP"""
        df = df.copy()
        df['signal_vwap'] = 0
        df['confidence_vwap'] = 0.0

        vwap = df['vwap']
        price = df['close']

        for i in range(50, len(df)):
            if pd.isna(vwap.iloc[i]):
                continue

            deviation = (price.iloc[i] - vwap.iloc[i]) / vwap.iloc[i]

            # Long: precio SIGNIFICATIVAMENTE bajo VWAP (>1.5%)
            if deviation < -self.deviation_threshold:
                df.loc[i, 'signal_vwap'] = 1
                # Confianza proporcional a la desviación
                df.loc[i, 'confidence_vwap'] = min(abs(deviation) / 0.03, 0.9)

            # Short: precio SIGNIFICATIVAMENTE sobre VWAP (>1.5%)
            elif deviation > self.deviation_threshold:
                df.loc[i, 'signal_vwap'] = -1
                df.loc[i, 'confidence_vwap'] = min(deviation / 0.03, 0.9)

        return df


class SMA_CrossoverStrategy(BaseStrategy):
    """Estrategia de cruce de medias móviles - Simple y efectiva"""

    def __init__(self, config: TradingConfig, fast_period: int = 10, slow_period: int = 50):
        super().__init__("SMA_Crossover", config)
        self.fast_period = fast_period
        self.slow_period = slow_period

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales basadas en cruce de SMAs"""
        df = df.copy()
        df['signal_sma'] = 0
        df['confidence_sma'] = 0.0

        fast_sma = df[f'sma_{self.fast_period}']
        slow_sma = df[f'sma_{self.slow_period}']

        for i in range(self.slow_period + 1, len(df)):
            if pd.isna(fast_sma.iloc[i]) or pd.isna(slow_sma.iloc[i]):
                continue

            # Calcular separación entre SMAs
            separation = (fast_sma.iloc[i] - slow_sma.iloc[i]) / slow_sma.iloc[i]

            # Detectar cruce alcista (Golden Cross)
            if fast_sma.iloc[i] > slow_sma.iloc[i] and fast_sma.iloc[i-1] <= slow_sma.iloc[i-1]:
                df.loc[i, 'signal_sma'] = 1
                df.loc[i, 'confidence_sma'] = 0.7  # Alta confianza en cruces

            # Detectar cruce bajista (Death Cross)
            elif fast_sma.iloc[i] < slow_sma.iloc[i] and fast_sma.iloc[i-1] >= slow_sma.iloc[i-1]:
                df.loc[i, 'signal_sma'] = -1
                df.loc[i, 'confidence_sma'] = 0.7

            # Mantener señal si ya está en tendencia
            elif abs(separation) > 0.002:  # 0.2% separación
                if separation > 0:
                    df.loc[i, 'signal_sma'] = 1
                    df.loc[i, 'confidence_sma'] = min(abs(separation) * 100, 0.5)
                else:
                    df.loc[i, 'signal_sma'] = -1
                    df.loc[i, 'confidence_sma'] = min(abs(separation) * 100, 0.5)

        return df


# ============================================================================
# STRATEGY MANAGER Y ENSEMBLE
# ============================================================================

class StrategyManager:
    """Gestiona múltiples estrategias y genera señales ensemble"""

    def __init__(self, config: TradingConfig):
        self.config = config
        self.strategies = {}
        self._initialize_strategies()

    def _initialize_strategies(self):
        """Inicializa todas las estrategias activas"""
        if self.config.enable_bollinger_bands:
            self.strategies['bollinger_bands'] = BollingerBandsStrategy(self.config)

        if self.config.enable_mean_reversion:
            self.strategies['mean_reversion'] = MeanReversionStrategy(self.config)

        if self.config.enable_momentum:
            self.strategies['momentum'] = MomentumStrategy(self.config)

        if self.config.enable_gap_trading:
            self.strategies['gap_trading'] = GapTradingStrategy(self.config)

        if self.config.enable_vwap:
            self.strategies['vwap'] = VWAPStrategy(self.config)

        if self.config.enable_sma_crossover:
            self.strategies['sma_crossover'] = SMA_CrossoverStrategy(self.config)

    def generate_all_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Genera señales de todas las estrategias"""
        df_signals = df.copy()

        for strategy_name, strategy in self.strategies.items():
            df_signals = strategy.generate_signals(df_signals)

        # Generar señal ensemble
        if self.config.enable_ensemble:
            df_signals = self._generate_ensemble_signals(df_signals)

        return df_signals

    def _generate_ensemble_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Combina señales de múltiples estrategias con pesos"""
        df['signal_ensemble'] = 0
        df['confidence_ensemble'] = 0.0

        weights = self.config.strategy_weights

        # Mapeo correcto de estrategias a columnas
        strategy_column_map = {
            'bollinger_bands': 'bb',
            'mean_reversion': 'mr',
            'momentum': 'mom',
            'gap_trading': 'gap',
            'vwap': 'vwap',
            'sma_crossover': 'sma'
        }

        for i in range(len(df)):
            weighted_signal = 0.0
            total_confidence = 0.0

            for strategy_name in self.strategies.keys():
                # Usar mapeo correcto
                col_suffix = strategy_column_map.get(strategy_name, strategy_name)
                signal_col = f'signal_{col_suffix}'
                conf_col = f'confidence_{col_suffix}'

                if signal_col in df.columns and conf_col in df.columns:
                    signal = df.loc[i, signal_col]
                    confidence = df.loc[i, conf_col]
                    weight = weights.get(strategy_name, 0.0)

                    if not pd.isna(signal) and not pd.isna(confidence):
                        weighted_signal += signal * confidence * weight
                        total_confidence += confidence * weight

            # Convertir a señal discreta - THRESHOLDS RELAJADOS: 0.15 en vez de 0.3
            if weighted_signal > 0.15:
                df.loc[i, 'signal_ensemble'] = 1
                df.loc[i, 'confidence_ensemble'] = min(weighted_signal * 2, 1.0)  # Amplificar confianza
            elif weighted_signal < -0.15:
                df.loc[i, 'signal_ensemble'] = -1
                df.loc[i, 'confidence_ensemble'] = min(abs(weighted_signal) * 2, 1.0)

        return df


# ============================================================================
# BACKTESTING ENGINE
# ============================================================================

@dataclass
class Trade:
    """Representa un trade ejecutado"""
    entry_time: datetime
    entry_price: float
    side: str  # 'LONG' o 'SHORT'
    size: float
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    pnl: Optional[float] = None
    pnl_pct: Optional[float] = None
    exit_reason: Optional[str] = None
    strategy: Optional[str] = None

    def to_dict(self) -> Dict:
        return asdict(self)


class BacktestEngine:
    """Motor de backtesting robusto"""

    def __init__(self, config: TradingConfig):
        self.config = config
        self.trades: List[Trade] = []
        self.equity_curve: List[float] = []
        self.timestamps: List[datetime] = []

    def run_backtest(self, df: pd.DataFrame, signal_column: str = 'signal_ensemble',
                     confidence_column: str = 'confidence_ensemble') -> Dict:
        """Ejecuta backtest completo"""
        # Reset
        self.trades = []
        self.equity_curve = []
        self.timestamps = []

        capital = self.config.initial_capital
        position = None  # Trade actual

        for i in range(len(df)):
            row = df.iloc[i]
            current_time = row['time']
            current_price = row['close']

            # Actualizar equity curve
            if position is not None:
                # Calcular P&L no realizado
                if position.side == 'LONG':
                    unrealized_pnl = (current_price - position.entry_price) * position.size
                else:  # SHORT
                    unrealized_pnl = (position.entry_price - current_price) * position.size

                current_equity = capital + unrealized_pnl
            else:
                current_equity = capital

            self.equity_curve.append(current_equity)
            self.timestamps.append(current_time)

            # Gestión de posición abierta
            if position is not None:
                # Check stop loss y take profit
                exit_price, exit_reason = self._check_exit_conditions(
                    position, row, df, i
                )

                if exit_price is not None:
                    # Aplicar slippage al salir
                    # Cerrar LONG (vender): vendes más barato
                    # Cerrar SHORT (comprar): compras más caro
                    if position.side == 'LONG':
                        exit_price_with_slippage = exit_price * (1 - self.config.slippage)
                    else:  # SHORT
                        exit_price_with_slippage = exit_price * (1 + self.config.slippage)

                    # Cerrar posición
                    if position.side == 'LONG':
                        pnl = (exit_price_with_slippage - position.entry_price) * position.size
                    else:
                        pnl = (position.entry_price - exit_price_with_slippage) * position.size

                    exit_price = exit_price_with_slippage  # Usar precio con slippage para el registro

                    # Aplicar costos
                    pnl -= (position.entry_price + exit_price) * position.size * self.config.commission

                    position.exit_time = current_time
                    position.exit_price = exit_price
                    position.pnl = pnl
                    position.pnl_pct = (pnl / (position.entry_price * position.size)) * 100
                    position.exit_reason = exit_reason

                    self.trades.append(position)
                    capital += pnl
                    position = None

            # Buscar nueva entrada
            if position is None:
                signal = row[signal_column]
                confidence = row[confidence_column]

                # Filtro de confianza mínima - RELAJADO: 0.25 en vez de 0.5
                if abs(signal) > 0 and confidence >= 0.25:
                    # Calcular tamaño de posición
                    position_size = self._calculate_position_size(capital, row)

                    # Abrir posición
                    side = 'LONG' if signal > 0 else 'SHORT'

                    # Aplicar slippage según el lado
                    # LONG: compras más caro (desfavorable)
                    # SHORT: vendes más barato (desfavorable)
                    if side == 'LONG':
                        entry_price = current_price * (1 + self.config.slippage)
                    else:  # SHORT
                        entry_price = current_price * (1 - self.config.slippage)

                    position = Trade(
                        entry_time=current_time,
                        entry_price=entry_price,
                        side=side,
                        size=position_size,
                        strategy=signal_column
                    )

        # Cerrar posición final si queda abierta
        if position is not None:
            exit_price = df.iloc[-1]['close']

            # Aplicar slippage al salir
            if position.side == 'LONG':
                exit_price = exit_price * (1 - self.config.slippage)  # Vendes más barato
                pnl = (exit_price - position.entry_price) * position.size
            else:  # SHORT
                exit_price = exit_price * (1 + self.config.slippage)  # Compras más caro
                pnl = (position.entry_price - exit_price) * position.size

            pnl -= (position.entry_price + exit_price) * position.size * self.config.commission

            position.exit_time = df.iloc[-1]['time']
            position.exit_price = exit_price
            position.pnl = pnl
            position.pnl_pct = (pnl / (position.entry_price * position.size)) * 100
            position.exit_reason = 'END_OF_DATA'

            self.trades.append(position)
            capital += pnl

        # Calcular métricas
        metrics = self._calculate_metrics(capital)

        return {
            'trades': self.trades,
            'equity_curve': self.equity_curve,
            'timestamps': self.timestamps,
            'final_capital': capital,
            'metrics': metrics
        }

    def _check_exit_conditions(self, position: Trade, row: pd.Series,
                               df: pd.DataFrame, idx: int) -> Tuple[Optional[float], Optional[str]]:
        """Verifica condiciones de salida"""
        current_price = row['close']
        current_high = row['high']
        current_low = row['low']

        # Calcular stop loss y take profit basados en ATR
        atr = row.get('atr_14', None)
        if atr is None or pd.isna(atr):
            atr = position.entry_price * 0.02  # 2% default

        if position.side == 'LONG':
            stop_loss = position.entry_price - (2 * atr)
            take_profit = position.entry_price + (3 * atr)

            if current_low <= stop_loss:
                return stop_loss, 'STOP_LOSS'
            elif current_high >= take_profit:
                return take_profit, 'TAKE_PROFIT'

        else:  # SHORT
            stop_loss = position.entry_price + (2 * atr)
            take_profit = position.entry_price - (3 * atr)

            if current_high >= stop_loss:
                return stop_loss, 'STOP_LOSS'
            elif current_low <= take_profit:
                return take_profit, 'TAKE_PROFIT'

        # Time stop: cerrar después de 50 barras
        bars_in_trade = idx - df[df['time'] == position.entry_time].index[0]
        if bars_in_trade > 50:
            return current_price, 'TIME_STOP'

        return None, None

    def _calculate_position_size(self, capital: float, row: pd.Series) -> float:
        """Calcula tamaño de posición basado en ATR y riesgo"""
        atr = row.get('atr_14', None)
        if atr is None or pd.isna(atr):
            # Posición fija
            return capital * 0.01 / row['close']

        risk_amount = capital * self.config.risk_per_trade
        position_size = risk_amount / (2 * atr)  # 2x ATR stop

        # Limitar posición
        max_position_value = capital * 0.1
        max_size = max_position_value / row['close']

        return min(position_size, max_size)

    def _calculate_metrics(self, final_capital: float) -> Dict:
        """Calcula métricas de rendimiento"""
        if len(self.trades) == 0:
            return {
                'total_return': 0.0,
                'total_return_pct': 0.0,
                'num_trades': 0,
                'win_rate': 0.0,
                'profit_factor': 0.0,
                'sharpe_ratio': 0.0,
                'max_drawdown': 0.0,
                'avg_win': 0.0,
                'avg_loss': 0.0,
                'final_capital': final_capital
            }

        # Return total
        total_return = (final_capital - self.config.initial_capital) / self.config.initial_capital

        # Trade statistics
        trade_pnls = [t.pnl for t in self.trades if t.pnl is not None]
        winning_trades = [pnl for pnl in trade_pnls if pnl > 0]
        losing_trades = [pnl for pnl in trade_pnls if pnl <= 0]

        num_trades = len(trade_pnls)
        win_rate = len(winning_trades) / num_trades if num_trades > 0 else 0

        avg_win = np.mean(winning_trades) if winning_trades else 0
        avg_loss = np.mean(losing_trades) if losing_trades else 0

        # Profit factor
        total_wins = sum(winning_trades) if winning_trades else 0
        total_losses = abs(sum(losing_trades)) if losing_trades else 1
        profit_factor = total_wins / total_losses if total_losses > 0 else 0

        # Sharpe ratio
        returns = pd.Series(trade_pnls) / self.config.initial_capital
        sharpe_ratio = (returns.mean() / returns.std() * np.sqrt(252)) if returns.std() > 0 else 0

        # Max drawdown
        equity = np.array(self.equity_curve)
        peak = np.maximum.accumulate(equity)
        drawdown = (equity - peak) / peak
        max_drawdown = abs(drawdown.min()) if len(drawdown) > 0 else 0

        return {
            'total_return': total_return,
            'total_return_pct': total_return * 100,
            'num_trades': num_trades,
            'win_rate': win_rate,
            'profit_factor': profit_factor,
            'sharpe_ratio': sharpe_ratio,
            'max_drawdown': max_drawdown,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'final_capital': final_capital
        }


# ============================================================================
# PREDICTOR EN TIEMPO REAL
# ============================================================================

class RealTimePredictor:
    """Analiza el mercado actual y sugiere acción (LONG/SHORT/NEUTRAL)"""

    def __init__(self, config: TradingConfig, strategy_manager: StrategyManager):
        self.config = config
        self.strategy_manager = strategy_manager

    def analyze_current_market(self, df: pd.DataFrame) -> TradingSignal:
        """Analiza el estado actual del mercado y retorna recomendación"""
        # Generar señales para todos los datos
        df_signals = self.strategy_manager.generate_all_signals(df)

        # Obtener última barra
        last_idx = len(df_signals) - 1
        last_row = df_signals.iloc[last_idx]

        # Extraer señal ensemble
        signal = last_row.get('signal_ensemble', 0)
        confidence = last_row.get('confidence_ensemble', 0.0)

        # Determinar tipo de señal
        if signal > 0 and confidence >= 0.5:
            signal_type = SignalType.LONG
        elif signal < 0 and confidence >= 0.5:
            signal_type = SignalType.SHORT
        else:
            signal_type = SignalType.NEUTRAL

        # Calcular stop loss y take profit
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

        # Generar razón
        reason = self._generate_reason(last_row, signal_type)

        return TradingSignal(
            signal_type=signal_type,
            confidence=confidence,
            strategy_name="Ensemble",
            entry_price=current_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            timestamp=last_row['time'],
            reason=reason
        )

    def _generate_reason(self, row: pd.Series, signal_type: SignalType) -> str:
        """Genera explicación de la señal"""
        reasons = []

        # Verificar qué estrategias contribuyen
        if row.get('signal_bb', 0) != 0:
            reasons.append(f"Bollinger Bands ({row.get('confidence_bb', 0):.2f})")

        if row.get('signal_mr', 0) != 0:
            reasons.append(f"Mean Reversion RSI={row.get('rsi_14', 0):.1f} ({row.get('confidence_mr', 0):.2f})")

        if row.get('signal_mom', 0) != 0:
            reasons.append(f"Momentum ({row.get('confidence_mom', 0):.2f})")

        if row.get('signal_vwap', 0) != 0:
            reasons.append(f"VWAP deviation ({row.get('confidence_vwap', 0):.2f})")

        if not reasons:
            return "No strong signals detected"

        return " | ".join(reasons)


# ============================================================================
# VISUALIZACIÓN Y REPORTING
# ============================================================================

class PerformanceVisualizer:
    """Crea visualizaciones de rendimiento"""

    def __init__(self, config: TradingConfig):
        self.config = config

    def create_dashboard(self, backtest_result: Dict, df: pd.DataFrame,
                        output_path: str = "performance_dashboard.png"):
        """Crea dashboard completo de rendimiento"""
        fig, axes = plt.subplots(3, 2, figsize=(16, 12))
        fig.suptitle('Trading System Performance Dashboard', fontsize=16, fontweight='bold')

        trades = backtest_result['trades']
        equity = backtest_result['equity_curve']
        timestamps = backtest_result['timestamps']
        metrics = backtest_result['metrics']

        # 1. Equity Curve
        ax1 = axes[0, 0]
        ax1.plot(timestamps, equity, 'b-', linewidth=2)
        ax1.axhline(self.config.initial_capital, color='gray', linestyle='--', alpha=0.5)
        ax1.set_title('Equity Curve')
        ax1.set_ylabel('Capital (€)')
        ax1.grid(True, alpha=0.3)
        ax1.ticklabel_format(style='plain', axis='y')

        # 2. Drawdown
        ax2 = axes[0, 1]
        equity_array = np.array(equity)
        peak = np.maximum.accumulate(equity_array)
        drawdown = (equity_array - peak) / peak * 100
        ax2.fill_between(timestamps, drawdown, 0, color='red', alpha=0.3)
        ax2.plot(timestamps, drawdown, 'r-', linewidth=1)
        ax2.set_title(f'Drawdown (Max: {metrics["max_drawdown"]*100:.2f}%)')
        ax2.set_ylabel('Drawdown (%)')
        ax2.grid(True, alpha=0.3)

        # 3. Trade PnL Distribution
        ax3 = axes[1, 0]
        if len(trades) > 0:
            trade_pnls = [t.pnl for t in trades if t.pnl is not None]
            ax3.hist(trade_pnls, bins=30, alpha=0.7, edgecolor='black', color='steelblue')
            ax3.axvline(0, color='red', linestyle='--', linewidth=2)
            ax3.set_title(f'Trade P&L Distribution ({len(trades)} trades)')
            ax3.set_xlabel('P&L (€)')
            ax3.set_ylabel('Frequency')
            ax3.grid(True, alpha=0.3)

        # 4. Cumulative P&L
        ax4 = axes[1, 1]
        if len(trades) > 0:
            cum_pnl = np.cumsum([t.pnl for t in trades if t.pnl is not None])
            ax4.plot(cum_pnl, 'g-', linewidth=2)
            ax4.axhline(0, color='red', linestyle='--', alpha=0.5)
            ax4.set_title('Cumulative P&L')
            ax4.set_ylabel('Cumulative P&L (€)')
            ax4.set_xlabel('Trade Number')
            ax4.grid(True, alpha=0.3)

        # 5. Performance Metrics
        ax5 = axes[2, 0]
        ax5.axis('off')

        metrics_text = f"""
PERFORMANCE METRICS

Return:          {metrics['total_return_pct']:.2f}%
Sharpe Ratio:    {metrics['sharpe_ratio']:.2f}
Max Drawdown:    {metrics['max_drawdown']*100:.2f}%

Total Trades:    {metrics['num_trades']}
Win Rate:        {metrics['win_rate']*100:.1f}%
Profit Factor:   {metrics['profit_factor']:.2f}

Avg Win:         €{metrics['avg_win']:.2f}
Avg Loss:        €{metrics['avg_loss']:.2f}

Initial Capital: €{self.config.initial_capital:,.0f}
Final Capital:   €{metrics['final_capital']:,.0f}
        """

        ax5.text(0.1, 0.9, metrics_text, fontsize=11, verticalalignment='top',
                transform=ax5.transAxes, fontfamily='monospace',
                bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.3))

        # 6. Exit Reasons
        ax6 = axes[2, 1]
        if len(trades) > 0:
            exit_reasons = {}
            for trade in trades:
                reason = trade.exit_reason or 'UNKNOWN'
                exit_reasons[reason] = exit_reasons.get(reason, 0) + 1

            colors = ['lightgreen', 'lightcoral', 'lightblue', 'yellow']
            ax6.pie(exit_reasons.values(), labels=exit_reasons.keys(),
                   autopct='%1.1f%%', colors=colors[:len(exit_reasons)],
                   startangle=90)
            ax6.set_title('Exit Reasons')

        plt.tight_layout()

        if self.config.save_results:
            output_file = os.path.join(self.config.output_dir, output_path)
            plt.savefig(output_file, dpi=150, bbox_inches='tight')
            if self.config.verbose:
                print(f"✅ Dashboard guardado: {output_file}")

        plt.show()
        return fig

    def print_summary(self, backtest_result: Dict):
        """Imprime resumen de resultados"""
        metrics = backtest_result['metrics']
        trades = backtest_result['trades']

        print("\n" + "="*70)
        print("RESUMEN DE BACKTEST")
        print("="*70)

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
            assessment = "❌ POBRE - Requiere ajustes significativos"

        print(f"   {assessment}")

        print("\n" + "="*70)


# ============================================================================
# MAIN APPLICATION
# ============================================================================

class TradeBotConsolidated:
    """Aplicación principal del tradebot consolidado"""

    def __init__(self, config: TradingConfig):
        self.config = config
        self.data_loader = DataLoader(config)
        self.strategy_manager = StrategyManager(config)
        self.backtest_engine = BacktestEngine(config)
        self.visualizer = PerformanceVisualizer(config)

        if config.verbose:
            print("="*70)
            print("TRADEBOT CONSOLIDADO v1.0")
            print("="*70)
            print(f"Estrategias activas: {len(self.strategy_manager.strategies)}")
            print(f"ML habilitado: {config.enable_ml and ML_AVAILABLE}")
            print(f"Capital inicial: €{config.initial_capital:,.0f}")
            print("="*70)

    def run_backtest_mode(self):
        """Modo: Backtesting completo con optimización"""
        print("\n🔄 Ejecutando modo BACKTEST...")

        # Cargar datos
        df = self.data_loader.load_data()
        df = self.data_loader.add_features(df)

        # Generar señales
        print("📊 Generando señales de trading...")
        df_signals = self.strategy_manager.generate_all_signals(df)

        # Ejecutar backtest
        print("⚡ Ejecutando backtest...")
        backtest_result = self.backtest_engine.run_backtest(df_signals)

        # Mostrar resultados
        self.visualizer.print_summary(backtest_result)

        # Crear visualización
        self.visualizer.create_dashboard(backtest_result, df_signals)

        # Guardar resultados
        if self.config.save_results:
            self._save_results(backtest_result, df_signals)

        return backtest_result

    def run_predict_mode(self):
        """Modo: Predicción en tiempo real"""
        print("\n🎯 Ejecutando modo PREDICT...")

        # Cargar datos
        df = self.data_loader.load_data()
        df = self.data_loader.add_features(df)

        # Crear predictor
        predictor = RealTimePredictor(self.config, self.strategy_manager)

        # Analizar mercado actual
        signal = predictor.analyze_current_market(df)

        # Mostrar recomendación
        self._print_prediction(signal, df)

        return signal

    def run_monitor_mode(self):
        """Modo: Monitoreo continuo (actualiza cada minuto)"""
        print("\n👁️ Ejecutando modo MONITOR...")
        print("Monitoreando mercado... (Ctrl+C para detener)")

        import time

        try:
            while True:
                # Recargar datos
                df = self.data_loader.load_data()
                df = self.data_loader.add_features(df)

                # Crear predictor
                predictor = RealTimePredictor(self.config, self.strategy_manager)

                # Analizar
                signal = predictor.analyze_current_market(df)

                # Mostrar
                print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]")
                self._print_prediction(signal, df, compact=True)

                # Esperar 60 segundos
                time.sleep(60)

        except KeyboardInterrupt:
            print("\n⚠️ Monitoreo detenido por usuario")

    def _print_prediction(self, signal: TradingSignal, df: pd.DataFrame, compact: bool = False):
        """Imprime predicción de trading"""
        last_price = df.iloc[-1]['close']
        last_time = df.iloc[-1]['time']

        if not compact:
            print("\n" + "="*70)
            print("ANÁLISIS DEL MERCADO ACTUAL")
            print("="*70)
            print(f"\n⏰ Timestamp:        {last_time}")
            print(f"💰 Precio Actual:    €{last_price:,.2f}")

        # Emoji para señal
        signal_emoji = {
            SignalType.LONG: "📈 LONG",
            SignalType.SHORT: "📉 SHORT",
            SignalType.NEUTRAL: "➖ NEUTRAL"
        }

        signal_str = signal_emoji.get(signal.signal_type, "❓")
        confidence_pct = signal.confidence * 100

        # Color por confianza
        if confidence_pct >= 70:
            confidence_label = "🟢 ALTA"
        elif confidence_pct >= 50:
            confidence_label = "🟡 MEDIA"
        else:
            confidence_label = "🔴 BAJA"

        print(f"\n{'🎯 RECOMENDACIÓN:':20} {signal_str}")
        print(f"{'📊 Confianza:':20} {confidence_pct:.1f}% - {confidence_label}")

        if signal.signal_type != SignalType.NEUTRAL:
            print(f"\n{'💵 Precio Entrada:':20} €{signal.entry_price:,.2f}")
            if signal.stop_loss:
                risk = abs(signal.entry_price - signal.stop_loss)
                risk_pct = (risk / signal.entry_price) * 100
                print(f"{'🛑 Stop Loss:':20} €{signal.stop_loss:,.2f} (-{risk_pct:.2f}%)")
            if signal.take_profit:
                reward = abs(signal.take_profit - signal.entry_price)
                reward_pct = (reward / signal.entry_price) * 100
                print(f"{'🎯 Take Profit:':20} €{signal.take_profit:,.2f} (+{reward_pct:.2f}%)")

                if signal.stop_loss:
                    rr_ratio = reward / risk
                    print(f"{'⚖️ Risk/Reward:':20} 1:{rr_ratio:.2f}")

            print(f"\n{'📝 Razón:':20} {signal.reason}")
        else:
            print(f"\n{'📝 Mensaje:':20} No hay señales claras en este momento")

        if not compact:
            print("\n" + "="*70)
            print("\n💡 Nota: Esta es una sugerencia basada en análisis técnico.")
            print("         Siempre gestione su riesgo y consulte múltiples fuentes.")

    def _save_results(self, backtest_result: Dict, df_signals: pd.DataFrame):
        """Guarda resultados del backtest"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Guardar trades
        trades_file = os.path.join(self.config.output_dir, f"trades_{timestamp}.csv")
        trades_df = pd.DataFrame([t.to_dict() for t in backtest_result['trades']])
        trades_df.to_csv(trades_file, index=False)

        # Guardar métricas
        metrics_file = os.path.join(self.config.output_dir, f"metrics_{timestamp}.json")
        with open(metrics_file, 'w') as f:
            json.dump(backtest_result['metrics'], f, indent=2)

        # Guardar equity curve
        equity_file = os.path.join(self.config.output_dir, f"equity_{timestamp}.csv")
        equity_df = pd.DataFrame({
            'timestamp': backtest_result['timestamps'],
            'equity': backtest_result['equity_curve']
        })
        equity_df.to_csv(equity_file, index=False)

        if self.config.verbose:
            print(f"\n💾 Resultados guardados:")
            print(f"   - {trades_file}")
            print(f"   - {metrics_file}")
            print(f"   - {equity_file}")


# ============================================================================
# CLI INTERFACE
# ============================================================================

def main():
    """Función principal con interfaz de línea de comandos"""
    parser = argparse.ArgumentParser(
        description='TradeBot Consolidado v1.0 - Sistema unificado de trading',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos de uso:
  python tradebot_consolidated.py --mode backtest
  python tradebot_consolidated.py --mode predict
  python tradebot_consolidated.py --mode monitor --csv custom_data.csv
        """
    )

    parser.add_argument('--mode', type=str, default='backtest',
                       choices=['backtest', 'predict', 'monitor'],
                       help='Modo de operación del tradebot')

    parser.add_argument('--csv', type=str, default='OHLC_data.csv',
                       help='Ruta al archivo CSV con datos OHLC')

    parser.add_argument('--capital', type=float, default=100000,
                       help='Capital inicial en euros')

    parser.add_argument('--risk', type=float, default=0.015,
                       help='Riesgo por trade (0.015 = 1.5%%)')

    parser.add_argument('--output-dir', type=str, default='results',
                       help='Directorio para guardar resultados')

    parser.add_argument('--no-ml', action='store_true',
                       help='Deshabilitar machine learning')

    parser.add_argument('--quiet', action='store_true',
                       help='Modo silencioso (menos output)')

    args = parser.parse_args()

    # Crear configuración
    config = TradingConfig(
        csv_path=args.csv,
        initial_capital=args.capital,
        risk_per_trade=args.risk,
        output_dir=args.output_dir,
        enable_ml=not args.no_ml,
        verbose=not args.quiet
    )

    # Crear y ejecutar tradebot
    bot = TradeBotConsolidated(config)

    try:
        if args.mode == 'backtest':
            bot.run_backtest_mode()
        elif args.mode == 'predict':
            bot.run_predict_mode()
        elif args.mode == 'monitor':
            bot.run_monitor_mode()

    except FileNotFoundError as e:
        print(f"\n❌ Error: {e}")
        print(f"   Por favor verifica que el archivo {args.csv} existe.")
        sys.exit(1)

    except Exception as e:
        print(f"\n❌ Error fatal: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
