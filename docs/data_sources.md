# Data Sources - IBKR + Yahoo Finance

## Overview

The bot uses **HybridFetcher** (`src/market_data/hybrid_fetcher.py`) that automatically selects the best data source with fallback capability.

### Priority Order

1. **IBKR** (Interactive Brokers) - Real-time market data
2. **Yahoo Finance** - Free fallback with 15-min delay (stocks), real-time (crypto)

---

## IBKR Configuration

### Connection Settings

```yaml
# config.yaml
data_source:
  primary: "auto"           # Options: 'ibkr', 'yahoo', or 'auto'

  ibkr:
    host: "127.0.0.1"
    port: 4002              # See port reference below
    client_id: 1            # 1-32, must be unique per connection
    timeout: 30
    retry_attempts: 3
    retry_delay: 1.0        # Exponential backoff: 1s, 2s, 4s, 8s

  fallback:
    enabled: true           # Auto-fallback to Yahoo if IBKR fails
```

### Port Reference

| Port | Application | Environment |
|------|-------------|-------------|
| 7497 | TWS (Trader Workstation) | Paper Trading |
| 7496 | TWS | Live Trading |
| 4002 | IB Gateway | Paper Trading |
| 4001 | IB Gateway | Live Trading |

**Recommended**: Use IB Gateway (ports 4001/4002) for automated trading - lighter weight than TWS.

