# Portfolio Strategies - Detailed Documentation

## Four Portfolio Architecture

**Updated 2026-01-22**: AGGRESSIVE and REDDIT portfolios eliminated based on performance analysis.
Historical data archived in `data/archive/agg_reddit_backup_*.json`.

V3 runs **four portfolios** simultaneously to compare different trading approaches:

| Portfolio | Quality | Score | Filters |
|-----------|---------|-------|---------|
| **CONSERVATIVE** | EXCELLENT/GOOD | > 40 | + Regime + Calendar + Sector limits + No Quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 35 | Uses CARVER for stocks, SMART for crypto |
| **SMART** | EXCELLENT/GOOD | > 35 | All CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 40 | ATR volatility targeting + Half-Kelly sizing + Regime transitions |

All portfolios share:
- Same $10,000 initial capital
- Same fee calculations (commission + spread + slippage)
- Same ATR-based trailing stops
- Same position management
- Calendar-based exits (EOD_CLOSE)
- B1 Correlation filter (no entry if correlation > 0.70)
- B1b Crypto correlation uses 0.90 threshold
- B2 Smart Cooldown (3 consecutive losses > $3 = 30min pause)
- B5 Risk:Reward filter (no entry if R:R < 1.1)
- Crypto limits: 2 positions (weekend edge disproved)
- US stocks: 2 positions max (23.5% WR - limited)
- International: 7 positions max (55.8% WR - prioritized)
- Crypto time exit: 24h max hold (longer holds = larger losses)

### Market Priority (Scanner Order)

Based on 2026-01-22 performance analysis:

| Priority | Market | Performance | Rationale |
|----------|--------|-------------|-----------|
| 1 | International | +$3,934, 55.8% WR | Best performer - evaluated first |
| 2 | Leveraged | +$78, 100% WR | Profitable (few trades) |
| 3 | Crypto | -$58, 74.2% WR | By tier (BTC/ETH first) |
| 4 | US Stocks | -$358, 23.5% WR | Worst - evaluated last |

---

## SMART Portfolio (A1-A5 Enhancements)

SMART includes ALL Conservative defensive filters plus these enhancements:

| Feature | Description | Config |
|---------|-------------|--------|
| **A1** | Partial exits - Take 50% profit at threshold | `partial_exit_pct: 1.5%` |
| **A2** | Momentum confirmation - N consecutive bars | `momentum_bars: 2` |
| **A3** | Volume filter - Volume > Nx average | `volume_multiplier: 1.3` |
| **A4** | Time-based exit - Exit after N hours | `max_hold_hours: 48` |
| **A5** | Dynamic sizing - Larger positions on strong signals | Score-based |

### A1: Partial Exits
When unrealized profit reaches 1.5%, close 50% of the position:
- Locks in profits early
- Reduces risk while keeping upside potential
- Only applies to crypto (high volatility)

### A2: Momentum Confirmation
Requires 2 consecutive bars with signal confirmation:
- Filters whipsaws and false signals
- Increases entry quality
- Reduces trades but improves win rate

### A3: Volume Filter
Entry requires volume > 1.3x 20-bar average:
- Confirms institutional interest
- Avoids low-liquidity entries
- Improves execution quality

### A4: Time-Based Exit
Automatically exit positions held > 48 hours:
- Prevents stale positions
- Forces capital recycling
- Reduces overnight/weekend risk

### A5: Dynamic Position Sizing
Position size adjusts by signal score:
- Score >= 80 (EXCELLENT): 100% size
- Score >= 60 (GOOD): 75% size
- Score >= 40 (FAIR): 50% size
- Below 40: No entry

---

## CARVER Portfolio (Volatility Targeting)

Named after Rob Carver's systematic trading approach. Uses volatility-adjusted position sizing inspired by professional CTAs.

| Feature | Description | Config |
|---------|-------------|--------|
| **ATR Risk** | Risk 1% of equity per trade | `atr_risk_pct: 1.0` |
| **ATR Stop** | Stop at 2x ATR distance | `atr_multiplier: 2.0` |
| **Max Position** | Max 15% of equity (lower than 20%) | `max_position_pct: 0.15` |
| **Half-Kelly** | Kelly criterion with 0.5x multiplier | `kelly_max_fraction: 0.10` |
| **Regime Transitions** | Adjust size based on market phase | See multipliers below |

### ATR Volatility Targeting

Instead of fixed % per trade, CARVER sizes positions by volatility:

```python
# Position sizing formula
distance_to_stop = entry_price - stop_price  # In dollars
shares = (equity * atr_risk_pct) / distance_to_stop

# Example: $10,000 equity, 1% risk, $100 stock, $5 ATR stop
distance = $100 - $90 = $10
shares = ($10,000 * 0.01) / $10 = 10 shares
position_value = 10 * $100 = $1,000 (10% of equity)

# Low volatility stock might get 15% position
# High volatility stock might get 5% position
```

### Half-Kelly Sizing

After 20+ trades, uses Kelly Criterion with conservative 0.5x multiplier:

```python
# Kelly formula
kelly_fraction = (win_rate * avg_win - (1 - win_rate) * avg_loss) / avg_win

# Example: 55% WR, $50 avg win, $40 avg loss
kelly = (0.55 * 50 - 0.45 * 40) / 50 = 0.19 (19%)

# CARVER uses half Kelly for safety
position_size = kelly_fraction * 0.5 = 9.5% per trade
```

Requires minimum 20 trades to calculate. Uses 2% default before sufficient data.

### Regime Transition Multipliers

Adjusts position sizes based on market regime phase:

| Global Regime | Multiplier | Rationale |
|---------------|------------|-----------|
| Bull Early | 100% | Beginning of uptrend, full size |
| Bull Established | 100% | Strong trend confirmed |
| Bull Late | **50%** | Potential reversal, reduce risk |
| Bear Early | 100% | Beginning of downtrend (shorts) |
| Bear Established | 100% | Strong downtrend |
| Bear Late | **50%** | Potential bottom, reduce |
| Sideways | **70%** | Choppy markets, moderate risk |

Example: CARVER calculates 10 shares, but regime is "Bull Late":
- Final size: 10 * 0.5 = 5 shares
- Protects capital near potential reversals

---

## REDDIT Portfolio (r/Daytrading Experimental)

> **⚠️ ARCHIVED (2026-01-22)**: REDDIT portfolio was eliminated based on performance analysis (-$130.68, 40% WR).
> Code preserved in `src/strategies/reddit_strategy.py` for reference.
> Historical data archived in `data/archive/agg_reddit_backup_*.json`.
> This documentation is kept for historical reference only.

Based on research of 50+ posts from r/Daytrading with 4,400+ combined upvotes.

### Why Separate From UnifiedScorer?

- **r/Daytrading consensus**: "Price action > indicators"
- Tests whether simple price-action beats complex multi-indicator scoring
- Serves as experimental control group for A/B testing
- Validates community wisdom vs institutional approaches

### Core Techniques

| Technique | Source | Priority |
|-----------|--------|----------|
| **Opening Range Breakout (ORB)** | "This setup helped me quit my 9-5" (1,940 pts) | Primary (first 2h) |
| **SMA10 + MACD crossover** | "$300K Strategy" (4,417 pts) - MOST VOTED | Primary (rest of day) |
| **Market Structure (HH/HL/LH/LL)** | 134+ mentions - MOST MENTIONED | Confirmation filter |

### Entry Rules

**1. ORB Entry (first 2 hours after market open - stocks only)**

Opening Range = first 15 minutes high/low

Entry conditions:
- Price breaks above Opening Range high (LONG)
- OR price breaks below Opening Range low (SHORT)
- Volume > 1.3x 20-bar average
- Market Structure confirms direction (HH/HL for long, LH/LL for short)

Stop placement:
- LONG: Stop at Opening Range low
- SHORT: Stop at Opening Range high

Target:
- Risk:Reward >= 1.5:1 from stop

**2. SMA10 + MACD Entry (rest of day - stocks and crypto)**

Entry conditions:
- Price crosses above SMA(10) + MACD histogram > 0 (LONG)
- OR price crosses below SMA(10) + MACD histogram < 0 (SHORT)
- Market Structure confirms (2+ swing points in direction)

Stop placement:
- LONG: 2x ATR below entry
- SHORT: 2x ATR above entry

### Market Structure Filter

Identifies swing highs/lows to determine trend:

- **BULLISH**: Higher Highs + Higher Lows
- **BEARISH**: Lower Highs + Lower Lows
- **RANGING**: Mixed structure

Applies multipliers to signal score:
- Structure CONFIRMS signal: 1.3x boost
- Structure CONTRADICTS signal: 0.6x penalty
- Structure NEUTRAL: 1.0x (no change)

### Configuration

```yaml
reddit:
  enabled: true
  opening_range:
    minutes: 15              # First 15 min define the range
    max_hours_active: 2.0    # ORB only active first 2 hours
  sma_macd:
    sma_period: 10           # Must be 10 per the strategy
    price_above_score: 15    # Score when price > SMA10
    crossover_bonus: 15      # Bonus when fresh crossover
  market_structure:
    swing_lookback: 5        # Bars for swing detection
    min_swings_for_trend: 2  # Minimum structures for confirmation
    confirm_boost: 1.3       # Multiplier when structure confirms
    contradict_penalty: 0.6  # Penalty when structure contradicts
  min_score: 30              # Lower threshold (pre-validated)
  min_rr_ratio: 1.5          # Risk:Reward minimum
```

### Production Backtest Results (2026-01-19)

Full 6-portfolio comparison with production features:

| Portfolio | Trades | Win Rate | P&L | Crypto P&L | Stock P&L |
|-----------|--------|----------|-----|------------|-----------|
| **REDDIT** | 655 | 47.2% | **+$2,076** | +$2,089 | -$13 |
| **SMART** | 447 | **67.6%** | +$1,874 | +$1,494 | +$380 |
| **HYBRID** | 484 | 58.5% | +$1,348 | +$1,494 | -$146 |
| CARVER | 469 | 43.5% | -$211 | -$117 | -$94 |
| CONSERVATIVE | 602 | 44.4% | -$213 | -$41 | -$171 |
| AGGRESSIVE | 595 | 44.0% | -$752 | -$529 | -$223 |

