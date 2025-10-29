# risk_management.py - Advanced Risk Management System
import numpy as np
import pandas as pd
from numba import jit
from sklearn.preprocessing import StandardScaler
import warnings
warnings.filterwarnings('ignore')

class AdvancedRiskManager:
    """Advanced risk management with adaptive position sizing and regime-aware controls"""
    
    def __init__(self, max_portfolio_risk=0.05):
        self.max_portfolio_risk = max_portfolio_risk
        self.position_sizer = AdaptivePositionSizer()
        self.volatility_estimator = VolatilityEstimator()
        self.correlation_monitor = CorrelationMonitor()
        self.drawdown_controller = DrawdownController()
        
    def filter_signals_with_risk_management(self, df, signals):
        """Apply comprehensive risk management filters to trading signals"""
        filtered_signals = signals.copy()
        
        # 1. Volatility-based filtering
        vol_filter = self.volatility_estimator.get_volatility_filter(df)
        
        # 2. Correlation-based filtering
        corr_filter = self.correlation_monitor.get_correlation_filter(df)
        
        # 3. Drawdown-based filtering
        dd_filter = self.drawdown_controller.get_drawdown_filter(df)
        
        # 4. Volume-based filtering
        volume_filter = self._get_volume_filter(df)
        
        # 5. Time-based filtering
        time_filter = self._get_time_filter(df)
        
        # Combine all filters
        for i in range(len(filtered_signals['signal'])):
            if not (vol_filter[i] and corr_filter[i] and dd_filter[i] and 
                   volume_filter[i] and time_filter[i]):
                filtered_signals['signal'][i] = 0
                filtered_signals['confidence'][i] *= 0.5
        
        # Apply position sizing
        filtered_signals = self.position_sizer.apply_position_sizing(df, filtered_signals)
        
        return filtered_signals
    
    def _get_volume_filter(self, df):
        """Filter based on volume conditions"""
        if 'VolumeRatio_20' not in df.columns:
            return np.ones(len(df), dtype=bool)
        
        volume_ratio = df['VolumeRatio_20'].fillna(1.0)
        # Require minimum volume activity
        return (volume_ratio > 0.5).values
    
    def _get_time_filter(self, df):
        """Filter based on time conditions"""
        time_filter = np.ones(len(df), dtype=bool)
        
        if 'Hour' in df.columns:
            hour = df['Hour']
            # Avoid very early morning and late evening
            time_filter = ((hour >= 8) & (hour <= 21)).values
        
        return time_filter
    
    def calculate_position_risk(self, entry_price, stop_loss, position_size):
        """Calculate position risk in monetary terms"""
        if entry_price <= 0 or position_size <= 0:
            return 0
        
        if stop_loss <= 0:
            # Assume 2% risk if no stop loss
            return entry_price * position_size * 0.02
        
        risk_per_unit = abs(entry_price - stop_loss)
        total_risk = risk_per_unit * position_size
        
        return total_risk
    
    def get_portfolio_risk_adjustment(self, current_positions, proposed_position):
        """Calculate portfolio-level risk adjustment"""
        # Simplified portfolio risk calculation
        total_risk = sum(pos.get('risk', 0) for pos in current_positions)
        new_risk = proposed_position.get('risk', 0)
        
        total_portfolio_risk = (total_risk + new_risk)
        
        if total_portfolio_risk > self.max_portfolio_risk:
            # Scale down the new position
            scale_factor = (self.max_portfolio_risk - total_risk) / new_risk
            return max(0, min(1, scale_factor))
        
        return 1.0