**TWS Offline (Stable) required for IBC**: The project uses IBC (IB Controller) v3.23.0 to manage TWS lifecycle (auto-login, 2FA retry, daily restarts). IBC requires **TWS Offline (Stable)** — the self-updating TWS uses a different launcher and lacks static JARs, so it does NOT work with IBC. TWS Offline installed at `C:\Jts\1037\`. See `docs/TROUBLESHOOTING.md` for IBC setup details.

---

## Symbol Mapping (Yahoo → IBKR)

The HybridFetcher automatically converts Yahoo Finance symbols to IBKR contract format.

### US Stocks (Direct Mapping)

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| AAPL | AAPL | SMART |
| TSLA | TSLA | SMART |
| IONQ | IONQ | SMART |
| HOOD | HOOD | SMART |

Most US stocks work directly without modification.

### European Stocks

#### UK - London Stock Exchange (LSE)

| Yahoo Symbol | IBKR Symbol | Exchange | Notes |
|--------------|-------------|----------|-------|
| BA.L | BA. | LSE | BAE Systems - needs trailing period |
| BP.L | BP. | LSE | BP - needs trailing period |
| RR.L | RR. | LSE | Rolls-Royce - needs period |
| NG.L | NG. | LSE | National Grid - needs period |
| VOD.L | VOD. | LSE | Vodafone - needs period |
| BT.L | BT. | LSE | BT Group - needs period |
| HSBA.L | HSBA | LSE | HSBC - no period needed |
| BARC.L | BARC | LSE | Barclays - no period needed |
| RIO.L | RIO | LSE | Rio Tinto - no period needed |

**Rule**: Some LSE stocks need trailing `.` in IBKR, handled automatically by HybridFetcher.

#### Spain - Madrid Stock Exchange (MC)

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| TEF.MC | TEF | SMART |
| SAN.MC | SAN | SMART |
| BBVA.MC | BBVA | SMART |

Madrid stocks routed via SMART exchange.

#### France - Euronext Paris (PA)

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| BNP.PA | BNP | SMART |
| OR.PA | OR | SMART |
| MC.PA | MC | SMART |

Paris stocks routed via SMART exchange.

#### Italy - Milan Stock Exchange (MI)

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| ENEL.MI | ENEL | SMART |
| UCG.MI | UCG | SMART |

Milan stocks routed via SMART exchange.

#### Germany - XETRA (DE)

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| SAP.DE | SAP | SMART |
| SIE.DE | SIE | SMART |
| BMW.DE | BMW | SMART |

German stocks routed via SMART exchange.

#### Special Cases

| Yahoo Symbol | IBKR Symbol | Exchange | Notes |
|--------------|-------------|----------|-------|
| SQ3.DE | SQ3 | XETRA | Block Inc. (no US listing in Yahoo for European trading) |

### Asian Stocks

#### Japan - Tokyo Stock Exchange (TSEJ)

| Yahoo Symbol | IBKR Symbol | Exchange | Notes |
|--------------|-------------|----------|-------|
| 9984.T | 9984 | TSEJ | SoftBank - requires TSEJ subscription |
| 9432.T | 9432 | TSEJ | NTT - requires subscription |
| 7203.T | 7203 | TSEJ | Toyota - requires subscription |

**Note**: TSEJ requires separate market data subscription (~$5/month).

#### Singapore - SGX

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| D05.SI | D05 | SGX |
| U11.SI | U11 | SGX |

#### Hong Kong - SEHK

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| 1810.HK | 1810 | SEHK |
| 0700.HK | 0700 | SEHK |
| 0941.HK | 0941 | SEHK |

### Crypto

IBKR offers crypto through two exchanges:

#### PAXOS Exchange (Original)

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| BTC-USD | BTC | PAXOS |
| ETH-USD | ETH | PAXOS |
| LTC-USD | LTC | PAXOS |
| BCH-USD | BCH | PAXOS |
| SOL-USD | SOL | PAXOS |
| LINK-USD | LINK | PAXOS |

#### ZEROHASH Exchange (New, March 2025)

| Yahoo Symbol | IBKR Symbol | Exchange |
|--------------|-------------|----------|
| DOGE-USD | DOGE | ZEROHASH |
| SOL-USD | SOL | ZEROHASH |
| ADA-USD | ADA | ZEROHASH |
| XRP-USD | XRP | ZEROHASH |
| AVAX-USD | AVAX | ZEROHASH |
| LINK-USD | LINK | ZEROHASH |
| SUI-USD | SUI | ZEROHASH |

**Note**: SOL and LINK available on both exchanges. HybridFetcher tries PAXOS first.

---

## Symbol Registry & Contract Resolution

Since v3.71.0, all symbol metadata (exchange, currency, IB contract details, Yahoo tickers) is centralized in the **Symbol Registry**:

- **`data/symbol_registry.json`** — 424 symbols (416 active), single source of truth
- **`src/core/symbol_registry.py`** — Registry loader (~790 LOC), replaces the old `symbol_classifier.py`, `currency.py`, and `futures_registry.py`

HybridFetcher imports from `src.core.symbol_registry` for contract resolution (futures, forex, CFDs). The old `symbol_classifier.py` is kept for backwards compatibility but is deprecated.

### Timeout Protection (v3.77.0+)

Yahoo Finance calls can hang indefinitely. Two timeout mechanisms protect against this:

1. **`src/utils/timeout.py`** — `run_with_timeout()` wraps blocking calls in a `ThreadPoolExecutor` with a configurable deadline. Used by `LiveMarketFetcher`, `market_regime.py`, `sector_ranking.py`, and `macro_scorer.py`.
2. **HybridFetcher** — Has its own inline timeout via `ThreadPoolExecutor` for batch/single Yahoo fetches (default 30s per symbol, 60-150s for batch).

### Contract Qualification Timeout (v3.100.0+)

`qualifyContracts()` previously hung indefinitely when IB's security definition server (`secdefil`) was disconnected. With ~386 symbols at startup, this blocked the bot for 65+ minutes. Three-layer fix in `src/ibkr/connector.py`:

1. **Scoped `RequestTimeout=10`**: Set before each `qualifyContracts()` call, restored immediately after (IB's default is `0` — infinite).
2. **`TimeoutError` catch**: Logs a warning and returns `None` for the affected symbol instead of hanging.
3. **Early abort**: After 10 consecutive qualification failures (100s budget), qualification stops entirely.
4. **Auto-recovery**: Error 2158 (`secdefil_recovered`) triggers watchlist reload and re-qualification automatically.

### IB PnL Streaming (v3.96.0+)

Beyond OHLCV bars, the IB Live bot subscribes to IB's account-level P&L feed for cross-validation:

- **`connector.subscribe_pnl()`**: Calls `ib.reqPnL()` and registers a `pnlEvent` handler. Streams `(dailyPnL, unrealizedPnL, realizedPnL)` in real time.
- **`setup_pnl_streaming()`** in `src/ib_live/connection_manager.py`: Wires the PnL callback to `TraderState` fields (`ib_daily_pnl`, `ib_unrealized_pnl`, `ib_realized_pnl`).
- **Divergence detection**: If IB's reported P&L differs from the bot's internal calculation by more than 20%, the scanner logs a `[PNL_DIVERGENCE]` warning — useful for catching fill tracking bugs.
- **Config**: `ib_pnl_streaming: true` (enabled by default in `config.yaml`).

### IB Scanner — Intraday Movers (v3.97.0+)

In addition to the static watchlist, IB Live can query IB's built-in market scanner to discover intraday opportunity candidates:

- **`connector.query_scanner()`**: One-shot `reqScannerData` query (not a persistent subscription). Returns a list of symbol strings. Never raises — returns `[]` on failure.
- **Default scan codes**: `TOP_PERC_GAIN` and `MOST_ACTIVE` against `STK.US.MAJOR`.
- **Filters**: $5–$500 price, 500K+ volume, up to `max_candidates` results.
- **Pipeline integration**: Scanner candidates are merged into the normal watchlist dict and pass through the **same** qualify → fetch → score → filter → enter pipeline. No special treatment or bypass.
- **Config** (disabled by default, opt-in):

```yaml
ib_scanner_enabled: false           # Set true to enable
ib_scanner_codes: [TOP_PERC_GAIN, MOST_ACTIVE]
ib_scanner_max_candidates: 10
```

**Real IB Commissions (v3.96.0+)**

After a fill is confirmed, the entry executor calls `get_real_commission()` in `src/ibkr/orders.py`, which reads `trade.fills[].commissionReport` with a 2-second timeout. The actual commission overwrites the estimated value on the `Position` object and is stored on `IBOrderState.ib_entry_commission`. Falls back to fee-model estimates if the commission report does not arrive in time. Config: `use_real_commissions: true`, `commission_report_timeout: 2`.

---

## Market Data Subscriptions

### Required Subscriptions by Market

| Market | Subscription Name | Cost (approx) | Notes |
|--------|-------------------|---------------|-------|
| **US Stocks** | US Securities Snapshot Bundle | ~$10/month | Real-time quotes |
| **UK (LSE)** | LSE Level 1 | ~£4/month | London stocks |
| **Europe (SMART)** | Usually included | - | Most EU stocks via SMART |
| **Japan (TSEJ)** | Tokyo Stock Exchange | ~$5/month | Required for .T symbols |
| **Singapore (SGX)** | SGX Level 1 | ~$2/month | Singapore stocks |
| **Hong Kong (SEHK)** | SEHK Level 1 | ~$5/month | Hong Kong stocks |
| **Crypto PAXOS** | Paxos Crypto | ~$1/month | BTC, ETH, LTC, BCH, SOL, LINK |
| **Crypto ZEROHASH** | Zero Hash Crypto | ~$1/month | DOGE, ADA, XRP, AVAX, SUI, LINK, SOL |

### Subscription Tiers

**For US stocks only (crypto via Yahoo)**:
- US Securities Bundle: $10/month
- Crypto PAXOS: $1/month
- Crypto ZEROHASH: $1/month
- **Total**: ~$12/month

**For full watchlist (424 symbols)**:
- US: $10
- UK: £4 (~$5)
- Japan: $5
- Singapore: $2
- Hong Kong: $5
- Crypto PAXOS: $1
- Crypto ZEROHASH: $1
- **Total**: ~$29/month

**Alternative**: Use QuantConnect for live trading - includes US + crypto market data (~$40/month total).

---

## Fallback Behavior

### Automatic Fallback

If IBKR fails for any symbol, HybridFetcher automatically falls back to Yahoo:

1. **No subscription**: Symbol requires subscription you don't have
2. **Wrong mapping**: Symbol mapping failed
3. **Connection lost**: IB Gateway disconnected
4. **Rate limit**: Too many requests to IBKR

**Behavior**:
```python
# Automatic in HybridFetcher
df = fetcher.fetch_data("BTC-USD", "4h", 100)
# Tries IBKR first → Falls back to Yahoo if fails
# User sees: "IBKR failed for BTC-USD, falling back to Yahoo"
```

### Delay Implications

| Source | US Stocks | Crypto | European | Asian |
|--------|-----------|--------|----------|-------|
| **IBKR** | Real-time | Real-time | Real-time | Real-time |
| **Yahoo** | 15-min delay | Real-time | 15-min delay | 15-min delay |

**Impact on strategies**:
- **Scalping/Intraday**: Needs IBKR real-time
- **Swing trading (4H/1D)**: Yahoo delay acceptable
- **Crypto**: Yahoo is real-time, no disadvantage

---

## Historical Data Configuration

### IBKR Historical Data

Different data types for different asset classes:

```python
# Handled automatically by HybridFetcher
whatToShow_map = {
    'stock': 'TRADES',        # Stock trades
    'crypto': 'AGGTRADES',    # Aggregated crypto trades (required by IB)
    'forex': 'MIDPOINT',      # FX midpoint
}
```

**Crypto Important**: IBKR requires `whatToShow='AGGTRADES'` for crypto. Using 'TRADES' will fail.

### Bar Size Mapping

| Timeframe | IBKR barSize | Yahoo interval |
|-----------|--------------|----------------|
| 1 minute | "1 min" | "1m" |
| 5 minutes | "5 mins" | "5m" |
| 15 minutes | "15 mins" | "15m" |
| 1 hour | "1 hour" | "1h" |
| 4 hours | "4 hours" | Not supported (use 1d) |
| 1 day | "1 day" | "1d" |

**Note**: Yahoo doesn't support 4H bars. Falls back to 1D for 4H requests.

---

## Testing Connection

### Check IBKR Availability

```bash
python -c "
from src.market_data.hybrid_fetcher import HybridFetcher
f = HybridFetcher()
print(f'IBKR available: {f.is_ibkr_available()}')
print(f'Sources: {f.sources_available}')
"
```

Expected output:
```
IBKR available: True
Sources: ['ibkr', 'yahoo']
```

If IBKR unavailable:
```
IBKR available: False
Sources: ['yahoo']
```

### Test Specific Symbol

```python
from src.market_data.hybrid_fetcher import HybridFetcher

