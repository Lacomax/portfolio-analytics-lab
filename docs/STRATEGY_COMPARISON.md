# Strategy Comparison - Five Portfolio Architecture

Definitive reference for how each portfolio works and differs from the others.
All values sourced from `config.yaml`, `src/core/entry_filters.py`, `src/core/exit_engine.py`,
`src/core/position_sizer.py`, and `src/paper_trading/exit_pipeline.py`.

Last updated: 2026-02-07

---

## 1. Overview Table

| Feature | CON | HYB | SMART | CARVER | MAX |
|---------|-----|-----|-------|--------|-----|
| **Min Quality** | GOOD | GOOD | GOOD | GOOD | GOOD |
| **Min Score (stocks)** | 45 | 40 | 45 | 45 | 50 |
| **Min Score (crypto)** | 55* | 55* | 55* | 55* | 45 |
| **R:R (stocks)** | >= 1.2 | Dynamic (1.4-2.0) | >= 1.2 | >= 1.2 | Dynamic (1.5-2.5) |
| **R:R (crypto)** | >= 1.1 | Dynamic (1.2-2.0) | >= 1.1 | >= 1.1 | Dynamic (1.2-2.0) |
| **ER (stocks)** | >= 0.20 | >= 0.20 | >= 0.20 | >= 0.20 | >= 0.20 |
| **ER (crypto)** | >= 0.30 | >= 0.30 | >= 0.30 | >= 0.30 | >= 0.30 |
| **Momentum A2** | No | Crypto: 1 bar | Stocks: 0 / Crypto: 1 bar | No | Stocks: 0 / Crypto: 1 bar |
| **Volume A3** | No | Crypto: 1.3x | 1.3x | No | 1.3x |
| **Sizing** | Standard (20%) | Standard (20%) | Standard (20%)** | ATR + Kelly + Regime | ATR + Kelly + Regime |
| **ATR Trail (stock)** | 2.0x | 2.0x | 2.0x | 2.0x | 2.5x |
| **ATR Trail (crypto)** | 1.5x | 1.5x | 1.5x | 1.5x | 1.5x |
| **ATR Trail (leveraged)** | 3.0x | 3.0x | 3.0x | 3.0x | 3.0x |
| **Breakeven** | +0.75% (dynamic) | +0.75% (dynamic) | +0.75% (dynamic) | +0.75% (dynamic) | +1.25% (both) |
| **Partial Exit** | No | Crypto only: 50% at +2.5% | 50% at +2.5% | 50% at +2.5% | Crypto: 50% at +2.0% / Stock: 50% at +1.5% |
| **Time Exit (crypto)** | 24h | 24h | 24h | 24h | 24h |
| **Time Exit (stocks)** | No | 48h (SMART path) | 48h (A4) | No | 48h |
| **Dynamic R:R** | No | Yes (VIX-based) | No | No | Yes (VIX-based) |
| **CPCV Optimized** | No | No | No | No | Yes |
| **Signal-Aware V2** | No | Yes | Yes | Yes | No |
| **Regime Transitions** | No | No | No | Yes (sizing) | No |
| **Excluded Symbols** | Quantum + Bad Crypto | Quantum + Bad Crypto (stocks path) | Quantum + Bad Crypto | Quantum + Bad Crypto | Quantum + Bad Crypto |
| **Sector Limit** | 2 per sector | 2 per sector (stocks path) | 2 per sector | 2 per sector | 2 per sector |
| **Leveraged ETF Limit** | 1 max | 1 max (stocks path) | 1 max | 1 max | 1 max |

*All portfolios override crypto min_score to 55 via `crypto.filters.min_score` in config.yaml. MAX uses asset-class-specific 45/50 through its own MaxEntryConfig, bypassing the shared crypto filter.

**SMART A5 dynamic sizing is currently DISABLED (`dynamic_sizing_enabled: false`).

---

## 2. Entry Filters

### 2.1 CONSERVATIVE

The baseline filter chain. All other portfolios either replicate or extend this.

```
1. Quality >= GOOD (accepts EXCELLENT or GOOD)
2. |Score| >= 45
3. Score != 0 (neutral guard)
4. No existing position in symbol
5. Position limits:
   - Total < 10 (European symbols get +1 bonus slot)
   - Crypto < 4
   - US stocks < 2
   - International < 7
   - Total stocks < 9
6. Symbol not excluded (IONQ, RGTI, QBTS, ARQQ, QUBT, DOGE-USD, GALA-USD, ETC-USD)
7. R:R >= 1.2 (stocks) or >= 1.1 (crypto)
8. Efficiency Ratio >= 0.20 (stocks) or >= 0.30 (crypto)
9. Leveraged ETF regime check:
   - Inverse ETFs blocked going long in BULL
   - Bull ETFs blocked going long in non-BULL
10. Sector concentration < 2 per sector
11. Leveraged ETF count < 1
```