class AdaptivePositionSizer:
    """Adaptive position sizing based on market conditions and confidence"""
    
    def __init__(self):
        self.base_risk_per_trade = 0.015  # 1.5%
        self.confidence_scaling = True
        self.volatility_scaling = True
        
    def apply_position_sizing(self, df, signals):
        """Apply adaptive position sizing to signals"""
        sized_signals = signals.copy()
        
        for i in range(len(signals['signal'])):
            if abs(signals['signal'][i]) > 0:
                # Base position size
                base_size = self._calculate_base_position_size(df, i)
                
                # Apply confidence scaling
                confidence = signals['confidence'][i]
                confidence_multiplier = self._get_confidence_multiplier(confidence)
                
                # Apply volatility scaling
                volatility_multiplier = self._get_volatility_multiplier(df, i)
                
                # Apply regime scaling
                regime_multiplier = self._get_regime_multiplier(df, i)
                
                # Final position size
                final_size = base_size * confidence_multiplier * volatility_multiplier * regime_multiplier
                final_size = self._apply_position_limits(final_size)
                
                sized_signals['strength'][i] = final_size
        
        return sized_signals
    
    def _calculate_base_position_size(self, df, index):
        """Calculate base position size using ATR"""
        if 'ATR' in df.columns and index < len(df):
            atr = df.iloc[index].get('ATR', 0)
            close_price = df.iloc[index].get('C', 1)
            
            if atr > 0 and close_price > 0:
                # Kelly-like sizing based on ATR
                risk_amount = self.base_risk_per_trade
                stop_distance = atr * 2.0  # 2x ATR stop
                
                if stop_distance > 0:
                    return risk_amount / (stop_distance / close_price)
        
        return 0.02  # Default 2% position
    
    def _get_confidence_multiplier(self, confidence):
        """Scale position based on signal confidence"""
        if not self.confidence_scaling:
            return 1.0
        
        # Non-linear scaling: higher confidence gets disproportionately larger size
        if confidence > 0.8:
            return 1.5
        elif confidence > 0.6:
            return 1.2
        elif confidence > 0.4:
            return 1.0
        else:
            return 0.5
    
    def _get_volatility_multiplier(self, df, index):
        """Scale position based on current volatility"""
        if not self.volatility_scaling or 'Volatility_20' not in df.columns:
            return 1.0
        
        if index >= len(df):
            return 1.0
        
        current_vol = df.iloc[index].get('Volatility_20', 0)
        if pd.isna(current_vol) or current_vol <= 0:
            return 1.0
        
        # Get average volatility
        vol_series = df['Volatility_20'].dropna()
        if len(vol_series) < 20:
            return 1.0
        
        avg_vol = vol_series.rolling(60).mean().iloc[-1]
        if pd.isna(avg_vol) or avg_vol <= 0:
            return 1.0
        
        vol_ratio = current_vol / avg_vol
        
        # Inverse relationship: higher volatility = smaller position
        if vol_ratio > 2.0:
            return 0.5  # High volatility
        elif vol_ratio > 1.5:
            return 0.75  # Moderate high volatility
        elif vol_ratio < 0.5:
            return 1.5  # Low volatility
        elif vol_ratio < 0.75:
            return 1.25  # Moderate low volatility
        else:
            return 1.0  # Normal volatility
    
    def _get_regime_multiplier(self, df, index):
        """Scale position based on market regime"""
        # Simplified regime detection based on momentum
        if 'Momentum_20' not in df.columns or index >= len(df):
            return 1.0
        
        momentum = df.iloc[index].get('Momentum_20', 0)
        if pd.isna(momentum):
            return 1.0
        
        # Strong trending market = larger positions
        if abs(momentum) > 0.02:  # Strong momentum
            return 1.3
        elif abs(momentum) > 0.01:  # Moderate momentum
            return 1.1
        else:  # Low momentum/choppy market
            return 0.9
    
    def _apply_position_limits(self, position_size):
        """Apply hard limits to position size"""
        max_position = 0.1  # Maximum 10% of capital
        min_position = 0.001  # Minimum position
        
        return np.clip(position_size, min_position, max_position)


