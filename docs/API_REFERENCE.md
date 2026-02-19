# API Reference

This document provides reference for the main public APIs in the trading bot.

**Generated:** 2026-01-16

---

## Table of Contents

1. [Signal Generation](#signal-generation)
2. [Market Regime Detection](#market-regime-detection)
3. [Risk Management](#risk-management)
4. [Market Data](#market-data)
5. [Circuit Breakers](#circuit-breakers)

---

## Signal Generation

### `src/signals/unified_scorer.py`

#### Class: `TradingSignal`

Dataclass representing a trading signal.

```python
@dataclass
class TradingSignal:
    symbol: str              # Trading symbol
    timestamp: datetime      # Signal generation time
    direction: str           # 'LONG', 'SHORT', 'NEUTRAL'
    score: float             # -100 to +100
    entry_quality: str       # 'EXCELLENT', 'GOOD', 'FAIR', 'POOR'
    entry_price: float       # Suggested entry price
    stop_loss: float         # Suggested stop loss
    target: float            # Suggested target price
    atr: float               # Current ATR value
    risk_reward: float       # Risk/reward ratio
    efficiency_ratio: float  # Perry Kaufman ER (0-1)
```

#### Class: `UnifiedSignalScorer`

Main signal scoring engine that combines multiple technical indicators.

```python
scorer = UnifiedSignalScorer()

# Generate signal for a symbol
signal = scorer.score_symbol(
    symbol: str,                # Symbol to analyze
    df: pd.DataFrame = None,    # Optional pre-loaded OHLCV data
    regime: str = None          # Optional market regime override
) -> Optional[TradingSignal]

# Get portfolio suitability
suitability = scorer.get_portfolio_suitability(
    signal: TradingSignal,
    portfolio: str              # 'aggressive', 'conservative', etc.
) -> bool
```

#### Function: `scan_with_unified_scorer`

Scan multiple symbols for trading signals.

```python
signals = scan_with_unified_scorer(
    symbols: List[str],         # Symbols to scan
    regime: str = None,         # Market regime override
    min_score: float = 0        # Minimum score filter
) -> List[TradingSignal]
```

**Example:**
```python
from src.signals.unified_scorer import UnifiedSignalScorer, scan_with_unified_scorer

# Single symbol
scorer = UnifiedSignalScorer()
signal = scorer.score_symbol('AAPL')
if signal and signal.score > 40:
    print(f"Strong {signal.direction} signal: {signal.score}")

# Batch scan
signals = scan_with_unified_scorer(['AAPL', 'TSLA', 'NVDA'], min_score=30)
```

---

## Market Regime Detection

### `src/regime/market_regime.py`

#### Enum: `TrendRegime`

```python
class TrendRegime(Enum):
    STRONG_UPTREND = "strong_uptrend"
    UPTREND = "uptrend"
    SIDEWAYS = "sideways"
    DOWNTREND = "downtrend"
    STRONG_DOWNTREND = "strong_downtrend"
```

#### Enum: `VolatilityRegime`

```python
class VolatilityRegime(Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    EXTREME = "extreme"
```

#### Class: `MarketRegimeDetector`

Detects current market regime using SPY/BTC data.

```python
detector = MarketRegimeDetector()

# Get current regime
state = detector.get_regime() -> MarketRegimeState

# MarketRegimeState properties:
state.trend          # TrendRegime enum
state.volatility     # VolatilityRegime enum
state.is_bullish     # bool - True if uptrend
state.is_bearish     # bool - True if downtrend
state.vix_level      # float - Current VIX
```

#### Class: `SectorRegimeDetector`

Detects regime for specific sectors using ETF proxies.

```python
sector_detector = SectorRegimeDetector()

# Get sector regime
sector_state = sector_detector.get_sector_regime(
    symbol: str,                # Symbol to analyze
    sector_etf: str = None      # Optional sector ETF override
) -> SectorRegimeState

# Check if trade allowed by regime
allowed = sector_detector.is_trade_allowed(
    symbol: str,
    direction: str,             # 'long' or 'short'
    global_regime: str          # 'bull', 'bear', 'sideways'
) -> Tuple[bool, float, str]    # (allowed, size_mult, reason)
```

**Example:**
```python
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector

# Global regime
detector = MarketRegimeDetector()
state = detector.get_regime()
print(f"Trend: {state.trend.value}, VIX: {state.vix_level}")

# Sector regime
sector = SectorRegimeDetector()
allowed, size, reason = sector.is_trade_allowed('IONQ', 'long', 'bull')
if allowed:
    print(f"Trade allowed with {size*100}% size")
```

---

## Risk Management

### `src/risk/analytics.py`

#### Class: `PositionSizer`

Calculate position sizes based on risk parameters.

```python
sizer = PositionSizer(
    equity: float,              # Account equity
    risk_per_trade: float = 0.02  # 2% risk per trade
)

# Calculate position size
shares = sizer.calculate_shares(
    entry_price: float,
    stop_loss: float,
    max_position_pct: float = 0.20  # Max 20% of equity
) -> int

# Kelly criterion sizing
shares = sizer.kelly_size(
    win_rate: float,            # Historical win rate (0-1)
    avg_win: float,             # Average win amount
    avg_loss: float,            # Average loss amount
    kelly_fraction: float = 0.5  # Half-Kelly
) -> int
```

#### Class: `RiskAnalyzer`

Analyze trade history for risk metrics.

```python
analyzer = RiskAnalyzer(trades: List[TradeRecord])

# Calculate metrics
metrics = analyzer.calculate_metrics() -> RiskMetrics

# RiskMetrics properties:
metrics.sharpe_ratio       # Risk-adjusted return
metrics.sortino_ratio      # Downside risk-adjusted return
metrics.max_drawdown       # Maximum drawdown percentage
metrics.win_rate           # Percentage of winning trades
metrics.profit_factor      # Gross profit / gross loss
metrics.avg_win            # Average winning trade
metrics.avg_loss           # Average losing trade
metrics.expectancy         # Expected $ per trade
```

### `src/risk/position_validator.py`

#### Class: `PositionRiskValidator`

Validate positions against risk rules.

```python
validator = PositionRiskValidator(config: dict)

# Validate new position
result = validator.validate_entry(
    symbol: str,
    direction: str,
    entry_price: float,
    stop_loss: float,
    target: float,
    shares: int,
    existing_positions: List[dict]
) -> RiskCheckResult

# RiskCheckResult properties:
result.passed          # bool - All checks passed
result.risk_level      # RiskLevel enum
result.messages        # List[str] - Validation messages
result.suggested_size  # int - Adjusted position size
```

**Example:**
```python
from src.risk.analytics import PositionSizer, RiskAnalyzer
from src.risk.position_validator import PositionRiskValidator

# Position sizing
sizer = PositionSizer(equity=10000, risk_per_trade=0.02)
shares = sizer.calculate_shares(entry_price=100, stop_loss=95)
print(f"Buy {shares} shares")

# Validate entry
validator = PositionRiskValidator({'max_positions': 5})
result = validator.validate_entry('AAPL', 'long', 150, 145, 165, 100, [])
if result.passed:
    print("Trade approved")
```

---

## Market Data

### `src/market_data/hybrid_fetcher.py`

#### Class: `HybridFetcher`

Fetch market data from IBKR (primary) with Yahoo fallback.

```python
fetcher = HybridFetcher()

# Check data sources
fetcher.is_ibkr_available() -> bool
fetcher.sources_available -> Dict[str, bool]

# Fetch OHLCV data
df = fetcher.fetch_ohlcv(
    symbol: str,
    interval: str = '5m',       # '1m', '5m', '15m', '1h', '4h', '1d'
    period: str = '5d',         # '1d', '5d', '1mo', '3mo', '1y'
    prefer_source: str = None   # 'ibkr', 'yahoo', or None (auto)
) -> Optional[pd.DataFrame]

# Fetch current quote
quote = fetcher.fetch_quote(
    symbol: str
) -> Optional[MarketQuote]

# MarketQuote properties:
quote.symbol      # str
quote.price       # float - Last price
quote.bid         # float - Bid price
quote.ask         # float - Ask price
quote.volume      # int - Today's volume
quote.source      # DataSource enum
```

#### Function: `get_hybrid_fetcher`

Get singleton instance of HybridFetcher.

```python
from src.market_data.hybrid_fetcher import get_hybrid_fetcher

fetcher = get_hybrid_fetcher()
df = fetcher.fetch_ohlcv('AAPL', interval='5m', period='5d')
```

**Example:**
```python
from src.market_data.hybrid_fetcher import HybridFetcher

fetcher = HybridFetcher()

# Check sources
print(f"IBKR: {fetcher.is_ibkr_available()}")
print(f"Sources: {fetcher.sources_available}")

# Fetch data
df = fetcher.fetch_ohlcv('AAPL', interval='5m', period='5d')
if df is not None:
    print(f"Got {len(df)} bars")
    print(df.tail())

# Fetch quote
quote = fetcher.fetch_quote('AAPL')
if quote:
    print(f"Price: ${quote.price}, Spread: ${quote.ask - quote.bid}")
```

---

## Circuit Breakers

### `src/risk/circuit_breaker.py`

#### Class: `CircuitBreakerManager`

Manages trading circuit breakers for risk protection.

```python
manager = CircuitBreakerManager(config: dict)

# Check if trading is allowed
result = manager.can_trade() -> Tuple[bool, str]
# Returns (allowed, reason)

# Update with new P&L
manager.update(
    daily_pnl_pct: float,       # Today's P&L %
    weekly_pnl_pct: float,      # Week's P&L %
    current_drawdown: float,    # Current drawdown %
    vix_level: float,           # Current VIX
    portfolio_heat: float       # Total risk exposure %
)

# Get current state
state = manager.get_state() -> CircuitBreakerState

# CircuitBreakerState properties:
state.is_trading_allowed   # bool
state.active_breakers      # List[BreakerType]
state.messages             # List[str]
```

#### Enum: `BreakerType`

```python
class BreakerType(Enum):
    DAILY_LOSS = "daily_loss"       # -2% daily loss
    WEEKLY_LOSS = "weekly_loss"     # -5% weekly loss
    MAX_DRAWDOWN = "max_drawdown"   # -10% drawdown
    VIX_HALT = "vix_halt"           # VIX > 35
    PORTFOLIO_HEAT = "portfolio_heat"  # Heat > 6%
```

**Example:**
```python
from src.risk.circuit_breaker import CircuitBreakerManager

config = {
    'daily_loss_limit': -0.02,
    'weekly_loss_limit': -0.05,
    'max_drawdown': -0.10,
    'vix_halt_threshold': 35,
    'portfolio_heat_limit': 0.06
}

manager = CircuitBreakerManager(config)
manager.update(
    daily_pnl_pct=-0.015,
    weekly_pnl_pct=-0.03,
    current_drawdown=-0.05,
    vix_level=22,
    portfolio_heat=0.04
)

allowed, reason = manager.can_trade()
if not allowed:
    print(f"Trading halted: {reason}")
```

---

## Common Patterns

### Initialization

Most modules support lazy initialization with singletons:

```python
# Preferred - uses singleton
from src.signals.unified_scorer import UnifiedSignalScorer
scorer = UnifiedSignalScorer()  # Reuses existing instance

# Or explicit
from src.market_data.hybrid_fetcher import get_hybrid_fetcher
fetcher = get_hybrid_fetcher()  # Singleton getter
```

### Error Handling

All data fetching functions return `None` on failure:

```python
df = fetcher.fetch_ohlcv('INVALID')
if df is None:
    print("Failed to fetch data")
    return

# Safe to use df
```

### Configuration

Most classes accept config dicts that map to `config.yaml`:

```python
from src.config import get_config

cfg = get_config()
risk_config = cfg._raw.get('risk', {})
validator = PositionRiskValidator(risk_config)
```

---

## See Also

- `CLAUDE.md` - Project overview and quick commands
- `config.yaml` - Configuration reference
- `docs/CHANGELOG.md` - Version history
