# ml_components.py - Machine Learning Components for DAX Trading
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.model_selection import TimeSeriesSplit
from sklearn.preprocessing import StandardScaler, RobustScaler
from sklearn.metrics import classification_report, confusion_matrix
import warnings
warnings.filterwarnings('ignore')

class MLSignalGenerator:
    """Machine Learning signal generator with multiple models and ensemble approach"""
    
    def __init__(self, confidence_threshold=0.6):
        self.confidence_threshold = confidence_threshold
        self.models = {
            'random_forest': RandomForestClassifier(
                n_estimators=100, max_depth=10, random_state=42,
                class_weight='balanced', n_jobs=-1
            ),
            'gradient_boost': GradientBoostingClassifier(
                n_estimators=100, max_depth=6, learning_rate=0.1, random_state=42
            )
        }
        self.scaler = RobustScaler()
        self.feature_importance = {}
        self.is_trained = False
        
    def generate_ml_signals(self, df):
        """Generate ML-based trading signals"""
        if not self.is_trained:
            print("Training ML models...")
            success = self.train_models(df)
            if not success:
                print("ML training failed, returning empty signals")
                return self._empty_signals(len(df))
        
        # Prepare features
        features = self._prepare_features(df)
        if features is None or len(features) == 0:
            return self._empty_signals(len(df))
        
        # Generate predictions
        predictions = self._generate_predictions(features)
        
        # Convert to signal format
        signals = self._convert_predictions_to_signals(predictions, len(df))
        
        return signals
    
    def train_models(self, df, test_size=0.3):
        """Train ML models on historical data"""
        try:
            # Prepare training data
            features, labels = self._prepare_training_data(df)
            
            if features is None or len(features) < 100:
                print("Insufficient training data")
                return False
            
            # Split data chronologically
            split_point = int(len(features) * (1 - test_size))
            X_train, X_test = features[:split_point], features[split_point:]
            y_train, y_test = labels[:split_point], labels[split_point:]
            
            # Scale features
            X_train_scaled = self.scaler.fit_transform(X_train)
            X_test_scaled = self.scaler.transform(X_test)
            
            # Train models
            model_scores = {}
            for name, model in self.models.items():
                print(f"Training {name}...")
                
                # Train model
                model.fit(X_train_scaled, y_train)
                
                # Evaluate
                train_score = model.score(X_train_scaled, y_train)
                test_score = model.score(X_test_scaled, y_test)
                
                model_scores[name] = {
                    'train_score': train_score,
                    'test_score': test_score
                }
                
                # Feature importance for tree-based models
                if hasattr(model, 'feature_importances_'):
                    self.feature_importance[name] = model.feature_importances_
                
                print(f"{name}: Train={train_score:.3f}, Test={test_score:.3f}")
            
            self.is_trained = True
            print("ML models trained successfully")
            return True
            
        except Exception as e:
            print(f"ML training error: {e}")
            return False
    
    def _prepare_training_data(self, df):
        """Prepare features and labels for training"""
        try:
            # Prepare features
            features = self._prepare_features(df)
            if features is None:
                return None, None
            
            # Create labels based on future returns
            labels = self._create_labels(df)
            
            # Ensure same length
            min_length = min(len(features), len(labels))
            features = features[:min_length]
            labels = labels[:min_length]
            
            # Remove any rows with NaN
            valid_mask = ~(np.isnan(features).any(axis=1) | np.isnan(labels))
            features = features[valid_mask]
            labels = labels[valid_mask]
            
            return features, labels
            
        except Exception as e:
            print(f"Error preparing training data: {e}")
            return None, None
    
    def _prepare_features(self, df):
        """Prepare feature matrix from dataframe"""
        try:
            feature_columns = []
            
            # Price-based features
            price_features = ['Returns', 'Momentum_5', 'Momentum_20', 'Momentum_60']
            for col in price_features:
                if col in df.columns:
                    feature_columns.append(col)
            
            # Technical indicators
            technical_features = ['RSI', 'MACD', 'MACD_Signal', 'BB_Position', 'Stoch_K']
            for col in technical_features:
                if col in df.columns:
                    feature_columns.append(col)
            
            # Volatility features
            vol_features = ['ATR', 'Volatility_5', 'Volatility_20', 'RangeVolatility_20']
            for col in vol_features:
                if col in df.columns:
                    feature_columns.append(col)
            
            # Volume features
            volume_features = ['VolumeRatio_20', 'OBV']
            for col in volume_features:
                if col in df.columns:
                    feature_columns.append(col)
            
            # Session features
            session_features = ['Hour', 'IsOpening', 'IsLunch', 'IsAfternoon']
            for col in session_features:
                if col in df.columns:
                    feature_columns.append(col)
            
            # Gap features
            gap_features = ['GapPercent', 'HasGap']
            for col in gap_features:
                if col in df.columns:
                    feature_columns.append(col)
            
            if len(feature_columns) == 0:
                print("No valid feature columns found")
                return None
            
            # Extract features
            feature_matrix = df[feature_columns].values
            
            # Handle missing values
            feature_matrix = pd.DataFrame(feature_matrix, columns=feature_columns)
            feature_matrix = feature_matrix.fillna(method='ffill').fillna(0)
            
            return feature_matrix.values
            
        except Exception as e:
            print(f"Error preparing features: {e}")
            return None
    
    def _create_labels(self, df, forward_periods=5):
        """Create classification labels based on future price movement"""
        if 'C' not in df.columns:
            return np.zeros(len(df))
        
        prices = df['C'].values
        labels = np.zeros(len(prices))
        
        # Calculate forward returns
        for i in range(len(prices) - forward_periods):
            current_price = prices[i]
            future_price = prices[i + forward_periods]
            
            if current_price > 0:
                future_return = (future_price - current_price) / current_price
                
                # Create three classes: -1 (down), 0 (neutral), 1 (up)
                if future_return > 0.002:  # > 0.2% gain
                    labels[i] = 1
                elif future_return < -0.002:  # > 0.2% loss
                    labels[i] = -1
                else:
                    labels[i] = 0
        
        return labels
    
    def _generate_predictions(self, features):
        """Generate predictions from all models"""
        if not self.is_trained or len(features) == 0:
            return {}
        
        try:
            # Scale features
            features_scaled = self.scaler.transform(features)
            
            predictions = {}
            
            for name, model in self.models.items():
                # Get predictions and probabilities
                pred = model.predict(features_scaled)
                pred_proba = model.predict_proba(features_scaled)
                
                predictions[name] = {
                    'predictions': pred,
                    'probabilities': pred_proba,
                    'confidence': np.max(pred_proba, axis=1)
                }
            
            return predictions
            
        except Exception as e:
            print(f"Error generating predictions: {e}")
            return {}
    
    def _convert_predictions_to_signals(self, predictions, data_length):
        """Convert ML predictions to trading signals"""
        if not predictions:
            return self._empty_signals(data_length)
        
        signals = {
            'signal': np.zeros(data_length),
            'confidence': np.zeros(data_length),
            'strength': np.zeros(data_length)
        }
        
        # Ensemble predictions from all models
        for i in range(min(data_length, len(list(predictions.values())[0]['predictions']))):
            ensemble_signal = 0
            total_confidence = 0
            model_count = 0
            
            for name, pred_data in predictions.items():
                if i < len(pred_data['predictions']):
                    model_signal = pred_data['predictions'][i]
                    model_confidence = pred_data['confidence'][i]
                    
                    # Only use high-confidence predictions
                    if model_confidence > self.confidence_threshold:
                        ensemble_signal += model_signal * model_confidence
                        total_confidence += model_confidence
                        model_count += 1
            
            # Average the ensemble
            if model_count > 0:
                avg_signal = ensemble_signal / total_confidence
                avg_confidence = total_confidence / model_count
                
                # Convert to discrete signal
                if avg_signal > 0.3:
                    signals['signal'][i] = 1
                elif avg_signal < -0.3:
                    signals['signal'][i] = -1
                else:
                    signals['signal'][i] = 0
                
                signals['confidence'][i] = avg_confidence
                signals['strength'][i] = avg_confidence
        
        return signals
    
    def _empty_signals(self, length):
        """Return empty signals structure"""
        return {
            'signal': np.zeros(length),
            'confidence': np.zeros(length),
            'strength': np.zeros(length)
        }
    
    def get_feature_importance_report(self):
        """Get feature importance report from trained models"""
        if not self.feature_importance:
            return "No feature importance data available"
        
        report = "ML Feature Importance Report:\n"
        report += "="*40 + "\n"
        
        for model_name, importance in self.feature_importance.items():
            report += f"\n{model_name.upper()}:\n"
            
            # Sort features by importance
            feature_names = [f"feature_{i}" for i in range(len(importance))]
            sorted_features = sorted(zip(feature_names, importance), 
                                   key=lambda x: x[1], reverse=True)
            
            for feature, imp in sorted_features[:10]:  # Top 10 features
                report += f"  {feature}: {imp:.4f}\n"
        
        return report
    
    def validate_model_performance(self, df, n_splits=5):
        """Validate model performance using time series cross-validation"""
        if not self.is_trained:
            print("Models not trained yet")
            return None
        
        features, labels = self._prepare_training_data(df)
        if features is None:
            return None
        
        # Time series cross-validation
        tscv = TimeSeriesSplit(n_splits=n_splits)
        
        results = {}
        
        for name, model in self.models.items():
            fold_scores = []
            
            for fold, (train_idx, test_idx) in enumerate(tscv.split(features)):
                X_train, X_test = features[train_idx], features[test_idx]
                y_train, y_test = labels[train_idx], labels[test_idx]
                
                # Scale features
                scaler = StandardScaler()
                X_train_scaled = scaler.fit_transform(X_train)
                X_test_scaled = scaler.transform(X_test)
                
                # Train and evaluate
                model_copy = type(model)(**model.get_params())
                model_copy.fit(X_train_scaled, y_train)
                score = model_copy.score(X_test_scaled, y_test)
                fold_scores.append(score)
            
            results[name] = {
                'mean_score': np.mean(fold_scores),
                'std_score': np.std(fold_scores),
                'fold_scores': fold_scores
            }
        
        return results


