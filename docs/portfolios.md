# Portfolio Strategies - Detailed Documentation

## Five Portfolio Architecture

**Updated 2026-01-22**: AGGRESSIVE and REDDIT portfolios eliminated based on performance analysis.
**Updated 2026-01-27**: MAX portfolio added with CPCV-optimized parameters.
Historical data archived in `data/archive/agg_reddit_backup_*.json`.

V4 runs **five portfolios** simultaneously to compare different trading approaches:

| Portfolio | Quality | Score | Filters |
|-----------|---------|-------|---------|
| **CONSERVATIVE** | EXCELLENT/GOOD | > 45 | + Regime + Calendar + Sector limits + No Quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 40 | Uses CARVER for stocks, SMART for crypto |
| **SMART** | EXCELLENT/GOOD | > 45 | All CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 45 | ATR volatility targeting + Half-Kelly sizing + Regime transitions |
| **MAX** | EXCELLENT/GOOD | >= 40 | CPCV-optimized, 22 symbols, crypto-focused |

All portfolios share:
- Same $10,000 initial capital
- Same fee calculations (commission + spread + slippage)
- Same ATR-based trailing stops
- Same position management
- Calendar-based exits (EOD_CLOSE)
- B1 Correlation filter (no entry if correlation > 0.70)
- B1b Crypto correlation uses 0.90 threshold
- B2 Smart Cooldown (3 consecutive losses > $3 = 30min pause)
- B5 Risk:Reward filter (no entry if R:R < 1.2)
- Crypto limits: 4 positions (weekend edge disproved)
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
| **A1** | Partial exits - Take 50% profit at threshold | `partial_exit_pct: 2.5%` |
| **A2** | Momentum confirmation - DISABLED | `momentum_bars: 0` |
| **A3** | Volume filter - Volume > Nx average | `volume_multiplier: 1.3` |
| **A4** | Time-based exit - Exit after N hours | `max_hold_hours: 48` |
| **A5** | Dynamic sizing - Larger positions on strong signals | Score-based |

### A1: Partial Exits
When unrealized profit reaches 2.5%, close 50% of the position:
- Locks in profits early
- Reduces risk while keeping upside potential
- Only applies to crypto (high volatility)

### A2: Momentum Confirmation (DISABLED)
Previously required 2 consecutive bars with signal confirmation. Backtest showed -$426 impact due to late entries missing moves. Currently disabled (`momentum_bars: 0`).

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
| **ATR Stop** | Stop at 1.5x ATR distance | `atr_multiplier: 1.5` |
| **Max Position** | Max 20% of equity | `max_position_pct: 0.20` |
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

## MAX Portfolio (CPCV-Optimized)

Added 2026-01-27. Uses differentiated parameters for crypto vs stocks based on CPCV optimization with 22 symbols and 10,368 parameter combinations. Full results: `docs/CPCV_OPTIMIZATION_RESULTS_2026-01-27.md`.

| Feature | Crypto | Stocks |
|---------|--------|--------|
| **Min Score** | 45 | 50 |
| **R:R Ratio** | Dynamic (1.2-2.0) | Dynamic (1.5-2.5) |
| **Trailing Stop** | 1.5x ATR | 2.5x ATR |
| **Breakeven** | +1.25% | +1.25% |
| **Partial Exit** | 50% at +2.0% | 50% at +1.5% |
| **Time Exit** | 24h max hold | 48h max hold |

### Key Differentiators
- **CPCV-validated**: Parameters selected via Combinatorial Purged Cross-Validation (IS/OOS ratio < 2.0 = robust)
- **Asset-class differentiation**: Separate parameters for crypto vs stocks (unlike other portfolios)
- **Dynamic R:R**: Risk:Reward adapts to current volatility regime (High/Normal/Low)
- **Carver-style sizing**: Uses ATR-based position sizing with Kelly criterion

---

## Archived: REDDIT and AGGRESSIVE Portfolios

> **⚠️ ELIMINATED (2026-01-22)**: AGGRESSIVE and REDDIT portfolios were removed based on performance analysis.
> - **AGGRESSIVE**: High risk, poor performance
> - **REDDIT**: Based on r/Daytrading strategies (ORB, SMA10+MACD, Market Structure) - underperformed
>
> Historical data archived in `data/archive/`. See `docs/REDDIT_RESEARCH_2026-01-24.md` for research details.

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

## Portfolio Comparison Summary (Active)

| Metric | CON | HYB | SMT | CVR | MAX |
|--------|-----|-----|-----|-----|-----|
| **Philosophy** | Safety | Best-of | Enhanced CON | Volatility | CPCV-Optimized |
| **Filters** | Maximum | Hybrid | CON + A1-A5 | Regime + Kelly | Per-asset-class |
| **Score Threshold** | 45 | 40 | 45 | 45 | 40 |
| **Best For** | Choppy | Diversified | Balanced | Pro | Crypto-focused |
| **Trade Frequency** | Low | Medium | Low | Medium | Medium |
| **Risk Level** | Low | Medium | Low-Medium | Medium | Medium |

**When to use each:**

- **CONSERVATIVE**: Uncertain markets, safety first, event-driven
- **HYBRID**: Balanced approach, delegates to specialists
- **SMART**: Want CON safety + profit optimization
- **CARVER**: Professional volatility targeting, systematic
- **MAX**: CPCV-optimized parameters, differentiated crypto/stock handling

*Note: AGGRESSIVE and REDDIT portfolios were eliminated 2026-01-22.*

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