Production adds I/O-dependent checks before calling this filter:
- Circuit breakers (daily loss, VIX, portfolio heat)
- Correlation filter (stock: 0.70, crypto: 0.90)
- Calendar filter (market hours, EOD)
- Sector regime (favorable regime required for US stocks)
- Cooldown (30 min after position close)

### 2.2 HYBRID

Same strategy as MAX for crypto. CARVER filters + dynamic R:R for stocks.

**Common checks (both paths):**
```
1. Quality >= GOOD
2. Neutral guard
3. No existing position
4. Position limits (same as CON)
5. Excluded symbols filter
```

**Crypto path (same as MAX crypto):**
```
6. |Score| >= 45 (from hybrid_crypto config)
7. Dynamic R:R based on VIX (same as MAX crypto):
   - VIX > 25 -> R:R >= 2.0
   - VIX 15-25 -> R:R >= 1.5
   - VIX < 15 -> R:R >= 1.2
8. ER >= 0.30
9. A2 Momentum: 1 consecutive bar in direction
10. A3 Volume: current > 1.3x 21-bar average
```

**Stock path (CARVER filters + dynamic R:R):**
```
6. |Score| >= 40 (from hybrid_stock config)
7. Dynamic R:R based on VIX:
   - VIX > 25 -> R:R >= 2.0
   - VIX 15-25 -> R:R >= 1.7
   - VIX < 15 -> R:R >= 1.4
8. ER >= 0.20
9. Leveraged ETF regime check
10. Sector concentration < 2
11. Leveraged ETF count < 1
```

Note: The stock path does NOT include A2/A3. Both paths use VIX-based dynamic R:R but with different thresholds.

### 2.3 SMART

All CONSERVATIVE filters plus A2 momentum and A3 volume.

```
1-11. Same as CONSERVATIVE (quality, score >= 45, limits, R:R, ER, regime, sector, leveraged)
12. A2 Momentum: stocks = 0 bars (DISABLED), crypto = 1 bar
13. A3 Volume: current > 1.3x 21-bar average (stocks and crypto)
```

SMART uses crypto-relaxed parameters when the symbol is crypto:
- `momentum_bars`: 1 (from `crypto.filters.momentum_bars`)
- `volume_multiplier`: 1.3 (from `crypto.filters.volume_multiplier`)

For stocks, SMART uses its own config:
- `momentum_bars`: 0 (A2 DISABLED, backtest showed -$426)
- `volume_multiplier`: 1.3

### 2.4 CARVER

Identical entry filters to CONSERVATIVE. The differentiation is in position sizing, not entry.

```
1-11. Same as CONSERVATIVE (quality, score >= 45, limits, R:R, ER, regime, sector, leveraged)
```

No A2 or A3 filters.

### 2.5 MAX

CPCV-optimized with asset-class-specific thresholds and dynamic R:R.

```
1. Quality >= GOOD
2. |Score| >= 45 (crypto) or >= 50 (stocks)
3. Neutral guard
4. No existing position
5. Position limits (same as CON)
6. Excluded symbols
7. Dynamic R:R based on VIX:
   - Crypto:  VIX > 25 -> R:R >= 2.0, VIX 15-25 -> R:R >= 1.5, VIX < 15 -> R:R >= 1.2
   - Stocks:  VIX > 25 -> R:R >= 2.5, VIX 15-25 -> R:R >= 2.0, VIX < 15 -> R:R >= 1.5
8. ER >= 0.20 (stocks) or >= 0.30 (crypto)
9. Leveraged ETF regime check
10. Sector concentration < 2
11. Leveraged ETF count < 1
12. A2 Momentum: stocks = 0 bars (DISABLED), crypto = 1 bar
13. A3 Volume: current > 1.3x 21-bar average
```

Key difference: MAX has **stricter stock entry** (score 50) but **more lenient crypto entry** (score 45 vs. the 55 used by CON/SMART/CARVER). HYBRID crypto shares MAX's dynamic R:R thresholds. MAX stock R:R (1.5-2.5) is stricter than HYBRID stock R:R (1.4-2.0).

