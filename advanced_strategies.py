# advanced_strategies.py - Advanced DAX Trading Strategies
import pandas as pd
import numpy as np
from numba import jit
from sklearn.mixture import GaussianMixture
import warnings
warnings.filterwarnings('ignore')

class AdvancedStrategyManager:
    """Advanced strategy management with regime detection and ensemble methods"""
    
    def __init__(self):
        self.regime_detector = RegimeDetector()
        self.strategies = {
            'gap_fade': GapFadeStrategy(),
            'vwap_reversion': VWAPReversionStrategy(),
            'momentum_breakout': MomentumBreakoutStrategy(),
            'opening_range': OpeningRangeStrategy()
        }
        
    def generate_strategy_signals(self, df, strategy_name):
        """Generate signals for a specific strategy"""
        if strategy_name not in self.strategies:
            raise ValueError(f"Unknown strategy: {strategy_name}")
        
        strategy = self.strategies[strategy_name]
        signals = strategy.generate_signals(df)
        
        return self._format_signals(signals, len(df))
    
    def generate_ensemble_signals(self, df):
        """Generate ensemble signals combining all strategies"""
        # Detect current market regime
        regime = self.regime_detector.detect_regime(df)
        
        # Generate signals from all strategies
        all_signals = {}
        for strategy_name, strategy in self.strategies.items():
            signals = strategy.generate_signals(df)
            all_signals[strategy_name] = self._format_signals(signals, len(df))
        
        # Combine signals with regime-aware weighting
        ensemble_signals = self._combine_signals_with_regime(all_signals, regime, df)
        
        return ensemble_signals
    
    def _format_signals(self, signals, data_length):
        """Format signals to consistent structure"""
        if isinstance(signals, dict):
            return signals
        
        # Convert to standard format
        formatted = {
            'signal': np.zeros(data_length),
            'confidence': np.zeros(data_length),
            'strength': np.zeros(data_length)
        }
        
        if hasattr(signals, '__len__') and len(signals) == data_length:
            formatted['signal'] = np.array(signals)
            formatted['confidence'] = np.abs(formatted['signal'])
            formatted['strength'] = formatted['confidence']
        
        return formatted
    
    def _combine_signals_with_regime(self, all_signals, regime, df):
        """Combine signals with regime-aware weighting"""
        n = len(df)
        combined = {
            'signal': np.zeros(n),
            'confidence': np.zeros(n),
            'strength': np.zeros(n)
        }
        
        # Regime-based strategy weights
        regime_weights = self._get_regime_weights(regime)
        
        for i in range(n):
            total_signal = 0.0
            total_confidence = 0.0
            total_weight = 0.0
            
            current_regime = regime[i] if len(regime) > i else 'neutral'
            
            for strategy_name, signals in all_signals.items():
                weight = regime_weights.get(current_regime, {}).get(strategy_name, 0.25)
                
                signal = signals['signal'][i] if i < len(signals['signal']) else 0
                confidence = signals['confidence'][i] if i < len(signals['confidence']) else 0
                
                total_signal += signal * confidence * weight
                total_confidence += confidence * weight
                total_weight += weight
            
            if total_weight > 0:
                combined['signal'][i] = 1 if total_signal > 0.3 else -1 if total_signal < -0.3 else 0
                combined['confidence'][i] = min(total_confidence / total_weight, 1.0)
                combined['strength'][i] = combined['confidence'][i]
        
        return combined
    
    def _get_regime_weights(self, regime):
        """Get strategy weights for different market regimes"""
        return {
            'low_volatility': {
                'gap_fade': 0.15,
                'vwap_reversion': 0.40,
                'momentum_breakout': 0.20,
                'opening_range': 0.25
            },
            'high_volatility': {
                'gap_fade': 0.35,
                'vwap_reversion': 0.15,
                'momentum_breakout': 0.35,
                'opening_range': 0.15
            },
            'trending': {
                'gap_fade': 0.20,
                'vwap_reversion': 0.20,
                'momentum_breakout': 0.45,
                'opening_range': 0.15
            },
            'neutral': {
                'gap_fade': 0.30,
                'vwap_reversion': 0.25,
                'momentum_breakout': 0.30,
                'opening_range': 0.15
            }
        }
    
    def combine_with_ml_signals(self, ensemble_signals, ml_signals):
        """Combine ensemble signals with ML signals"""
        combined = ensemble_signals.copy()
        
        for i in range(len(combined['signal'])):
            if i < len(ml_signals['signal']):
                # ML signal confirmation
                ml_signal = ml_signals['signal'][i]
                ml_confidence = ml_signals.get('confidence', [0.5])[i]
                
                # Only modify if ML has high confidence
                if ml_confidence > 0.7:
                    if ml_signal * combined['signal'][i] > 0:
                        # Reinforce signal
                        combined['confidence'][i] = min(combined['confidence'][i] * 1.2, 1.0)
                    elif abs(ml_signal) > 0:
                        # Contradictory signal - reduce confidence
                        combined['confidence'][i] *= 0.7
        
        return combined


