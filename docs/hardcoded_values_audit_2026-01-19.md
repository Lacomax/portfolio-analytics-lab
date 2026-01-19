# Hardcoded Values Audit - 2026-01-19

This document catalogs all hardcoded values found in Python files that should be moved to `config.yaml` for centralized configuration.

## Summary

| Severity | Count |
|----------|-------|
| HIGH (trading logic) | 18 |
| MEDIUM (display/formatting) | 12 |
| LOW (technical constants) | 25 |

---

## HIGH Priority - Trading Logic Values

### 1. src/signals/unified_scorer.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 46 | `9` | DEFAULT_EMA_FAST | `indicators.ema_fast` | EMA period affects signal generation |
| 47 | `21` | DEFAULT_EMA_SLOW | `indicators.ema_slow` | EMA period affects signal generation |
| 48 | `50` | DEFAULT_EMA_TREND | `indicators.ema_trend` | EMA period affects signal generation |
| 51 | `12` | MACD_FAST | `indicators.macd_fast` | MACD already has standard values in config but not being used here |
| 52 | `26` | MACD_SLOW | `indicators.macd_slow` | MACD already has standard values in config but not being used here |
| 53 | `9` | MACD_SIGNAL | `indicators.macd_signal` | MACD already has standard values in config but not being used here |
| 65 | `20` | DEFAULT_BB_PERIOD | `indicators.bollinger_period` | Bollinger Bands period |
| 66 | `2.0` | DEFAULT_BB_STD | `indicators.bollinger_std` | Bollinger Bands standard deviation |
| 69-71 | `5, 10, 20` | ROC_SHORT/MEDIUM/LONG | `indicators.roc_short`, `indicators.roc_medium`, `indicators.roc_long` | Rate of Change periods |
| 77 | `20` | OBV_EMA_PERIOD | `indicators.obv_ema_period` | OBV smoothing period |
| 83 | `2` | KAMA_FAST_PERIOD | `indicators.kama_fast` | Kaufman Adaptive MA period |
| 84 | `30` | KAMA_SLOW_PERIOD | `indicators.kama_slow` | Kaufman Adaptive MA period |
| 87 | `5` | KAMA_SLOPE_BARS | `indicators.kama_slope_bars` | KAMA slope lookback |
| 114 | `30` | ADX_TREND_THRESHOLD | `indicators.adx_trend_threshold` | ADX threshold for trending vs ranging |
| 97-111 | Weight dicts | DEFAULT_WEIGHTS_TRENDING/RANGING | `scoring.weights_trending.*`, `scoring.weights_ranging.*` | Score component weights |

### 2. src/strategies/reddit_strategy.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 160 | `15` | Price > SMA score | `reddit.sma_macd.price_above_score` | Score for price above SMA |
| 163 | `15` | Crossover bonus | `reddit.sma_macd.crossover_bonus` | Score for fresh crossover |
| 173-177 | `15, 15` | MACD hist scores | `reddit.sma_macd.hist_score`, `reddit.sma_macd.turn_bonus` | MACD histogram scoring |
| 254 | `50` | Min data length | `reddit.min_data_bars` | Minimum bars for evaluation |
| 272-273 | `14` | ATR period | Already in config but hardcoded in function call | Use config value |
| 276 | `14` | ADX period | Already in config but hardcoded in function call | Use config value |
| 287 | `20.0` | min_adx_for_structure | `reddit.market_structure.min_adx_for_structure` | Already in config but passed as literal |
| 310-312 | `1.3, 0.6` | Structure multipliers | `reddit.structure_confirm_boost`, `reddit.structure_contradict_penalty` | Structure confirmation score adjustment |
| 328-330 | `1.3, 0.7` | SMA+MACD structure multipliers | Same as above | Redundant with 310-312 |
| 357-361 | `25, -25` | Fallback structure score | `reddit.fallback_structure_score` | Score when using structure alone |
| 377-381 | `2.0, 3.0` | ATR multipliers for stop/target | Use config values from `carver.atr_multiplier` | Stop loss and target ATR multipliers |
| 397-403 | `60, 40, 20` | Quality thresholds | `scoring.quality_excellent`, `scoring.quality_good`, `scoring.quality_fair` | Signal quality classification |

### 3. src/indicators/opening_range.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 63 | `time(9, 30)` | market_open_time default | `market_hours.us_open` | Market open time (already in config) |
| 64 | `1.5` | target_multiplier_1 default | `reddit.opening_range.target_multiplier_1` | Already in config but hardcoded as default |
| 65 | `2.0` | target_multiplier_2 default | `reddit.opening_range.target_multiplier_2` | Already in config but hardcoded as default |
| 66 | `1.3` | min_volume_ratio default | `reddit.opening_range.volume_multiplier` | Already in config but hardcoded as default |
| 128 | `0.001` | Range size minimum | `reddit.opening_range.min_range_size` | Minimum range size to be valid |
| 187 | `30` | Extension score calculation | `reddit.opening_range.max_extension_score` | Max score from extension |
| 192-195 | `1.0, 0.5` | Range % thresholds | `reddit.opening_range.large_range_pct`, `reddit.opening_range.medium_range_pct` | Range size classification |
| 242 | `2.0` | max_hours_active default | `reddit.opening_range.max_hours_active` | Already in config but hardcoded as default |