class VolatilityEstimator:
    """Advanced volatility estimation and filtering"""
    
    def __init__(self):
        self.high_vol_threshold = 2.0  # 2x average volatility
        self.low_vol_threshold = 0.5   # 0.5x average volatility
        
    def get_volatility_filter(self, df):
        """Get volatility-based filter"""
        vol_filter = np.ones(len(df), dtype=bool)
        
        if 'Volatility_20' not in df.columns:
            return vol_filter
        
        volatility = df['Volatility_20'].fillna(method='ffill')
        
        if len(volatility) < 60:
            return vol_filter
        
        # Calculate rolling average volatility
        avg_volatility = volatility.rolling(60).mean()
        vol_ratio = volatility / avg_volatility
        
        # Filter extreme volatility periods
        for i in range(len(vol_filter)):
            if i < len(vol_ratio) and not pd.isna(vol_ratio.iloc[i]):
                ratio = vol_ratio.iloc[i]
                # Allow trading in normal to moderately high volatility
                vol_filter[i] = (self.low_vol_threshold <= ratio <= self.high_vol_threshold * 1.5)
        
        return vol_filter
    
    def estimate_intraday_volatility(self, df):
        """Estimate intraday volatility patterns"""
        if 'Hour' not in df.columns:
            return np.ones(len(df))
        
        hourly_vol = {}
        
        # Calculate volatility by hour
        for hour in range(8, 22):  # Trading hours
            hour_mask = df['Hour'] == hour
            if hour_mask.sum() > 10:  # Minimum observations
                hour_returns = df[hour_mask]['Returns'].dropna()
                if len(hour_returns) > 0:
                    hourly_vol[hour] = hour_returns.std()
        
        # Apply hourly volatility estimates
        vol_estimates = np.ones(len(df))
        for i, hour in enumerate(df['Hour']):
            if hour in hourly_vol:
                vol_estimates[i] = hourly_vol[hour]
        
        return vol_estimates


class CorrelationMonitor:
    """Monitor and filter based on cross-asset correlations"""
    
    def __init__(self):
        self.max_correlation = 0.8
        self.lookback_window = 100
        
    def get_correlation_filter(self, df):
        """Get correlation-based filter (simplified implementation)"""
        # For now, return all True (no filtering)
        # In a full implementation, this would calculate correlations
        # with other assets/strategies and filter high correlation periods
        return np.ones(len(df), dtype=bool)
    
    def calculate_rolling_correlation(self, series1, series2, window=20):
        """Calculate rolling correlation between two series"""
        corr = series1.rolling(window).corr(series2)
        return corr.fillna(0)


class DrawdownController:
    """Control trading based on drawdown levels"""
    
    def __init__(self):
        self.max_drawdown_threshold = 0.15  # 15%
        self.reduce_size_threshold = 0.10   # 10%
        self.stop_trading_threshold = 0.20  # 20%
        
    def get_drawdown_filter(self, df):
        """Get drawdown-based trading filter"""
        # Simplified implementation - in practice would track actual portfolio drawdown
        filter_array = np.ones(len(df), dtype=bool)
        
        # Calculate price-based drawdown as proxy
        if 'C' in df.columns:
            prices = df['C']
            running_max = prices.expanding().max()
            drawdown = (prices - running_max) / running_max
            
            # Stop trading during extreme market drawdowns
            for i, dd in enumerate(abs(drawdown)):
                if dd > self.stop_trading_threshold:
                    filter_array[i] = False
        
        return filter_array
    
    def get_position_size_adjustment(self, current_drawdown):
        """Adjust position size based on current drawdown"""
        if current_drawdown > self.stop_trading_threshold:
            return 0.0  # Stop trading
        elif current_drawdown > self.reduce_size_threshold:
            # Reduce position size proportionally
            reduction_factor = 1.0 - ((current_drawdown - self.reduce_size_threshold) / 
                                    (self.stop_trading_threshold - self.reduce_size_threshold))
            return max(0.2, reduction_factor)  # Minimum 20% of normal size
        else:
            return 1.0  # Normal position size


