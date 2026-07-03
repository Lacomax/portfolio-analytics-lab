# Trading Bot v3.140.9 --- Complete Pipeline Workflow Reference

> Updated 2026-05-19. Each `## Slide N` section maps to one PowerPoint slide.
> All values cross-referenced against `config.yaml` and source code.

---

## Slide 1: Title Slide

**Trading Bot v3.140.9 --- Complete Pipeline Workflow**

- 6-stage pipeline: Data Gathering -> Signal Scoring -> Entry Filters -> Position Sizing -> Exit Engine -> Risk Management
- **Unified executor architecture** (v3.103.0): `paper_trader_v4.py` is sole decision engine; IB execution via configurable `executor: paper | ib | both` per portfolio
- 416 active symbols across 8 market types (long + short strategies)
- 5 portfolios: CONSERVATIVE, HYBRID, SMART, CARVER, MAX
- $10,000 initial capital per portfolio
- 300-second scan cycle (5 minutes)
- Python 3.11 + IBKR + Yahoo Finance

---

## Slide 2: Architecture Overview

```
+-------------------+     +-------------------+     +-------------------+
|  DATA GATHERING   | --> |  SIGNAL SCORING   | --> |  ENTRY FILTERS    |
|  Yahoo + IB data  |     |  26 indicators    |     |  26 checks in     |
|  416 symbols      |     |  5 components     |     |  4 layers          |
|  Parquet cache    |     |  Score: -100..+100 |     |  ALL must pass    |
+-------------------+     +-------------------+     +-------------------+
         |                                                     |
         v                                                     v
+-------------------+     +-------------------+     +-------------------+
|  RISK MANAGEMENT  | <-- |  EXIT ENGINE      | <-- |  POSITION SIZING  |
|  Circuit breakers |     |  8 exit checks    |     |  Standard / CARVER|
|  VIX / Heat / DD  |     |  Trailing stops   |     |  Futures / CFD /  |
|  Correlation      |     |  Partial exits    |     |  Forex sizing     |
+-------------------+     +-------------------+     +-------------------+
                                   |
                                   v
                          +-------------------+
                          | EXECUTOR DISPATCH | (v3.103.0)
                          | paper | ib | both |
                          | PaperExecutor     |
                          | IBExecutor        |
                          +-------------------+
```

**Unified Executor Architecture (v3.103.0)**: `paper_trader_v4.py` is the sole decision engine.
Each portfolio has a configurable `executor: paper | ib | both` setting. When `executor: both`,
entries and exits are dispatched to both `PaperExecutor` (JSON state) and `IBExecutor` (IB API)
simultaneously. IB-backed positions carry an `ib_execution` dict for TCA tracking (IB fill prices,
paper/Yahoo prices, commissions, order IDs --- both entry and exit sides). `ib_live_v4.py` is **deprecated** (archived to `archive/ib_live_v4.py`, v3.108.0).

**Key Files**:

| Stage | File | LOC |
|-------|------|-----|
| Scan Loop + Decision Engine | `paper_trader_v4.py` | ~1,000 |
| Scanner | `src/paper_trading/scanner.py` | ~400 |
| Signal Scorer | `src/signals/unified_scorer.py` | ~900 |
| CFD Index Scorer | `src/signals/cfd_scorer.py` | ~260 |
| Entry Filters | `src/core/entry_filters.py` | ~1,240 |
| Position Sizer | `src/core/position_sizer.py` | ~300 |
| Exit Engine | `src/core/exit_engine.py` | ~460 |
| Exit Pipeline | `src/paper_trading/exit_pipeline.py` | ~1,000 |
| Executor Protocol | `src/core/executor.py` | ~80 |
| Paper Executor | `src/paper_trading/paper_executor.py` | ~120 |
| IB Executor | `src/ib_live/ib_executor.py` | ~300 |
| IB Reconciler | `src/ib_live/reconciler.py` | ~200 |
| Circuit Breaker | `src/risk/circuit_breaker.py` | ~720 |
| Pause Manager | `src/utils/pause_manager.py` | ~200 |
| Config | `config.yaml` | ~1,400 |

---

## Slide 3: Key Numbers

| Metric | Value |
|--------|-------|
| Active Symbols | 416 (424 total, 8 crypto excluded from scan) |
| Portfolios | 5 (CON / HYBRID / SMART / CARVER / MAX) |
| Capital per Portfolio | $10,000 |
| Scan Cycle | 300 seconds (5 minutes) |
| Market Types | 8 (US, International, Leveraged, Crypto, Futures, Forex, CFD, UCITS) |
| Indicator Columns | 26+ computed per bar |
| Entry Filter Checks | 27 across 4 layers |
| Exit Checks | 8 in priority order |
| NSGA-II Optimized Params | 20 params per market, 2 markets (forex, us_stock) with custom overrides |
| Config Dataclasses | 78 frozen dataclasses |
| Tests | 4,100+ passing, 0 failures |
| Type Checking | ruff 0 / mypy strict 0 / pyright strict 0 errors |

---

## Slide 4: Scan Cycle Trigger

**Main Loop**: `paper_trader_v4.py` -> `run_cycle()`

```
run_cycle() Step Order:
  1. Update Regime   (SPY-based market regime + BTC crypto regime)
  2. Update VIX      (^VIX level for circuit breakers + R:R scaling)
  3. IB Reconcile    (Periodic runtime reconciliation every 30min, v3.126.0)
  4. Close Requests  (Process /close + deferred IB close — v3.133.0+: StateStore data/state/ipc_queue/close_ib.json)
  5. Exit Check      (Run exit pipeline on ALL open positions)
  6. Sector Check    (Force-close on major sector moves > 1.5%)
  7. Save State      (Flush portfolio state to data/paper_trading_v4.json)
  8. Scan Signals    (Batch-fetch OHLCV, score all 416 symbols)
  9. Try Entries     (Per signal x per portfolio, sorted by |score| desc)
     └─ Executor dispatch: paper → PaperExecutor (JSON state)
                           ib    → IBExecutor (IB API + bracket orders)
                           both  → PaperExecutor + IBExecutor in parallel
 10. Save State      (Final state flush)
```

**Timing Constants** (`config.yaml` + `src/paper_trading/constants.py`):

| Constant | Value | Source |
|----------|-------|--------|
| `scan_interval_seconds` | 60 | `config.yaml:446` |
| `heartbeat_interval` | 60s | `constants.py` |
| `config_check_interval` | 300s | `config.yaml:451` |
| `file_lock_timeout` | 10s | `config.yaml:452` |
| `kill_switch_sleep` | 30s | `config.yaml:449` |
| `emergency_halt_sleep` | 60s | `config.yaml:450` |
| `max_consecutive_errors` | 5 | Then: halt + Telegram notify |

---

## Slide 5: Symbol Loading

**Source File**: `data/validated_watchlist.json` (424 symbols, 416 active)

| Watchlist Key | Count | Timeframe | Category |
|---------------|-------|-----------|----------|
| `validated_us_stocks_1h` | 110 | 1h | US Stocks |
| `validated_international_1h` | 154 | 1h | EU/Asian/Emerging |
| `validated_leveraged_etfs_1h` | 11 | 1h | Leveraged ETFs |
| `validated_crypto_4h` | 9 | 4h | Crypto (scan skipped) |
| `validated_futures_4h` | 9 | 4h | CME Futures |
| `validated_forex_4h` | 4 | 4h | Forex Pairs |
| `validated_cfd_4h` | 10 | 4h | CFD Indices |
| `validated_ucits_1h` | 11 | 1h | UCITS ETFs (.L/.DE) |

**UCITS ETFs**: EU-regulated index-tracking ETFs (e.g., CSPX.L = S&P 500, VWRL.L = All-World).
Required for EU investors who cannot buy US-domiciled ETFs (SPY, QQQ) due to PRIIPs/KID regulation.
Classified as "international" for priority purposes (same .L/.DE suffixes).

**Scan Config** (`config.yaml:24-31`):

| Market | Enabled | Note |
|--------|---------|------|
| `us_stocks` | true | |
| `international` | true | |
| `crypto` | false | EU IB: no spot crypto trading |
| `futures` | true | |
| `forex` | true | |
| `cfd_indices` | true | |
| `leveraged_etfs` | true | |

---

## Slide 6: Market Open Check

**Function**: `TradingCalendar.is_market_open()` in `src/calendar/trading_calendar.py`

| Market | Open (Local) | Close (Local) | Timezone | Lunch | Overnight |
|--------|-------------|---------------|----------|-------|-----------|
| US | 09:30 | 16:00 | US/Eastern | 12:00-13:00 | No |
| UK | 08:00 | 16:30 | Europe/London | -- | No |
| EU | 09:00 | 17:30 | Europe/Paris | -- | No |
| JP | 09:00 | 15:00 | Asia/Tokyo | 11:30-12:30 | No |
| HK | 09:30 | 16:00 | Asia/Hong_Kong | 12:00-13:00 | No |
| SG | 09:00 | 17:00 | Asia/Singapore | 12:00-13:00 | No |
| IN | 09:15 | 15:30 | Asia/Kolkata | -- | No |
| KR | 09:00 | 15:30 | Asia/Seoul | -- | No |
| AU | 10:00 | 16:00 | Australia/Sydney | -- | No |
| ZA | 09:00 | 17:00 | Africa/Johannesburg | -- | No |
| TW | 09:00 | 13:30 | Asia/Taipei | -- | No |
| CME | 18:00 | 17:00 | US/Eastern | -- | Yes |
| COMEX | 18:00 | 17:00 | US/Eastern | -- | Yes |
| NYMEX | 18:00 | 17:00 | US/Eastern | -- | Yes |
| CBOT | 18:00 | 17:00 | US/Eastern | -- | Yes |

**Overnight Session Logic**: When `open_time > close_time` (e.g., 18:00-17:00):
- `is_open = (t >= open_time) OR (t < close_time)` (spans midnight)

**Bypass**: Crypto, futures, and forex skip market-open checks (24/7 or near-24/7 markets).