### 4. src/indicators/market_structure.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 81 | `5` | lookback default | `reddit.market_structure.swing_lookback` | Already in config but hardcoded as default |
| 194 | `6` | Recent swing count | `market_structure.recent_swing_count` | Number of recent swings to analyze |
| 212-214 | `5, 2, 20.0` | Function defaults | Config values exist, should use them | swing_lookback, min_swings, min_adx |
| 274 | `6` | Recent structure count | Same as 194 | Number of recent structures |
| 290 | `50` | Structure score divisor | `market_structure.score_base` | Base for structure score calculation |
| 298-300 | `25` | Consecutive structure bonus | `market_structure.consecutive_bonus` | Bonus for same-direction structures |
| 313 | `4` | Structure string count | `market_structure.display_count` | Number of structures to display |
| 353-354 | `1.2, 0.7` | Structure multipliers | `market_structure.confirm_boost`, `market_structure.contradict_penalty` | Position size multipliers |

### 5. src/indicators/core.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 87 | `14` | RSI period default | `indicators.rsi_period` | Already in config, should use it |
| 139-140 | `14, 3` | Stochastic defaults | `indicators.stochastic_k`, `indicators.stochastic_d` | Stochastic parameters |
| 180 | `14` | Williams %R default | `indicators.williams_r_period` | Williams %R period |
| 216 | `20` | CCI period default | `indicators.cci_period` | CCI period |
| 249 | `0.015` | CCI constant | `indicators.cci_constant` | CCI calculation constant |
| 260-262 | `12, 26, 9` | MACD defaults | `indicators.macd_*` | Already in config |
| 308 | `14` | ADX period default | `indicators.atr_period` | Already in config |
| 398-399 | `20, 2.0` | Bollinger defaults | `indicators.bollinger_*` | Bollinger parameters |
| 431 | `14` | ATR period default | `indicators.atr_period` | Already in config |
| 547 | `10` | Momentum default | `indicators.momentum_period` | Momentum period |
| 567 | `10` | ROC default | `indicators.roc_period` | Rate of Change period |

### 6. src/indicators/multi_timeframe.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 30 | `20` | SMA period default | `multi_timeframe.sma_period` | Already in config |
| 41 | `5` | Min extra bars | `multi_timeframe.min_extra_bars` | Minimum extra bars beyond SMA period |
| 54-56 | `1.01, 0.99` | Trend thresholds | `multi_timeframe.trend_threshold_pct` | Already in config as 1.0 |
| 149-153 | `1.3, 1.0, 0.7` | MTF multipliers | `multi_timeframe.confirmed_multiplier`, `multi_timeframe.neutral_multiplier`, `multi_timeframe.contradicted_multiplier` | Already in config |

---

## MEDIUM Priority - Display/Formatting Values

### 7. telegram_daemon.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 125 | `10*1024*1024, 5` | Log rotation size | `logging.telegram_max_size_mb`, `logging.telegram_backups` | Telegram log rotation |
| 204 | `[7497, 4002]` | PAPER_TRADING_PORTS | `data_source.ibkr.paper_ports` | IB paper trading ports |
| 215 | `2` | Socket timeout | `telegram.socket_timeout` | IB connection test timeout |
| 228 | `30` | Error reason truncation | `telegram.error_truncate_length` | Max chars for error messages |
| 308 | `4096` | MAX_MESSAGE_LENGTH | `telegram.max_message_length` | Telegram API limit |
| 320 | `5` | STATE_CACHE_TTL | `telegram.state_cache_ttl` | State cache TTL seconds |
| 323 | `3600` | RATE_LIMIT_CLEANUP_SECONDS | `telegram.rate_limit_cleanup_seconds` | Rate limit cache cleanup |
| 401 | `15.0` | Price fetch timeout | `telegram.price_fetch_timeout` | External API timeout |
| 510 | `10000` | Default initial_capital | Already uses config but has fallback | Use config.defaults.initial_capital |
| 570 | `200` | Message truncation threshold | `telegram.truncation_threshold` | Characters before breaking at newline |
| 617-624 | Shares formatting thresholds | | `telegram.shares_format_*` | Share count display formatting |
| 1018 | `5` | Default days for US stocks | `telegram.us_stock_data_days` | Days of data for analysis |
| 1037-1038 | `40, 37` | Stock name truncation | `telegram.stock_name_max_length` | Max chars for stock names |

### 8. paper_trader_v3.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 301 | `0.0001` | FLOAT_EPSILON | `constants.float_epsilon` | Float comparison epsilon |
| 579 | `50` | Last N trades to save | `persistence.max_trades_history` | Trades to persist in state |
| 1033-1035 | Time formatting | | Display logic, OK as-is | Time formatting for logs |
| 1137-1139 | `3` | State backup count | `persistence.state_backup_count` | Number of state backups |

---

## LOW Priority - Technical Constants