class RegimeDetector:
    """Market regime detection using multiple methods"""
    
    def __init__(self):
        self.hmm_model = None
        self.volatility_threshold_high = 1.5
        self.volatility_threshold_low = 0.7
        
    def detect_regime(self, df):
        """Detect market regime for each point in time"""
        regimes = []
        
        # Calculate regime indicators
        volatility_regime = self._detect_volatility_regime(df)
        momentum_regime = self._detect_momentum_regime(df)
        volume_regime = self._detect_volume_regime(df)
        
        # Combine regimes
        for i in range(len(df)):
            vol_reg = volatility_regime[i] if i < len(volatility_regime) else 'neutral'
            mom_reg = momentum_regime[i] if i < len(momentum_regime) else 'neutral'
            vol_vol_reg = volume_regime[i] if i < len(volume_regime) else 'neutral'
            
            # Simple majority voting
            regime_votes = [vol_reg, mom_reg, vol_vol_reg]
            regime = max(set(regime_votes), key=regime_votes.count)
            regimes.append(regime)
        
        return regimes
    
    def _detect_volatility_regime(self, df):
        """Detect volatility-based regimes"""
        if 'Volatility_20' not in df.columns:
            return ['neutral'] * len(df)
        
        volatility = df['Volatility_20'].fillna(df['Volatility_20'].mean())
        vol_ma = volatility.rolling(60).mean()
        vol_ratio = volatility / vol_ma
        
        regimes = []
        for ratio in vol_ratio:
            if pd.isna(ratio):
                regimes.append('neutral')
            elif ratio > self.volatility_threshold_high:
                regimes.append('high_volatility')
            elif ratio < self.volatility_threshold_low:
                regimes.append('low_volatility')
            else:
                regimes.append('neutral')
        
        return regimes
    
    def _detect_momentum_regime(self, df):
        """Detect momentum-based regimes"""
        if 'Momentum_20' not in df.columns:
            return ['neutral'] * len(df)
        
        momentum = df['Momentum_20'].fillna(0)
        momentum_ma = momentum.rolling(20).mean()
        
        regimes = []
        for mom in momentum_ma:
            if pd.isna(mom):
                regimes.append('neutral')
            elif abs(mom) > 0.01:  # Strong momentum
                regimes.append('trending')
            else:
                regimes.append('neutral')
        
        return regimes
    
    def _detect_volume_regime(self, df):
        """Detect volume-based regimes"""
        if 'VolumeRatio_20' not in df.columns:
            return ['neutral'] * len(df)
        
        volume_ratio = df['VolumeRatio_20'].fillna(1.0)
        
        regimes = []
        for ratio in volume_ratio:
            if ratio > 1.5:
                regimes.append('high_volatility')  # High volume often means volatility
            elif ratio < 0.7:
                regimes.append('low_volatility')
            else:
                regimes.append('neutral')
        
        return regimes