**CBOT Grain Futures Exception (ZC/ZW/ZS)**: While CME/CBOT/NYMEX/COMEX are listed as
near-24h (18:00-17:00 ET), CBOT grain futures have restricted hours with significant gaps:
- **Session 1**: Sun 7PM - Mon 7:45AM ET (overnight)
- **Session 2**: Mon 8:30AM - 1:20PM ET (day session)
- **5h40m afternoon gap** (2:20PM - 8PM ET) and **45min morning gap** (8:45AM - 9:30AM ET)
- These are NOT nearly-24h like ES, NQ, CL, GC, or other CME/CBOT products.
- The bypass still applies (no market-open filter), but stale quotes during gaps may affect
  signal quality and stop monitoring.

---

## Slide 7: Yahoo Finance Fetch

**Class**: `HybridFetcher` in `src/market_data/hybrid_fetcher.py`

| Parameter | Value | Source |
|-----------|-------|--------|
| Primary source | `"yahoo"` | `config.yaml:846` |
| Rate limit | 5 req/min | Yahoo hard limit ~360 req/hour |
| Backoff | Exponential: 1s, 2s, 4s, 8s, 16s, max 32s | `backoff_base: 2.0` |
| Fetch timeout | 30s per symbol | `YAHOO_FETCH_TIMEOUT` |
| Batch timeout | 150s (min 60 + 2*N symbols, capped) | `config.yaml:494` |
| Thread pool | `max_workers=5` | Parallel fetches |

**Parquet Cache** (`src/market_data/ohlcv_cache.py` + `config.yaml:1196-1221`):

| Setting | Value |
|---------|-------|
| Staleness TTL (intraday) | 300s (5 min) --- re-fetch after 5 min |
| Staleness TTL (daily) | 3600s (1 hour) --- re-fetch after 1 hour |
| Retention (intraday) | 60 days |
| Retention (daily) | 730 days (2 years) |
| Compression | snappy |
| Cache dir | `data/cache/` |

**Note**: The 5-minute staleness is a **TTL** (time-to-live), not the candle timeframe.
It means cached OHLCV data is considered fresh for 5 minutes before a re-fetch from Yahoo.
The actual candle timeframe depends on the symbol (1h for stocks, 4h for crypto/futures/forex).
Cache is used for BOTH live paper trading AND backtests (backtests also use it to avoid redundant downloads).

---

## Slide 8: Bad Tick Detection

**Function**: `_clean_bad_ticks()` in `HybridFetcher`

| Check | Threshold | Action |
|-------|-----------|--------|
| Zero volume bars | >30% of bars have volume=0 | Flag symbol |
| Rolling median outlier | 20-bar window, >10% deviation | Remove outlier bar |
| Outlier cap | >20% of data are outliers | Keep original (too many to remove) |

**OHLCV Structural Validation** (10 checks):

1. DataFrame not None / not empty
2. Has required columns (open, high, low, close, volume)
3. No NaN in close prices
4. High >= Low for all bars
5. High >= Open and High >= Close
6. Low <= Open and Low <= Close
7. Volume >= 0
8. Close > 0 (no zero/negative prices)
9. Minimum bars >= `min_trend_bars` (50)
10. No duplicate timestamps

---

## Slide 9: Market Priority

**Scan Order** (`config.yaml:85-91` + `scanner.py:sort_symbols_by_priority()`):

| Priority | Market | Count | Rationale |
|----------|--------|-------|-----------|
| 0 (first) | International (EU/Asian/Emerging) | 154 | Best performer: +$3,934, 55.8% WR (v3.141.0: European entries now blocked by 0.70% commission gate; scan order unchanged) |
| 0 | UCITS ETFs (.L/.DE) | 11 | Classified as international (same suffix) |
| 1 | Leveraged ETFs | 11 | Profitable: +$78, 100% WR |
| 3 | US Stocks | 110 | Worst performer: -$358, 23.5% WR |
| 3 | Futures (CME) | 9 | Same priority as US (no explicit priority) |
| 3 | Forex | 4 | Same priority as US (no explicit priority) |
| 3 | CFD Indices | 10 | Same priority as US (no explicit priority) |
| -- | Crypto | 9 | **Scan DISABLED** (EU IB: no spot crypto trading) |

**Within each priority**: sorted by `abs(score)` descending (strongest signals first).

**Per-market signal cap**: `max_signals_per_market: 6` (`config.yaml:659`)

**Direction**: Both LONG and SHORT signals are evaluated. Direction is determined by
the signal scorer (STRONG_LONG/LONG/SHORT/STRONG_SHORT). No direction filter in scanner.

---

## Slide 10: Indicator Calculation

**Scorer routing** (v3.102.0): CFD index symbols are routed to `CfdIndexScorer`
(subclass of `UnifiedSignalScorer`) which overrides weight selection, volume
neutralization, and post-composition penalties via 3 Template Method hooks.
All other symbols use `UnifiedSignalScorer` directly.

**Function**: `UnifiedSignalScorer._compute_indicators()` in `src/signals/unified_scorer.py`

**26+ Computed Columns** (from OHLCV bars):

| # | Column | Formula | Default Period |
|---|--------|---------|----------------|
| 1 | `ema_fast` | EMA(close) | 9 |
| 2 | `ema_slow` | EMA(close) | 21 |
| 3 | `ema_trend` | EMA(close) | 50 |
| 4 | `rsi` | Wilder RSI | 14 |
| 5 | `macd` | EMA(12) - EMA(26) | 12/26 |
| 6 | `macd_signal` | EMA(macd) | 9 |
| 7 | `macd_hist` | macd - signal | -- |
| 8 | `atr` | Average True Range | 14 |
| 9 | `atr_pct` | ATR / close * 100 | -- |
| 10 | `bb_middle` | SMA(close) | 20 |
| 11 | `bb_upper` | middle + 2.0 * std | 20/2.0 |
| 12 | `bb_lower` | middle - 2.0 * std | 20/2.0 |
| 13 | `bb_width` | (upper - lower) / middle | -- |
| 14 | `bb_position` | (close - lower) / (upper - lower) scaled to -1..+1 | -- |
| 15 | `ibs` | (close - low) / (high - low) | -- |
| 16 | `adx` | Average Directional Index | 14 |
| 17 | `plus_di` | +DI component | 14 |
| 18 | `minus_di` | -DI component | 14 |
| 19 | `roc_5` | (close / close[-5] - 1) * 100 | 5 |
| 20 | `roc_10` | (close / close[-10] - 1) * 100 | 10 |
| 21 | `roc_20` | (close / close[-20] - 1) * 100 | 20 |
| 22 | `volume_sma` | SMA(volume) | 21 |
| 23 | `volume_ratio` | volume / volume_sma | -- |
| 24 | `obv` | On-Balance Volume (cumulative) | -- |
| 25 | `obv_ema` | EMA(OBV) | 20 |
| 26 | `efficiency_ratio` | Kaufman ER: abs(net_change) / sum(abs(bar_changes)) | 10 |
| 27 | `kama` | Kaufman Adaptive MA | fast=2, slow=30 |
| 28 | `kama_slope` | KAMA % change over N bars | 5 |

**Minimum bars required**: 50 (`config.yaml:535`)

---

## Slide 11: Per-Market Optimized Params

**Source**: NSGA-II Step 1 optimizer (`backtests/indicator_optimizer.py`, 20 params, Spearman rank correlation)
**Config**: `config.yaml:567-620` (`indicators.per_market`)

| Parameter | Global Default | Forex | US Stock |
|-----------|---------------|-------|----------|
| `ema_fast` | 9 | **14** | **12** |
| `ema_medium` | 21 | **31** | **22** |
| `ema_trend` | 50 | **35** | **38** |
| `macd_fast` | 12 | **11** | **6** |
| `macd_slow` | 26 | **19** | **18** |
| `macd_signal` | 9 | **10** | **5** |
| `rsi_period` | 14 | **12** | **26** |
| `bollinger_period` | 20 | **10** | **11** |
| `bollinger_std` | 2.0 | **1.534** | **2.352** |

**Forex params status**: Applied from 2026-02-22 staged run (IS corr=+0.069). Full CPCV re-run (2026-03-10) showed OOS corr=+0.002 with IS/OOS=7.81x overfit. Params remain in config as they do no harm (`TECHNICAL_SCALE = 0.5` already dampens technical signal to near-zero for forex). Removing them is optional — the real forex edge is carry+macro scoring, not indicator tuning.

**CFD Index optimized params** (v3.102.0, `CfdIndexScorer`):

| Parameter | CFD Value | vs Global |
|-----------|-----------|-----------|
| `ema_fast` | **3** | 9 |
| `ema_medium` | **16** | 21 |
| `ema_trend` | **98** | 50 |
| `macd_fast` | **4** | 12 |
| `macd_slow` | **15** | 26 |
| `macd_signal` | **6** | 9 |
| `rsi_period` | **6** | 14 |
| `bollinger_period` | **9** | 20 |
| `bollinger_std` | **1.21** | 2.0 |

**Markets using global defaults** (no edge found in NSGA-II):
- Asian (corr=-0.075 OOS), European (corr=-0.010), Futures (corr=-0.040 OOS)

**Forex**: OOS corr=+0.002, hit=52.5%, IS/OOS ratio=7.81 **OVERFIT** (2026-03-10 full CPCV). Previous IS-only run showed corr=+0.069 but OOS collapsed to noise. **DO NOT apply optimized forex params** — forex edge comes from carry/macro, not technicals (see `TECHNICAL_SCALE = 0.5`).
**US Stock edge**: corr=+0.025, hit=51.4%, noise=0.074 (modest, params applied)

---

## Slide 12: Component 1 --- Trend Score

**Range**: -100 to +100

| Sub-Component | Weight | Max Points | Logic |
|---------------|--------|------------|-------|
| EMA Alignment | 30% | +/-30 | Bullish: close > ema_fast > ema_slow > ema_trend = +30. Bearish reverse = -30. Above trend only = +12. Mixed = 0 |
| KAMA Position | 15% | +/-15 | `clip(kama_position * 5, -15, +15)` |
| KAMA Slope | 10% | +/-10 | `clip(kama_slope * 5, -10, +10)` |
| ADX Strength | 25% | +/-25 | ADX > 25: `25 * sign(DI_diff) * min(ADX/50, 1)`. ADX 15-25: `8 * sign(DI_diff)`. ADX <= 15: 0 |
| EMA Distance | 20% | +/-20 | `clip(ema_distance_pct * 8, -20, +20)` |

---

## Slide 13: Component 2 --- Momentum Score

**Range**: -100 to +100