class RegimeDetectionML:
    """Machine Learning-based market regime detection"""
    
    def __init__(self, n_regimes=3):
        self.n_regimes = n_regimes
        self.model = GradientBoostingClassifier(
            n_estimators=50, max_depth=5, random_state=42
        )
        self.scaler = StandardScaler()
        self.is_trained = False
        self.regime_names = {0: 'low_volatility', 1: 'trending', 2: 'high_volatility'}
        
    def detect_regimes(self, df):
        """Detect market regimes using ML"""
        if not self.is_trained:
            self.train_regime_model(df)
        
        features = self._prepare_regime_features(df)
        if features is None:
            return ['neutral'] * len(df)
        
        try:
            features_scaled = self.scaler.transform(features)
            predictions = self.model.predict(features_scaled)
            
            # Convert numeric predictions to regime names
            regimes = [self.regime_names.get(pred, 'neutral') for pred in predictions]
            
            return regimes
            
        except Exception as e:
            print(f"Error detecting regimes: {e}")
            return ['neutral'] * len(df)
    
    def train_regime_model(self, df):
        """Train regime detection model"""
        try:
            features = self._prepare_regime_features(df)
            labels = self._create_regime_labels(df)
            
            if features is None or labels is None:
                return False
            
            # Ensure same length and remove NaN
            min_length = min(len(features), len(labels))
            features = features[:min_length]
            labels = labels[:min_length]
            
            valid_mask = ~(np.isnan(features).any(axis=1) | np.isnan(labels))
            features = features[valid_mask]
            labels = labels[valid_mask]
            
            if len(features) < 100:
                print("Insufficient data for regime training")
                return False
            
            # Scale and train
            features_scaled = self.scaler.fit_transform(features)
            self.model.fit(features_scaled, labels)
            
            self.is_trained = True
            print("Regime detection model trained successfully")
            return True
            
        except Exception as e:
            print(f"Error training regime model: {e}")
            return False
    
    def _prepare_regime_features(self, df):
        """Prepare features for regime detection"""
        try:
            feature_list = []
            
            # Volatility features
            if 'Volatility_20' in df.columns:
                vol = df['Volatility_20'].fillna(method='ffill')
                vol_ma = vol.rolling(60).mean()
                vol_ratio = (vol / vol_ma).fillna(1)
                feature_list.append(vol_ratio.values)
            
            # Momentum features
            if 'Momentum_20' in df.columns:
                momentum = df['Momentum_20'].fillna(0)
                momentum_ma = momentum.rolling(20).mean().fillna(0)
                feature_list.append(momentum.values)
                feature_list.append(momentum_ma.values)
            
            # Range features
            if all(col in df.columns for col in ['H', 'L', 'C']):
                true_range = np.maximum(
                    df['H'] - df['L'],
                    np.maximum(
                        abs(df['H'] - df['C'].shift(1)),
                        abs(df['L'] - df['C'].shift(1))
                    )
                )
                tr_norm = (true_range / df['C']).fillna(0)
                feature_list.append(tr_norm.values)
            
            # Volume features
            if 'VolumeRatio_20' in df.columns:
                vol_ratio = df['VolumeRatio_20'].fillna(1)
                feature_list.append(vol_ratio.values)
            
            if len(feature_list) == 0:
                return None
            
            # Combine features
            features = np.column_stack(feature_list)
            return features
            
        except Exception as e:
            print(f"Error preparing regime features: {e}")
            return None
    
    def _create_regime_labels(self, df):
        """Create regime labels based on market characteristics"""
        try:
            labels = np.zeros(len(df))
            
            if 'Volatility_20' not in df.columns:
                return labels
            
            volatility = df['Volatility_20'].fillna(method='ffill')
            vol_ma = volatility.rolling(60).mean()
            vol_ratio = volatility / vol_ma
            
            # Simple regime classification
            for i, ratio in enumerate(vol_ratio):
                if pd.isna(ratio):
                    labels[i] = 1  # neutral/trending
                elif ratio > 1.5:
                    labels[i] = 2  # high_volatility
                elif ratio < 0.7:
                    labels[i] = 0  # low_volatility
                else:
                    labels[i] = 1  # trending
            
            return labels
            
        except Exception as e:
            print(f"Error creating regime labels: {e}")
            return np.zeros(len(df))