class BaseStrategy:
    """Base class for all trading strategies"""
    
    def __init__(self):
        self.name = "BaseStrategy"
        
    def generate_signals(self, df):
        """Generate trading signals - to be implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement generate_signals method")
    
    def _validate_dataframe(self, df):
        """Validate that dataframe has required columns"""
        required_cols = ['Datetime', 'O', 'H', 'L', 'C']
        missing = [col for col in required_cols if col not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {missing}")


class GapFadeStrategy(BaseStrategy):
    """Gap fade/continuation strategy optimized for DAX"""
    
    def __init__(self):
        super().__init__()
        self.name = "GapFadeStrategy"
        self.gap_threshold = 0.002  # 0.2%
        self.strong_gap_threshold = 0.005  # 0.5%
        
    def generate_signals(self, df):
        """Generate gap-based signals"""
        self._validate_dataframe(df)
        
        signals = {
            'signal': np.zeros(len(df)),
            'confidence': np.zeros(len(df)),
            'strength': np.zeros(len(df))
        }
        
        # Detect session openings
        df_copy = df.copy()
        df_copy['Hour'] = df_copy['Datetime'].dt.hour
        df_copy['Minute'] = df_copy['Datetime'].dt.minute
        df_copy['IsOpen'] = (df_copy['Hour'] == 9) & (df_copy['Minute'] == 0)
        
        # Calculate gaps
        df_copy['PrevClose'] = df_copy['C'].shift(1)
        df_copy['Gap'] = (df_copy['O'] - df_copy['PrevClose']) / df_copy['PrevClose']
        
        for i in range(1, len(df)):
            if not df_copy.iloc[i]['IsOpen']:
                continue
                
            gap = df_copy.iloc[i]['Gap']
            
            if pd.isna(gap):
                continue
                
            # Strategy logic
            if abs(gap) > self.strong_gap_threshold:
                # Strong gaps tend to continue
                signals['signal'][i] = 1 if gap > 0 else -1
                signals['confidence'][i] = min(abs(gap) * 200, 1.0)
                signals['strength'][i] = signals['confidence'][i]
                
            elif abs(gap) > self.gap_threshold:
                # Weak gaps tend to fade
                signals['signal'][i] = -1 if gap > 0 else 1
                signals['confidence'][i] = min(abs(gap) * 100, 0.8)
                signals['strength'][i] = signals['confidence'][i]
        
        return signals


class VWAPReversionStrategy(BaseStrategy):
    """VWAP mean reversion strategy for lunch hours"""
    
    def __init__(self):
        super().__init__()
        self.name = "VWAPReversionStrategy"
        self.deviation_threshold = 0.003  # 0.3%
        self.strong_deviation_threshold = 0.005  # 0.5%
        
    def generate_signals(self, df):
        """Generate VWAP reversion signals"""
        self._validate_dataframe(df)
        
        signals = {
            'signal': np.zeros(len(df)),
            'confidence': np.zeros(len(df)),
            'strength': np.zeros(len(df))
        }
        
        # Calculate VWAP
        df_copy = df.copy()
        df_copy['TypicalPrice'] = (df_copy['H'] + df_copy['L'] + df_copy['C']) / 3
        df_copy['VWAP'] = self._calculate_vwap(df_copy['TypicalPrice'].values, df_copy['V'].values)
        
        # Session detection
        df_copy['Hour'] = df_copy['Datetime'].dt.hour
        df_copy['IsLunchSession'] = (df_copy['Hour'] >= 12) & (df_copy['Hour'] <= 14)
        
        for i in range(390, len(df)):  # Start after VWAP calculation period
            if not df_copy.iloc[i]['IsLunchSession']:
                continue
                
            current_price = df_copy.iloc[i]['TypicalPrice']
            vwap_price = df_copy.iloc[i]['VWAP']
            
            if pd.isna(vwap_price) or vwap_price == 0:
                continue
                
            deviation = (current_price - vwap_price) / vwap_price
            
            if abs(deviation) > self.deviation_threshold:
                # Mean reversion signal
                signals['signal'][i] = -1 if deviation > 0 else 1
                signals['confidence'][i] = min(abs(deviation) * 200, 1.0)
                signals['strength'][i] = signals['confidence'][i]
        
        return signals
    
    @staticmethod
    @jit(nopython=True)
    def _calculate_vwap(prices, volumes, window=390):
        """Calculate Volume Weighted Average Price"""
        vwap = np.zeros_like(prices)
        
        for i in range(window, len(prices)):
            price_window = prices[i-window:i]
            volume_window = volumes[i-window:i]
            
            total_volume = np.sum(volume_window)
            if total_volume > 0:
                vwap[i] = np.sum(price_window * volume_window) / total_volume
            else:
                vwap[i] = prices[i]
        
        return vwap


class MomentumBreakoutStrategy(BaseStrategy):
    """Momentum breakout strategy for trending sessions"""
    
    def __init__(self):
        super().__init__()
        self.name = "MomentumBreakoutStrategy"
        self.momentum_threshold = 0.002  # 0.2%
        self.volume_threshold = 1.2
        
    def generate_signals(self, df):
        """Generate momentum breakout signals"""
        self._validate_dataframe(df)
        
        signals = {
            'signal': np.zeros(len(df)),
            'confidence': np.zeros(len(df)),
            'strength': np.zeros(len(df))
        }
        
        # Check required columns
        if 'Momentum_20' not in df.columns or 'RSI' not in df.columns:
            return signals
        
        df_copy = df.copy()
        df_copy['Hour'] = df_copy['Datetime'].dt.hour
        df_copy['IsTrendingSession'] = (
            ((df_copy['Hour'] >= 10) & (df_copy['Hour'] <= 12)) |
            ((df_copy['Hour'] >= 14) & (df_copy['Hour'] <= 17))
        )
        
        for i in range(20, len(df)):
            if not df_copy.iloc[i]['IsTrendingSession']:
                continue
            
            momentum = df_copy.iloc[i]['Momentum_20']
            rsi = df_copy.iloc[i]['RSI']
            volume_ratio = df_copy.iloc[i].get('VolumeRatio_20', 1.0)
            
            if pd.isna(momentum) or pd.isna(rsi):
                continue
            
            # Momentum conditions
            strong_momentum = abs(momentum) > self.momentum_threshold
            volume_confirmation = volume_ratio > self.volume_threshold
            
            if strong_momentum and volume_confirmation:
                if momentum > 0 and rsi < 70:  # Bullish momentum, not overbought
                    signals['signal'][i] = 1
                    signals['confidence'][i] = min(momentum * 300 * volume_ratio, 1.0)
                elif momentum < 0 and rsi > 30:  # Bearish momentum, not oversold
                    signals['signal'][i] = -1
                    signals['confidence'][i] = min(abs(momentum) * 300 * volume_ratio, 1.0)
                
                signals['strength'][i] = signals['confidence'][i]
        
        return signals


class OpeningRangeStrategy(BaseStrategy):
    """Opening Range Breakout with asymmetric DAX optimization"""
    
    def __init__(self):
        super().__init__()
        self.name = "OpeningRangeStrategy"
        self.long_multiplier = 0.4  # Asymmetric for DAX upward bias
        self.short_multiplier = 0.9
        self.min_range_pct = 0.002  # 0.2%
        
    def generate_signals(self, df):
        """Generate opening range breakout signals"""
        self._validate_dataframe(df)
        
        signals = {
            'signal': np.zeros(len(df)),
            'confidence': np.zeros(len(df)),
            'strength': np.zeros(len(df))
        }
        
        df_copy = df.copy()
        df_copy['Hour'] = df_copy['Datetime'].dt.hour
        df_copy['Minute'] = df_copy['Datetime'].dt.minute
        
        # Track opening ranges
        opening_high = -np.inf
        opening_low = np.inf
        in_opening_range = False
        
        for i in range(len(df)):
            hour, minute = df_copy.iloc[i]['Hour'], df_copy.iloc[i]['Minute']
            current_price = df_copy.iloc[i]['C']
            current_high = df_copy.iloc[i]['H']
            current_low = df_copy.iloc[i]['L']
            
            # Start of opening range (09:00)
            if hour == 9 and minute == 0:
                opening_high = current_high
                opening_low = current_low
                in_opening_range = True
                
            # During opening range (09:00-09:30)
            elif in_opening_range and hour == 9 and minute < 30:
                opening_high = max(opening_high, current_high)
                opening_low = min(opening_low, current_low)
                
            # After opening range (09:30+)
            elif hour == 9 and minute >= 30:
                if in_opening_range:
                    in_opening_range = False
                
                # Calculate range
                if opening_high > opening_low:
                    range_size = (opening_high - opening_low) / opening_low
                    
                    # Only trade if range is significant
                    if range_size > self.min_range_pct:
                        long_trigger = opening_high * (1 + self.long_multiplier * 0.001)
                        short_trigger = opening_low * (1 - self.short_multiplier * 0.001)
                        
                        if current_price > long_trigger:
                            signals['signal'][i] = 1
                            signals['confidence'][i] = min(range_size * 500, 1.0)
                        elif current_price < short_trigger:
                            signals['signal'][i] = -1
                            signals['confidence'][i] = min(range_size * 500, 1.0)
                        
                        signals['strength'][i] = signals['confidence'][i]
        
        return signals
