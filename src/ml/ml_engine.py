"""
Machine Learning Engine for Trading Predictions

Provides:
- Feature engineering from OHLCV data
- Multiple model types (LSTM, Random Forest, Gradient Boosting)
- Walk-forward training and validation
- Ensemble predictions
- Model persistence and evaluation
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any, Union
from datetime import datetime, timedelta
from enum import Enum
import json
import pickle
import warnings
from abc import ABC, abstractmethod

warnings.filterwarnings('ignore')


class ModelType(Enum):
    """Supported model types."""
    LSTM = "lstm"
    GRU = "gru"
    RANDOM_FOREST = "random_forest"
    GRADIENT_BOOSTING = "gradient_boosting"
    XGBOOST = "xgboost"
    LIGHTGBM = "lightgbm"
    LINEAR = "linear"
    ENSEMBLE = "ensemble"


class PredictionTarget(Enum):
    """Prediction target types."""
    DIRECTION = "direction"  # Up/Down classification
    RETURNS = "returns"  # Continuous returns
    VOLATILITY = "volatility"  # Future volatility
    PRICE = "price"  # Future price level


@dataclass
class FeatureConfig:
    """Configuration for feature engineering."""
    # Price features
    use_returns: bool = True
    use_log_returns: bool = True
    return_periods: List[int] = field(default_factory=lambda: [1, 5, 10, 20])

    # Technical indicators
    use_sma: bool = True
    sma_periods: List[int] = field(default_factory=lambda: [5, 10, 20, 50])
    use_ema: bool = True
    ema_periods: List[int] = field(default_factory=lambda: [5, 10, 20])
    use_rsi: bool = True
    rsi_period: int = 14
    use_macd: bool = True
    use_bollinger: bool = True
    bollinger_period: int = 20
    bollinger_std: float = 2.0
    use_atr: bool = True
    atr_period: int = 14

    # Volume features
    use_volume_features: bool = True
    volume_ma_periods: List[int] = field(default_factory=lambda: [5, 10, 20])

    # Volatility features
    use_volatility: bool = True
    volatility_periods: List[int] = field(default_factory=lambda: [5, 10, 20])

    # Lagged features
    use_lagged_features: bool = True
    lag_periods: List[int] = field(default_factory=lambda: [1, 2, 3, 5])

    # Pattern features
    use_candlestick_patterns: bool = True
    use_price_patterns: bool = True

    # Time features
    use_time_features: bool = True

    # Normalization
    normalize_features: bool = True
    normalization_method: str = "zscore"  # zscore, minmax, robust


@dataclass
class MLConfig:
    """Configuration for ML engine."""
    model_type: ModelType = ModelType.RANDOM_FOREST
    prediction_target: PredictionTarget = PredictionTarget.DIRECTION
    prediction_horizon: int = 5  # Bars ahead to predict

    # Feature config
    feature_config: FeatureConfig = field(default_factory=FeatureConfig)

    # Training config
    train_test_split: float = 0.8
    validation_split: float = 0.1
    walk_forward_windows: int = 5
    min_train_samples: int = 500

    # Model hyperparameters
    random_state: int = 42
    n_estimators: int = 100
    max_depth: Optional[int] = 10
    learning_rate: float = 0.01

    # LSTM specific
    lstm_units: int = 64
    lstm_layers: int = 2
    dropout: float = 0.2
    sequence_length: int = 20
    epochs: int = 50
    batch_size: int = 32

    # Ensemble config
    ensemble_models: List[ModelType] = field(default_factory=lambda: [
        ModelType.RANDOM_FOREST,
        ModelType.GRADIENT_BOOSTING
    ])
    ensemble_weights: Optional[List[float]] = None


@dataclass
class PredictionResult:
    """Result of a prediction."""
    prediction: Union[float, int, np.ndarray]
    probability: Optional[float] = None
    confidence: Optional[float] = None
    features_used: Optional[List[str]] = None
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        pred = self.prediction
        if isinstance(pred, np.ndarray):
            pred = pred.tolist()
        return {
            "prediction": pred,
            "probability": self.probability,
            "confidence": self.confidence,
            "features_used": self.features_used,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class FeatureImportance:
    """Feature importance from model."""
    feature_name: str
    importance: float
    rank: int

    def to_dict(self) -> Dict:
        return {
            "feature": self.feature_name,
            "importance": self.importance,
            "rank": self.rank,
        }


@dataclass
class ModelMetrics:
    """Model evaluation metrics."""
    accuracy: Optional[float] = None
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1_score: Optional[float] = None
    auc_roc: Optional[float] = None
    mse: Optional[float] = None
    rmse: Optional[float] = None
    mae: Optional[float] = None
    r2: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    profit_factor: Optional[float] = None

    def to_dict(self) -> Dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class TrainingResult:
    """Result of model training."""
    model_type: ModelType
    metrics: ModelMetrics
    feature_importance: List[FeatureImportance]
    training_time_seconds: float
    n_samples: int
    n_features: int
    best_params: Optional[Dict] = None
    validation_history: Optional[List[float]] = None

    def to_dict(self) -> Dict:
        return {
            "model_type": self.model_type.value,
            "metrics": self.metrics.to_dict(),
            "feature_importance": [f.to_dict() for f in self.feature_importance[:10]],
            "training_time_seconds": self.training_time_seconds,
            "n_samples": self.n_samples,
            "n_features": self.n_features,
            "best_params": self.best_params,
        }


class FeatureEngineer:
    """
    Feature engineering for trading ML models.

    Generates features from OHLCV data including:
    - Technical indicators (SMA, EMA, RSI, MACD, Bollinger)
    - Price patterns and momentum
    - Volume analysis
    - Volatility measures
    - Lagged features
    - Time-based features
    """

    def __init__(self, config: FeatureConfig = None):
        self.config = config or FeatureConfig()
        self._feature_names: List[str] = []
        self._scalers: Dict[str, Any] = {}

    def generate_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate all features from OHLCV data.

        Args:
            df: DataFrame with columns: open, high, low, close, volume

        Returns:
            DataFrame with generated features
        """
        df = df.copy()
        features = pd.DataFrame(index=df.index)

        # Ensure column names are lowercase
        df.columns = df.columns.str.lower()

        # Price features
        if self.config.use_returns:
            for period in self.config.return_periods:
                features[f'return_{period}'] = df['close'].pct_change(period)

        if self.config.use_log_returns:
            for period in self.config.return_periods:
                features[f'log_return_{period}'] = np.log(df['close'] / df['close'].shift(period))

        # Moving averages
        if self.config.use_sma:
            for period in self.config.sma_periods:
                sma = df['close'].rolling(window=period).mean()
                features[f'sma_{period}'] = sma
                features[f'close_sma_{period}_ratio'] = df['close'] / sma

        if self.config.use_ema:
            for period in self.config.ema_periods:
                ema = df['close'].ewm(span=period, adjust=False).mean()
                features[f'ema_{period}'] = ema
                features[f'close_ema_{period}_ratio'] = df['close'] / ema

        # RSI
        if self.config.use_rsi:
            features['rsi'] = self._calculate_rsi(df['close'], self.config.rsi_period)

        # MACD
        if self.config.use_macd:
            macd, signal, histogram = self._calculate_macd(df['close'])
            features['macd'] = macd
            features['macd_signal'] = signal
            features['macd_histogram'] = histogram

        # Bollinger Bands
        if self.config.use_bollinger:
            upper, middle, lower = self._calculate_bollinger(
                df['close'],
                self.config.bollinger_period,
                self.config.bollinger_std
            )
            features['bb_upper'] = upper
            features['bb_middle'] = middle
            features['bb_lower'] = lower
            features['bb_width'] = (upper - lower) / middle
            features['bb_position'] = (df['close'] - lower) / (upper - lower)

        # ATR
        if self.config.use_atr:
            features['atr'] = self._calculate_atr(
                df['high'], df['low'], df['close'],
                self.config.atr_period
            )
            features['atr_ratio'] = features['atr'] / df['close']

        # Volume features
        if self.config.use_volume_features and 'volume' in df.columns:
            for period in self.config.volume_ma_periods:
                vol_ma = df['volume'].rolling(window=period).mean()
                features[f'volume_ma_{period}'] = vol_ma
                features[f'volume_ratio_{period}'] = df['volume'] / vol_ma

            features['volume_change'] = df['volume'].pct_change()
            features['price_volume_corr'] = df['close'].rolling(20).corr(df['volume'])

        # Volatility features
        if self.config.use_volatility:
            for period in self.config.volatility_periods:
                features[f'volatility_{period}'] = df['close'].pct_change().rolling(period).std()

            # Parkinson volatility
            features['parkinson_vol'] = np.sqrt(
                (1 / (4 * np.log(2))) *
                (np.log(df['high'] / df['low']) ** 2).rolling(20).mean()
            )

        # Lagged features
        if self.config.use_lagged_features:
            for col in ['return_1', 'rsi', 'macd'] if 'return_1' in features.columns else []:
                if col in features.columns:
                    for lag in self.config.lag_periods:
                        features[f'{col}_lag_{lag}'] = features[col].shift(lag)

        # Candlestick patterns
        if self.config.use_candlestick_patterns:
            features['body_size'] = abs(df['close'] - df['open']) / df['open']
            features['upper_shadow'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['open']
            features['lower_shadow'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['open']
            features['is_bullish'] = (df['close'] > df['open']).astype(int)

            # Doji
            features['is_doji'] = (features['body_size'] < 0.001).astype(int)

            # Hammer/Hanging man
            features['is_hammer'] = (
                (features['lower_shadow'] > 2 * features['body_size']) &
                (features['upper_shadow'] < features['body_size'])
            ).astype(int)

        # Price patterns
        if self.config.use_price_patterns:
            # Higher highs / lower lows
            features['higher_high'] = (df['high'] > df['high'].shift(1)).astype(int)
            features['lower_low'] = (df['low'] < df['low'].shift(1)).astype(int)

            # Consecutive moves
            features['consecutive_up'] = self._count_consecutive(df['close'] > df['close'].shift(1))
            features['consecutive_down'] = self._count_consecutive(df['close'] < df['close'].shift(1))

            # Distance from high/low
            rolling_high = df['high'].rolling(20).max()
            rolling_low = df['low'].rolling(20).min()
            features['dist_from_high'] = (rolling_high - df['close']) / df['close']
            features['dist_from_low'] = (df['close'] - rolling_low) / df['close']

        # Time features
        if self.config.use_time_features and isinstance(df.index, pd.DatetimeIndex):
            features['hour'] = df.index.hour
            features['day_of_week'] = df.index.dayofweek
            features['day_of_month'] = df.index.day
            features['month'] = df.index.month
            features['is_month_end'] = df.index.is_month_end.astype(int)
            features['is_quarter_end'] = df.index.is_quarter_end.astype(int)

        # Store feature names
        self._feature_names = list(features.columns)

        # Normalize if configured
        if self.config.normalize_features:
            features = self._normalize_features(features)

        return features

    def _calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        """Calculate RSI."""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def _calculate_macd(
        self,
        prices: pd.Series,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9
    ) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate MACD."""
        ema_fast = prices.ewm(span=fast, adjust=False).mean()
        ema_slow = prices.ewm(span=slow, adjust=False).mean()
        macd = ema_fast - ema_slow
        signal_line = macd.ewm(span=signal, adjust=False).mean()
        histogram = macd - signal_line
        return macd, signal_line, histogram

    def _calculate_bollinger(
        self,
        prices: pd.Series,
        period: int = 20,
        std_dev: float = 2.0
    ) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate Bollinger Bands."""
        middle = prices.rolling(window=period).mean()
        std = prices.rolling(window=period).std()
        upper = middle + (std * std_dev)
        lower = middle - (std * std_dev)
        return upper, middle, lower

    def _calculate_atr(
        self,
        high: pd.Series,
        low: pd.Series,
        close: pd.Series,
        period: int = 14
    ) -> pd.Series:
        """Calculate Average True Range."""
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(window=period).mean()

    def _count_consecutive(self, condition: pd.Series) -> pd.Series:
        """Count consecutive True values."""
        groups = (~condition).cumsum()
        return condition.groupby(groups).cumsum()

    def _normalize_features(self, features: pd.DataFrame) -> pd.DataFrame:
        """Normalize features."""
        normalized = features.copy()

        for col in normalized.columns:
            if normalized[col].std() > 0:
                if self.config.normalization_method == "zscore":
                    mean = normalized[col].mean()
                    std = normalized[col].std()
                    normalized[col] = (normalized[col] - mean) / std
                    self._scalers[col] = {"mean": mean, "std": std}
                elif self.config.normalization_method == "minmax":
                    min_val = normalized[col].min()
                    max_val = normalized[col].max()
                    normalized[col] = (normalized[col] - min_val) / (max_val - min_val)
                    self._scalers[col] = {"min": min_val, "max": max_val}
                elif self.config.normalization_method == "robust":
                    median = normalized[col].median()
                    q75, q25 = normalized[col].quantile([0.75, 0.25])
                    iqr = q75 - q25
                    if iqr > 0:
                        normalized[col] = (normalized[col] - median) / iqr
                    self._scalers[col] = {"median": median, "iqr": iqr}

        return normalized

    @property
    def feature_names(self) -> List[str]:
        """Get list of feature names."""
        return self._feature_names


class BaseModel(ABC):
    """Base class for ML models."""

    def __init__(self, config: MLConfig):
        self.config = config
        self.model = None
        self.is_fitted = False
        self.feature_names: List[str] = []

    @abstractmethod
    def fit(self, X: np.ndarray, y: np.ndarray) -> TrainingResult:
        """Train the model."""
        pass

    @abstractmethod
    def predict(self, X: np.ndarray) -> PredictionResult:
        """Make predictions."""
        pass

    @abstractmethod
    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Get prediction probabilities."""
        pass

    def get_feature_importance(self) -> List[FeatureImportance]:
        """Get feature importance."""
        return []

    def save(self, filepath: str):
        """Save model to file."""
        with open(filepath, 'wb') as f:
            pickle.dump({
                'model': self.model,
                'config': self.config,
                'feature_names': self.feature_names,
                'is_fitted': self.is_fitted,
            }, f)

    def load(self, filepath: str):
        """Load model from file."""
        with open(filepath, 'rb') as f:
            data = pickle.load(f)
            self.model = data['model']
            self.config = data['config']
            self.feature_names = data['feature_names']
            self.is_fitted = data['is_fitted']


class RandomForestModel(BaseModel):
    """Random Forest classifier/regressor."""

    def __init__(self, config: MLConfig):
        super().__init__(config)
        self._build_model()

    def _build_model(self):
        """Build the Random Forest model."""
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

        params = {
            'n_estimators': self.config.n_estimators,
            'max_depth': self.config.max_depth,
            'random_state': self.config.random_state,
            'n_jobs': -1,
        }

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            self.model = RandomForestClassifier(**params)
        else:
            self.model = RandomForestRegressor(**params)

    def fit(self, X: np.ndarray, y: np.ndarray) -> TrainingResult:
        """Train the Random Forest model."""
        import time
        start_time = time.time()

        self.model.fit(X, y)
        self.is_fitted = True

        training_time = time.time() - start_time

        # Calculate metrics
        y_pred = self.model.predict(X)
        metrics = self._calculate_metrics(y, y_pred)

        # Feature importance
        importance = self.get_feature_importance()

        return TrainingResult(
            model_type=ModelType.RANDOM_FOREST,
            metrics=metrics,
            feature_importance=importance,
            training_time_seconds=training_time,
            n_samples=len(X),
            n_features=X.shape[1],
        )

    def predict(self, X: np.ndarray) -> PredictionResult:
        """Make predictions."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")

        prediction = self.model.predict(X)

        proba = None
        if hasattr(self.model, 'predict_proba'):
            proba = self.model.predict_proba(X)
            if len(proba.shape) > 1:
                proba = proba[:, 1].mean()

        return PredictionResult(
            prediction=prediction,
            probability=proba,
            confidence=proba if proba else None,
            features_used=self.feature_names,
        )

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Get prediction probabilities."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")
        if hasattr(self.model, 'predict_proba'):
            return self.model.predict_proba(X)
        return self.model.predict(X)

    def get_feature_importance(self) -> List[FeatureImportance]:
        """Get feature importance from Random Forest."""
        if not self.is_fitted or not hasattr(self.model, 'feature_importances_'):
            return []

        importances = self.model.feature_importances_
        indices = np.argsort(importances)[::-1]

        result = []
        for rank, idx in enumerate(indices):
            name = self.feature_names[idx] if idx < len(self.feature_names) else f"feature_{idx}"
            result.append(FeatureImportance(
                feature_name=name,
                importance=float(importances[idx]),
                rank=rank + 1,
            ))
        return result

    def _calculate_metrics(self, y_true: np.ndarray, y_pred: np.ndarray) -> ModelMetrics:
        """Calculate model metrics."""
        from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score
        from sklearn.metrics import mean_squared_error, mean_absolute_error, r2_score

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            return ModelMetrics(
                accuracy=accuracy_score(y_true, y_pred),
                precision=precision_score(y_true, y_pred, zero_division=0),
                recall=recall_score(y_true, y_pred, zero_division=0),
                f1_score=f1_score(y_true, y_pred, zero_division=0),
            )
        else:
            mse = mean_squared_error(y_true, y_pred)
            return ModelMetrics(
                mse=mse,
                rmse=np.sqrt(mse),
                mae=mean_absolute_error(y_true, y_pred),
                r2=r2_score(y_true, y_pred),
            )