| Sub-Component | Weight | Max Points | Logic |
|---------------|--------|------------|-------|
| RSI Linear | 35% | +/-35 | RSI 30-70: linear `(rsi-50) * 35/20`. RSI > 70: fades `35 * (1-(rsi-70)/30)`. RSI < 30: fades `-35 * (1-(30-rsi)/30)` |
| MACD Histogram | 35% | +/-35 | `clip(macd_hist / ATR * 100, -35, +35)` (ATR-normalized) |
| Rate of Change | 30% | +/-30 | `clip(avg(ROC_5, ROC_10, ROC_20) * 10, -30, +30)` |

---

## Slide 14: Component 3 --- Volatility Score

**Range**: -100 to +100

**Base (Bollinger Position)**:
- `bb_pos > 0.5`: score = `30 + (bb_pos - 0.5) * 80` (range 30 to 70)
- `bb_pos < -0.5`: score = `-30 + (bb_pos + 0.5) * 80` (range -70 to -30)
- `-0.5 <= bb_pos <= 0.5`: score = `bb_pos * 60` (range -30 to +30)

**ATR Percentile Modifier**:

| ATR Percentile | Classification | Multiplier |
|---------------|----------------|------------|
| >= 75th | HIGH | 1.2x |
| 25th-75th | NORMAL | 1.0x |
| < 25th | LOW | 0.8x |

---

## Slide 15: Component 4 --- Volume Score

**Range**: -100 to +100

| Condition | Score |
|-----------|-------|
| Price UP + volume > 1.2x avg | +50 to +100 (scaled by vol_ratio) |
| Price UP + volume <= 1.2x avg | +25 |
| Price DOWN + volume > 1.2x avg | -50 to -100 |
| Price DOWN + volume <= 1.2x avg | -25 |
| No price change | 0 |
| Forex | Always 0 (OTC volume is noise) |

**OBV Multipliers**:
- OBV confirms price direction: **1.2x**
- OBV diverges from price: **0.8x**

---

## Slide 16: Component 5 --- Mean Reversion Score

**Range**: -100 to +100

| BB Position | Base Score | Logic |
|-------------|-----------|-------|
| > 0.9 (near upper) | -50 to -100 | `-50 - (bb_pos - 0.9) * 500` (overbought reversal) |
| < -0.9 (near lower) | +50 to +100 | `50 + (-0.9 - bb_pos) * 500` (oversold reversal) |
| -0.9 to 0.9 | -30 to +30 | `-bb_pos * 30` (mild reversion) |

**RSI Confirmation**: If (RSI > 70 AND bb > 0.5) OR (RSI < 30 AND bb < -0.5): multiply by **1.3x**

**IBS Modifier** (+/-10 points):
- IBS < 0.2 AND bb < -0.3: **+10** (oversold confirmation)
- IBS > 0.8 AND bb > 0.3: **-10** (overbought confirmation)

---

## Slide 17: Weight Sets + Score Assembly

**Step 1: Select weight set** (based on ADX and market type):

| Regime | Trend | Momentum | Volatility | Volume | Reversion | Trigger |
|--------|-------|----------|------------|--------|-----------|---------|
| Trending | 0.35 | 0.30 | 0.15 | 0.15 | 0.05 | ADX > 30 |
| Ranging | 0.25 | 0.25 | 0.15 | 0.15 | 0.20 | ADX <= 30 |
| Forex | 0.10 | 0.15 | 0.10 | 0.00 | 0.65 | Symbol is forex |
| CFD Index | 0.15 | 0.25 | 0.20 | 0.00 | 0.40 | Symbol is CFD (v3.102.0) |

**Step 2: Weighted composite** = SUM(component * weight)

**Step 3: Apply multipliers** (sequential):

| Multiplier | Value | Condition |
|------------|-------|-----------|
| Counter-trend penalty | 0.5x | Trading against major EMA trend (not applied to CFD) |
| Trend-aligned boost | 1.15x | Trading with major EMA trend |
| Trend+momentum boost | 1.2x | Both trend and momentum agree |
| Choppy dampening | 0.6x | Trendiness < 30 (not applied to CFD) |
| Moderate chop | 0.8x | Trendiness 30-40 (not applied to CFD) |
| Trending boost | 1.1x | Trendiness > 60 |

**Step 4: Macro overlay** (AUDUSD-FX only): +/-20 additive from `macro_scorer.py`

**Step 4b: VIX macro overlay** (CFD indices only, v3.102.0): +/-15 additive from VIX z-score.
VIX is also integrated as a volatility sub-component (±50) within the CFD scorer.

---

## Slide 18: Direction + Quality + Confidence

**Direction** (from final score, `config.yaml:818-823`):

| Classification | Score Range | Action |
|----------------|------------|--------|
| STRONG_LONG | >= 40 | Open long position |
| LONG | 15 to 39 | Open long position |
| NEUTRAL | -14 to +14 | No entry |
| SHORT | -39 to -15 | Open short position |
| STRONG_SHORT | <= -40 | Open short position |

**Both long and short entries are enabled** (v3.81.0). Short positions use inverted
stop/target logic (stop above entry, target below entry).

**Quality** (from score threshold, `config.yaml:616-620`):

| Quality | Stock/Crypto Threshold | Forex Threshold (v3.116.1) |
|---------|------------------------|---------------------------|
| EXCELLENT | confidence >= 0.8 AND abs(score) >= 40 | confidence >= 0.6 AND abs(score) >= 25 |
| GOOD | confidence >= 0.6 AND abs(score) >= 25 | confidence >= 0.4 AND abs(score) >= 15 |
| FAIR | confidence >= 0.4 OR abs(score) >= 15 | confidence >= 0.3 OR abs(score) >= 10 |
| POOR | else | else |

**Forex quality thresholds are lower** because `ForexScorer` applies `TECHNICAL_SCALE = 0.5`
(halving the technical component), so forex scores range ~[-60, +60] vs stocks ~[-100, +100].
Without adjustment, forex would never reach EXCELLENT quality.

**Confidence** (fraction of components agreeing):
- `base = same_sign_count / 4` (of trend, momentum, volatility, volume)
- If abs(score) > 50: `confidence *= 1.2` (cap 1.0)
- If trend+momentum both abs > 20: `confidence *= 1.15` (cap 1.0)

**Entry requires**: Quality >= GOOD AND confidence-based EXCELLENT/GOOD classification

---

## Slide 19: Stop/Target/R:R Calculation

**ATR Percentile -> Multiplier Table** (`unified_scorer.py`):

| ATR Percentile | Classification | Stop Mult | Target Mult |
|----------------|---------------|-----------|-------------|
| > 75th | HIGH | 2.5x ATR | 3.5x ATR |
| 50th-75th | NORMAL | 2.0x ATR | 3.0x ATR |
| < 25th | LOW | 1.5x ATR | 2.5x ATR |
| Forex | FOREX | 1.5x ATR | 2.5x ATR |

**Minimum Stop Floor**: `max(stop_mult * ATR, price * 0.005)` (0.5% of price, stocks/crypto only)

**Target Boost**: When trend+momentum agree: target multiplied by **1.2x**

**R:R Calculation**: `R:R = (target - entry) / (entry - stop)` for longs

**Volatility Regime -> Position Size Multiplier**:

| ATR Percentile | Regime | Size Mult |
|---------------|--------|-----------|
| >= 85th | EXTREME | 0.5x (50%) |
| 70th-84th | HIGH | 0.7x (70%) |
| 30th-69th | NORMAL | 1.0x (100%) |
| < 30th | LOW | 1.2x (120%) |

---

## Slide 20: Entry Filter Overview

**Function**: `can_enter_*()` in `src/core/entry_filters.py`

**27 checks in 4 layers --- ALL must pass**:

```
Layer 1: I/O Base (9 checks)
  1a. Circuit Breakers (VIX, Heat)
  1b. Cooling + Daily Loss + Drawdown
  1c. EOD + Cooldown + Correlation
  1d. VIX Size + Cash

Layer 2: Sector + Calendar (2 checks)
  Sector regime alignment + Calendar safety windows

Layer 3: Common Core (11 checks)
  Quality, Score, Neutral, Position, Limits, Commission, Profit:Fee, Blacklist, Daily, R:R/ER, Risk-at-Stop

Layer 4: Portfolio-Specific (5 checks)
  Dynamic R:R, ER override, Regime ETF, A2 Momentum, A3 Volume
```

---

## Slide 21: Layer 1a --- Circuit Breakers

**File**: `src/risk/circuit_breaker.py` | **Config**: `config.yaml:362-401`

| Breaker | Threshold | Enabled | Reset |
|---------|-----------|---------|-------|
| VIX Halt | VIX >= 35.0 | **YES** | When VIX drops below |
| Portfolio Heat | >= 6.0% | **YES** | When heat drops below |
| Daily Loss | -2.0% | NO (B4 handles) | 9 AM ET next day |
| Weekly Loss | -5.0% | NO (redundant) | Monday |
| Max Drawdown | -10.0% | NO (B5 handles) | Manual reset |

**Portfolio Heat Formula**:
```
heat = SUM(|entry_price - effective_stop| * shares * multiplier) / equity * 100
```

**Dynamic VaR Mode**: Disabled (`dynamic_var_mode: false`)

---

## Slide 22: Layer 1b --- Cooling + Daily Loss + Drawdown

**Smart Cooldown** (`config.yaml:353-360`):

| Parameter | Value |
|-----------|-------|
| Enabled | true |
| Consecutive losses threshold | 3 |
| Min loss to count | > $3.00 |
| Cooldown duration | 30 minutes |
| Exclude breakeven | true (range: -$0.50 to +$0.50) |
| Loss window | 4 hours (only recent losses count) |

**Per-Portfolio Loss Halts** (B4/B5, checked in `exit_pipeline.py`):

| Check | Threshold | Action |
|-------|-----------|--------|
| B4: Daily loss | -3.0% | Halt entries for portfolio until next day |
| B5: Emergency drawdown | -10.0% | Pause affected portfolio only (v3.116.0, `/resume` to restart) |

---

## Slide 23: Layer 1c --- EOD + Cooldown + Correlation

**Market Open Check**:
- Non-crypto, non-futures, non-forex must have market open
- **EOD buffer**: 15 minutes before market close (`config.yaml:833`)
- **Opening avoid**: 30 minutes after open (`config.yaml:831`)
- **Closing avoid**: 30 minutes before close (`config.yaml:832`)
- **Lunch avoid**: 12:00-13:00 US market (`config.yaml:834-835`)
- **Reopen cooldown**: 30 minutes (`config.yaml:447`)

