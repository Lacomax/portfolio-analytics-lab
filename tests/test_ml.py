"""
Comprehensive tests for Machine Learning module.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from src.ml.ml_engine import (
    MLEngine,
    MLConfig,
    FeatureConfig,
    ModelType,
    PredictionTarget,
    PredictionResult,
    TrainingResult,
    FeatureImportance,
    ModelMetrics,
    FeatureEngineer,
    LSTMModel,
    RandomForestModel,
    GradientBoostingModel,
    EnsembleModel,
)


def generate_sample_data(n_samples: int = 500, seed: int = 42) -> pd.DataFrame:
    """Generate sample OHLCV data for testing."""
    np.random.seed(seed)

    dates = pd.date_range(start='2023-01-01', periods=n_samples, freq='1h')

    # Generate price with trend and noise
    trend = np.linspace(100, 120, n_samples)
    noise = np.random.randn(n_samples) * 2
    close = trend + noise + np.sin(np.linspace(0, 10, n_samples)) * 5

    # Generate OHLC from close
    high = close + np.abs(np.random.randn(n_samples)) * 1.5
    low = close - np.abs(np.random.randn(n_samples)) * 1.5
    open_price = close + np.random.randn(n_samples) * 0.5

    # Volume
    volume = np.random.randint(1000000, 5000000, n_samples)

    return pd.DataFrame({
        'open': open_price,
        'high': high,
        'low': low,
        'close': close,
        'volume': volume,
    }, index=dates)


class TestFeatureConfig:
    """Tests for FeatureConfig."""

    def test_default_config(self):
        """Test default configuration values."""
        config = FeatureConfig()
        assert config.use_returns is True
        assert config.use_rsi is True
        assert config.use_macd is True
        assert config.rsi_period == 14
        assert len(config.return_periods) == 4

    def test_custom_config(self):
        """Test custom configuration."""
        config = FeatureConfig(
            use_returns=False,
            rsi_period=21,
            sma_periods=[10, 20, 50, 100],
        )
        assert config.use_returns is False
        assert config.rsi_period == 21
        assert len(config.sma_periods) == 4

    def test_normalization_options(self):
        """Test normalization configuration."""
        config = FeatureConfig(
            normalize_features=True,
            normalization_method="minmax",
        )
        assert config.normalize_features is True
        assert config.normalization_method == "minmax"


class TestMLConfig:
    """Tests for MLConfig."""

    def test_default_config(self):
        """Test default ML configuration."""
        config = MLConfig()
        assert config.model_type == ModelType.RANDOM_FOREST
        assert config.prediction_target == PredictionTarget.DIRECTION
        assert config.prediction_horizon == 5

    def test_lstm_config(self):
        """Test LSTM configuration."""
        config = MLConfig(
            model_type=ModelType.LSTM,
            lstm_units=128,
            lstm_layers=3,
            sequence_length=30,
        )
        assert config.model_type == ModelType.LSTM
        assert config.lstm_units == 128
        assert config.sequence_length == 30

    def test_ensemble_config(self):
        """Test ensemble configuration."""
        config = MLConfig(
            model_type=ModelType.ENSEMBLE,
            ensemble_models=[ModelType.RANDOM_FOREST, ModelType.GRADIENT_BOOSTING],
            ensemble_weights=[0.6, 0.4],
        )
        assert len(config.ensemble_models) == 2
        assert config.ensemble_weights == [0.6, 0.4]


class TestPredictionResult:
    """Tests for PredictionResult."""

    def test_classification_result(self):
        """Test classification prediction result."""
        result = PredictionResult(
            prediction=1,
            probability=0.75,
            confidence=0.5,
        )
        assert result.prediction == 1
        assert result.probability == 0.75
        assert result.confidence == 0.5

    def test_to_dict(self):
        """Test conversion to dictionary."""
        result = PredictionResult(
            prediction=0.5,
            probability=0.6,
            features_used=['rsi', 'macd'],
        )
        d = result.to_dict()
        assert 'prediction' in d
        assert 'timestamp' in d
        assert d['features_used'] == ['rsi', 'macd']

    def test_array_prediction(self):
        """Test array prediction handling."""
        result = PredictionResult(
            prediction=np.array([0.1, 0.2, 0.3]),
        )
        d = result.to_dict()
        assert isinstance(d['prediction'], list)


class TestFeatureImportance:
    """Tests for FeatureImportance."""

    def test_creation(self):
        """Test feature importance creation."""
        fi = FeatureImportance(
            feature_name='rsi',
            importance=0.15,
            rank=1,
        )
        assert fi.feature_name == 'rsi'
        assert fi.importance == 0.15
        assert fi.rank == 1

    def test_to_dict(self):
        """Test conversion to dictionary."""
        fi = FeatureImportance('macd', 0.1, 2)
        d = fi.to_dict()
        assert d['feature'] == 'macd'
        assert d['importance'] == 0.1
        assert d['rank'] == 2


class TestModelMetrics:
    """Tests for ModelMetrics."""

    def test_classification_metrics(self):
        """Test classification metrics."""
        metrics = ModelMetrics(
            accuracy=0.75,
            precision=0.72,
            recall=0.68,
            f1_score=0.70,
        )
        assert metrics.accuracy == 0.75
        assert metrics.precision == 0.72

    def test_regression_metrics(self):
        """Test regression metrics."""
        metrics = ModelMetrics(
            mse=0.001,
            rmse=0.0316,
            mae=0.02,
            r2=0.85,
        )
        assert metrics.mse == 0.001
        assert metrics.r2 == 0.85

    def test_to_dict_filters_none(self):
        """Test that None values are filtered."""
        metrics = ModelMetrics(accuracy=0.8)
        d = metrics.to_dict()
        assert 'accuracy' in d
        assert 'mse' not in d


class TestTrainingResult:
    """Tests for TrainingResult."""

    def test_creation(self):
        """Test training result creation."""
        result = TrainingResult(
            model_type=ModelType.RANDOM_FOREST,
            metrics=ModelMetrics(accuracy=0.8),
            feature_importance=[],
            training_time_seconds=5.0,
            n_samples=1000,
            n_features=50,
        )
        assert result.model_type == ModelType.RANDOM_FOREST
        assert result.n_samples == 1000

    def test_to_dict(self):
        """Test conversion to dictionary."""
        result = TrainingResult(
            model_type=ModelType.GRADIENT_BOOSTING,
            metrics=ModelMetrics(accuracy=0.75),
            feature_importance=[FeatureImportance('rsi', 0.2, 1)],
            training_time_seconds=10.0,
            n_samples=500,
            n_features=30,
        )
        d = result.to_dict()
        assert d['model_type'] == 'gradient_boosting'
        assert len(d['feature_importance']) == 1


class TestFeatureEngineer:
    """Tests for FeatureEngineer."""

    @pytest.fixture
    def engineer(self):
        """Create feature engineer instance."""
        return FeatureEngineer()

    @pytest.fixture
    def sample_data(self):
        """Generate sample data."""
        return generate_sample_data(200)

    def test_generate_features(self, engineer, sample_data):
        """Test feature generation."""
        features = engineer.generate_features(sample_data)
        assert len(features) == len(sample_data)
        assert len(features.columns) > 10

    def test_return_features(self, sample_data):
        """Test return features."""
        config = FeatureConfig(
            use_returns=True,
            return_periods=[1, 5],
        )
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'return_1' in features.columns
        assert 'return_5' in features.columns

    def test_sma_features(self, sample_data):
        """Test SMA features."""
        config = FeatureConfig(
            use_sma=True,
            sma_periods=[5, 10],
        )
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'sma_5' in features.columns
        assert 'sma_10' in features.columns
        assert 'close_sma_5_ratio' in features.columns

    def test_ema_features(self, sample_data):
        """Test EMA features."""
        config = FeatureConfig(
            use_ema=True,
            ema_periods=[5, 10],
        )
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'ema_5' in features.columns
        assert 'close_ema_10_ratio' in features.columns

    def test_rsi_feature(self, sample_data):
        """Test RSI feature."""
        config = FeatureConfig(use_rsi=True, rsi_period=14, normalize_features=False)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'rsi' in features.columns
        # RSI should be between 0 and 100 (when not normalized)
        valid_rsi = features['rsi'].dropna()
        assert valid_rsi.min() >= 0
        assert valid_rsi.max() <= 100

    def test_macd_features(self, sample_data):
        """Test MACD features."""
        config = FeatureConfig(use_macd=True)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'macd' in features.columns
        assert 'macd_signal' in features.columns
        assert 'macd_histogram' in features.columns

    def test_bollinger_features(self, sample_data):
        """Test Bollinger Band features."""
        config = FeatureConfig(use_bollinger=True)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'bb_upper' in features.columns
        assert 'bb_middle' in features.columns
        assert 'bb_lower' in features.columns
        assert 'bb_width' in features.columns
        assert 'bb_position' in features.columns

    def test_atr_feature(self, sample_data):
        """Test ATR feature."""
        config = FeatureConfig(use_atr=True, atr_period=14)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'atr' in features.columns
        assert 'atr_ratio' in features.columns

    def test_volume_features(self, sample_data):
        """Test volume features."""
        config = FeatureConfig(use_volume_features=True)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'volume_ma_5' in features.columns
        assert 'volume_ratio_5' in features.columns
        assert 'volume_change' in features.columns

    def test_volatility_features(self, sample_data):
        """Test volatility features."""
        config = FeatureConfig(
            use_volatility=True,
            volatility_periods=[5, 10],
        )
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'volatility_5' in features.columns
        assert 'volatility_10' in features.columns
        assert 'parkinson_vol' in features.columns

    def test_candlestick_patterns(self, sample_data):
        """Test candlestick pattern features."""
        config = FeatureConfig(use_candlestick_patterns=True)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'body_size' in features.columns
        assert 'upper_shadow' in features.columns
        assert 'lower_shadow' in features.columns
        assert 'is_bullish' in features.columns
        assert 'is_doji' in features.columns

    def test_price_patterns(self, sample_data):
        """Test price pattern features."""
        config = FeatureConfig(use_price_patterns=True)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'higher_high' in features.columns
        assert 'lower_low' in features.columns
        assert 'consecutive_up' in features.columns
        assert 'dist_from_high' in features.columns

    def test_time_features(self, sample_data):
        """Test time-based features."""
        config = FeatureConfig(use_time_features=True)
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        assert 'hour' in features.columns
        assert 'day_of_week' in features.columns
        assert 'day_of_month' in features.columns

    def test_normalization_zscore(self, sample_data):
        """Test z-score normalization."""
        config = FeatureConfig(
            normalize_features=True,
            normalization_method="zscore",
            use_time_features=False,  # Time features can be constant
        )
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        # Check that features are normalized (mean ~0, std ~1)
        for col in features.columns:
            valid = features[col].dropna()
            # Skip features with no variance
            if len(valid) > 10 and valid.std() > 0:
                assert abs(valid.mean()) < 0.5  # Close to 0

    def test_normalization_minmax(self, sample_data):
        """Test min-max normalization."""
        config = FeatureConfig(
            normalize_features=True,
            normalization_method="minmax",
        )
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)

        # Check that features are in [0, 1] range
        for col in features.columns:
            valid = features[col].dropna()
            if len(valid) > 10:
                assert valid.min() >= -0.01  # Allow small tolerance
                assert valid.max() <= 1.01

    def test_feature_names_property(self, engineer, sample_data):
        """Test feature names property."""
        engineer.generate_features(sample_data)
        names = engineer.feature_names
        assert len(names) > 0
        assert isinstance(names, list)

    def test_no_features_selected(self, sample_data):
        """Test with minimal features."""
        config = FeatureConfig(
            use_returns=False,
            use_log_returns=False,
            use_sma=False,
            use_ema=False,
            use_rsi=False,
            use_macd=False,
            use_bollinger=False,
            use_atr=False,
            use_volume_features=False,
            use_volatility=False,
            use_lagged_features=False,
            use_candlestick_patterns=False,
            use_price_patterns=False,
            use_time_features=False,
            normalize_features=False,
        )
        engineer = FeatureEngineer(config)
        features = engineer.generate_features(sample_data)
        assert len(features.columns) == 0


class TestRandomForestModel:
    """Tests for RandomForestModel."""

    @pytest.fixture
    def sample_data(self):
        """Generate sample data."""
        return generate_sample_data(500)

    @pytest.fixture
    def classifier_config(self):
        """Configuration for classification."""
        return MLConfig(
            model_type=ModelType.RANDOM_FOREST,
            prediction_target=PredictionTarget.DIRECTION,
            n_estimators=10,
            max_depth=5,
        )

    @pytest.fixture
    def regressor_config(self):
        """Configuration for regression."""
        return MLConfig(
            model_type=ModelType.RANDOM_FOREST,
            prediction_target=PredictionTarget.RETURNS,
            n_estimators=10,
            max_depth=5,
        )

    def test_classifier_creation(self, classifier_config):
        """Test classifier creation."""
        model = RandomForestModel(classifier_config)
        assert model.model is not None
        assert model.is_fitted is False

    def test_regressor_creation(self, regressor_config):
        """Test regressor creation."""
        model = RandomForestModel(regressor_config)
        assert model.model is not None

    def test_classifier_fit(self, classifier_config):
        """Test classifier training."""
        model = RandomForestModel(classifier_config)

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)

        result = model.fit(X, y)

        assert model.is_fitted is True
        assert result.model_type == ModelType.RANDOM_FOREST
        assert result.metrics.accuracy is not None

    def test_classifier_predict(self, classifier_config):
        """Test classifier prediction."""
        model = RandomForestModel(classifier_config)

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)
        model.fit(X, y)

        X_test = np.random.randn(10, 10)
        result = model.predict(X_test)

        assert result.prediction is not None
        assert len(result.prediction) == 10

    def test_predict_proba(self, classifier_config):
        """Test probability prediction."""
        model = RandomForestModel(classifier_config)

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)
        model.fit(X, y)

        X_test = np.random.randn(10, 10)
        proba = model.predict_proba(X_test)

        assert proba is not None
        assert len(proba) == 10

    def test_feature_importance(self, classifier_config):
        """Test feature importance extraction."""
        model = RandomForestModel(classifier_config)
        model.feature_names = [f'feature_{i}' for i in range(10)]

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)
        model.fit(X, y)

        importance = model.get_feature_importance()

        assert len(importance) == 10
        assert importance[0].rank == 1
        assert sum(fi.importance for fi in importance) > 0

    def test_predict_before_fit_raises(self, classifier_config):
        """Test that predicting before fitting raises error."""
        model = RandomForestModel(classifier_config)

        X = np.random.randn(10, 10)
        with pytest.raises(ValueError, match="not fitted"):
            model.predict(X)


class TestGradientBoostingModel:
    """Tests for GradientBoostingModel."""

    @pytest.fixture
    def config(self):
        """Configuration for testing."""
        return MLConfig(
            model_type=ModelType.GRADIENT_BOOSTING,
            prediction_target=PredictionTarget.DIRECTION,
            n_estimators=10,
            max_depth=3,
            learning_rate=0.1,
        )

    def test_creation(self, config):
        """Test model creation."""
        model = GradientBoostingModel(config)
        assert model.model is not None
        assert model.is_fitted is False

    def test_fit(self, config):
        """Test model training."""
        model = GradientBoostingModel(config)

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)

        result = model.fit(X, y)

        assert model.is_fitted is True
        assert result.metrics.accuracy is not None

    def test_predict(self, config):
        """Test prediction."""
        model = GradientBoostingModel(config)

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)
        model.fit(X, y)

        X_test = np.random.randn(10, 10)
        result = model.predict(X_test)

        assert result.prediction is not None

    def test_feature_importance(self, config):
        """Test feature importance."""
        model = GradientBoostingModel(config)
        model.feature_names = [f'f{i}' for i in range(10)]

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)
        model.fit(X, y)

        importance = model.get_feature_importance()
        assert len(importance) > 0


class TestLSTMModel:
    """Tests for LSTMModel."""

    @pytest.fixture
    def config(self):
        """Configuration for LSTM."""
        return MLConfig(
            model_type=ModelType.LSTM,
            prediction_target=PredictionTarget.DIRECTION,
            lstm_units=16,
            sequence_length=10,
            epochs=5,
            learning_rate=0.01,
        )

    def test_creation(self, config):
        """Test LSTM creation."""
        model = LSTMModel(config)
        assert model.model is None  # Built during fit
        assert model.is_fitted is False

    def test_fit(self, config):
        """Test LSTM training."""
        model = LSTMModel(config)

        X = np.random.randn(100, 5)
        y = (np.random.randn(100) > 0).astype(int)

        result = model.fit(X, y)

        assert model.is_fitted is True
        assert result.model_type == ModelType.LSTM
        assert result.validation_history is not None

    def test_predict(self, config):
        """Test LSTM prediction."""
        model = LSTMModel(config)

        X = np.random.randn(100, 5)
        y = (np.random.randn(100) > 0).astype(int)
        model.fit(X, y)

        X_test = np.random.randn(20, 5)
        result = model.predict(X_test)

        assert result.prediction is not None
        assert result.prediction in [0, 1]

    def test_predict_proba(self, config):
        """Test LSTM probability prediction."""
        model = LSTMModel(config)

        X = np.random.randn(100, 5)
        y = (np.random.randn(100) > 0).astype(int)
        model.fit(X, y)

        X_test = np.random.randn(50, 5)
        proba = model.predict_proba(X_test)

        assert proba is not None

    def test_short_sequence_padding(self, config):
        """Test handling of short sequences."""
        model = LSTMModel(config)

        X = np.random.randn(100, 5)
        y = (np.random.randn(100) > 0).astype(int)
        model.fit(X, y)

        # Shorter than sequence length
        X_test = np.random.randn(5, 5)
        result = model.predict(X_test)

        assert result.prediction is not None


class TestEnsembleModel:
    """Tests for EnsembleModel."""

    @pytest.fixture
    def config(self):
        """Configuration for ensemble."""
        return MLConfig(
            model_type=ModelType.ENSEMBLE,
            prediction_target=PredictionTarget.DIRECTION,
            ensemble_models=[ModelType.RANDOM_FOREST, ModelType.GRADIENT_BOOSTING],
            ensemble_weights=[0.5, 0.5],
            n_estimators=10,
            max_depth=3,
        )

    def test_creation(self, config):
        """Test ensemble creation."""
        model = EnsembleModel(config)
        assert len(model.models) == 2
        assert len(model.weights) == 2

    def test_fit(self, config):
        """Test ensemble training."""
        model = EnsembleModel(config)
        model.feature_names = [f'f{i}' for i in range(10)]

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)

        result = model.fit(X, y)

        assert model.is_fitted is True
        assert result.model_type == ModelType.ENSEMBLE

    def test_predict(self, config):
        """Test ensemble prediction."""
        model = EnsembleModel(config)
        model.feature_names = [f'f{i}' for i in range(10)]

        X = np.random.randn(200, 10)
        y = (np.random.randn(200) > 0).astype(int)
        model.fit(X, y)

        X_test = np.random.randn(10, 10)
        result = model.predict(X_test)

        assert result.prediction is not None
        assert result.prediction in [0, 1]

    def test_equal_weights_default(self):
        """Test equal weights when not specified."""
        config = MLConfig(
            model_type=ModelType.ENSEMBLE,
            ensemble_models=[ModelType.RANDOM_FOREST, ModelType.GRADIENT_BOOSTING],
            n_estimators=5,
        )
        model = EnsembleModel(config)
        assert model.weights == [0.5, 0.5]


class TestMLEngine:
    """Tests for MLEngine."""

    @pytest.fixture
    def sample_data(self):
        """Generate sample data."""
        return generate_sample_data(500)

    @pytest.fixture
    def engine(self):
        """Create ML engine."""
        config = MLConfig(
            model_type=ModelType.RANDOM_FOREST,
            prediction_target=PredictionTarget.DIRECTION,
            prediction_horizon=5,
            n_estimators=10,
            max_depth=5,
            min_train_samples=100,
        )
        return MLEngine(config)

    def test_prepare_data(self, engine, sample_data):
        """Test data preparation."""
        X, y, feature_names = engine.prepare_data(sample_data)

        assert len(X) > 0
        assert len(y) == len(X)
        assert len(feature_names) > 0

    def test_train(self, engine, sample_data):
        """Test model training."""
        result = engine.train(sample_data)

        assert result is not None
        assert result.model_type == ModelType.RANDOM_FOREST
        assert result.metrics.accuracy is not None
        assert engine.model is not None
        assert engine.model.is_fitted is True

    def test_predict(self, engine, sample_data):
        """Test prediction."""
        engine.train(sample_data)

        result = engine.predict(sample_data.iloc[-50:])

        assert result is not None
        assert result.prediction is not None

    def test_predict_before_train_raises(self, engine, sample_data):
        """Test that predicting before training raises error."""
        with pytest.raises(ValueError, match="not trained"):
            engine.predict(sample_data)

    def test_train_walk_forward(self, sample_data):
        """Test walk-forward training."""
        config = MLConfig(
            model_type=ModelType.RANDOM_FOREST,
            prediction_target=PredictionTarget.DIRECTION,
            walk_forward_windows=3,
            n_estimators=10,
            min_train_samples=50,
        )
        engine = MLEngine(config)

        results = engine.train_walk_forward(sample_data)

        assert len(results) > 0
        for result in results:
            assert result.model_type == ModelType.RANDOM_FOREST

    def test_get_feature_importance(self, engine, sample_data):
        """Test getting feature importance."""
        engine.train(sample_data)
        importance = engine.get_feature_importance()

        assert len(importance) > 0
        assert all(isinstance(fi, FeatureImportance) for fi in importance)

    def test_get_training_history(self, engine, sample_data):
        """Test training history."""
        engine.train(sample_data)
        engine.train(sample_data)

        history = engine.get_training_history()
        assert len(history) == 2

    def test_evaluate_trading_performance(self, engine, sample_data):
        """Test trading performance evaluation."""
        engine.train(sample_data)

        # Get predictions
        X, y, _ = engine.prepare_data(sample_data)
        predictions = engine.model.model.predict(X)

        metrics = engine.evaluate_trading_performance(
            sample_data.iloc[:len(predictions)],
            predictions,
        )

        assert 'total_return' in metrics
        assert 'sharpe_ratio' in metrics
        assert 'max_drawdown' in metrics
        assert 'win_rate' in metrics

    def test_insufficient_samples_raises(self, sample_data):
        """Test that insufficient samples raises error."""
        config = MLConfig(min_train_samples=10000)
        engine = MLEngine(config)

        with pytest.raises(ValueError, match="Not enough samples"):
            engine.train(sample_data)

    def test_different_model_types(self, sample_data):
        """Test different model types."""
        for model_type in [ModelType.RANDOM_FOREST, ModelType.GRADIENT_BOOSTING]:
            config = MLConfig(
                model_type=model_type,
                n_estimators=10,
                min_train_samples=100,
            )
            engine = MLEngine(config)
            result = engine.train(sample_data)
            assert result.model_type == model_type

    def test_regression_target(self, sample_data):
        """Test regression prediction target."""
        config = MLConfig(
            model_type=ModelType.RANDOM_FOREST,
            prediction_target=PredictionTarget.RETURNS,
            n_estimators=10,
            min_train_samples=100,
        )
        engine = MLEngine(config)
        result = engine.train(sample_data)

        assert result.metrics.mse is not None
        assert result.metrics.accuracy is None

    def test_lstm_engine(self, sample_data):
        """Test LSTM through engine."""
        config = MLConfig(
            model_type=ModelType.LSTM,
            prediction_target=PredictionTarget.DIRECTION,
            lstm_units=16,
            sequence_length=10,
            epochs=3,
            min_train_samples=50,
        )
        engine = MLEngine(config)
        result = engine.train(sample_data)

        assert result.model_type == ModelType.LSTM

    def test_ensemble_engine(self, sample_data):
        """Test ensemble through engine."""
        config = MLConfig(
            model_type=ModelType.ENSEMBLE,
            ensemble_models=[ModelType.RANDOM_FOREST, ModelType.GRADIENT_BOOSTING],
            n_estimators=10,
            min_train_samples=100,
        )
        engine = MLEngine(config)
        result = engine.train(sample_data)

        assert result.model_type == ModelType.ENSEMBLE


class TestModelPersistence:
    """Tests for model save/load."""

    def test_random_forest_save_load(self, tmp_path):
        """Test Random Forest save and load."""
        config = MLConfig(n_estimators=10)
        model = RandomForestModel(config)
        model.feature_names = ['f1', 'f2', 'f3']

        X = np.random.randn(100, 3)
        y = (np.random.randn(100) > 0).astype(int)
        model.fit(X, y)

        # Save
        filepath = tmp_path / "model.pkl"
        model.save(str(filepath))

        # Load
        new_model = RandomForestModel(config)
        new_model.load(str(filepath))

        assert new_model.is_fitted is True
        assert new_model.feature_names == ['f1', 'f2', 'f3']

        # Predictions should match
        X_test = np.random.randn(10, 3)
        pred1 = model.predict(X_test)
        pred2 = new_model.predict(X_test)
        np.testing.assert_array_equal(pred1.prediction, pred2.prediction)


class TestEdgeCases:
    """Tests for edge cases."""

    def test_single_feature(self):
        """Test with single feature."""
        config = MLConfig(n_estimators=10, min_train_samples=10)
        engine = MLEngine(config)

        # Minimal data
        dates = pd.date_range('2023-01-01', periods=100, freq='1h')
        df = pd.DataFrame({
            'open': np.random.randn(100) + 100,
            'high': np.random.randn(100) + 101,
            'low': np.random.randn(100) + 99,
            'close': np.random.randn(100) + 100,
            'volume': np.random.randint(1000, 10000, 100),
        }, index=dates)

        result = engine.train(df)
        assert result is not None

    def test_missing_volume(self):
        """Test with missing volume column."""
        config = FeatureConfig(use_volume_features=False)
        engineer = FeatureEngineer(config)

        dates = pd.date_range('2023-01-01', periods=100, freq='1h')
        df = pd.DataFrame({
            'open': np.random.randn(100) + 100,
            'high': np.random.randn(100) + 101,
            'low': np.random.randn(100) + 99,
            'close': np.random.randn(100) + 100,
        }, index=dates)

        features = engineer.generate_features(df)
        assert len(features) > 0

    def test_constant_price(self):
        """Test with constant price (edge case)."""
        config = FeatureConfig(normalize_features=False)
        engineer = FeatureEngineer(config)

        dates = pd.date_range('2023-01-01', periods=100, freq='1h')
        df = pd.DataFrame({
            'open': [100.0] * 100,
            'high': [100.5] * 100,
            'low': [99.5] * 100,
            'close': [100.0] * 100,
            'volume': [1000000] * 100,
        }, index=dates)

        features = engineer.generate_features(df)
        # Should handle without error
        assert len(features) == 100

    def test_very_short_data(self):
        """Test with very short data."""
        config = MLConfig(
            model_type=ModelType.RANDOM_FOREST,
            n_estimators=5,
            min_train_samples=5,
            prediction_horizon=1,
        )
        config.feature_config = FeatureConfig(
            sma_periods=[2],
            ema_periods=[2],
            return_periods=[1],
            volatility_periods=[2],
            volume_ma_periods=[2],
            bollinger_period=5,
            atr_period=5,
            rsi_period=5,
        )
        engine = MLEngine(config)

        dates = pd.date_range('2023-01-01', periods=50, freq='1h')
        df = pd.DataFrame({
            'open': np.random.randn(50) + 100,
            'high': np.random.randn(50) + 101,
            'low': np.random.randn(50) + 99,
            'close': np.random.randn(50) + 100,
            'volume': np.random.randint(1000, 10000, 50),
        }, index=dates)

        result = engine.train(df)
        assert result is not None