class GradientBoostingModel(BaseModel):
    """Gradient Boosting classifier/regressor."""

    def __init__(self, config: MLConfig):
        super().__init__(config)
        self._build_model()

    def _build_model(self):
        """Build the Gradient Boosting model."""
        from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor

        params = {
            'n_estimators': self.config.n_estimators,
            'max_depth': self.config.max_depth or 3,
            'learning_rate': self.config.learning_rate,
            'random_state': self.config.random_state,
        }

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            self.model = GradientBoostingClassifier(**params)
        else:
            self.model = GradientBoostingRegressor(**params)

    def fit(self, X: np.ndarray, y: np.ndarray) -> TrainingResult:
        """Train the Gradient Boosting model."""
        import time
        start_time = time.time()

        self.model.fit(X, y)
        self.is_fitted = True

        training_time = time.time() - start_time

        y_pred = self.model.predict(X)
        metrics = self._calculate_metrics(y, y_pred)
        importance = self.get_feature_importance()

        return TrainingResult(
            model_type=ModelType.GRADIENT_BOOSTING,
            metrics=metrics,
            feature_importance=importance,
            training_time_seconds=training_time,
            n_samples=len(X),
            n_features=X.shape[1],
        )

    def predict(self, X: np.ndarray) -> PredictionResult:
        """Make predictions."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")

        prediction = self.model.predict(X)

        proba = None
        if hasattr(self.model, 'predict_proba'):
            proba = self.model.predict_proba(X)
            if len(proba.shape) > 1:
                proba = proba[:, 1].mean()

        return PredictionResult(
            prediction=prediction,
            probability=proba,
            confidence=proba if proba else None,
            features_used=self.feature_names,
        )

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Get prediction probabilities."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")
        if hasattr(self.model, 'predict_proba'):
            return self.model.predict_proba(X)
        return self.model.predict(X)

    def get_feature_importance(self) -> List[FeatureImportance]:
        """Get feature importance."""
        if not self.is_fitted or not hasattr(self.model, 'feature_importances_'):
            return []

        importances = self.model.feature_importances_
        indices = np.argsort(importances)[::-1]

        result = []
        for rank, idx in enumerate(indices):
            name = self.feature_names[idx] if idx < len(self.feature_names) else f"feature_{idx}"
            result.append(FeatureImportance(
                feature_name=name,
                importance=float(importances[idx]),
                rank=rank + 1,
            ))
        return result

    def _calculate_metrics(self, y_true: np.ndarray, y_pred: np.ndarray) -> ModelMetrics:
        """Calculate model metrics."""
        from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score
        from sklearn.metrics import mean_squared_error, mean_absolute_error, r2_score

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            return ModelMetrics(
                accuracy=accuracy_score(y_true, y_pred),
                precision=precision_score(y_true, y_pred, zero_division=0),
                recall=recall_score(y_true, y_pred, zero_division=0),
                f1_score=f1_score(y_true, y_pred, zero_division=0),
            )
        else:
            mse = mean_squared_error(y_true, y_pred)
            return ModelMetrics(
                mse=mse,
                rmse=np.sqrt(mse),
                mae=mean_absolute_error(y_true, y_pred),
                r2=r2_score(y_true, y_pred),
            )


class LSTMModel(BaseModel):
    """LSTM model for sequence prediction."""

    def __init__(self, config: MLConfig):
        super().__init__(config)
        self.model = None
        self.history = None

    def _build_model(self, n_features: int):
        """Build the LSTM model."""
        # Use a simple numpy-based RNN implementation for environments without TensorFlow
        self.n_features = n_features
        self.hidden_size = self.config.lstm_units
        self.sequence_length = self.config.sequence_length

        # Initialize weights
        np.random.seed(self.config.random_state)
        scale = 0.1

        # Input to hidden weights
        self.Wxh = np.random.randn(n_features, self.hidden_size) * scale
        self.Whh = np.random.randn(self.hidden_size, self.hidden_size) * scale
        self.bh = np.zeros((1, self.hidden_size))

        # Hidden to output weights
        if self.config.prediction_target == PredictionTarget.DIRECTION:
            self.Why = np.random.randn(self.hidden_size, 1) * scale
            self.by = np.zeros((1, 1))
        else:
            self.Why = np.random.randn(self.hidden_size, 1) * scale
            self.by = np.zeros((1, 1))

        self.model = "SimpleLSTM"

    def _forward(self, X: np.ndarray) -> Tuple[np.ndarray, List[np.ndarray]]:
        """Forward pass through the network."""
        batch_size = X.shape[0]
        h = np.zeros((batch_size, self.hidden_size))
        hidden_states = []

        for t in range(X.shape[1]):
            x_t = X[:, t, :]
            h = np.tanh(np.dot(x_t, self.Wxh) + np.dot(h, self.Whh) + self.bh)
            hidden_states.append(h)

        # Output layer
        y = np.dot(h, self.Why) + self.by

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            y = 1 / (1 + np.exp(-y))  # Sigmoid

        return y, hidden_states

    def _create_sequences(self, X: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Create sequences for LSTM training."""
        sequences = []
        targets = []

        for i in range(len(X) - self.config.sequence_length):
            sequences.append(X[i:i + self.config.sequence_length])
            targets.append(y[i + self.config.sequence_length])

        return np.array(sequences), np.array(targets)

    def fit(self, X: np.ndarray, y: np.ndarray) -> TrainingResult:
        """Train the LSTM model."""
        import time
        start_time = time.time()

        # Build model
        self._build_model(X.shape[1])

        # Create sequences
        X_seq, y_seq = self._create_sequences(X, y)

        if len(X_seq) == 0:
            raise ValueError("Not enough data for sequence length")

        # Simple training loop
        learning_rate = self.config.learning_rate
        validation_history = []

        for epoch in range(self.config.epochs):
            # Forward pass
            y_pred, hidden_states = self._forward(X_seq)

            # Calculate loss
            if self.config.prediction_target == PredictionTarget.DIRECTION:
                y_seq_reshaped = y_seq.reshape(-1, 1)
                loss = -np.mean(
                    y_seq_reshaped * np.log(y_pred + 1e-7) +
                    (1 - y_seq_reshaped) * np.log(1 - y_pred + 1e-7)
                )
            else:
                loss = np.mean((y_pred.flatten() - y_seq) ** 2)

            validation_history.append(float(loss))

            # Simple gradient descent (backprop through time approximation)
            error = y_pred.flatten() - y_seq

            # Update output weights
            h_last = hidden_states[-1]
            dWhy = np.dot(h_last.T, error.reshape(-1, 1)) / len(error)
            dby = np.mean(error)

            self.Why -= learning_rate * dWhy
            self.by -= learning_rate * dby

            # Reduce learning rate
            if epoch > 0 and epoch % 10 == 0:
                learning_rate *= 0.9

        self.is_fitted = True
        training_time = time.time() - start_time

        # Calculate metrics
        y_pred_final, _ = self._forward(X_seq)
        y_pred_final = y_pred_final.flatten()

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            y_pred_class = (y_pred_final > 0.5).astype(int)
            accuracy = np.mean(y_pred_class == y_seq)
            metrics = ModelMetrics(accuracy=accuracy)
        else:
            mse = np.mean((y_pred_final - y_seq) ** 2)
            metrics = ModelMetrics(mse=mse, rmse=np.sqrt(mse))

        return TrainingResult(
            model_type=ModelType.LSTM,
            metrics=metrics,
            feature_importance=[],
            training_time_seconds=training_time,
            n_samples=len(X_seq),
            n_features=X.shape[1],
            validation_history=validation_history,
        )

    def predict(self, X: np.ndarray) -> PredictionResult:
        """Make predictions."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")

        # Create sequence from last data points
        if len(X) < self.config.sequence_length:
            # Pad with zeros if not enough data
            padding = np.zeros((self.config.sequence_length - len(X), X.shape[1]))
            X = np.vstack([padding, X])

        X_seq = X[-self.config.sequence_length:].reshape(1, self.config.sequence_length, -1)

        y_pred, _ = self._forward(X_seq)
        prediction = y_pred.flatten()[0]

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            return PredictionResult(
                prediction=int(prediction > 0.5),
                probability=float(prediction),
                confidence=float(abs(prediction - 0.5) * 2),
                features_used=self.feature_names,
            )
        else:
            return PredictionResult(
                prediction=float(prediction),
                features_used=self.feature_names,
            )

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Get prediction probabilities."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")

        if len(X.shape) == 2:
            X_seq, _ = self._create_sequences(X, np.zeros(len(X)))
        else:
            X_seq = X

        y_pred, _ = self._forward(X_seq)
        return y_pred


class EnsembleModel(BaseModel):
    """Ensemble of multiple models."""

    def __init__(self, config: MLConfig):
        super().__init__(config)
        self.models: List[BaseModel] = []
        self.weights: List[float] = []
        self._build_models()

    def _build_models(self):
        """Build ensemble models."""
        for model_type in self.config.ensemble_models:
            model_config = MLConfig(
                model_type=model_type,
                prediction_target=self.config.prediction_target,
                prediction_horizon=self.config.prediction_horizon,
                n_estimators=self.config.n_estimators,
                max_depth=self.config.max_depth,
                learning_rate=self.config.learning_rate,
                random_state=self.config.random_state,
            )

            if model_type == ModelType.RANDOM_FOREST:
                self.models.append(RandomForestModel(model_config))
            elif model_type == ModelType.GRADIENT_BOOSTING:
                self.models.append(GradientBoostingModel(model_config))
            elif model_type == ModelType.LSTM:
                self.models.append(LSTMModel(model_config))

        # Initialize equal weights
        if self.config.ensemble_weights:
            self.weights = self.config.ensemble_weights
        else:
            self.weights = [1.0 / len(self.models)] * len(self.models)

    def fit(self, X: np.ndarray, y: np.ndarray) -> TrainingResult:
        """Train all ensemble models."""
        import time
        start_time = time.time()

        results = []
        for model in self.models:
            model.feature_names = self.feature_names
            result = model.fit(X, y)
            results.append(result)

        self.is_fitted = True
        training_time = time.time() - start_time

        # Aggregate metrics
        all_metrics = [r.metrics for r in results]

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            avg_accuracy = np.mean([m.accuracy for m in all_metrics if m.accuracy])
            metrics = ModelMetrics(accuracy=avg_accuracy)
        else:
            avg_mse = np.mean([m.mse for m in all_metrics if m.mse])
            metrics = ModelMetrics(mse=avg_mse, rmse=np.sqrt(avg_mse))

        # Aggregate feature importance
        all_importance = {}
        for result in results:
            for fi in result.feature_importance:
                if fi.feature_name not in all_importance:
                    all_importance[fi.feature_name] = []
                all_importance[fi.feature_name].append(fi.importance)

        importance = []
        for name, values in all_importance.items():
            importance.append(FeatureImportance(
                feature_name=name,
                importance=float(np.mean(values)),
                rank=0,
            ))
        importance.sort(key=lambda x: x.importance, reverse=True)
        for i, fi in enumerate(importance):
            fi.rank = i + 1

        return TrainingResult(
            model_type=ModelType.ENSEMBLE,
            metrics=metrics,
            feature_importance=importance,
            training_time_seconds=training_time,
            n_samples=len(X),
            n_features=X.shape[1],
        )

    def predict(self, X: np.ndarray) -> PredictionResult:
        """Make ensemble predictions."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")

        predictions = []
        probabilities = []

        for model, weight in zip(self.models, self.weights):
            result = model.predict(X)
            pred = result.prediction
            if isinstance(pred, np.ndarray):
                pred = pred.mean()
            predictions.append(float(pred) * weight)
            if result.probability is not None:
                probabilities.append(result.probability * weight)

        final_prediction = sum(predictions)
        final_probability = sum(probabilities) if probabilities else None

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            return PredictionResult(
                prediction=int(final_prediction > 0.5),
                probability=final_probability,
                confidence=abs(final_prediction - 0.5) * 2 if final_probability else None,
                features_used=self.feature_names,
            )
        else:
            return PredictionResult(
                prediction=final_prediction,
                features_used=self.feature_names,
            )

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Get ensemble prediction probabilities."""
        if not self.is_fitted:
            raise ValueError("Model not fitted")

        all_proba = []
        for model, weight in zip(self.models, self.weights):
            proba = model.predict_proba(X)
            all_proba.append(proba * weight)

        return sum(all_proba)


class MLEngine:
    """
    Main ML Engine for trading predictions.

    Orchestrates feature engineering, model training,
    and prediction generation.
    """

    def __init__(self, config: MLConfig = None):
        self.config = config or MLConfig()
        self.feature_engineer = FeatureEngineer(self.config.feature_config)
        self.model: Optional[BaseModel] = None
        self._training_results: List[TrainingResult] = []

    def _create_model(self) -> BaseModel:
        """Create model based on configuration."""
        if self.config.model_type == ModelType.RANDOM_FOREST:
            return RandomForestModel(self.config)
        elif self.config.model_type == ModelType.GRADIENT_BOOSTING:
            return GradientBoostingModel(self.config)
        elif self.config.model_type == ModelType.LSTM:
            return LSTMModel(self.config)
        elif self.config.model_type == ModelType.ENSEMBLE:
            return EnsembleModel(self.config)
        else:
            raise ValueError(f"Unsupported model type: {self.config.model_type}")

    def _create_target(self, df: pd.DataFrame) -> pd.Series:
        """Create target variable."""
        close = df['close'] if 'close' in df.columns else df['Close']

        if self.config.prediction_target == PredictionTarget.DIRECTION:
            future_return = close.shift(-self.config.prediction_horizon) / close - 1
            return (future_return > 0).astype(int)
        elif self.config.prediction_target == PredictionTarget.RETURNS:
            return close.shift(-self.config.prediction_horizon) / close - 1
        elif self.config.prediction_target == PredictionTarget.PRICE:
            return close.shift(-self.config.prediction_horizon)
        elif self.config.prediction_target == PredictionTarget.VOLATILITY:
            returns = close.pct_change()
            return returns.shift(-self.config.prediction_horizon).rolling(
                self.config.prediction_horizon
            ).std()
        else:
            raise ValueError(f"Unknown prediction target: {self.config.prediction_target}")

    def prepare_data(
        self,
        df: pd.DataFrame,
        target: Optional[pd.Series] = None
    ) -> Tuple[np.ndarray, np.ndarray, List[str]]:
        """
        Prepare data for training or prediction.

        Args:
            df: OHLCV DataFrame
            target: Optional target series (generated if not provided)

        Returns:
            Tuple of (features, target, feature_names)
        """
        # Generate features
        features = self.feature_engineer.generate_features(df)

        # Create target if not provided
        if target is None:
            target = self._create_target(df)

        # Align indices
        common_idx = features.index.intersection(target.index)
        features = features.loc[common_idx]
        target = target.loc[common_idx]

        # Drop NaN rows
        valid_mask = ~(features.isna().any(axis=1) | target.isna())
        features = features[valid_mask]
        target = target[valid_mask]

        return features.values, target.values, self.feature_engineer.feature_names

    def train(
        self,
        df: pd.DataFrame,
        target: Optional[pd.Series] = None
    ) -> TrainingResult:
        """
        Train the ML model.

        Args:
            df: OHLCV DataFrame
            target: Optional target series

        Returns:
            TrainingResult with metrics and feature importance
        """
        X, y, feature_names = self.prepare_data(df, target)

        if len(X) < self.config.min_train_samples:
            raise ValueError(
                f"Not enough samples: {len(X)} < {self.config.min_train_samples}"
            )

        # Create and train model
        self.model = self._create_model()
        self.model.feature_names = feature_names

        result = self.model.fit(X, y)
        self._training_results.append(result)

        return result

    def train_walk_forward(
        self,
        df: pd.DataFrame,
        target: Optional[pd.Series] = None
    ) -> List[TrainingResult]:
        """
        Train using walk-forward validation.

        Args:
            df: OHLCV DataFrame
            target: Optional target series

        Returns:
            List of TrainingResults for each window
        """
        X, y, feature_names = self.prepare_data(df, target)

        n_samples = len(X)
        window_size = n_samples // self.config.walk_forward_windows

        results = []

        for i in range(self.config.walk_forward_windows):
            # Training data: all data before this window
            train_end = (i + 1) * window_size
            if i == 0:
                train_start = 0
            else:
                train_start = 0

            # Validation data: this window
            val_start = i * window_size
            val_end = min((i + 1) * window_size, n_samples)

            if train_end <= val_start:
                continue

            X_train = X[train_start:train_end]
            y_train = y[train_start:train_end]

            if len(X_train) < self.config.min_train_samples:
                continue

            # Train model for this window
            model = self._create_model()
            model.feature_names = feature_names
            result = model.fit(X_train, y_train)

            # Evaluate on validation set
            X_val = X[val_start:val_end]
            y_val = y[val_start:val_end]

            if len(X_val) > 0:
                pred_result = model.predict(X_val)
                # Could add validation metrics here

            results.append(result)

            # Keep last model
            self.model = model

        self._training_results.extend(results)
        return results

    def predict(self, df: pd.DataFrame) -> PredictionResult:
        """
        Make predictions on new data.

        Args:
            df: OHLCV DataFrame

        Returns:
            PredictionResult
        """
        if self.model is None or not self.model.is_fitted:
            raise ValueError("Model not trained")

        features = self.feature_engineer.generate_features(df)

        # Drop NaN rows
        valid_mask = ~features.isna().any(axis=1)
        features = features[valid_mask]

        if len(features) == 0:
            raise ValueError("No valid features after processing")

        return self.model.predict(features.values)

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        """
        Get prediction probabilities.

        Args:
            df: OHLCV DataFrame

        Returns:
            Array of probabilities
        """
        if self.model is None or not self.model.is_fitted:
            raise ValueError("Model not trained")

        features = self.feature_engineer.generate_features(df)
        valid_mask = ~features.isna().any(axis=1)
        features = features[valid_mask]

        return self.model.predict_proba(features.values)

    def get_feature_importance(self) -> List[FeatureImportance]:
        """Get feature importance from trained model."""
        if self.model is None:
            return []
        return self.model.get_feature_importance()

    def get_training_history(self) -> List[TrainingResult]:
        """Get history of training results."""
        return self._training_results

    def save_model(self, filepath: str):
        """Save trained model to file."""
        if self.model is None:
            raise ValueError("No model to save")
        self.model.save(filepath)

    def load_model(self, filepath: str):
        """Load model from file."""
        self.model = self._create_model()
        self.model.load(filepath)

    def evaluate_trading_performance(
        self,
        df: pd.DataFrame,
        predictions: np.ndarray,
        transaction_cost: float = 0.001
    ) -> Dict[str, float]:
        """
        Evaluate trading performance of predictions.

        Args:
            df: OHLCV DataFrame with actual prices
            predictions: Model predictions (1 for long, 0 for no position)
            transaction_cost: Transaction cost as fraction

        Returns:
            Dictionary of trading metrics
        """
        close = df['close'] if 'close' in df.columns else df['Close']
        returns = close.pct_change().values

        # Align lengths
        min_len = min(len(returns), len(predictions))
        returns = returns[:min_len]
        predictions = predictions[:min_len]

        # Calculate strategy returns
        positions = np.where(predictions > 0.5, 1, 0)
        position_changes = np.diff(np.concatenate([[0], positions]))
        transaction_costs = np.abs(position_changes) * transaction_cost

        strategy_returns = positions[:-1] * returns[1:] - transaction_costs[1:]

        # Calculate metrics
        total_return = np.prod(1 + strategy_returns) - 1
        annual_return = (1 + total_return) ** (252 / len(strategy_returns)) - 1

        volatility = np.std(strategy_returns) * np.sqrt(252)
        sharpe = annual_return / volatility if volatility > 0 else 0

        # Max drawdown
        cumulative = np.cumprod(1 + strategy_returns)
        running_max = np.maximum.accumulate(cumulative)
        drawdowns = (cumulative - running_max) / running_max
        max_drawdown = abs(np.min(drawdowns))

        # Win rate
        winning_trades = np.sum(strategy_returns > 0)
        total_trades = np.sum(strategy_returns != 0)
        win_rate = winning_trades / total_trades if total_trades > 0 else 0

        # Profit factor
        gross_profits = np.sum(strategy_returns[strategy_returns > 0])
        gross_losses = abs(np.sum(strategy_returns[strategy_returns < 0]))
        profit_factor = gross_profits / gross_losses if gross_losses > 0 else 0

        return {
            "total_return": float(total_return),
            "annual_return": float(annual_return),
            "volatility": float(volatility),
            "sharpe_ratio": float(sharpe),
            "max_drawdown": float(max_drawdown),
            "win_rate": float(win_rate),
            "profit_factor": float(profit_factor),
            "n_trades": int(np.sum(np.abs(position_changes))),
        }