fetcher = HybridFetcher()

# Test US stock
df = fetcher.fetch_data("AAPL", "5m", 100)
print(f"AAPL: {len(df)} bars from {fetcher.last_source_used}")

# Test crypto
df = fetcher.fetch_data("BTC-USD", "1h", 100)
print(f"BTC: {len(df)} bars from {fetcher.last_source_used}")

# Test European stock
df = fetcher.fetch_data("BA.L", "1h", 100)
print(f"BA.L: {len(df)} bars from {fetcher.last_source_used}")
```

---

## Common Issues

### Issue: "No security definition found"

**Cause**: Symbol mapping incorrect or missing subscription

**Solution**:
1. Check if subscription is active in IB account
2. Verify symbol mapping in HybridFetcher
3. Check logs for exact IBKR symbol used

### Issue: "Socket connection broken"

**Cause**: IB Gateway disconnected or restarted

**Solution**:
- HybridFetcher auto-retries with exponential backoff (1s, 2s, 4s, 8s)
- 90% of socket errors resolve within 8s
- If persistent, check IB Gateway is running

### Issue: "Historical data request pacing violation"

**Cause**: Too many requests to IBKR in short time

**Solution**:
- HybridFetcher has built-in rate limiting (50 req/sec)
- Increase delay between requests if hitting limit
- Consider caching historical data

### Issue: Crypto data returns empty

**Cause**: Using wrong `whatToShow` parameter

**Solution**:
- Crypto MUST use `whatToShow='AGGTRADES'`
- HybridFetcher handles this automatically
- If manually calling IB API, specify AGGTRADES

### Issue: Sector ETFs (XLF, XLE, etc.) Not Performing

**Cause**: Volatility 5-10x lower than stocks/crypto

**Analysis** (from IBKR Research 2026-01-20):
- Sector ETFs: 0.32-0.52% daily volatility
- Crypto (4H): 1.5-3.0% volatility
- Individual stocks (5m): 2.0-5.0% volatility

**Impact**:
- ATR-based stops (0.8-1.1%) hit by normal noise
- ATR-based targets (1.2-1.6%) take 4-8 hours
- Commission 13-17% of target vs 1-3% for validated symbols

**Conclusion**: Sector ETFs are **NOT compatible** with ATR-based swing trading strategy. Use them only for **regime detection** (already implemented).

---

## Performance Comparison

| Metric | IBKR | Yahoo |
|--------|------|-------|
| **Latency** | 50-200ms | 500-2000ms |
| **Data Quality** | Real-time, accurate | 15-min delay (stocks) |
| **Reliability** | 99%+ (with retry) | 99.5%+ |
| **Cost** | $10-40/month | Free |
| **Rate Limit** | 50/sec | 30/min |
| **Crypto Support** | Yes (subscription) | Yes (free, real-time) |
| **Historical Depth** | Excellent | Limited (max 730 days) |

---

## Recommendations

### For Paper Trading (Current Setup)

**Use Yahoo Finance only**:
- Free, no subscriptions needed
- 15-min delay acceptable for 4H/1D crypto swing trading
- Real-time for crypto
- Sufficient for backtesting and strategy validation

```yaml
# config.yaml
data_source:
  primary: "yahoo"
  fallback:
    enabled: false