class RiskMetricsCalculator:
    """Calculate various risk metrics for monitoring"""
    
    def __init__(self):
        self.confidence_level = 0.05  # 95% VaR
        
    def calculate_var(self, returns, confidence_level=None):
        """Calculate Value at Risk"""
        if confidence_level is None:
            confidence_level = self.confidence_level
        
        if len(returns) == 0:
            return 0
        
        return np.percentile(returns, confidence_level * 100)
    
    def calculate_cvar(self, returns, confidence_level=None):
        """Calculate Conditional Value at Risk (Expected Shortfall)"""
        if confidence_level is None:
            confidence_level = self.confidence_level
        
        if len(returns) == 0:
            return 0
        
        var = self.calculate_var(returns, confidence_level)
        tail_returns = returns[returns <= var]
        
        return np.mean(tail_returns) if len(tail_returns) > 0 else 0
    
    def calculate_maximum_drawdown(self, equity_curve):
        """Calculate maximum drawdown from equity curve"""
        if len(equity_curve) == 0:
            return 0
        
        equity = np.array(equity_curve)
        running_max = np.maximum.accumulate(equity)
        drawdown = (equity - running_max) / running_max
        
        return abs(np.min(drawdown))
    
    def calculate_sharpe_ratio(self, returns, risk_free_rate=0.02):
        """Calculate Sharpe ratio"""
        if len(returns) == 0 or np.std(returns) == 0:
            return 0
        
        excess_returns = returns - (risk_free_rate / (252 * 6.5 * 60))  # 1-minute periods
        return np.mean(excess_returns) / np.std(excess_returns) * np.sqrt(252 * 6.5 * 60)
    
    def calculate_sortino_ratio(self, returns, risk_free_rate=0.02):
        """Calculate Sortino ratio"""
        if len(returns) == 0:
            return 0
        
        excess_returns = returns - (risk_free_rate / (252 * 6.5 * 60))
        negative_returns = excess_returns[excess_returns < 0]
        
        if len(negative_returns) == 0 or np.std(negative_returns) == 0:
            return float('inf') if np.mean(excess_returns) > 0 else 0
        
        return np.mean(excess_returns) / np.std(negative_returns) * np.sqrt(252 * 6.5 * 60)
    
    def calculate_calmar_ratio(self, returns, equity_curve):
        """Calculate Calmar ratio"""
        if len(returns) == 0 or len(equity_curve) == 0:
            return 0
        
        annual_return = np.mean(returns) * 252 * 6.5 * 60  # Annualized
        max_drawdown = self.calculate_maximum_drawdown(equity_curve)
        
        if max_drawdown == 0:
            return float('inf') if annual_return > 0 else 0
        
        return annual_return / max_drawdown


@jit(nopython=True, cache=True)
def calculate_dynamic_stops(prices, atr_values, multiplier=2.0, lookback=20):
    """Calculate dynamic stop losses using ATR"""
    stops = np.zeros_like(prices)
    
    for i in range(lookback, len(prices)):
        if atr_values[i] > 0:
            stops[i] = atr_values[i] * multiplier
        else:
            stops[i] = np.mean(atr_values[max(0, i-lookback):i]) * multiplier
    
    return stops


@jit(nopython=True, cache=True)
def apply_kelly_criterion(win_rate, avg_win, avg_loss):
    """Calculate optimal position size using Kelly criterion"""
    if avg_win <= 0 or avg_loss >= 0:
        return 0
    
    kelly_f = win_rate - ((1 - win_rate) / (avg_win / abs(avg_loss)))
    
    # Apply fractional Kelly for safety
    return max(0, min(0.25, kelly_f * 0.5))  # Half Kelly, max 25%


class EmergencyRiskControls:
    """Emergency risk controls and circuit breakers"""
    
    def __init__(self):
        self.max_daily_loss = 0.05  # 5% daily loss limit
        self.max_consecutive_losses = 5
        self.volatility_spike_threshold = 3.0  # 3x normal volatility
        self.correlation_spike_threshold = 0.9
        
    def check_emergency_stop_conditions(self, current_metrics):
        """Check if emergency stop conditions are met"""
        emergency_reasons = []
        
        # Daily loss limit
        if current_metrics.get('daily_pnl_pct', 0) < -self.max_daily_loss:
            emergency_reasons.append("Daily loss limit exceeded")
        
        # Consecutive losses
        if current_metrics.get('consecutive_losses', 0) >= self.max_consecutive_losses:
            emergency_reasons.append("Too many consecutive losses")
        
        # Volatility spike
        if current_metrics.get('volatility_ratio', 1) > self.volatility_spike_threshold:
            emergency_reasons.append("Extreme volatility detected")
        
        # System health checks
        if current_metrics.get('data_quality_score', 1) < 0.8:
            emergency_reasons.append("Data quality issues")
        
        return emergency_reasons
    
    def execute_emergency_procedures(self, reasons):
        """Execute emergency risk procedures"""
        print(f"EMERGENCY RISK CONTROLS ACTIVATED: {', '.join(reasons)}")
        
        # In a live system, this would:
        # 1. Cancel all pending orders
        # 2. Close all positions
        # 3. Stop strategy execution
        # 4. Send alerts to risk managers
        # 5. Log all actions
        
        return {
            'action': 'EMERGENCY_STOP',
            'timestamp': pd.Timestamp.now(),
            'reasons': reasons,
            'status': 'EXECUTED'
        }