---

## 3. Exit Rules

All portfolios share the same core exit engine (`src/core/exit_engine.py`). Exits are evaluated in this priority order:

### 3.1 Shared Exit Chain (All Portfolios)

```
Priority 1: Crypto time exit (24h max hold for all portfolios)
Priority 2: SMART/HYBRID A4 time exit (48h max hold, if P&L < +1.0%)
Priority 3: Tiered trailing stop tightening
Priority 4: Dynamic breakeven (cost-based)
Priority 5: ATR trailing stop update
Priority 6: Stop loss / trailing stop hit check
Priority 7: Target price hit
```

### 3.2 Tiered Trailing

Applies to all portfolios when `tiered.enabled: true` (default).

| Profit Level | ATR Multiplier | Effect |
|-------------|----------------|--------|
| Below +1.5% | Base multiplier (stock: 2.0x, crypto: 1.5x) | Normal trailing distance |
| At +1.5% | Tightens to 1.0x ATR | Closer trailing stop |
| At +3.0% | Tightens to 0.75x ATR | Very close trailing stop |

MAX portfolio uses CPCV-optimized tiers:

| Asset | Tier 1 Threshold | Tier 1 Mult | Tier 2 Threshold | Tier 2 Mult |
|-------|-----------------|-------------|-----------------|-------------|
| Crypto | +2.0% | 1.0x | +4.0% | 0.75x |
| Stocks | +1.5% | 1.0x | +3.0% | 0.75x |

### 3.3 Breakeven

**Standard (CON/HYB/SMART/CARVER):**
- Triggered at +0.75% profit (or dynamic cost-based threshold, whichever is higher)
- Dynamic formula: `round_trip_commission_pct * 1.2` (buffer)
- Capped at 2.0% maximum
- Stop moves to entry price + commission per share

**MAX:**
- Triggered at +1.25% for both crypto and stocks (CPCV-optimized)
- After partial exit, stop moves to true breakeven (entry + commission per share)

### 3.4 Partial Exits

| Portfolio | Applies To | Threshold | Fraction | After Partial |
|-----------|-----------|-----------|----------|---------------|
| CON | None | N/A | N/A | N/A |
| HYB | Crypto only | +2.5% | 50% | Move to breakeven |
| SMART | All symbols | +2.5% | 50% | Move to breakeven |
| CARVER | All symbols | +2.5% | 50% | Move to breakeven |
| MAX (crypto) | Crypto | +2.0% | 50% | Move to true breakeven |
| MAX (stock) | Stocks | +1.5% | 50% | Move to true breakeven |

Minimum shares for partial exit: 0.01 (crypto), 1 (MAX stocks).

### 3.5 Time Exits

| Portfolio | Crypto | Stocks |
|-----------|--------|--------|
| CON | 24h (all portfolios) | None |
| HYB | 24h | 48h (if P&L < +1.0%) |
| SMART | 24h | 48h (if P&L < +1.0%) |
| CARVER | 24h | None |
| MAX | 24h | 48h (if P&L < +1.0%) |

Time exits only trigger when the position's P&L is below the minimum profit threshold (+1.0%). Profitable positions are allowed to continue running.

### 3.6 Signal-Aware Trailing V2

Active for: HYBRID, SMART, CARVER (not CON, not MAX).

When a trailing stop is hit, instead of exiting immediately:
1. Re-evaluate the current signal for the symbol
2. If opposing signal score >= 25, proceed with exit (confirmed reversal)
3. If no strong opposing signal exists, HOLD the position (ignore trailing stop)
4. Maximum 3 holds per position, with 30 min cooldown between holds
5. After 3 holds exhausted, trailing stop exits are enforced normally

Configuration values:
```yaml
signal_aware_trailing_v2:
  enabled: true
  max_holds_per_position: 3
  cooldown_minutes: 30
  min_opposing_score: 25
```

### 3.7 Stop Loss

All portfolios use 2x ATR as the initial stop loss distance (set at entry). This is separate from the trailing stop, which uses the ATR multipliers listed in the overview table.

---

## 4. Position Sizing

### 4.1 Standard Sizing (CON, HYB, SMART)

```
shares = (equity * 0.20) / entry_price
```

- Maximum 20% of equity per position
- Minimum position value: $200 (positions below this are rejected)
- VIX adjustment: positions reduced to 50% when VIX > 25, 25% when VIX > 30