**Correlation** (`config.yaml:340-343`):

| Market | Threshold | Method |
|--------|-----------|--------|
| Stocks | 0.70 Pearson | 60-day rolling correlation |
| Crypto | 0.90 Pearson | `config.yaml:408` |

**Correlation checks BOTH**: existing positions AND `cycle_entries` (symbols entered this scan cycle)

**Min data points**: 20 bars (`min_correlation_data_points`)

---

## Slide 24: Layer 1d --- VIX Size + Cash

**VIX Position Scaling** (`config.yaml:760-771`):

| VIX Level | Position Mult | Action |
|-----------|---------------|--------|
| <= 25 | 1.0x | Normal sizing |
| > 25 | 0.5x | 50% position size |
| > 30 | 0.25x | 25% position size |
| > 35 | 0.0x | BLOCKED (circuit breaker) |

**VIX Score Penalty** (`entry_filters.py:apply_vix_score_penalty()`):

| VIX Range | Penalty |
|-----------|---------|
| < 25 | 0 |
| 25-30 | -10 |
| 30-35 | -20 |
| >= 35 | N/A (circuit breaker blocks) |

**Cash Minimum**: `min_position_value: $200` (`config.yaml:18`)
- Margin-aware for futures/CFDs/forex (uses margin, not notional)

---

## Slide 25: Layer 2 --- Sector + Calendar

**Sector Regime Alignment** (`entry_filters.py:check_regime_etf()`):
- Non-crypto stocks only
- Inverse ETFs blocked in BULL regime (e.g., SQQQ long in BULL = blocked)
- Bull ETFs blocked in non-BULL regime (e.g., TQQQ long in BEAR = blocked)
- US stocks with `require_sector_regime: true` must have favorable sector regime

**Calendar Safety Window**:
- Opening buffer: 30 min after market open
- Closing buffer: 30 min before market close
- Lunch window: 12:00-13:00 (US only)
- Friday early close: ALL markets close early (per-market times, see Slide 43)

---

## Slide 26: Layer 3a --- Quality + Score + Neutral + Position

| Check | Function | Condition | Default |
|-------|----------|-----------|---------|
| Quality | `check_quality()` | `quality >= min_quality` | GOOD |
| Score | `check_score()` | `abs(score) >= min_score` | 45 (after VIX penalty) |
| Neutral Guard | `check_neutral_guard()` | `score != 0` | -- |
| Existing Position | `check_existing_position()` | `symbol NOT in open_symbols` | -- |

**Score after VIX**: `penalized_score = raw_score + vix_penalty` (penalty is negative)
- Example: raw score 50, VIX=27 -> penalized = 50 - 10 = 40

**Forex min_score scaling (v3.117.5)**: Forex entry `min_score` is scaled by `FOREX_MIN_SCORE_SCALE = 0.5`
(`entry_filters.py`). This matches the `TECHNICAL_SCALE = 0.5` applied by `ForexScorer`, which halves
technical scores. Without this scaling, forex would rarely pass the score threshold.
- Example: portfolio min_score = 45 -> effective forex min_score = 22
- Applied in both `check_score()` and scanner portfolio-criteria checks

---

## Slide 27: Layer 3b --- Limits + Commission + Blacklist + Daily

**Position Limits** (`config.yaml:7-19`):

| Limit | Value | Note |
|-------|-------|------|
| Max total | 12 | Per portfolio |
| Max stocks | 9 | US + International |
| Max US stocks | 2 | Poor WR (23.5%) |
| Max international | 7 | Best WR (55.8%) |
| Max crypto | 0 | EU IB restriction |
| Max futures | 4 | Separate pool |
| Max forex | 0 | IDEALPRO $25K min — disabled |
| Max CFDs | 3 | Separate pool |

**Commission Viability** (`check_commission_viable()`, `config.yaml:19`):
- Threshold: 0.70% of position value round-trip (v3.141.0: was 1.5% — passed every EU entry; EU RT ~1.02% means EU stocks are now blocked by design)
- `roundtrip = entry_commission * 2`
- `comm_pct = roundtrip / position_value`
- Block if `comm_pct > 0.0070`

**Profit-to-Fee Ratio** (`check_min_profit_fee_ratio()`):
- Minimum ratio: 10.0x (`min_profit_fee_ratio: 10.0`; v3.141.0: was 3.0, which blocked zero historical entries — only 11% of trades reach the 3xATR target the gate assumes)
- `expected_target_profit = target_price - entry_price` (per share)
- `roundtrip_commission = entry_commission + exit_commission` (total round-trip)
- Block if `expected_target_profit < roundtrip_commission * 10.0`
- Ensures expected target profit >= 10x round-trip commission before entry
- Complements commission viability: that check guards cost as % of position, this guards cost vs expected reward

**Auto-Blacklist** (`check_symbol_performance()`, `config.yaml:274-279`):
- 4 consecutive losses OR cumulative < -$100 in last 20 trades
- Cooldown: 168 hours (1 week)

**Daily Entry Limit** (`check_daily_entry_limit()`):
- SMART: 6/day, CARVER: 6/day (`config.yaml:205,217`)
- Others: no limit

**Risk-at-Stop** (`check_max_risk_at_stop()`, v3.119.0, `config.yaml: max_risk_at_stop_pct: 5.0`):
- `risk_pct = |entry_price - stop_loss| * shares * multiplier / equity * 100`
- Block if `risk_pct > 5.0%`
- Prevents oversized risk when stop is wide (e.g. futures with high ATR or large multiplier)
- Complements heat filter: heat is cumulative portfolio risk, this is per-trade risk cap

---

## Slide 28: Layer 4 --- Portfolio-Specific

| Filter | Function | CON | HYBRID | SMART | CARVER | MAX |
|--------|----------|-----|--------|-------|--------|-----|
| R:R Static | `check_risk_reward()` | 1.2 | 1.2 | 1.2 | 1.2 | -- |
| R:R Dynamic | `get_*_dynamic_rr()` | -- | -- | -- | -- | VIX-based |
| ER Stock | `check_efficiency_ratio()` | 0.20 | 0.20 | 0.20 | 0.20 | 0.20 |
| ER Crypto | `check_efficiency_ratio()` | 0.30 | 0.30 | 0.30 | 0.30 | 0.30 |
| ER Forex | -- | Bypass | Bypass | Bypass | Bypass | Bypass |
| Regime ETF | `check_regime_etf()` | Yes | Yes | Yes | Yes | Yes |
| Sector Limit | `check_sector_limit()` | max 2 | max 2 | max 2 | max 2 | max 2 |
| Leveraged Limit | `check_leveraged_limit()` | max 1 | max 1 | max 1 | max 1 | max 1 |
| A2 Momentum | `check_momentum()` | No | Yes | Yes | No | Yes |
| A3 Volume | `check_volume()` | No | 1.3x | 1.3x | No | 1.3x |

**Dynamic R:R Table** (MAX only — HYBRID redesigned to use static R:R in v3.127.0):

| Portfolio | Asset | VIX > 25 | VIX 15-25 | VIX < 15 |
|-----------|-------|----------|-----------|----------|
| MAX crypto | crypto | 2.0 | 1.7 | 1.2 |
| MAX stock | stock | 2.5 | 1.9 | 1.5 |

---

## Slide 29: Portfolio Filter Matrix

**All 5 Portfolios x 27 Checks**:

| # | Check | CON | HYB | SMT | CRV | MAX |
|---|-------|-----|-----|-----|-----|-----|
| 1 | VIX Circuit Breaker | Y | Y | Y | Y | Y |
| 2 | Heat Circuit Breaker | Y | Y | Y | Y | Y |
| 3 | Smart Cooldown | Y | Y | Y | Y | Y |
| 4 | Daily Loss -3% | Y | Y | Y | Y | Y |
| 5 | Emergency DD -10% | Y | Y | Y | Y | Y |
| 6 | Market Open | Y | Y | Y | Y | Y |
| 7 | EOD Buffer 15min | Y | Y | Y | Y | Y |
| 8 | Reopen Cooldown | Y | Y | Y | Y | Y |
| 9 | Correlation (0.70/0.90) | Y | Y | Y | Y | Y |
| 10 | VIX Position Sizing | Y | Y | Y | Y | Y |
| 11 | Min Cash $200 | Y | Y | Y | Y | Y |
| 12 | Sector Regime | Y | Y | Y | Y | Y |
| 13 | Calendar Safety | Y | Y | Y | Y | Y |
| 14 | Quality >= GOOD | Y | Y | Y | Y | Y |
| 15 | Score >= 45 (forex: 0.5x) | Y | Y | Y | Y | Y |
| 16 | Neutral Guard | Y | Y | Y | Y | Y |
| 17 | No Existing Position | Y | Y | Y | Y | Y |
| 18 | Position Limits | Y | Y | Y | Y | Y |
| 19 | Commission < 0.70% (v3.141.0) | Y | Y | Y | Y | Y |
| 20 | Profit:Fee >= 10.0x (v3.141.0) | Y | Y | Y | Y | Y |
| 21 | Auto-Blacklist | Y | Y | Y | Y | Y |
| 22 | Daily Entry Limit | -- | -- | 6/day | 6/day | -- |
| 23 | R:R (static 1.2 / dynamic) | 1.2 | 1.2 | 1.2 | 1.2 | DYN |
| 24 | Efficiency Ratio | 0.20 | 0.20 | 0.20 | 0.20 | 0.20 |
| 25 | A2 Momentum | -- | Yes | Yes | -- | Yes |
| 26 | A3 Volume 1.3x | -- | Yes | Yes | -- | Yes |
| 27 | Risk-at-Stop <= 5.0% | Y | Y | Y | Y | Y |

---

## Slide 30: Standard Position Sizing

**Function**: `calculate_standard_size()` in `src/core/position_sizer.py`

```
shares = (equity * max_position_pct / 100) / entry_price
```

| Parameter | Value | Source |
|-----------|-------|--------|
| `max_position_pct` | 20% (stored as 0.20) | `config.yaml:17` |
| Min position value | $200 | `config.yaml:18` |
| Safety: `entry_price > 0` | Required | Prevents division by zero |
| Safety: `equity > 0` | Required | Prevents negative sizing |

