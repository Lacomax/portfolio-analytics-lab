# config_debug.py - Configuration for DEBUG - Less Restrictive Bollinger Bands Trading System

# Session Configuration
SESSION_TZ = "Europe/Berlin"
SESSION_FROM = (2, 0)    # 02:00
SESSION_TO = (22, 0)     # 22:00
COOLDOWN = 0             # Bars after exit before new entry

# Feature Toggles - RELAXED FOR DEBUG
ENABLE_ANTI_NOISE = False           # ❌ DISABLED - Was removing too many signals
ENABLE_ADAPTIVE_STOPS = True
ENABLE_QUALITY_FILTER = False       # ❌ DISABLED - Already disabled
ENABLE_ENHANCED_METRICS = True
ENABLE_VOLATILITY_FILTER = False    # ❌ DISABLED - Already disabled
ENABLE_BREAKEVEN = True
ENABLE_TRAILING_STOP = True
ENABLE_POSITION_SIZING = True
ENABLE_MOMENTUM_FILTER = False      # ❌ DISABLED - Was the main culprit removing signals
ENABLE_STRATEGY_INVERSION = True

# DEBUG Bollinger Bands Parameters - EXPANDED FOR MORE TESTING
GRID_WF = [5, 6, 7, 8, 9]              # Expanded fast windows
GRID_WS = [35, 37, 40, 43, 45]         # Expanded slow windows  
GRID_SF = [1.6, 1.8, 2.0, 2.2, 2.4]   # Expanded fast std devs
GRID_SS = [1.2, 1.4, 1.5, 1.6, 1.8]   # Expanded slow std devs
GRID_SPR = [0.0]                       # No spread for debugging
GRID_SLP = [0.0]                       # No slippage for debugging

# Stop Loss & Take Profit - KEEP SUCCESSFUL VALUES
GRID_STOP = [1.0]                      # Keep successful value
GRID_TP = [2.0]                        # Keep successful value

# Optimization Settings - MORE COMBINATIONS BUT FAST
RAND_TRIALS = 10                       # Moderate random trials
BAYES_ITERS = 5                        # Local optimization iterations  
MULTI_START_RUNS = 1                   # Single run

# VERBOSE CONTROL - NEW SETTINGS
VERBOSE_DURING_SEARCH = False          # ❌ Minimal output during search
VERBOSE_SIGNALS = False                # ❌ Don't show signal generation details
VERBOSE_BACKTEST = False               # ❌ Don't show individual trades during search
VERBOSE_FINAL_RESULT = True            # ✅ Full details for winner

# Risk Management - UNCHANGED
VOL_LOOKBACK = 20
STOP_MIN_MULT = 0.5
STOP_MAX_MULT = 2.0
INITIAL_CAPITAL = 100000
RISK_PER_TRADE = 0.01
MIN_POSITION_SIZE = 1
MAX_POSITION_SIZE = 1000
MIN_TRADES_REQUIRED = 5             # ❌ LOWERED - Was 80, too restrictive for debug

# Advanced Exit Management - UNCHANGED
BREAKEVEN_AT = 0.3
TRAILING_START = 0.4
TRAILING_DISTANCE = 0.3
MOMENTUM_WINDOW = 5

# Quality Filters - RELAXED
MIN_VOLUME_PCT = 10                 # ❌ LOWERED - Was 20
SPREAD_PERCENTILE = 95              # ❌ HIGHER - Was 90, more permissive
NOISE_BUFFER = 0.0001               # ❌ HALVED - Was 0.0002
VOLATILITY_WINDOW = 20
VOLATILITY_THRESHOLD = 6.0          # ❌ INCREASED - Was 4.0, more permissive

# Data Configuration
CSV_PATH = "../OHLC_data.csv"
OUTPUT_DIR = "."

print("🔧 DEBUG CONFIG LOADED:")
print(f"   MOMENTUM_FILTER: {ENABLE_MOMENTUM_FILTER}")
print(f"   ANTI_NOISE: {ENABLE_ANTI_NOISE}")
print(f"   MIN_TRADES_REQUIRED: {MIN_TRADES_REQUIRED}")
print(f"   Grid combinations: {len(GRID_WF) * len(GRID_WS) * len(GRID_SF) * len(GRID_SS)}")
print(f"   VERBOSE_DURING_SEARCH: {VERBOSE_DURING_SEARCH}")
print(f"   VERBOSE_FINAL_RESULT: {VERBOSE_FINAL_RESULT}")