```

### For Live Trading (Future)

**Option 1: IBKR subscription ($12/month)**
- US Securities Bundle: $10
- Crypto PAXOS: $1
- Crypto ZEROHASH: $1
- Covers your current watchlist (US stocks + crypto)

**Option 2: QuantConnect ($40/month)**
- Includes US + crypto market data
- No separate IBKR subscriptions needed
- Professional execution with co-location

**Recommendation**: Start with Yahoo (free) for paper trading, migrate to QuantConnect when ready for live (includes data + execution).

---

## Data Quality Checks

### Bad Tick Detection

Automatically removes outlier prices:

```yaml
# config.yaml
data_cleaning:
  bad_tick_detection:
    enabled: true
    lookback_bars: 20         # Use 20-bar median
    threshold_pct: 0.10       # Remove outliers >10% from median
```

**Example**: If median price is $100, any price >$110 or <$90 is removed.

**Why critical**: Reddit research found story of trader losing account due to "BTC @ $1M glitch" tick.

### Data Validation

HybridFetcher validates all returned data:

1. **Column check**: Ensures OHLCV columns present
2. **NaN/zero price guard**: Drops rows with NaN or zero/negative close prices (v3.81.0: M18/M21 fixes)
3. **Duplicate check**: Removes duplicate timestamps
4. **Sort check**: Ensures chronological order
5. **Outlier check**: Bad tick detection (if enabled)

**NaN propagation defense (v3.81.0)**: Beyond the fetcher, NaN guards were added at multiple pipeline stages to prevent corrupt data from reaching trading decisions:
- `unified_scorer.py`: Rejects signals with NaN scores (H1a)
- `entry_pipeline.py`: Rejects entries with NaN/zero entry prices (H1b)
- `indicators/core.py`: ATR calculation guards against NaN inputs (M22)
- `entry_filters.py`: Commission check uses fail-close on invalid price/value (L7)
- `ib_live/entry_executor.py`: NaN entry price guard before IB order placement (L11)

---

## Migration Path

### Current (Paper Trading)
```
Yahoo Finance (free)
  ↓
Paper Trading V4 (5 portfolios: CON/HYBRID/SMART/CARVER/MAX)
  ↓
Monitor 1-3 months
  ↓
Select best portfolio
```

### Future (Live Trading)
```
QuantConnect ($40/month)
  ↓
1 portfolio live (CARVER or SMART)
  ↓
Use QuantConnect market data (included)
  ↓
No separate IBKR subscription needed
```

**Total cost**: $40/month (QuantConnect) vs $52/month (IBKR $12 + QuantConnect $40)

**Savings**: Use QuantConnect data, avoid IBKR subscription fees.