**Example**: $10,000 equity, $50 stock price
- `shares = (10000 * 0.20) / 50 = 40 shares`
- Position value = $2,000 (20% of equity)

**Used by**: CONSERVATIVE, SMART (when A5 disabled)

---

## Slide 31: CARVER ATR+Kelly Sizing

**Function**: `calculate_carver_size()` in `src/core/position_sizer.py`
**Config**: `config.yaml:114-139`

```
Step 1: Kelly Fraction
  If trades < kelly_min_trades (20): kelly = kelly_default (0.02 = 2%)
  Else: kelly = min(win_rate * avg_win / avg_loss, kelly_max (0.10))
  Half-Kelly: kelly_max capped at 10%

Step 2: ATR Risk
  risk_amount = equity * atr_risk_pct / 100    (= equity * 1%)
  stop_distance = ATR * atr_multiplier          (= ATR * 1.5)
  base_shares = risk_amount / stop_distance

Step 3: Kelly Adjustment
  adjusted = base_shares * (kelly / kelly_default)

Step 4: Regime Transition Multiplier
  final = adjusted * transition_multiplier
```

**Transition Multipliers** (`config.yaml:126-132`):

| Regime State | Multiplier |
|-------------|------------|
| BULL_EARLY | 1.0 |
| BULL_ESTABLISHED | 1.0 |
| BULL_LATE | 0.5 |
| BEAR_EARLY | 1.0 |
| BEAR_ESTABLISHED | 1.0 |
| BEAR_LATE | 0.5 |
| SIDEWAYS | 0.7 |

**Cap**: `carver.max_position_pct: 0.15` = max 15% of equity per position (CARVER override; global is 20%).
CARVER/MAX sizing can produce SMALLER positions than standard (ATR risk limits), but never larger.

**Used by**: CARVER, MAX (when `sizing.use_carver: true`)

---

## Slide 32: Futures/CFD/Forex Sizing

**Futures** (`calculate_futures_size()`):
```
contracts = int(max_value / margin_per_contract)
max_value = equity * max_position_pct / 100
```
- Sizing is **margin-based**, NOT notional (critical: $10K equity, MES margin $2,000 = 0-2 contracts)

**CFD** (`calculate_cfd_size()`):
```
Cap 1 (Margin):   margin_contracts = int(equity * pct / (price * margin_pct/100))
Cap 2 (Notional):  notional_contracts = int(equity * notional_pct/100 / price)
Final: min(cap1, cap2)
```
- Default margin: 5%, max notional: 100% equity

**Forex** (`calculate_forex_size()`):
```
risk_amount = equity * risk_pct / 100          (1% risk)
stop_pips = ATR / pip_size                     (pip_size = 0.0001, JPY = 0.01)
pip_value = pip_size (or pip_size/price for JPY)
units = risk_amount / (pip_value * stop_pips)
units = int(units / min_lot) * min_lot         (lot rounding: min_lot = 1000)
```

---

## Slide 33: Stop ATR Floor

**Per-Portfolio x Per-Market minimum stop distance** (ATR multiplier floor):
**Config**: `config.yaml:175-235` (`portfolio_exit_overrides.*.market_overrides.*.stop_atr_minimum`)

| Portfolio | Global | US Stock | Crypto | Futures | European | CFD |
|-----------|--------|----------|--------|---------|----------|-----|
| **CON** | 4.5 | 4.5 | 3.0 | 4.5 | 4.5 | 6.0 |
| **HYBRID** | 3.0 | 4.5 | 3.0 | 3.0 | 3.0 | 6.0 |
| **SMART** | 3.0 | 4.5 | 3.0 | 6.0 | 4.5 | -- |
| **CARVER** | 4.5 | 4.5 | 6.0 | **2.5** | 4.5 | 6.0 |
| **MAX** | 3.0 | -- | 3.0 | 6.0 | -- | 4.5 |

Floor ensures stop is never tighter than `floor * ATR` from entry price.

---

## Slide 34: Exit Check Order

**Function**: `ExitEngine.evaluate_exit()` in `src/core/exit_engine.py`

**8 checks in priority order** (first match exits):

| Priority | Check | Function | Trigger |
|----------|-------|----------|---------|
| 1 | Stop/Trail Hit | `_check_stop_hit()` | price <= stop (long) |
| 2 | Crypto Time Exit | `_check_time_exit()` | hold >= 96h (MAX: 24h) |
| 2b | Forex Time Exit | `_check_time_exit()` | hold >= 720h |
| 2c | Futures Time Exit | `_check_time_exit()` | hold >= 720h |
| 3 | SMART/HYBRID Time Exit | `_check_smart_time_exit()` | hold >= 720h AND profit < 1.0% |
| 4 | Breakeven Move | `_calculate_dynamic_breakeven_pct()` | pnl >= dynamic_be% (state update, no exit) |
| 5-7 | ATR Trail Update | `_update_trailing_stop()` | Ratchet on highest_price (state update, no exit) |
| 8 | Target Hit | `_check_target_hit()` | price >= target (long) |

