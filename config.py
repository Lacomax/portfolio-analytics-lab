# config.py - DAX Trading System Configuration
import numpy as np
from datetime import time

class DAXConfig:
    """Configuration class for DAX Trading System"""
    
    def __init__(self):
        # Capital and Risk Management
        self.INITIAL_CAPITAL = 100000.0  # 100,000 EUR
        self.COMMISSION = 0.0002  # 0.02% per trade (institutional rate)
        self.SLIPPAGE = 0.0001   # 0.01% slippage
        self.RISK_PER_TRADE = 0.015  # 1.5% risk per trade
        self.MAX_PORTFOLIO_RISK = 0.05  # 5% max portfolio risk
        
        # Position Sizing
        self.MIN_POSITION_SIZE = 0.01
        self.MAX_POSITION_SIZE = 1.0
        self.POSITION_SIZING_METHOD = 'atr'  # 'fixed', 'atr', 'kelly'
        
        # DAX Trading Sessions (CET/CEST)
        self.TRADING_SESSIONS = {
            'pre_market': (time(7, 30), time(9, 0)),
            'opening': (time(9, 0), time(10, 30)),
            'morning': (time(10, 30), time(12, 0)),
            'lunch': (time(12, 0), time(14, 0)),
            'afternoon': (time(14, 0), time(17, 30)),
            'closing': (time(17, 30), time(22, 0)),
        }
        
        # Strategy Parameters
        self.STRATEGY_WEIGHTS = {
            'gap_fade': 0.30,
            'vwap_reversion': 0.25,
            'momentum_breakout': 0.30,
            'opening_range': 0.15
        }
        
        # Gap Trading Parameters
        self.GAP_THRESHOLD = 0.002  # 0.2% minimum gap
        self.STRONG_GAP_THRESHOLD = 0.005  # 0.5% strong gap
        self.GAP_FADE_MULTIPLIER = 1.0
        self.GAP_CONTINUATION_MULTIPLIER = 1.2
        
        # VWAP Parameters
        self.VWAP_WINDOW = 390  # Full day (6.5 hours * 60 minutes)
        self.VWAP_DEVIATION_THRESHOLD = 0.003  # 0.3%
        self.VWAP_STRONG_DEVIATION = 0.005  # 0.5%
        
        # Opening Range Breakout Parameters
        self.ORB_WINDOW_MINUTES = 30  # First 30 minutes
        self.ORB_LONG_MULTIPLIER = 0.4  # Asymmetric for DAX upward bias
        self.ORB_SHORT_MULTIPLIER = 0.9
        self.ORB_MIN_RANGE = 0.002  # Minimum 0.2% range
        
        # Momentum Parameters
        self.MOMENTUM_LOOKBACK = 20  # 20-minute momentum
        self.MOMENTUM_THRESHOLD = 0.002  # 0.2% minimum momentum
        self.MOMENTUM_RSI_PERIOD = 14
        self.MOMENTUM_RSI_OVERBOUGHT = 70
        self.MOMENTUM_RSI_OVERSOLD = 30
        
        # Technical Indicators
        self.ATR_PERIOD = 14
        self.ATR_MULTIPLIER_STOP = 3.0
        self.ATR_MULTIPLIER_TARGET = 6.0
        self.RSI_PERIOD = 14
        self.BOLLINGER_PERIOD = 20
        self.BOLLINGER_STD = 2.0
        
        # Risk Management
        self.ENABLE_ADAPTIVE_STOPS = True
        self.ENABLE_REGIME_DETECTION = True
        self.ENABLE_CORRELATION_FILTER = True
        self.ENABLE_VOLUME_FILTER = True
        
        # Regime Detection Parameters
        self.REGIME_LOOKBACK = 60  # 60 periods for regime detection
        self.VOLATILITY_THRESHOLD_HIGH = 1.5  # High volatility threshold
        self.VOLATILITY_THRESHOLD_LOW = 0.7   # Low volatility threshold
        
        # Volume Filter Parameters
        self.MIN_VOLUME_PERCENTILE = 20  # Minimum volume percentile
        self.VOLUME_MA_PERIOD = 20
        
        # Machine Learning Parameters
        self.ENABLE_ML_SIGNALS = True
        self.ML_CONFIDENCE_THRESHOLD = 0.6
        self.ML_LOOKBACK_PERIOD = 100
        self.ML_FEATURE_SET = [
            'price_momentum_5', 'price_momentum_20', 'price_momentum_60',
            'volume_ratio', 'volatility_ratio', 'rsi', 'macd_signal',
            'bollinger_position', 'atr_ratio', 'session_indicator'
        ]
        
        # Walk-Forward Analysis
        self.WF_TRAIN_DAYS = 60
        self.WF_TEST_DAYS = 20
        self.WF_MIN_TRADES = 10
        
        # Performance Requirements
        self.MIN_SHARPE_RATIO = 1.0
        self.MAX_DRAWDOWN = 0.20
        self.MIN_WIN_RATE = 0.45
        self.MIN_PROFIT_FACTOR = 1.2
        
        # Cross-Asset Parameters (if available)
        self.ENABLE_CROSS_ASSET = False  # Disable by default
        self.CROSS_ASSET_SYMBOLS = ['EUROBLX', 'EURUSD']  # Bond and currency
        self.CROSS_ASSET_LOOKBACK = [1, 5, 20, 60]  # Multiple horizons
        
        # Optimization Parameters
        self.OPTIMIZATION_METRIC = 'sharpe_ratio'  # Primary optimization target
        self.OPTIMIZATION_CONSTRAINTS = {
            'min_trades': 20,
            'max_drawdown': 0.25,
            'min_win_rate': 0.40
        }
        
        # Data Requirements
        self.REQUIRED_COLUMNS = ['Datetime', 'O', 'H', 'L', 'C', 'V']
        self.TIMEZONE = 'Europe/Berlin'
        self.MIN_DATA_POINTS = 1000
        
        # Output Settings
        self.SAVE_TRADES = True
        self.SAVE_EQUITY_CURVE = True
        self.SAVE_PERFORMANCE_CHARTS = True
        self.OUTPUT_PRECISION = 4
        
        # Validation Settings
        self.ENABLE_MONTE_CARLO = True
        self.MONTE_CARLO_TRIALS = 1000
        self.BOOTSTRAP_SAMPLES = 500
        
        # Real-time Settings (for future implementation)
        self.REAL_TIME_MODE = False
        self.UPDATE_FREQUENCY_MS = 100
        self.MAX_LATENCY_MS = 50
        
    def get_session_for_time(self, dt_time):
        """Get trading session for given time"""
        for session_name, (start_time, end_time) in self.TRADING_SESSIONS.items():
            if start_time <= dt_time <= end_time:
                return session_name
        return 'closed'
    
    def is_trading_hours(self, dt_time):
        """Check if given time is within trading hours"""
        return self.get_session_for_time(dt_time) != 'closed'
    
    def get_strategy_config(self, strategy_name):
        """Get configuration for specific strategy"""
        configs = {
            'gap_fade': {
                'threshold': self.GAP_THRESHOLD,
                'strong_threshold': self.STRONG_GAP_THRESHOLD,
                'multiplier': self.GAP_FADE_MULTIPLIER
            },
            'vwap_reversion': {
                'window': self.VWAP_WINDOW,
                'threshold': self.VWAP_DEVIATION_THRESHOLD,
                'strong_threshold': self.VWAP_STRONG_DEVIATION
            },
            'momentum_breakout': {
                'lookback': self.MOMENTUM_LOOKBACK,
                'threshold': self.MOMENTUM_THRESHOLD,
                'rsi_period': self.MOMENTUM_RSI_PERIOD
            },
            'opening_range': {
                'window': self.ORB_WINDOW_MINUTES,
                'long_multiplier': self.ORB_LONG_MULTIPLIER,
                'short_multiplier': self.ORB_SHORT_MULTIPLIER,
                'min_range': self.ORB_MIN_RANGE
            }
        }
        return configs.get(strategy_name, {})
    
    def validate_config(self):
        """Validate configuration settings"""
        assert self.INITIAL_CAPITAL > 0, "Initial capital must be positive"
        assert 0 < self.RISK_PER_TRADE < 1, "Risk per trade must be between 0 and 1"
        assert 0 <= self.COMMISSION < 0.01, "Commission seems too high"
        assert sum(self.STRATEGY_WEIGHTS.values()) == 1.0, "Strategy weights must sum to 1.0"
        
        print("Configuration validated successfully")
        return True
    
    def print_config_summary(self):
        """Print configuration summary"""
        print("\n" + "="*50)
        print("DAX TRADING SYSTEM CONFIGURATION")
        print("="*50)
        print(f"Initial Capital: {self.INITIAL_CAPITAL:,.0f} EUR")
        print(f"Commission: {self.COMMISSION*100:.3f}%")
        print(f"Risk per Trade: {self.RISK_PER_TRADE*100:.1f}%")
        print(f"Position Sizing: {self.POSITION_SIZING_METHOD.upper()}")
        print(f"ML Signals: {'ENABLED' if self.ENABLE_ML_SIGNALS else 'DISABLED'}")
        print(f"Regime Detection: {'ENABLED' if self.ENABLE_REGIME_DETECTION else 'DISABLED'}")
        print("\nStrategy Weights:")
        for strategy, weight in self.STRATEGY_WEIGHTS.items():
            print(f"  {strategy.replace('_', ' ').title()}: {weight:.1%}")
        print("="*50)
