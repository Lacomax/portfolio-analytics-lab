# Portfolio Strategies - Detailed Documentation

## Five Portfolio Architecture

**Updated 2026-04-27**: Reflects v3.135.0 (audit backlog closure — 64/64 findings; HYBRID redesign v3.127.0 — SMART entries + CARVER sizing, removed HybridCryptoConfig/HybridStockConfig, max_total raised to 12, max_position_pct 20%, IB orphan lifecycle v3.126.0, TWS reset cooldown v3.128.0).
Historical data archived in `data/archive/agg_reddit_backup_*.json`.

V4 runs **five portfolios** simultaneously to compare different trading approaches. Each portfolio can independently route execution via `executor: paper | ib | both` in `config.yaml` (see [docs/configuration.md](configuration.md#unified-ib-executor-v3-1030)).

| Portfolio | Quality | Score | Filters |
|-----------|---------|-------|---------|
| **CONSERVATIVE** | EXCELLENT/GOOD | > 45 | + Regime + Calendar + Sector limits + No Quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 45 | SMART entries (A3 volume) + CARVER sizing (ATR+Kelly+Regime) |
| **SMART** | EXCELLENT/GOOD | > 45 | All CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 45 | ATR volatility targeting + Half-Kelly sizing + Regime transitions |
| **MAX** | EXCELLENT/GOOD | >= 40 (stock) / >= 45 (crypto) | CPCV-optimized, per-asset-class parameters |

All portfolios share:
- Same $10,000 initial capital
- Same fee calculations (commission + spread + slippage)
- Same ATR-based trailing stops
- Same position management
- Calendar-based exits (EOD_CLOSE)
- B1 Correlation filter (no entry if correlation > 0.70)
- B1b Crypto correlation uses 0.90 threshold
- B2 Smart Cooldown (3 consecutive losses > $3 = 30min pause)
- Per-portfolio kill switch: `/pause SMT` halts one portfolio, others continue (v3.116.0)
- B5 Risk:Reward filter (no entry if R:R < 1.2)
- Crypto time exit: 96h global (MAX 24h)
- Commission-aware entry filter: skip if round-trip commission > 0.70% of position value (v3.141.0: was 1.5% — European stocks now blocked by design, EU RT ~1.02%)
- Auto-blacklist: block symbols after 4 consecutive losses or -$100 cumulative (1-week cooldown)
- Overnight hold override: international stocks hold Mon-Thu unless loss > 2% or VIX > 30
- Excluded symbols: quantum stocks, poor-performing cryptos, 5 UK stocks (BP.L, GSK.L, IAG.L, MKS.L, MRO.L)

### Position Limits (Per Asset Class)

| Asset Class | Max Positions | Notes |
|-------------|--------------|-------|
| **Total** | 12 | Per portfolio |
| **Stocks (total)** | 9 | US + International combined |
| **US Stocks** | 2 | 23.5% WR - limited |
| **International** | 7 | 55.8% WR - prioritized (v3.141.0: European entries blocked by 0.70% commission gate; Asian/Emerging unaffected) |
| **Crypto** | 0 | EU IB: no spot crypto trading |
| **Futures (CME)** | 4 | Separate pool, margin-based sizing |
| **Forex** | 0 | IDEALPRO $25K min order — disabled |
| **CFDs** | 3 | Index CFDs, separate pool |
| **Per position** | Max 20% of equity | Min $200 value |

### Market Priority (Scanner Order)

Based on 2026-01-22 performance analysis. Futures, forex, and CFDs are evaluated in the general pool alongside US stocks.

| Priority | Market | Performance | Rationale |
|----------|--------|-------------|-----------|
| 1 | International | +$3,934, 55.8% WR | Best performer - evaluated first (v3.141.0: European entries now blocked by 0.70% commission gate; scan order unchanged) |
| 2 | Leveraged ETFs | +$78, 100% WR | Profitable (few trades) |
| 3 | Crypto | -$58, 74.2% WR | By tier (BTC/ETH first) |
| 4 | Futures / Forex / CFDs / US Stocks | Various | Evaluated last (no priority ordering within this group) |

---

## Exit Rules Summary

All portfolios use ATR-based exits with per-portfolio overrides from CPCV optimization.

### Global Defaults (config.yaml)

| Rule | Default | Description |
|------|---------|-------------|
| **Breakeven** | +1.0% profit | Stop moves to entry price |
| **Trailing Stop** | 2.0x ATR (stock), 2.0x ATR (crypto), 3.0x ATR (leveraged ETFs) | ATR-based trailing |
| **Tiered Trailing** | Tier 1 at +2.0% (1.2x ATR), Tier 2 at +4.0% (0.85x ATR) | Tightens as profit grows |
| **Target** | 3x ATR from entry | Profit target |
| **Time Exit** | Crypto 96h (MAX 24h), stocks 720h (SMART 48h) | Auto-exit stale positions |

### Per-Portfolio Exit Overrides (CPCV 2026-02-13)

| Parameter | CON | HYBRID | SMART | CARVER | MAX |
|-----------|-----|--------|-------|--------|-----|
| **Breakeven** | 0.75% | 0.5% | 0.75% | 0.75% | 1.25% (crypto) / 0.5% (stock) |
| **Trailing stock** | 2.0x (global) | 2.5x | 2.5x | 2.0x (global) | 2.5x |
| **Trailing crypto** | 2.0x (global) | 1.0x | 1.0x | 2.0x (global) | 2.0x |
| **Tier1 trigger** | 2.0% (global) | 2.0% (global) | 2.0% (global) | 2.0% (global) | 2.0% (crypto), 2.0% (stock) |
| **Partial exit** | 1.5% | 1.5% (global) | 1.5% (global) | 1.5% | 1.5% (crypto) / 2.0% (stock) |
| **Stop ATR min** | 4.5 | 3.0 | 3.0 | 4.5 (2.5 for futures) | 3.0 |
| **Max entries/day** | - | 20 | 20 | 20 | - |

### IB Live: Native Trailing Stops (v3.95.0)

For live trading via the unified executor (`executor: both` in config.yaml), stocks, ETFs, and futures use **IB-native `TRAIL` bracket orders** instead of software-managed stop orders. Spot crypto remains software-managed (IB does not support bracket orders for crypto).

> **Note (v3.103.0)**: `ib_live_v4.py` is deprecated. IB execution is now routed through `paper_trader_v4.py` via the unified executor. Set `executor: both` per portfolio and `ib_executor.enabled: true` in config.yaml.

| Behavior | Description |
|----------|-------------|
| **Entry** | Creates `TRAIL` bracket with `auxPrice` = ATR x multiplier (not a fixed `STP`) |
| **Tiered tightening** | Exit executor calls `modify_trailing_amount()` at +1.5% and +3% profit tiers |
| **Breakeven fallback** | At +1.0% profit, if TRAIL stop is below entry, falls back to software `STP` at entry |
| **Failure resilience** | If `modify_trailing_amount()` fails, position auto-falls back to software-managed stops |
| **Config** | `use_native_trailing: true` (default on) |

**Why it matters**: Eliminates the 60-second software polling gap — IB's server tracks the trailing stop in real time.

### IB Live: Adaptive Algo Entries (v3.94.0)

Entry orders for stocks, ETFs, and futures use IB's `Adaptive` algo strategy for better fill prices. IB works the bid-ask spread automatically; `lmtPrice` acts as a safety price cap. Spot crypto stays `MARKET` (no algo support).

| Config key | Default | Description |
|------------|---------|-------------|
| `use_adaptive_orders` | `true` | Enable Adaptive algo for entries |
| `adaptive_priority` | `Normal` | IB algo priority (Normal / Urgent) |
| `adaptive_timeout` | `45` | Seconds before fallback to standard LMT |

---

### Signal-Aware Trailing Stop V2

Active for HYBRID, SMART, and CARVER portfolios. When trailing stop is hit, re-evaluates the signal before exiting. Max 3 holds per position, 30min cooldown between holds, max 2 resets (V1). See [Signal-Aware Trailing Stop V2](#signal-aware-trailing-stop-v2-1) section for details.

---

## SMART Portfolio (A1-A5 Enhancements)

SMART includes ALL Conservative defensive filters plus these enhancements:

| Feature | Description | Config |
|---------|-------------|--------|
| **A1** | Partial exits - Take 50% profit at threshold | `partial_exit_pct: 1.5%` |
| **A2** | Momentum confirmation - DISABLED | `momentum_bars: 0` |
| **A3** | Volume filter - Volume > Nx average | `volume_multiplier: 1.3` |
| **A4** | Time-based exit - Exit after N hours | `max_hold_hours: 720` |
| **A5** | Dynamic sizing - DISABLED (backtest -$388) | `dynamic_sizing_enabled: false` |

### A1: Partial Exits
When unrealized profit reaches 1.5%, close 50% of the position:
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
Automatically exit positions held > 720 hours (30 days):
- Prevents stale positions
- Forces capital recycling
- Reduces overnight/weekend risk

### A5: Dynamic Position Sizing (DISABLED)
Previously adjusted position size by signal score. Backtest showed -$388 impact (score-size correlation is non-linear). Currently disabled (`dynamic_sizing_enabled: false`). When enabled, thresholds are:
- Score >= 80 (EXCELLENT): 100% size
- Score >= 60 (GOOD): 75% size
- Score >= 40 (FAIR): 50% size
- Below 40: 25% size (default)

---

## CARVER Portfolio (Volatility Targeting)

Named after Rob Carver's systematic trading approach. Uses volatility-adjusted position sizing inspired by professional CTAs.

| Feature | Description | Config |
|---------|-------------|--------|
| **ATR Risk** | Risk 1% of equity per trade | `atr_risk_pct: 1.0` |
| **ATR Stop** | Stop at 1.5x ATR distance | `atr_multiplier: 1.5` |
| **Max Position** | Max 15% of equity | `max_position_pct: 0.15` |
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

## HYBRID Portfolio (SMART+CARVER)

HYBRID combines SMART's entry quality filters with CARVER's volatility-aware sizing. Redesigned in v3.127.0 (was: CARVER filters for stocks, MAX filters for crypto with dynamic R:R).

### Entry: SMART Filters

Uses the same entry path as SMART — CON base filters plus A2 momentum and A3 volume confirmation:

| Parameter | Value |
|-----------|-------|
| **Min score** | 45 |
| **R:R** | Static 1.2 (same as SMART) |
| **A2 momentum** | 1 bar confirmation |
| **A3 volume** | 1.3x multiplier |
| **Efficiency ratio** | 0.20 (stocks) / 0.30 (crypto) |

### Sizing: CARVER ATR+Kelly+Regime

Position size calculated via `calculate_carver_size()` instead of standard percentage:

| Parameter | Value |
|-----------|-------|
| **ATR risk %** | 1% of equity per trade |
| **Kelly** | Half-Kelly (max 10%), min 20 trades required |
| **Regime multiplier** | 0.5x (Bull Late/Bear Early), 1.0x otherwise |
| **Trailing stop** | 2.5x ATR (SMART override) |
| **Breakeven** | 0.5% (CARVER override) |
| **Partial exit** | 2.0% trigger, 50% of position |

---

## MAX Portfolio (CPCV-Optimized)

Added 2026-01-27. Uses differentiated parameters for crypto vs stocks based on CPCV optimization across 101 validated symbols. Parameters re-optimized in v3.54.0 (2026-02-13).

| Feature | Crypto | Stocks |
|---------|--------|--------|
| **Min Score** | 45 | 40 |
| **R:R Ratio** | Dynamic 2.0/1.7/1.2 | Dynamic 2.0/1.9/1.5 |
| **Min R:R** | 1.2 | 1.5 |
| **Trailing Stop** | 2.0x ATR | 2.5x ATR |
| **Breakeven** | +1.25% | +0.5% |
| **Partial Exit** | 50% at +1.5% | 50% at +2.0% |
| **Tiered Tier1** | +2.0% (1.2x ATR) | +2.0% (1.2x ATR) |
| **Tiered Tier2** | +4.0% (0.85x ATR) | +4.0% (0.85x ATR) |
| **Time Exit** | 24h max hold | 48h max hold |

### Key Differentiators
- **CPCV-validated**: Parameters selected via Combinatorial Purged Cross-Validation (IS/OOS ratio < 2.0 = robust)
- **Asset-class differentiation**: Separate parameters for crypto vs stocks (unlike other portfolios)
- **Dynamic R:R**: Risk:Reward adapts to current volatility regime (High/Normal/Low)
- **Carver-style sizing**: Uses ATR-based position sizing with Kelly criterion

---

## Entry Filters (All Portfolios)

### Fail-Close Semantics (v3.81.0)

All entry filter checks use **fail-close** behavior: if a safety check raises an exception (e.g., EOD calendar lookup, sector regime fetch, calendar API error, circuit breaker evaluation, correlation calculation), the entry is **rejected** rather than silently allowed through. This prevents trades from entering when safety systems are unavailable or erroring.

Affected checks: circuit breakers, EOD window, sector regime, calendar events, correlation filter, commission viability (invalid price/value).

### Commission-Aware Entry Filter (v3.78.0)

Skips entries where broker commission would eat too much of the position value. Configured via `positions.commission_threshold_pct: 0.70` (skip if round-trip commission > 0.70% of position value). v3.141.0: tightened from 1.5 — at 1.5 the gate passed every structurally unviable EU entry (EU round-trip ~1.02% on the $2,000 estimation basis); at 0.70 European stocks are blocked by design.

**Why this matters**: Small positions (near the $200 minimum) on international stocks with high per-share commissions can have 3-5% round-trip costs, making profitable exits nearly impossible.

### Auto-Blacklist (v3.78.0)

Per-symbol rolling performance filter that temporarily blocks consistently losing symbols:

| Parameter | Value | Description |
|-----------|-------|-------------|
| `consecutive_losses` | 4 | Block after 4 consecutive losses on same symbol |
| `loss_threshold` | -$100 | Block if cumulative loss exceeds $100 in lookback |
| `lookback_trades` | 20 | Only look at last 20 trades per symbol |
| `cooldown_hours` | 168 | Block for 1 week, then retry |

### Daily Entry Limit (v3.78.0)

HYBRID, SMART, and CARVER portfolios have a soft cap of **20 entries per day** via `max_entries_per_day: 20` (raised from 6 after commission drag was addressed via the commission-aware filter). CON and MAX have no daily cap.

### Forex Entry Threshold Scaling (v3.116.1-v3.116.2)

Forex scores are inherently lower than stock scores because `ForexScorer` applies a 0.5x technical scaling (`TECHNICAL_SCALE = 0.5`). Two adjustments compensate:

1. **Quality thresholds** (`ForexScorer._classify_quality`): EXCELLENT >= 25 (vs stock 60), GOOD >= 15 (vs stock 40), FAIR >= 10 (vs stock 20)
2. **Min score scaling** (`FOREX_MIN_SCORE_SCALE = 0.5`): Entry min_score thresholds are halved for forex symbols

| Portfolio | Stock min_score | Forex effective min_score |
|-----------|----------------|--------------------------|
| CON/HYBRID/SMART/CARVER | 45 | 22 |
| MAX (stock path) | 40 | 20 |

Without this scaling, forex pairs would never pass entry filters because their scores rarely exceed 30-40.

### Risk-at-Stop Cap (v3.119.0)

Blocks entries where the per-trade dollar risk exceeds 5% of equity, regardless of how the position was sized. This is distinct from the heat circuit breaker (cumulative portfolio risk) — it caps risk on a single trade.

```
risk_pct = |entry_price - stop_loss| * shares * multiplier / equity * 100
```

Configured via `positions.max_risk_at_stop_pct: 5.0`. Applies to all portfolios and all instrument types (futures multiplier included).

**Why this matters**: Futures with wide ATR-based stops and high multipliers (e.g. M2K at 5x, NQ at 20x) can produce entries that risk 15-30% of equity per trade even when position sizing is correct. The heat check catches cumulative risk but not per-trade spikes before entry.

---

## Overnight Holding Override (v3.78.0)

International stocks are allowed to hold overnight Mon-Thu to capture overnight gaps:

| Parameter | Value | Description |
|-----------|-------|-------------|
| `allow_overnight_stocks` | true | Skip EOD close Mon-Thu for stocks |
| `protective_close_loss_pct` | -2.0% | Force EOD close if unrealized loss > 2% |
| `protective_close_vix` | 30 | Force EOD close if VIX > 30 |

**Protective conditions**: Even when overnight holding is enabled, positions are force-closed at EOD if:
- The position has an unrealized loss exceeding 2%
- Market fear is elevated (VIX > 30)
- It is Friday (weekend gap risk always triggers close)

---

## Excluded Symbols

### Quantum Stocks (All Portfolios)
IONQ, RGTI, QBTS, ARQQ, QUBT -- high volatility, low win rate, high inter-correlation.

### Poor-Performing Cryptos
DOGE-USD, GALA-USD, ETC-USD -- 0% win rate in backtest.

### UK Stocks (v3.78.0)
BP.L, GSK.L, IAG.L, MKS.L, MRO.L -- 43% WR, -$235 total across 90 trades. Performance analysis showed these 5 symbols dragged down the otherwise profitable UK/European stock pool.

---

## Archived: REDDIT and AGGRESSIVE Portfolios

> **ELIMINATED (2026-01-22)**: AGGRESSIVE and REDDIT portfolios were removed based on performance analysis.
> - **AGGRESSIVE**: High risk, poor performance
> - **REDDIT**: Based on r/Daytrading strategies (ORB, SMA10+MACD, Market Structure) - underperformed
>
> Historical data archived in `data/archive/`.

---

## Crypto Priority Evaluation

All cryptos correlate highly (>0.85), so evaluation order matters.

| Tier | Cryptos | Rationale |
|------|---------|-----------|
| 1 | BTC-USD, ETH-USD | Majors - evaluated first, become "base" position |
| 2 | SOL-USD, AVAX-USD | Alt L1s - next priority |
| 3 | LINK-USD, AAVE-USD, LTC-USD, BCH-USD, XRP-USD, ADA-USD | DeFi/Utility/Legacy |
| 4 | DOGE-USD, SUI-USD | Meme + Alt L1 - evaluated last |

**Why this matters:**

Due to B1b correlation filter (0.90 threshold for crypto), only ONE crypto position typically allowed.

Example scan cycle:
1. BTC-USD scores 45 -> Enter LONG BTC
2. ETH-USD scores 50 -> SKIP (correlation with BTC = 0.92 > 0.90)
3. DOGE scores 40 -> SKIP (correlation with BTC = 0.88 > 0.90)

If order was reversed:
1. DOGE scores 40 -> Enter LONG DOGE
2. BTC-USD scores 45 -> SKIP (blocked by DOGE)

This prevents low-quality memecoins from blocking high-quality majors.

---

## Portfolio Comparison Summary (Active)

| Metric | CON | HYB | SMT | CVR | MAX |
|--------|-----|-----|-----|-----|-----|
| **Philosophy** | Safety | Best-of | Enhanced CON | Volatility | CPCV-Optimized |
| **Filters** | Maximum | Hybrid | CON + A1-A5 | Regime + Kelly | Per-asset-class |
| **Score Threshold** | 45 | 45 | 45 | 45 | 45 (crypto) / 40 (stock) |
| **Breakeven** | 0.75% | 0.5% | 0.75% | 0.75% | 1.25% (crypto) / 0.5% (stock) |
| **Best For** | Choppy | Diversified | Balanced | Pro | CPCV-optimized |
| **Trade Frequency** | Low | Medium | Low | Medium | Medium |
| **Risk Level** | Low | Medium | Low-Medium | Medium | Medium |

**When to use each:**

- **CONSERVATIVE**: Uncertain markets, safety first, event-driven
- **HYBRID**: SMART entry quality + CARVER volatility-aware sizing — best of both signal and size disciplines
- **SMART**: Want CON safety + profit optimization (A1-A5 enhancements)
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
- **Max resets per position**: 2 (V1 trailing stop resets)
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