**Additional pipeline checks** (`exit_pipeline.py`):
- EOD close (15 min before market close)
- Friday close (30 min before each market's close)
- Overnight holding override (5-layer safety)
- Sector movement close (underlying > 1.5% move)
- Partial exit (portfolio-specific thresholds)
- Signal-aware trailing V2 (hold on no opposing signal)

---

## Slide 35: Stop Loss + Trailing

**Stop Hit Logic** (`_check_stop_hit()`):
- Uses `trailing_stop` if set, else `stop_loss` (original)
- Long: `current_price <= stop` -> exit at `min(current_price, stop)`
- Short: `current_price >= stop` -> exit at `max(current_price, stop)`

**Trailing Ratchet** (`_update_trailing_stop()`):
- Long: `new_trail = highest_price - trail_distance` (only moves UP)
- Short: `new_trail = lowest_price + trail_distance` (only moves DOWN)
- Update condition: `new_trail > old_trail` (long) or `new_trail < old_trail` (short)

**ATR Fallback**: When ATR = 0: `trail_distance = entry_price * 0.02` (2% of entry)

**ATR Multiplier Resolution Chain** (7 levels, most specific wins):

```
1. Leveraged ETF -> leveraged multiplier (3.0x)
2. Forex -> forex multiplier (2.0x)
3. CFD -> CFD multiplier
4. MAX portfolio -> MAX-specific (crypto 2.0, stock 2.5)
5. Portfolio override -> per-portfolio config
6. Global -> stock 2.0, crypto 2.0
7. Adaptive ATR -> multiply by volatility adjustment
```

---

## Slide 36: Trailing Multiplier Table

**Per-Portfolio x Asset Type** (ATR multiplier for trailing stop distance):
**Config**: `config.yaml:148-151` + `portfolio_exit_overrides`

| Portfolio | Stock | Crypto | Leveraged | Forex | Source |
|-----------|-------|--------|-----------|-------|--------|
| **CON** | 2.0 | 2.0 | 3.0 | 2.0 | Global defaults |
| **HYBRID** | **2.5** | 2.0 | 3.0 | 2.0 | `config.yaml:186` |
| **SMART** | **2.5** | **1.0** | 3.0 | 2.0 | `config.yaml:201-202` |
| **CARVER** | 2.0 | 2.0 | 3.0 | 2.0 | Global defaults |
| **MAX** | **2.5** | 2.0 | 3.0 | 2.0 | `config.yaml:1296` |

**Example**: SMART portfolio, stock with ATR=$1.50
- Trail distance = 2.5 * $1.50 = $3.75 below highest price
- If highest = $55.00, trailing stop = $51.25

---

## Slide 37: Tiered Trailing (layered on top of base trailing)

**Both trailing and tiered trailing are ACTIVE simultaneously.** The base trailing
(Slide 36) sets the ATR multiplier per portfolio. Tiered trailing can only TIGHTEN
the multiplier at profit thresholds using `min()`. They are not alternatives.

**Config**: `config.yaml:161-167`

| Parameter | Value |
|-----------|-------|
| Enabled | true |
| Tier 1 profit threshold | +2.0% |
| Tier 1 ATR multiplier | 1.2x |
| Tier 2 profit threshold | +4.0% |
| Tier 2 ATR multiplier | 0.85x |

**Logic** (exit_engine.py): Uses `min()` so tiered can only TIGHTEN the stop:

```
atr_mult = base_mult              # e.g., 2.0x (from portfolio table)

if pnl_pct >= 4.0:
    atr_mult = min(atr_mult, 0.85)    # Tightest at +4% profit
elif pnl_pct >= 2.0:
    atr_mult = min(atr_mult, 1.2)     # Tighter at +2% profit
```

**Example**: SMART stock, ATR=$1.50, base=2.5x
- Base trail: 2.5 * $1.50 = $3.75
- At +2% profit: min(2.5, 1.2) = 1.2 -> trail = 1.2 * $1.50 = $1.80
- At +4% profit: min(2.5, 0.85) = 0.85 -> trail = 0.85 * $1.50 = $1.28

**Adaptive ATR** (on top of tiered, `config.yaml:152-160`):

| Condition | Adjustment |
|-----------|------------|
| Recent vol > 1.5x historical (5d vs 20d) | Widen stop: base * 1.3 |
| Recent vol < 0.7x historical | Tighten stop: base * 0.85 |

---

## Slide 38: Breakeven Move

**Function**: `_calculate_dynamic_breakeven_pct()` + `_move_to_breakeven()` in `exit_engine.py`

**Per-Portfolio Breakeven Thresholds** (`config.yaml:175-235`):

| Portfolio | Breakeven % | Config |
|-----------|-------------|--------|
| **CON** | 0.75% | `config.yaml:177` |
| **HYBRID** | 0.50% | `config.yaml:187` |
| **SMART** | 0.75% | `config.yaml:203` |
| **CARVER** | 0.75% | `config.yaml:214` |
| **MAX** | 0.50% | `config.yaml:229` |

**Dynamic Breakeven Calculation**:
```
1. cost_pct = (entry_commission + exit_commission) / position_value * 100
2. dynamic = cost_pct * buffer_multiplier (1.0; v3.141.0: was 1.2)
3. result = max(base_pct, min(dynamic, ceiling_pct (2.0%)))
```

**Move-to-Breakeven Action**:
- Calculates commission per price unit
- Long: `stop = entry_price + commission_per_unit` (ensures profit covers costs)
- Sets `position.at_breakeven = True`

---

## Slide 39: Partial Exit

**Function**: `check_smart_partial_exit()` in `src/core/exit_engine.py`

**Threshold Matrix** (by portfolio + asset type):

| Portfolio | Crypto % | Stock % | Fraction | Config |
|-----------|----------|---------|----------|--------|
| **CON** | 1.5% | 1.5% | 50% | `config.yaml:178` |
| **HYBRID** | 2.0% | 2.0% | 50% | `config.yaml:188` (global override, applies to all assets) |
| **SMART** | 1.5% | 1.5% | 50% | `config.yaml:97` |
| **CARVER** | 3.0% | 2.0% | 50% | `config.yaml:215,220` |
| **MAX** | 1.5% | 2.0% | 50% | `config.yaml:1306-1308` |

**Parameters** (`config.yaml:101-102`):
- `partial_exit_fraction`: 0.5 (50% of position)
- `min_partial_exit_shares`: 0.01

**Post-Partial Behavior**:
- Remaining shares kept open
- Trailing stop moves to **entry_price** (breakeven)
- `position.at_breakeven = True`

---

## Slide 40: Time Exits + Target

**Time Exit Durations** (max hold hours before forced exit):

| Asset/Portfolio | Duration | Config | Condition |
|-----------------|----------|--------|-----------|
| Crypto (global) | 96h | `config.yaml:412` | -- |
| MAX crypto | **24h** | `config.yaml:1335` | Override |
| MAX stock | **48h** | `config.yaml:1336` | Override |
| SMART/HYBRID stock | 720h (30d) | `config.yaml:100` | Profit < 1.0% |
| Forex | 720h (30d) | `config.yaml:1393` | -- |
| Futures | 720h (30d) | `config.yaml:1384` | -- |

**Time Exit Override**: If `pnl_pct >= time_exit_min_profit_pct` (1.0%), time exit is skipped (let winners run).

**Target Exit**:
- Target = entry_price + 3.0x ATR (long) / entry_price - 3.0x ATR (short)
- Check: `current_price >= target` (long)
- Target multiplier may be boosted 1.2x when trend+momentum agree at entry

---

## Slide 41: Signal-Aware Trailing

**V1: Reset Mode** (`config.yaml:1109-1117`) --- **DISABLED**

| Parameter | Value |
|-----------|-------|
| Enabled | **false** (backtest: -$4,033) |
| Portfolios | hybrid, smart, carver |
| Max resets | 2 per position |
| Cooldown | 30 min between resets |
| Min score for reset | 20 (same direction) |

Logic: When trail stop hit, re-evaluate signal. If score >= 20 same direction -> reset trail.

---

**V2: Hold Mode** (`config.yaml:1186-1194`) --- **ENABLED**

| Parameter | Value |
|-----------|-------|
| Enabled | **true** (backtest: +$2,849) |
| Portfolios | hybrid, smart, carver |
| Max holds | 3 per position |
| Cooldown | 30 min between holds |
| Min opposing score | 25 |

Logic: When trail stop hit, check for opposing signal. If NO opposing signal (abs(score) >= 25 in opposite direction) -> HOLD position (ignore trail this cycle). If opposing signal exists -> EXIT normally.

---

## Slide 42: Circuit Breakers

**File**: `src/risk/circuit_breaker.py` | **Config**: `config.yaml:367-401`

| Breaker | Threshold | Enabled | Scope | Reset |
|---------|-----------|---------|-------|-------|
| **B1: VIX Halt** | VIX >= 35.0 | YES | Global | Auto (VIX drops) |
| **B2: Portfolio Heat** | >= 6.0% | YES | Per-portfolio | Auto (heat drops) |
| **B3a: Daily Loss** | -2.0% | NO | -- | 9 AM ET (daily_reset_hour_utc=14) |
| **B3b: Weekly Loss** | -5.0% | NO | -- | Monday (weekly_reset_day=0) |
| **B3c: Max Drawdown** | -10.0% | NO | -- | Manual reset |
| **B4: Daily Loss** | -3.0% | YES (per-portfolio) | Per-portfolio | Next day |
| **B5: Emergency DD** | -10.0% | YES (per-portfolio) | Per-portfolio | Pause portfolio via `pause_manager` (v3.116.0) |

**Per-Portfolio Kill Switches (v3.116.0)**: Emergency drawdown halt (B5) now pauses ONLY the
affected portfolio via `src/utils/pause_manager.py` (v3.133.0+: StateStore `pause/` namespace). Other
portfolios continue trading. Previously, B5 triggered a global halt for all 5 portfolios.
Resume via `/resume SMT` (Telegram) or `resume_portfolio("smart")` (API). `/status` shows
paused portfolios with `!` prefix. `/pause ALL` and `/resume ALL` also available.

**State Persistence**: `persist_state: true` (survives daemon restarts)

---

## Slide 43: Overnight Holding

**Config**: `config.yaml:1119-1178`

**5-Layer Safety Check** (`_should_hold_overnight()` in `exit_pipeline.py`):

| Layer | Check | Pass Condition |
|-------|-------|----------------|
| 1 | Master enabled | `overnight_holding.enabled = true` |
| 2 | Stocks allowed | `allow_overnight_stocks = true` |
| 3 | Weekday check | Mon=true, Tue=true, Wed=true, Thu=true, **Fri=false** |
| 4 | Loss protection | Unrealized P&L >= -2.0% |
| 5 | VIX protection | Current VIX <= 30.0 (fail-close: assume 35 if unknown) |

**ALL 5 layers must pass** to hold overnight. Any failure -> force EOD close.

**IB Execution Parity** (v3.86.0+, unified in v3.103.0): IB execution uses the same 5-layer
overnight holding logic (enabled + Mon-Thu + P&L >= -2% + VIX <= 30). Since v3.103.0, this
is automatic because `paper_trader_v4.py` is the sole decision engine for both paper and IB.

**Overnight Financing Estimates** (v3.100.6): Positions held overnight incur estimated financing costs, computed by `count_overnights()` and `calculate_overnight_fee()` in `src/core/commission.py`. Rates are configurable per asset type under `config.yaml: overnight_holding.overnight_financing`:

| Asset Type | Rate (bps/day) | Basis |
|------------|----------------|-------|
| Stocks | 1.6 | ~5.8% p.a. (benchmark + 1.5% spread) |
| Futures | 0.0 | No swap (daily settlement) |
| Forex | 1.0 | Average swap estimate (pair-dependent) |
| CFDs | 1.6 | Same as stocks |
| Crypto | 3.0 | Exchange financing estimate |

`count_overnights()` counts weekday closes between entry and now (skipping weekends). `calculate_overnight_fee()` = `notional_value * bps/10000 * nights`. These are **estimates for display** --- actual IB charges may vary. Shown as `ON:$X` in `/trades`, `ON` row in `/status`, and `ON` row in `/daily`.

**Friday**: ALWAYS close ALL markets (no weekend gap risk). Each market has its own early-close time:
- US: 15:30 ET, UK: 16:00 GMT, EU: 17:00 CET, JP: 14:30 JST, HK: 15:30 HKT, Default: 15:30
- Applies to stocks, futures, forex, CFDs --- all asset types
- Crypto: also closed Friday (scan disabled, but if positions existed they'd close too)

**Protective Close**: **DISABLED** (`enabled: false`, backtest: -$4,607 impact, 8.2% WR --- cutting winners too early)

---

## Slide 44: Correlation + Sector + Limits

**Correlation** (`entry_filters.py:check_correlation()`):

| Type | Threshold | Min Data Points |
|------|-----------|-----------------|
| Stock-Stock | 0.70 Pearson | 20 bars |
| Crypto-Crypto | 0.90 Pearson | 20 bars |
| Cross-type | 0.70 Pearson | 10 bars (combined) |

Checks: existing positions **AND** `cycle_entries` (prevents BTC+ETH same cycle).

**Sector Movement Exit** (`exit_pipeline.py`):
- Threshold: sector underlying moves > 1.5% (`config.yaml:736`)
- Long position + correlated underlying drops > 1.5% -> force exit
- Uses CORRELATED_PAIRS: `dict[str, set[str]]` (1:many clusters)

**Position Limits Summary**:

| Limit | Value | Pool |
|-------|-------|------|
| Total per portfolio | 12 | Shared |
| Max stocks | 9 | US(2) + Intl(7) |
| Max crypto | 0 | EU IB restriction |
| Max futures | 4 | Separate pool |
| Max forex | 0 | IDEALPRO $25K min — disabled |
| Max CFDs | 3 | Separate pool |
| Max per sector | 2 | `config.yaml:241` |
| Max leveraged ETFs | 1 | `config.yaml:243` |

---

## Slide 45: Complete Pipeline Flow Diagram

```
                    TRADING BOT v3.140.9 --- COMPLETE PIPELINE
===============================================================================

  SCAN CYCLE (every 60s)
  |
  v
+--[1. DATA GATHERING]--------------------------------------------------------+
|  416 symbols (8 markets) -> Yahoo Finance / IB / Parquet cache              |
|  Priority: Intl+UCITS(0) > Leveraged(1) > US/Futures/Forex/CFD(3)          |
|  Bad tick filter: zero-vol + median outlier + OHLCV validation (10 checks)  |
+-----------------------------------------------------------------------------+
  |
  v
+--[2. SIGNAL SCORING]--------------------------------------------------------+
|  26 indicators -> 5 components (T/M/V/Vol/R) -> weighted composite          |
|  Weights: Trending(35/30/15/15/5) | Ranging(25/25/15/15/20) | Forex MR     |
|  Multipliers: trend filter + trendiness + macro (AUDUSD only)               |
|  Output: Score(-100..+100), Quality(EXCELLENT/GOOD), Direction, R:R, Stops  |
+-----------------------------------------------------------------------------+
  |
  v
+--[3. ENTRY FILTERS]---------------------------------------------------------+
|  26 checks in 4 layers --- ALL must pass                                    |
|  L1: CB(VIX>35,Heat>6%) + Cooling(3x$3=30m) + Corr(0.70/0.90) + VIX size  |
|  L2: Sector regime + Calendar (opening/closing/lunch buffers)               |
|  L3: Quality>=GOOD + Score>=45(forex 0.5x) + Limits(10/9/2/7/0/4/3/3) + Comm + P:F>=3x |
|  L4: R:R(1.2/dynamic) + ER(0.20) + A2(momentum) + A3(volume 1.3x)         |
+-----------------------------------------------------------------------------+
  |
  v
+--[4. POSITION SIZING]-------------------------------------------------------+
|  Standard: equity*15%/price | CARVER: ATR*1.5 stop, 1% risk, Half-Kelly    |
|  Futures: margin-based | CFD: dual cap | Forex: ATR pip-based              |
|  VIX scaling: >25=0.5x, >30=0.25x | Vol regime: EXTREME=0.5x..LOW=1.2x   |
+-----------------------------------------------------------------------------+
  |
  v
+--[4b. EXECUTOR DISPATCH (v3.103.0)]----------------------------------------+
|  Per-portfolio: executor=paper | ib | both                                  |
|  PaperExecutor: JSON state write | IBExecutor: IB API bracket orders       |
|  Both: parallel dispatch, ib_execution dict for TCA (entry+exit fill vs Yahoo) |
+-----------------------------------------------------------------------------+
  |
  v
+--[5. EXIT ENGINE]------------------------------------------------------------+
|  8-priority check: Stop -> Time(96h/24h/720h) -> Breakeven -> Trail -> Tgt |
|  Trail: ratchet-only, ATR mult per-portfolio (1.0x-3.0x)                    |
|  Tiered: +2.0%=1.2x ATR, +4.0%=0.85x ATR | Adaptive: vol-adjusted         |
|  Partial exit: 50% at +1.5-2.0% | Signal-Aware V2: hold if no opposing     |
+-----------------------------------------------------------------------------+
  |
  v
+--[6. RISK MANAGEMENT]-------------------------------------------------------+
|  CB: VIX>=35 halt, Heat>=6% halt | Per-portfolio: daily -3%, DD -10%(pause) |
|  Overnight: 5-layer (enabled+allow+weekday+loss-2%+VIX30) | Fri=close     |
|  Correlation: 0.70/0.90 Pearson | Sector: 1.5% move -> force exit          |
|  Limits: 10 total, 2/sector, 1 leveraged, 0 crypto (EU IB)                |
+-----------------------------------------------------------------------------+

  STATE: data/paper_trading_v4.json  |  DECISIONS: data/v4_decisions.jsonl
  SIGNALS: data/state/signals/v4.json | CONFIG: config.yaml (single source)
```

---

## Slide 46: IB Execution --- Unified Executor + 3-Layer Stop Protection

> **v3.103.0**: IB execution is now handled by `IBExecutor` (adapter over `src/ib_live/entry_executor.py`)
> dispatched from `paper_trader_v4.py`. The standalone `ib_live_v4.py` daemon is **deprecated** (archived to `archive/ib_live_v4.py`, v3.108.0).

**Entry Flow** (via `IBExecutor.execute_entry()` -> `src/ib_live/entry_executor.py`):

1. Signal passes all 26 entry filters in `paper_trader_v4.py` (single decision engine)
2. `paper_trader_v4.py` dispatches to executor based on portfolio config (`executor: paper | ib | both`)
2a. **Entry reconnect (v3.112.0)**: For `ib`/`both` portfolios, calls `IBExecutor.ensure_connected()` before dispatch to recover from scan-induced disconnections (scan takes 3-10 min, TWS drops idle connections). If reconnect fails, position gets `ib_execution = {"status": "FAILED", "error": "IB disconnected at entry time"}` and paper position stands.
3. Contract prequalification with scoped timeout (`reqContractDetails` + `whatIf` margin check). `RequestTimeout=10` per call; early abort after 10 consecutive failures (v3.100.0, Bug #113). Auto-recovery on `secdefil` reconnect (Error 2158). `whatIf` also catches Warning 2161 (v3.118.4: EU exchanges reject certain TIF/order combos).
4. **Stop direction guard (v3.91.0, Bug #106)**: Rejects if `stop_loss >= entry_price` for LONG or `stop_loss <= entry_price` for SHORT. Prevents the bracket SELL STP from triggering immediately on fill, which would close the position and potentially create an unintended SHORT.
5. Tick-size rounding (`round_to_tick_protective` -- rounds stop away from price)
6. **Adaptive algo entry (v3.94.0)**: Non-crypto entries use IB `Adaptive` algo (`algoStrategy='Adaptive'`, priority `Normal`). IB works the bid-ask spread; `lmtPrice` acts as safety cap. Timeout: 45s, then fallback to MKT. Crypto stays MKT (no algo support). Config: `use_adaptive_orders: true`, `adaptive_timeout: 45`.
7. Place bracket order: parent Adaptive LMT + child stop. Stop type depends on `use_native_trailing` (see below). **EU stock TIF (v3.118.4)**: Detects EU suffixes (.L, .DE, .AS, .PA, .MI, .MC, .BR, .LS, .HE, .ST, .CO, .OL) and uses `tif='GTC'` instead of `'DAY'` (LSE rejects DAY for bracket orders, Warning 2161).
8. `wait_for_fill()` -- 4-phase order verification (v3.124.0: was 10s poll). Phase 1: fast poll (10s). Phase 2: extended poll (20s more, 2s intervals). Phase 3: position verification via `ib.positions()`. Phase 4: cancel unfilled order + final position verify. Prevents orphan positions from GTC orders filling after timeout (Bug Prevention #176)
9. **Real commission capture (v3.96.0, improved v3.118.4)**: After fill, extracts actual commission from `trade.fills[].commissionReport` (polls up to 10s, filters IB sentinel 1e308). Overwrites estimated commission on Position when available. Config: `use_real_commissions: true`. **FX normalization (v3.118.5)**: IB fill prices converted from local exchange currency to USD via `get_fx_rate()` before storing.
10. `ExecutorResult` returned with fill_price (fx-normalized), fill_shares, commission, order_ids
11. Paper position updated with `ib_execution` dict (real fill data for TCA tracking). Entry-side fields: `fill_price` (IB, USD-normalized), `entry_paper_price` (Yahoo at decision time), `commission` (real from fills), `order_id`, `status`
12. Track stop order in OrderMonitor (Layer 2)
13. Write state to `data/paper_trading_v4.json` (unified state file)

**Exit-side TCA (v3.114.4, updated v3.118.5)**: When `_sync_ib_exit()` runs inside `exit_position()`, the `ib_execution` dict is enriched with exit-side fields: `exit_fill_price` (IB, USD-normalized via `get_fx_rate()`), `exit_paper_price` (Yahoo at exit time), `exit_commission`. `flatten_position()` uses 4-phase verification for fill detection (v3.124.0: was 10s poll). This enables full round-trip TCA: entry slippage = `fill_price - entry_paper_price`, exit slippage = `exit_fill_price - exit_paper_price`. The `ib_execution` dict is copied from Position to Trade on exit so historical TCA data is preserved in the trade log. **Partial exit (v3.118.4)**: `entry_commission` is pro-rated and carried forward to residual position.

**Deferred IB Exit for Closed Markets (v3.118.5)**: `_sync_ib_exit()` checks `is_market_open()` before placing IB exit orders for stocks. If the market is closed (e.g., trailing stop triggered 10 min after LSE close), the exit is written to `data/ib_close_requests.json` instead of placing an immediate MarketOrder. The deferred request is processed at the next scan cycle when the market reopens. This prevents unfilled after-hours MarketOrders that would execute at unpredictable open prices. Futures and forex (nearly 24h markets) are not affected by this check.

**Startup Reconciliation (v3.103.0, updated v3.118.5)**: `src/ib_live/reconciler.py` compares paper vs IB positions on startup. Four outcomes:
- **SYNC**: paper matches IB — reconciled. Uses paper `entry_price` as `fill_price` in `ib_execution` dict (v3.118.5: IB `avg_cost` unreliable — includes multiplier for futures, local currency for stocks). Sets `reconciled: true` flag.
- **CLOSE_PAPER**: paper position has successful `ib_execution` but no IB counterpart — IB filled offline, close paper copy. Handled automatically by ExitPipeline (receives `ib_executor` reference, v3.114.0)
- **PAPER_ONLY** (v3.112.0): paper position was never sent to IB (`ib_execution is None` or `status: "FAILED"`) — leave as paper-only, no action needed
- **ORPHAN_IB**: IB position not tracked in paper — auto-queued to `data/ib_close_requests.json` as `DEFERRED_ORPHAN` for close (v3.125.0). Telegram alert sent.

**Periodic Runtime Reconciliation (v3.126.0)**: `_periodic_ib_reconciliation()` runs every 30 minutes inside `run_cycle()` (was startup-only before v3.126.0). Compares `ib.positions()` against all IB-enabled paper portfolios. New orphans are deduplicated against existing close requests and auto-queued as `DEFERRED_ORPHAN` with `retry_count: 0`. Telegram alert lists each new orphan with share count.

**IB Close Request Retry (v3.125.0, updated v3.126.0)**: All failed `flatten_position()` calls (not just "order cancelled") are auto-re-queued as `DEFERRED_*` with `retry_count` incremented (max 5 retries, 24h TTL). Market-closed re-queues renew `requested_at` to prevent TTL expiry before market opens. Exit pipeline failures during live-market hours also queue retries. Telegram alert when max retries exhausted.

**Native IB Trailing Stops (v3.95.0)**:

When `use_native_trailing: true` (default), entry creates IB native `TRAIL` orders (`auxPrice` = ATR x multiplier) instead of `STP` for stocks/ETFs/futures. IB server tracks the trailing stop in real time, eliminating the 60s software polling gap.

| Feature | Behavior |
|---------|----------|
| **Entry** | Bracket child is `TRAIL` with `auxPrice = ATR * trail_mult` |
| **Tiered tightening** | `_maybe_tighten_trailing()` calls `modify_trailing_amount()` at +1.5% and +3% profit tiers |
| **Breakeven fallback** | At +1.0% profit, if TRAIL stop still below entry, falls back to software `STP` at entry price |
| **Failure resilience** | If `modify_trailing_amount()` fails, position reverts to software-managed stops |
| **Crypto exclusion** | Spot crypto: software-managed stops only (IB Error 10292 rejects brackets) |
| **IBOrderState fields** | `current_trail_amount: float`, `is_native_trailing: bool` |

**3-Layer Stop Protection** (`src/ib_live/connection_manager.py`):

| Layer | Mechanism | Trigger | Action |
|-------|-----------|---------|--------|
| **L1** | `modify_stop()` / `modify_trailing_amount()` failure | IB rejects stop/trail modify | Log warning, fallback to software stops, retry next cycle |
| **L2** | `OrderMonitor` (60s poll thread) | Stop order Missing/Cancelled/Inactive | Fire `on_orphaned` callback -- replaces stop |
| **L2** | `OrderMonitor` filled detection | Stop order status = **Filled** | Fire `on_orphaned` with "Filled" reason -- marks position **CLOSING** + untracks order (v3.91.0: prevents exit engine from placing duplicate SELL that would create unintended SHORT) |
| **L3** | IB error callback (`error()` override) | IB error codes on stop order | Fire `on_orphaned` callback -- same recovery path as L2 |

**Orphan Handler Flow** (`on_orphaned_order()`):
- If position is already CLOSING: skip (no double-exit)
- If position not found: untrack from OrderMonitor
- If reason contains "Filled": mark CLOSING only (stop already executed on IB side, no replacement needed)
- Otherwise: attempt to place replacement stop order (L1 recovery)

**Kill Switch**: `reqGlobalCancel()` (v3.94.0) -- single atomic IB call cancels ALL open orders. Used in `--close-all` and `STOP_TRADING` kill switch detection.

**Crypto Exception**: Software-managed stops only (IB Error 10292 rejects bracket orders for crypto). Exit engine polls every ~60s. Crash = unprotected.

**PnL Streaming (v3.96.0)**: `connector.subscribe_pnl()` subscribes to `ib.reqPnL()` for real-time account-level daily/unrealized/realized P&L. Scanner logs `[PNL_DIVERGENCE]` warning when IB vs calculated PnL differ >20%. Config: `ib_pnl_streaming: true`.

**Reconnection Data-Loss Awareness (v3.96.0)**: Error 1101 (data lost) vs 1102 (data maintained) sets `_data_lost_on_reconnect` flag. Callers can re-verify orders after reconnection.

**Auto-Reconnect via `ensure_connected()` (v3.108.0, hardened v3.137.1)**: `paper_trader_v4.py` calls `ensure_connected()` at the start of every scan cycle (~60s). If TWS/Gateway drops the connection, the bot logs `"IB disconnected — entries will be paper-only this cycle"` and continues operating in paper-only mode for that cycle. When TWS returns, the next `ensure_connected()` call re-establishes the connection and logs `"IB reconnected successfully"`. The bot degrades gracefully to paper-only during outages and self-heals when TWS is back. **v3.137.1 fixes** (Bug #210/#211): Error 1102 ("data maintained") now clears the Bug #66 5-min cooldown and reconnect flag in `_on_error`, and `ensure_connected()` short-circuits via a heartbeat (`is_connection_alive`) when cooldown is active but the connection is genuinely usable. Notification gating uses a state-tracker `self._ib_last_notified_state` (driven by pure helper `_ib_connection_transition`) so DISCONNECTED/RECONNECTED Telegrams reflect what the user has been told, not internal status flags that can stay frozen across a 1100/1102 flap.

**IBC Supervisor Escalation (v3.137.0)**: When `ensure_connected()` cannot recover an outage on its own — typically because TWS is sitting on the "Unrecognized Username or Password" auth dialog after IBKR's daily auth-server reset — the main loop escalates to an IBC CommandServer `RESTART`. `IBKRConnector.disconnect_duration_s` exposes how long the current outage has lasted (stamped on the FIRST `disconnectedEvent`, cleared on `connectedEvent`). `paper_trader_v4._maybe_restart_ibc_via_command_server()` calls `src/utils/ibc_command.restart_ibc()` (sends `RESTART\n` to `127.0.0.1:7462`) when ALL four conditions hold: (a) active disconnect, (b) duration ≥ `IBC_RESTART_AFTER_S` (300 s), (c) NOT inside the IBKR daily reset window (`06:55-07:20 UTC`, half-open — sending RESTART then can cascade into the very dialog we are trying to escape), (d) ≥ `IBC_RESTART_COOLDOWN_S` (1800 s) since the last attempt. On fire, sends Telegram notification with outage duration + IBC reply. The supervisor is independent of `ensure_connected()` — it is the escape hatch for TWS-level UI blocks that no API-level recovery can solve. Pure helpers `_in_reset_window(now_utc)` and `_should_attempt_ibc_restart(...)` are unit-testable without spinning up a connector or a clock. See bug #209 for the IBC config recipe (`AutoRestartTime=` blank, `ColdRestartTime=10:00`).

**IB Scanner as Complementary Source (v3.97.0)**: `connector.query_scanner()` queries IB's built-in scanner (`reqScannerData`, one-shot) for intraday movers (TOP_PERC_GAIN, MOST_ACTIVE). Candidates merge into the standard scan pipeline (qualify -> fetch -> score -> filter -> enter). Config: `ib_scanner_enabled: false` (opt-in), `ib_scanner_max_candidates: 10`.

**Conditional Orders with PriceCondition (v3.98.0)**: When a signal's current price is >N% from the entry level, a dormant LMT order with IB `PriceCondition` is placed instead of an immediate entry. Order sits idle until trigger price is touched, then executes with bracket children (SL/TP). Managed by `ConditionalTracker` (~190 LOC, TTL expiry, max 5 pending per portfolio). Config: `conditional_orders_enabled: false` (opt-in), `conditional_ttl_minutes: 30`, `conditional_trigger_pct: 0.3`.

**Buying Power Rejection Cache (v3.93.0)**: `IBKRInsufficientFundsError` now propagates from `create_order()` instead of being swallowed by generic `except Exception`. Entry executor catches it, logs the rejection (required vs available amounts), and caches the symbol in `entry_rejection_cache` (24h TTL). Prevents retry spam: Bug #110 showed 262 errors over 6 hours for IBJP225-CFD.

**qualifyContracts Timeout + Recovery (v3.100.0)**: Scoped `RequestTimeout=10` per `qualifyContracts()` call prevents indefinite hang when IB's `secdefil` server is down. Early abort after 10 consecutive failures (~100s vs 65 min). Auto-recovery: `secdefil_recovered` flag on Error 2158 triggers watchlist reload + re-qualification.

**Deferred Requalification on Reconnect (v3.99.0)**: `_on_ib_reconnected()` sets `_needs_requalify` flag instead of calling `qualifyContracts()` directly inside ib_async's `connectedEvent` handler. The main loop runs re-qualification outside the event loop, avoiding "event loop already running" crash (Bug #111). Same deferred-flag pattern as `_needs_reconnect`.

**IB primaryExchange by Country of Registration (v3.100.1)**: IB assigns `primaryExchange` based on ISIN country prefix, not listing exchange. Stellantis NV (NL ISIN) routes to AEB (Amsterdam), not BVME (Milan), despite trading on Borsa Italiana. Same pattern: EXOR NV→AEB, ASML→AEB. Fix: `ib_exchange: "AEB"` in symbol_registry.json for cross-listed stocks whose ISIN differs from listing country (Bug #114).

**Heartbeat IB Status (v3.103.0 / v3.104.0, StateStore-backed v3.133.0)**: Paper trader heartbeat (`data/state/heartbeat/paper_v4.json`, migrated from `data/heartbeat_v4.json`) includes an `ib_executor` section with connection state and live account snapshot:

```json
{
  "ib_executor": {
    "connected": true,
    "dry_run": false,
    "account": {
      "net_liquidation": 52341.87,
      "total_cash": 18200.00,
      "gross_position_value": 34141.87,
      "maintenance_margin": 6800.00,
      "available_funds": 11400.00
    }
  }
}
```

- `account` fields are snapshots from IB `reqAccountSummary()`, written each heartbeat cycle while connected.
- **Telegram `/status` IB column (v3.104.0+ / v3.115.0)**: The IB column is **always visible** when at least one portfolio has `executor: ib` or `executor: both` configured (v3.114.6: heartbeat writes `ib_executor` section even when TWS is offline). Three connection states: connected, disconnected (historical data still visible), off (no IB configured). Reads `heartbeat_v4.json`. IB equity = `$10K + realized + unrealized - fees`. IB cash = `equity - unrealized` (v3.115.0 fix: was `shares * avg_cost` which inflated for futures with multiplier). IB entry prices normalized by `avg_cost / registry.multiplier` for futures. Heat, Sharpe, avg_win, avg_loss now calculated from real trade data (v3.114.9+, were hardcoded to 0).
- **Telegram `/daily` and `/metrics` IB column (v3.115.0)**: Both commands now show a 6th **IB** column aggregating trades with `ib_execution` from all portfolios (v3.118.6: excludes `status: "FAILED"` — paper-only trades that never reached IB). Previously 5 columns (CON/HYB/SMT/CVR/MAX only).
- **Telegram `/positions` IB section (v3.115.0, updated v3.119.0)**: Shows real IB fill price (`ib_execution["fill_price"]`, USD-normalized) as entry price when available, falling back to paper entry price. Previously (v3.115.0) showed normalized `avg_cost / multiplier` which could diverge from actual fill price. Also shows market price and multiplier indicator (`x5`, `x10`) for futures.
- **Telegram alerts (v3.114.8)**: Sends immediate notifications on IB disconnect, reconnect, and entry failure. Critical for operator awareness during live trading.
- The legacy fallback to `heartbeat_ib_live_v4.json` was **removed in v3.108.0**. `data/state/heartbeat/paper_v4.json` (v3.133.0 StateStore path) is now the sole heartbeat source.

**Dashboard IB data (v3.104.0)**: `serve_dashboard.py` reads `data/heartbeat_v4.json` for live IB account data. The IB equity curve on the dashboard **combines** trades from `data/ib_live_v4.json` (legacy, pre-v3.103.0 standalone daemon fills) **and** the unified executor trades in `data/paper_trading_v4.json` (positions with `ib_execution` dict set and `status != "FAILED"`). `data/ib_live_v4.json` itself is stale (no longer written) --- it is read once at startup for historical continuity only.

**State**: `data/paper_trading_v4.json` (unified) | **Logs**: `logs/paper_trader_v4.log`
**Deprecated**: `data/ib_live_v4.json` and `logs/ib_live_v4.log` (legacy, from standalone `ib_live_v4.py` archived to `archive/ib_live_v4.py` in v3.108.0 --- read-only for historical IB equity curve; never written after v3.103.0)