### 9. src/regime/market_regime.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 145 | `14` | ATR rolling period | `indicators.atr_period` | Already in config |
| 155-158 | Stock symbols list | | `regime.breadth_symbols` | Symbols for breadth calculation |
| 164 | `60d` | Breadth data period | `regime.breadth_data_period` | Data period for breadth |
| 174 | `50` | SMA period for breadth | `regime.breadth_sma_period` | SMA period for breadth |
| 191 | `60d` | Fallback data period | Same as 164 | Fallback data period |
| 207-208 | `200` | Minimum data rows | `regime.min_stock_data_rows` | Already in config |
| 210-211 | `50, 200` | SMA periods | `indicators.sma_medium`, `indicators.sma_slow` | Already in config |
| 374 | `10` | Sector cache minutes | `regime.sector_cache_minutes` | Already in config |
| 376 | `250` | Proxy data days | `regime.sector_data_days` | Days for sector proxy |
| 407-408 | `100` | Min BTC data rows | `regime.min_btc_data_rows` | Already in config |
| 412-413 | `50, 100` | Crypto SMA periods | `regime.crypto_sma_short`, `regime.crypto_sma_long` | Crypto-specific SMAs |
| 437-438 | `200` | Min ETF data rows | Same as 207-208 | Min data for ETF analysis |
| 442-443 | `50, 200` | ETF SMA periods | Same as 210-211 | SMA periods for ETFs |

### 10. src/utils/price_fetcher.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 40 | `30` | Default cache TTL | `timing.price_cache_seconds` | Already in config |
| 75 | `"1d", "1m"` | History params | `data_source.price_fetch_period`, `data_source.price_fetch_interval` | Price fetch parameters |

### 11. src/risk/circuit_breaker.py

| Line | Value | Current | Suggested Config Path | Reason |
|------|-------|---------|----------------------|--------|
| 295-296 | `100` | Max trip history | `circuit_breakers.max_trip_history` | Max trip records to keep |

---

## Recommendations

### Immediate Actions (HIGH Priority)

1. **Add new `indicators` section entries to config.yaml:**
```yaml
indicators:
  # Existing entries...
  ema_fast: 9
  ema_slow: 21
  ema_trend: 50
  macd_fast: 12
  macd_slow: 26
  macd_signal: 9
  bollinger_period: 20
  bollinger_std: 2.0
  roc_short: 5
  roc_medium: 10
  roc_long: 20
  obv_ema_period: 20
  kama_fast: 2
  kama_slow: 30
  kama_slope_bars: 5
  adx_trend_threshold: 30
  stochastic_k: 14
  stochastic_d: 3
  williams_r_period: 14
  cci_period: 20
  cci_constant: 0.015
  momentum_period: 10
```

2. **Add scoring weights section:**
```yaml
scoring:
  weights_trending:
    trend: 0.35
    momentum: 0.30
    volatility: 0.15
    volume: 0.15
    reversion: 0.05
  weights_ranging:
    trend: 0.25
    momentum: 0.25
    volatility: 0.15
    volume: 0.15
    reversion: 0.20
  quality_excellent: 60
  quality_good: 40
  quality_fair: 20
```

3. **Add market_structure section:**
```yaml
market_structure:
  recent_swing_count: 6
  score_base: 50
  consecutive_bonus: 25
  display_count: 4
  confirm_boost: 1.2
  contradict_penalty: 0.7
```

4. **Update unified_scorer.py to load from config:**
```python
_ind_cfg = _cfg._raw.get('indicators', {})
DEFAULT_EMA_FAST = _ind_cfg.get('ema_fast', 9)
DEFAULT_EMA_SLOW = _ind_cfg.get('ema_slow', 21)
DEFAULT_EMA_TREND = _ind_cfg.get('ema_trend', 50)
MACD_FAST = _ind_cfg.get('macd_fast', 12)
# ... etc
```

### Medium-Term Actions

1. Update all `src/indicators/*.py` functions to accept periods from config with sensible defaults
2. Consolidate display/formatting constants in telegram_daemon.py
3. Create a constants validation function to ensure config values are within expected ranges

### Notes

- Values of 0, 1, 100 are excluded as they are obvious constants
- Index values like `[-1]`, `[0]` are excluded as they are array accessors
- Math operations like `* 2` for doubling are excluded as they are algorithmic
- File paths are mostly already in config.yaml
- Many values already exist in config.yaml but are hardcoded as function defaults; these should be updated to load from config

---

## Files Audited

1. `paper_trader_v3.py` - Main trading logic
2. `telegram_daemon.py` - Telegram bot
3. `src/strategies/reddit_strategy.py` - Reddit strategy
4. `src/indicators/core.py` - Core indicators
5. `src/indicators/opening_range.py` - ORB indicator
6. `src/indicators/market_structure.py` - Market structure
7. `src/indicators/multi_timeframe.py` - MTF confirmation
8. `src/signals/unified_scorer.py` - Signal scoring
9. `src/regime/market_regime.py` - Regime detection
10. `src/utils/price_fetcher.py` - Price fetching
11. `src/risk/circuit_breaker.py` - Circuit breakers

---

*Audit completed: 2026-01-19*
*Auditor: Claude Opus 4.5*