**Key Findings:**
1. **REDDIT wins on total P&L** - Simple price-action outperformed complex multi-indicator approaches
2. **SMART wins on win rate** - 67.6% (highest) but fewer trades due to strict filters
3. **HYBRID delegation verified** - Crypto results match SMART exactly (280 trades, $1,494 each)
4. **Crypto > Stocks** - All portfolios except REDDIT performed better on crypto

**Conclusion:** REDDIT's r/Daytrading techniques (ORB + SMA10/MACD + Market Structure) validated community wisdom.

---

## Crypto Priority Evaluation

All cryptos correlate highly (>0.85), so evaluation order matters.

| Tier | Cryptos | Rationale |
|------|---------|-----------|
| 1 | BTC-USD, ETH-USD | Majors - evaluated first, become "base" position |
| 2 | SOL, AVAX, DOT, NEAR, ATOM | Alt L1s - next priority |
| 3 | LINK, UNI, AAVE, LTC, BCH, XRP, ADA, MATIC | DeFi/Utility/Legacy |
| 4 | FET, RENDER, AXS, MANA, SAND | AI/Emerging/Metaverse |
| 5 | ETC, BNB | Others |
| 6 | DOGE, SHIB | Memecoins - evaluated last |

**Why this matters:**

Due to B1b correlation filter (0.90 threshold for crypto), only ONE crypto position typically allowed.

Example scan cycle:
1. BTC-USD scores 45 → Enter LONG BTC
2. ETH-USD scores 50 → SKIP (correlation with BTC = 0.92 > 0.90)
3. DOGE scores 40 → SKIP (correlation with BTC = 0.88 > 0.90)

If order was reversed:
1. DOGE scores 40 → Enter LONG DOGE
2. BTC-USD scores 45 → SKIP (blocked by DOGE)

This prevents low-quality memecoins from blocking high-quality majors.

---

## Portfolio Comparison Summary

| Metric | AGG | CON | HYB | SMT | CVR | RDT |
|--------|-----|-----|-----|-----|-----|-----|
| **Philosophy** | Momentum | Safety | Best-of | Enhanced CON | Volatility | Price Action |
| **Filters** | Basic | Maximum | Hybrid | CON + A1-A5 | Regime + Kelly | r/Daytrading |
| **Score Threshold** | 35 | 40 | 40 | 40 | 40 | 30 |
| **Best For** | Trending | Choppy | Diversified | Balanced | Pro | Experimental |
| **Trade Frequency** | High | Low | Medium | Low | Medium | High |
| **Risk Level** | High | Low | Medium | Low-Medium | Medium | Medium-High |

**When to use each:**

- **AGGRESSIVE**: Strong trending markets, high risk tolerance
- **CONSERVATIVE**: Uncertain markets, safety first, event-driven
- **HYBRID**: Balanced approach, delegates to specialists
- **SMART**: Want CON safety + profit optimization
- **CARVER**: Professional volatility targeting, systematic

---

## Signal-Aware Trailing Stop V2

V2 is **active** for HYBRID, SMART, and CARVER portfolios. Backtest showed **+$2,849** improvement vs standard trailing stops.

### How It Works

When trailing stop is hit, V2 **re-evaluates the signal** before exiting:

```python
# Standard trailing: Exit immediately when stop hit
# V2 trailing: Check if opposing signal exists

if trailing_stop_hit:
    current_score = calculate_signal(symbol)

    if position.direction == "LONG":
        # Only exit if strong SHORT signal (-25 or lower)
        if current_score <= -25:
            EXIT  # Confirmed reversal
        else:
            HOLD  # No opposing signal, keep position

    elif position.direction == "SHORT":
        # Only exit if strong LONG signal (+25 or higher)
        if current_score >= +25:
            EXIT  # Confirmed reversal
        else:
            HOLD  # No opposing signal, keep position
```

### Hold Limits

- **Max holds per position**: 3
- **Cooldown between holds**: 30 minutes
- **Exit forced** after 3 holds if trailing hit again

### Configuration

```yaml
signal_aware_trailing_v2:
  enabled: true
  portfolios: [hybrid, smart, carver]
  max_holds_per_position: 3
  cooldown_minutes: 30
  min_opposing_score: 25  # Threshold for "opposing" signal
```

### V1 vs V2 Comparison

| Feature | V1 | V2 |
|---------|----|----|
| Behavior | Reset stop on favorable | Hold on no opposing |
| Philosophy | Aggressive (extend winners) | Defensive (avoid whipsaws) |
| Best for | Trending markets | Choppy markets |
| Status | Disabled | **Active** |

### Understanding Log Messages

```
TRAILING HOLD (V2)
005380.KS [HYBRID]
No opposing signal - keeping position
Score: -7.22
Holds: 1/3
```

- **Score -7.22**: Slightly bearish but in "neutral zone" (-25 to +25)
- **Holds 1/3**: First hold, can hold 2 more times
- **Decision**: HOLD - no confirmed reversal signal