SMART A5 dynamic sizing is DISABLED (`dynamic_sizing_enabled: false`). Backtest showed -$388 impact. If it were enabled, sizing would scale:
- Score >= 80: 100% of base
- Score >= 60: 75% of base
- Score >= 40: 50% of base
- Score < 40: 25% of base

### 4.2 CARVER Sizing (CARVER, MAX)

```
risk_amount = equity * (1.0 / 100)            # Risk 1% per trade
stop_distance = ATR * 1.5                      # Stop at 1.5x ATR
base_shares = risk_amount / stop_distance      # ATR-based sizing
kelly_ratio = kelly_fraction / 0.02            # Adjust vs default 2%
transition_mult = get_transition_multiplier()  # Regime phase
shares = base_shares * kelly_ratio * transition_mult
shares = min(shares, equity * 0.20 / entry_price)  # Cap at 20%
```

**Kelly Criterion:**
- Requires minimum 20 trades to calculate
- Before 20 trades: uses default fraction of 2%
- After 20 trades: half-Kelly, capped at 10% maximum
- Formula: `(win_rate * avg_win - loss_rate * avg_loss) / avg_win`

**Regime Transition Multipliers (CARVER only):**

| State | Multiplier | Description |
|-------|------------|-------------|
| BULL_EARLY | 1.0 | Full size at start of uptrend |
| BULL_ESTABLISHED | 1.0 | Full size in confirmed trend |
| BULL_LATE | 0.5 | Half size near potential reversal |
| BEAR_EARLY | 1.0 | Full size at start of downtrend |
| BEAR_ESTABLISHED | 1.0 | Full size in confirmed downtrend |
| BEAR_LATE | 0.5 | Half size near potential bottom |
| SIDEWAYS | 0.7 | 70% size in choppy markets |

Transition detection thresholds:
- Early: SMA cross within 5 days
- Late Bull: RSI > 70 or Price > SMA20 * 1.05
- Late Bear: RSI < 30 or Price < SMA20 * 0.95

MAX uses CARVER-style sizing but does NOT apply regime transition multipliers through the position sizer (it relies on dynamic R:R for regime adjustment instead).

---

## 5. Risk Management

### 5.1 Circuit Breakers

All portfolios share the same circuit breaker system:

| Breaker | Threshold | Effect | Status |
|---------|-----------|--------|--------|
| Daily loss (B4) | -3.0% of equity | Halt entries until next 9:00 AM ET | Active (per-portfolio) |
| Emergency drawdown (B5) | -10.0% | Create STOP_TRADING kill switch | Active (per-portfolio) |
| VIX halt | VIX > 35 | No new entries (positions managed) | Active (global) |
| Portfolio heat | > 6.0% total risk | No new entries | Active (per-portfolio) |
| Weekly loss | -5.0% | Halt until Monday | Disabled |
| Max drawdown | -10.0% | Halt indefinitely | Disabled (B5 handles) |

### 5.2 VIX Position Sizing Adjustments

| VIX Level | Category | Position Size Multiplier |
|-----------|----------|------------------------|
| < 15 | Complacent | 100% |
| 15-20 | Mild | 100% |
| 20-25 | Elevated | 100% |
| 25-30 | High Fear | 50% |
| 30-35 | Very High | 25% |
| > 35 | Panic | 0% (halted) |

### 5.3 Correlation Filter

Prevents concentrated risk by rejecting entries that correlate too highly with existing positions.

| Asset Class | Correlation Threshold | Effect |
|------------|----------------------|--------|
| Stock-Stock | 0.70 | Reject if correlation > 0.70 |
| Crypto-Crypto | 0.90 | Reject if correlation > 0.90 |
| Minimum data points | 20 | Skip filter if insufficient data |

### 5.4 Smart Cooldown (B2)

Per-portfolio independent cooldown triggered by consecutive losses.

```
Threshold:       3 consecutive significant losses
Min loss:        > $3.00 (losses <= $3 ignored)
Cooldown:        30 minutes (no new entries)
Breakeven range: -$0.50 to +$0.50 (doesn't break streak)
```

### 5.5 US Stock Restrictions

US stocks have stricter entry requirements due to poor historical performance (23.5% win rate):

| Filter | US Stocks | Other |
|--------|-----------|-------|
| Min score | 50 | Portfolio default |
| Min ER | 0.20 | 0.20 |
| Sector regime | Required | Optional |
| Max positions | 2 | N/A |

### 5.6 Position Limits (All Portfolios)

