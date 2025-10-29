# data_manager.py - Advanced Data Management System
import pandas as pd
import numpy as np
from numba import jit
import warnings
from datetime import datetime, time
import os

warnings.filterwarnings('ignore')

class DataManager:
    """Advanced data management with optimized feature engineering"""
    
    def __init__(self):
        self.feature_cache = {}
        self.data_cache = {}
        
    def load_data(self, file_path):
        """Load and validate OHLC data"""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Data file not found: {file_path}")
        
        # Try to load from cache first
        cache_key = f"{file_path}_{os.path.getmtime(file_path)}"
        if cache_key in self.data_cache:
            return self.data_cache[cache_key].copy()
        
        # Load data
        df = pd.read_csv(file_path)
        
        # Handle different column naming conventions
        column_mapping = self._detect_column_mapping(df.columns)
        df = df.rename(columns=column_mapping)
        
        # Ensure required columns exist
        required_cols = ['Datetime', 'O', 'H', 'L', 'C']
        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            raise ValueError(f"Missing required columns: {missing_cols}")
        
        # Convert datetime
        df['Datetime'] = pd.to_datetime(df['Datetime'])
        
        # Create volume if missing
        if 'V' not in df.columns:
            df['V'] = self._estimate_volume(df)
        
        # Sort by datetime
        df = df.sort_values('Datetime').reset_index(drop=True)
        
        # Basic validation
        self._validate_data(df)
        
        # Cache the data
        self.data_cache[cache_key] = df.copy()
        
        return df
    
    def _detect_column_mapping(self, columns):
        """Detect column mapping from various naming conventions"""
        mapping = {}
        columns_lower = [col.lower() for col in columns]
        
        for col in columns:
            col_lower = col.lower()
            if col_lower in ['t', 'time', 'datetime', 'timestamp']:
                mapping[col] = 'Datetime'
            elif col_lower in ['o', 'open']:
                mapping[col] = 'O'
            elif col_lower in ['h', 'high']:
                mapping[col] = 'H'
            elif col_lower in ['l', 'low']:
                mapping[col] = 'L'
            elif col_lower in ['c', 'close']:
                mapping[col] = 'C'
            elif col_lower in ['v', 'volume']:
                mapping[col] = 'V'
        
        return mapping
    
    def _estimate_volume(self, df):
        """Estimate volume based on price movement and volatility"""
        price_change = abs(df['C'].pct_change().fillna(0))
        volatility = (df['H'] - df['L']) / df['C']
        
        # Simple volume estimation based on price activity
        estimated_volume = (price_change + volatility) * 1000000
        return estimated_volume.fillna(estimated_volume.mean())
    
    def _validate_data(self, df):
        """Validate data quality"""
        # Check for missing values
        if df[['O', 'H', 'L', 'C']].isnull().any().any():
            print("Warning: Missing values detected in OHLC data")
        
        # Check for impossible prices
        invalid_bars = (df['H'] < df['L']).sum()
        if invalid_bars > 0:
            print(f"Warning: {invalid_bars} bars with High < Low")
        
        # Check for zero/negative prices
        zero_prices = (df[['O', 'H', 'L', 'C']] <= 0).any(axis=1).sum()
        if zero_prices > 0:
            print(f"Warning: {zero_prices} bars with zero/negative prices")
    
    def prepare_features(self, df):
        """Prepare advanced features for trading strategies"""
        # Cache key for features
        cache_key = f"features_{len(df)}_{hash(str(df['C'].iloc[:10].values))}"
        if cache_key in self.feature_cache:
            cached_features = self.feature_cache[cache_key]
            for col, values in cached_features.items():
                if col not in df.columns:
                    df[col] = values
            return df
        
        # Time-based features
        df = self._add_time_features(df)
        
        # Price-based features
        df = self._add_price_features(df)
        
        # Volume-based features
        df = self._add_volume_features(df)
        
        # Technical indicators
        df = self._add_technical_indicators(df)
        
        # Session-based features
        df = self._add_session_features(df)
        
        # Cross-asset features (placeholder for future implementation)
        df = self._add_cross_asset_features(df)
        
        # Cache new features
        new_features = {col: df[col].values for col in df.columns 
                       if col not in ['Datetime', 'O', 'H', 'L', 'C', 'V']}
        self.feature_cache[cache_key] = new_features
        
        return df
    
    def _add_time_features(self, df):
        """Add time-based features"""
        df = df.copy()
        df['Hour'] = df['Datetime'].dt.hour
        df['Minute'] = df['Datetime'].dt.minute
        df['DayOfWeek'] = df['Datetime'].dt.dayofweek
        df['IsMonday'] = (df['DayOfWeek'] == 0).astype(int)
        df['IsFriday'] = (df['DayOfWeek'] == 4).astype(int)
        
        # Session indicators
        sessions = {
            'PreMarket': (7.5, 9.0),
            'Opening': (9.0, 10.5),
            'Morning': (10.5, 12.0),
            'Lunch': (12.0, 14.0),
            'Afternoon': (14.0, 17.5),
            'Closing': (17.5, 22.0)
        }
        
        df['TimeDecimal'] = df['Hour'] + df['Minute'] / 60.0
        
        for session_name, (start, end) in sessions.items():
            df[f'Is{session_name}'] = (
                (df['TimeDecimal'] >= start) & (df['TimeDecimal'] < end)
            ).astype(int)
        
        return df
    
    def _add_price_features(self, df):
        """Add price-based features"""
        df = df.copy()
        
        # Basic price features
        df['HL2'] = (df['H'] + df['L']) / 2
        df['HLC3'] = (df['H'] + df['L'] + df['C']) / 3
        df['OHLC4'] = (df['O'] + df['H'] + df['L'] + df['C']) / 4
        
        # Price changes and returns
        df['PriceChange'] = df['C'] - df['O']
        df['PriceChangePercent'] = (df['C'] - df['O']) / df['O']
        df['Returns'] = df['C'].pct_change()
        df['LogReturns'] = np.log(df['C'] / df['C'].shift(1))
        
        # Gap analysis
        df['Gap'] = df['O'] - df['C'].shift(1)
        df['GapPercent'] = df['Gap'] / df['C'].shift(1)
        df['HasGap'] = (abs(df['GapPercent']) > 0.002).astype(int)
        
        # Range analysis
        df['Range'] = df['H'] - df['L']
        df['RangePercent'] = df['Range'] / df['C']
        df['BodySize'] = abs(df['C'] - df['O'])
        df['BodyPercent'] = df['BodySize'] / df['Range']
        
        # Momentum features
        for period in [5, 10, 20, 60]:
            df[f'Momentum_{period}'] = df['C'].pct_change(period)
            df[f'PriceVelocity_{period}'] = (
                df['C'] - df['C'].shift(period)
            ) / period
        
        # Volatility features
        for period in [5, 10, 20]:
            df[f'Volatility_{period}'] = df['Returns'].rolling(period).std()
            df[f'RangeVolatility_{period}'] = df['RangePercent'].rolling(period).std()
        
        return df
    
    def _add_volume_features(self, df):
        """Add volume-based features"""
        df = df.copy()
        
        # Volume ratios
        for period in [5, 10, 20]:
            df[f'VolumeRatio_{period}'] = df['V'] / df['V'].rolling(period).mean()
        
        # Price-Volume features
        df['PriceVolumeProduct'] = df['PriceChangePercent'] * df['V']
        df['VolumeWeightedPrice'] = (df['HLC3'] * df['V']).rolling(20).sum() / df['V'].rolling(20).sum()
        
        # On-Balance Volume approximation
        df['OBV'] = (df['Returns'].apply(lambda x: 1 if x > 0 else -1 if x < 0 else 0) * df['V']).cumsum()
        
        return df
    
    def _add_technical_indicators(self, df):
        """Add technical indicators using optimized calculations"""
        df = df.copy()
        
        # Simple Moving Averages
        for period in [5, 10, 20, 50]:
            df[f'SMA_{period}'] = df['C'].rolling(period).mean()
        
        # Exponential Moving Averages
        for period in [5, 10, 20, 50]:
            df[f'EMA_{period}'] = df['C'].ewm(span=period).mean()
        
        # RSI
        df['RSI'] = self._calculate_rsi(df['C'].values)
        
        # ATR
        df['ATR'] = self._calculate_atr(df['H'].values, df['L'].values, df['C'].values)
        
        # Bollinger Bands
        bb_upper, bb_middle, bb_lower = self._calculate_bollinger_bands(df['C'].values)
        df['BB_Upper'] = bb_upper
        df['BB_Middle'] = bb_middle
        df['BB_Lower'] = bb_lower
        df['BB_Width'] = (bb_upper - bb_lower) / bb_middle
        df['BB_Position'] = (df['C'] - bb_lower) / (bb_upper - bb_lower)
        
        # MACD
        macd, macd_signal, macd_histogram = self._calculate_macd(df['C'].values)
        df['MACD'] = macd
        df['MACD_Signal'] = macd_signal
        df['MACD_Histogram'] = macd_histogram
        
        # Stochastic
        df['Stoch_K'], df['Stoch_D'] = self._calculate_stochastic(
            df['H'].values, df['L'].values, df['C'].values
        )
        
        return df
    
    @staticmethod
    @jit(nopython=True)
    def _calculate_rsi(prices, period=14):
        """Optimized RSI calculation"""
        rsi = np.full(len(prices), 50.0)
        if len(prices) <= period:
            return rsi
        
        deltas = np.diff(prices)
        seed = deltas[:period]
        up = seed[seed >= 0].sum() / period
        down = -seed[seed < 0].sum() / period
        
        if down == 0:
            return rsi
        
        rs = up / down
        rsi[period] = 100.0 - 100.0 / (1.0 + rs)
        
        for i in range(period + 1, len(prices)):
            delta = deltas[i - 1]
            if delta > 0:
                upval = delta
                downval = 0.0
            else:
                upval = 0.0
                downval = -delta
            
            up = (up * (period - 1) + upval) / period
            down = (down * (period - 1) + downval) / period
            
            if down == 0:
                rsi[i] = 100.0
            else:
                rs = up / down
                rsi[i] = 100.0 - 100.0 / (1.0 + rs)
        
        return rsi
    
    @staticmethod
    @jit(nopython=True)
    def _calculate_atr(high, low, close, period=14):
        """Optimized ATR calculation"""
        atr = np.zeros(len(high))
        if len(high) <= period:
            return atr
        
        # Calculate True Range
        tr = np.zeros(len(high))
        for i in range(1, len(high)):
            tr[i] = max(
                high[i] - low[i],
                abs(high[i] - close[i-1]),
                abs(low[i] - close[i-1])
            )
        
        # Calculate ATR
        atr[period] = np.mean(tr[1:period+1])
        for i in range(period + 1, len(high)):
            atr[i] = (atr[i-1] * (period - 1) + tr[i]) / period
        
        return atr
    
    def _calculate_bollinger_bands(self, prices, period=20, std_dev=2):
        """Calculate Bollinger Bands"""
        if len(prices) < period:
            return np.zeros(len(prices)), np.zeros(len(prices)), np.zeros(len(prices))
        
        prices_series = pd.Series(prices)
        middle = prices_series.rolling(period).mean().fillna(0).values
        std = prices_series.rolling(period).std().fillna(0).values
        
        upper = middle + (std * std_dev)
        lower = middle - (std * std_dev)
        
        return upper, middle, lower
    
    def _calculate_macd(self, prices, fast=12, slow=26, signal=9):
        """Calculate MACD"""
        if len(prices) < slow:
            return np.zeros(len(prices)), np.zeros(len(prices)), np.zeros(len(prices))
        
        prices_series = pd.Series(prices)
        ema_fast = prices_series.ewm(span=fast).mean().fillna(0).values
        ema_slow = prices_series.ewm(span=slow).mean().fillna(0).values
        
        macd = ema_fast - ema_slow
        macd_series = pd.Series(macd)
        signal_line = macd_series.ewm(span=signal).mean().fillna(0).values
        histogram = macd - signal_line
        
        return macd, signal_line, histogram
    
    def _calculate_stochastic(self, high, low, close, k_period=14, d_period=3):
        """Calculate Stochastic oscillator"""
        if len(high) < k_period:
            return np.zeros(len(high)), np.zeros(len(high))
        
        high_series = pd.Series(high)
        low_series = pd.Series(low)
        close_series = pd.Series(close)
        
        lowest_low = low_series.rolling(k_period).min()
        highest_high = high_series.rolling(k_period).max()
        
        k_percent = ((close_series - lowest_low) / (highest_high - lowest_low)) * 100
        d_percent = k_percent.rolling(d_period).mean()
        
        return k_percent.fillna(50).values, d_percent.fillna(50).values
    
    def _add_session_features(self, df):
        """Add session-specific features"""
        df = df.copy()
        
        # Opening gap features
        df['IsSessionOpen'] = (df['Hour'] == 9) & (df['Minute'] == 0)
        df['OpeningGap'] = np.where(
            df['IsSessionOpen'], 
            df['GapPercent'], 
            0
        )
        
        # Opening range features
        df['OpeningRangeHigh'] = np.nan
        df['OpeningRangeLow'] = np.nan
        
        current_high = -np.inf
        current_low = np.inf
        in_opening_range = False
        
        for i in range(len(df)):
            hour, minute = df.iloc[i]['Hour'], df.iloc[i]['Minute']
            
            if hour == 9 and minute == 0:  # Start of session
                current_high = df.iloc[i]['H']
                current_low = df.iloc[i]['L']
                in_opening_range = True
            elif in_opening_range and hour == 9 and minute < 30:
                current_high = max(current_high, df.iloc[i]['H'])
                current_low = min(current_low, df.iloc[i]['L'])
            elif hour == 9 and minute >= 30:
                if in_opening_range:
                    in_opening_range = False
                df.loc[i, 'OpeningRangeHigh'] = current_high
                df.loc[i, 'OpeningRangeLow'] = current_low
        
        # Forward fill opening range values
        df['OpeningRangeHigh'] = df['OpeningRangeHigh'].fillna(method='ffill')
        df['OpeningRangeLow'] = df['OpeningRangeLow'].fillna(method='ffill')
        
        # Opening range breakout signals
        df['AboveORHigh'] = (df['C'] > df['OpeningRangeHigh']).astype(int)
        df['BelowORLow'] = (df['C'] < df['OpeningRangeLow']).astype(int)
        
        return df
    
    def _add_cross_asset_features(self, df):
        """Add placeholder for cross-asset features"""
        df = df.copy()
        
        # Placeholder for bond and currency momentum
        df['BondMomentum'] = 0.0
        df['CurrencyMomentum'] = 0.0
        df['CrossAssetSignal'] = 0.0
        
        return df
    
    def get_feature_importance(self, df):
        """Calculate basic feature importance metrics"""
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        numeric_cols = [col for col in numeric_cols if col not in ['O', 'H', 'L', 'C', 'V']]
        
        # Calculate correlation with forward returns
        df['ForwardReturn'] = df['Returns'].shift(-1)
        correlations = df[numeric_cols].corrwith(df['ForwardReturn']).abs().sort_values(ascending=False)
        
        return correlations.head(20).to_dict()
    
    def clean_data(self, df):
        """Clean data removing outliers and handling missing values"""
        df = df.copy()
        
        # Remove extreme outliers using z-score
        numeric_cols = ['Returns', 'RangePercent', 'PriceChangePercent']
        for col in numeric_cols:
            if col in df.columns:
                z_scores = np.abs((df[col] - df[col].mean()) / df[col].std())
                df = df[z_scores < 5]  # Remove extreme outliers
        
        # Fill remaining missing values
        df = df.fillna(method='ffill').fillna(method='bfill')
        
        return df.reset_index(drop=True)