class FeatureEngineering:
    """Advanced feature engineering for ML models"""
    
    def __init__(self):
        self.lookback_periods = [5, 10, 20, 60]
        
    def create_technical_features(self, df):
        """Create advanced technical features"""
        df_enhanced = df.copy()
        
        # Price momentum features
        for period in self.lookback_periods:
            if f'Momentum_{period}' not in df_enhanced.columns:
                df_enhanced[f'Momentum_{period}'] = df_enhanced['C'].pct_change(period)
        
        # Volatility features
        for period in [5, 10, 20]:
            if f'Volatility_{period}' not in df_enhanced.columns:
                returns = df_enhanced['C'].pct_change()
                df_enhanced[f'Volatility_{period}'] = returns.rolling(period).std()
        
        # Price action features
        df_enhanced['BodySize'] = abs(df_enhanced['C'] - df_enhanced['O'])
        df_enhanced['UpperShadow'] = df_enhanced['H'] - np.maximum(df_enhanced['O'], df_enhanced['C'])
        df_enhanced['LowerShadow'] = np.minimum(df_enhanced['O'], df_enhanced['C']) - df_enhanced['L']
        
        # Relative strength features
        for period in [14, 21]:
            if f'RSI_{period}' not in df_enhanced.columns:
                df_enhanced[f'RSI_{period}'] = self._calculate_rsi(df_enhanced['C'], period)
        
        return df_enhanced
    
    def create_cross_asset_features(self, df, additional_data=None):
        """Create cross-asset momentum features"""
        # Placeholder for cross-asset features
        df_enhanced = df.copy()
        
        # In a full implementation, this would include:
        # - Bond momentum
        # - Currency momentum  
        # - Sector rotation signals
        # - International market correlations
        
        df_enhanced['CrossAssetMomentum'] = 0.0  # Placeholder
        
        return df_enhanced
    
    def _calculate_rsi(self, prices, period=14):
        """Calculate RSI"""
        delta = prices.diff()
        gain = delta.where(delta > 0, 0).rolling(period).mean()
        loss = -delta.where(delta < 0, 0).rolling(period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50)
    
    def create_interaction_features(self, df):
        """Create feature interactions"""
        df_enhanced = df.copy()
        
        # Price-Volume interactions
        if all(col in df_enhanced.columns for col in ['Returns', 'VolumeRatio_20']):
            df_enhanced['PriceVolumeInteraction'] = df_enhanced['Returns'] * df_enhanced['VolumeRatio_20']
        
        # Volatility-Momentum interactions
        if all(col in df_enhanced.columns for col in ['Volatility_20', 'Momentum_20']):
            df_enhanced['VolMomentumInteraction'] = df_enhanced['Volatility_20'] * abs(df_enhanced['Momentum_20'])
        
        # Technical indicator combinations
        if all(col in df_enhanced.columns for col in ['RSI', 'MACD']):
            df_enhanced['RSI_MACD_Interaction'] = (df_enhanced['RSI'] - 50) * df_enhanced['MACD']
        
        return df_enhanced