| Limit | Value |
|-------|-------|
| Max total positions | 10 (European: +1 bonus) |
| Max stocks | 9 |
| Max US stocks | 2 |
| Max international | 7 |
| Max crypto | 4 |
| Max crypto weekend | 2 |
| Max per position | 20% of equity |
| Min position value | $200 |
| Max per sector (CON) | 2 |
| Max leveraged ETFs | 1 |
| Max quantum stocks | 0 (excluded) |

---

## 6. Unique Features

### CONSERVATIVE
- **Maximum defensive filters**: Every filter enabled, no enhancements
- **No partial exits**: Positions run to target or stop, no midway profit-taking
- **No time exits for stocks**: Only crypto has the 24h time exit
- **No signal-aware trailing**: Trailing stops execute immediately when hit
- Designed for: uncertain or volatile markets where capital preservation matters most

### HYBRID
- **Dynamic R:R on both paths**: VIX-based R:R for crypto (2.0/1.5/1.2 = same as MAX) and stocks (2.0/1.7/1.4)
- **Crypto = MAX strategy**: Same score threshold (45), same dynamic R:R, plus A2/A3 filters
- **Stocks = CARVER + dynamic R:R**: CARVER defensive filters (regime, sector, leveraged) but with VIX-adapted R:R requirements
- **Crypto partial exits**: Gets SMART's A1 partial profit taking, but only for crypto positions
- **Signal-aware V2**: Trailing stops are re-evaluated before execution
- Designed for: aggressive VIX-adapted trading with asset-class-specific R:R requirements

### SMART
- **A1 Partial exits**: All symbols get 50% profit taking at +2.5%
- **A3 Volume filter**: Requires volume > 1.3x 21-bar average (confirms institutional activity)
- **A4 Time exit**: Stocks auto-exit after 48h if P&L < +1.0%
- **Signal-aware V2**: Trailing stops re-evaluated (holds unless opposing score >= 25)
- **A2 Momentum**: DISABLED for stocks (backtest: -$426), active for crypto at 1 bar
- **A5 Dynamic sizing**: DISABLED (backtest: -$388)
- Designed for: traders who want CON safety plus active profit optimization

### CARVER
- **ATR volatility targeting**: Position sizes inversely proportional to volatility
- **Half-Kelly criterion**: Data-driven sizing after 20+ trades
- **Regime transition multipliers**: 50-100% sizing based on market phase (BULL_LATE gets 50%)
- **Signal-aware V2**: Trailing stops re-evaluated before execution
- **Partial exits**: Same A1 as SMART (50% at +2.5% for all symbols)
- **No A2/A3 filters**: Simpler entry chain, same as CON
- Designed for: systematic, volatility-aware traders following Rob Carver's approach

### MAX
- **CPCV-optimized parameters**: All thresholds validated via Combinatorial Purged Cross-Validation (IS/OOS < 2.0)
- **Asset-class differentiation**: Separate parameters for crypto vs stocks across all dimensions
- **Dynamic R:R**: Adapts to VIX regime (higher R:R demand when volatility is high)
- **Earlier partial exits**: Crypto at +2.0% and stocks at +1.5% (vs +2.5% for others)
- **Higher breakeven**: +1.25% threshold (vs +0.75% for others)
- **Wider stock trailing**: 2.5x ATR for stocks (vs 2.0x for others)
- **Higher stock score threshold**: 50 (vs 45 for others)
- **Lower crypto score threshold**: 45 (vs 55 for others via crypto filter override)
- **No signal-aware trailing**: Uses standard trailing stop execution
- Designed for: data-driven parameter selection with asset-class specialization

---

## 7. When to Use Which

### Decision Matrix

| Scenario | Recommended | Rationale |
|----------|-------------|-----------|
| High VIX (> 25), uncertain market | CON | Maximum filters, no unnecessary trades |
| Balanced portfolio, stocks + crypto | HYB | MAX-style crypto + CARVER stocks, both with dynamic R:R |
| Want safety + profit optimization | SMART | CON base + volume filter + partial exits + time exits |
| Systematic, volatility-aware | CARVER | ATR sizing + Kelly + regime awareness |
| Data-driven, differentiated parameters | MAX | CPCV-optimized, asset-class-specific thresholds |
| Low conviction, choppy market | CON or CARVER | CON filters everything; CARVER reduces sizing to 70% in SIDEWAYS |
| Strong trend, clear momentum | SMART or MAX | Volume filter confirms trend; MAX has dynamic R:R |
| Crypto-focused trading | MAX or HYB | Both use same crypto dynamic R:R (2.0/1.5/1.2) and score 45; HYB adds A2/A3 |
| Stock-focused trading | CARVER | ATR sizing adjusts for stock volatility; regime transitions protect capital |

### Risk Spectrum

```
Lowest Risk <<<--------------------------------------------->>> Highest Opportunity

  CON         SMART        CARVER         HYB           MAX
  |             |             |             |             |
  All filters   CON + A1-A5   CON + sizing  Dynamic R:R  CPCV-optimized
  No extras     Profit mgmt   Vol targeting  Both paths   Dynamic R:R
  Fewest trades Moderate       Data-driven   VIX-adapted  Asset-specific
```

### Key Trade-Offs

| Portfolio | Advantage | Disadvantage |
|-----------|-----------|-------------|
| CON | Fewest false entries, safest | Misses valid trades, no profit optimization |
| HYB | Best of both worlds for mixed portfolios | More complex logic, harder to debug |
| SMART | Active profit management (partial exits, time exits) | Volume filter can reject valid low-volume signals |
| CARVER | Professional sizing, adapts to volatility | Requires 20+ trades for Kelly; small sizes early |
| MAX | Statistically validated parameters | Higher stock score threshold (50) rejects more signals |

---

## Appendix: Configuration Quick Reference

All values from `config.yaml` as of 2026-02-07.

### Entry Thresholds

```yaml
entry:
  conservative: { min_quality: "GOOD", min_score: 45 }
  hybrid:       { min_quality: "GOOD", min_score: 40 }
  smart:        { min_quality: "GOOD", min_score: 45 }
  carver:       { min_quality: "GOOD", min_score: 45 }
  min_risk_reward: 1.2
  min_efficiency_ratio: 0.2

crypto.filters:
  min_score: 55
  min_rr_ratio: 1.1
  momentum_bars: 1
  volume_multiplier: 1.3
  min_efficiency_ratio: 0.30

max.entry:
  crypto: { min_score: 45, dynamic_rr: true, rr_high: 2.0, rr_normal: 1.5, rr_low: 1.2 }
  stock:  { min_score: 50, dynamic_rr: true, rr_high: 2.5, rr_normal: 2.0, rr_low: 1.5 }
```

### Exit Configuration

```yaml
exit:
  breakeven_pct: 0.75
  breakeven_buffer_multiplier: 1.2
  breakeven_ceiling_pct: 2.0
  trailing_stop: { stock: 2.0, crypto: 1.5, leveraged: 3.0 }
  tiered: { tier1: +1.5% -> 1.0x, tier2: +3.0% -> 0.75x }

smart: { partial_exit_pct: 2.5, momentum_bars: 0, volume_multiplier: 1.3, max_hold_hours: 48 }

max:
  trailing: { crypto: 1.5, stock: 2.5 }
  breakeven: { crypto: 1.25%, stock: 1.25% }
  partial_exit: { crypto: 2.0%, stock: 1.5%, fraction: 0.5 }
  time_exits: { crypto: 24h, stock: 48h }
  tiered: { crypto: [+2.0% -> 1.0x, +4.0% -> 0.75x], stock: [+1.5% -> 1.0x, +3.0% -> 0.75x] }
```

### CARVER Sizing

```yaml
carver:
  atr_risk_pct: 1.0
  atr_multiplier: 1.5
  max_position_pct: 0.20
  kelly_min_trades: 20
  kelly_default_fraction: 0.02
  kelly_max_fraction: 0.10
  transitions:
    bull_early: 1.0, bull_established: 1.0, bull_late: 0.5
    bear_early: 1.0, bear_established: 1.0, bear_late: 0.5
    sideways: 0.7
```

### Risk Management

```yaml
circuit_breakers:
  vix_halt_level: 35.0
  portfolio_heat_max_pct: 6.0
  daily_loss_pct: 2.0 (disabled, B4 handles at -3%)

risk:
  daily_loss_limit_pct: -3.0
  emergency_drawdown_pct: 10.0
  correlation_threshold_stock: 0.70
  crypto.correlation_threshold: 0.90

cooldown:
  consecutive_losses_threshold: 3
  min_loss_dollars: -3.0
  cooldown_duration_minutes: 30

vix_thresholds:
  elevated: 25 (50% size)
  high: 30 (25% size)
  panic: 35 (halt)
```
