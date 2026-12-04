# 01 — OHLCV manifest (shared market-data cache)

Owner: P1_ohlcv. Built 2026-10-22 19:06–19:20 UTC with yfinance 1.3.0 (tradebot env): 1,002 download tasks in 605 s (15 benchmark copies, 5 resumed from a smoke test) plus 8 retry tasks; 2 workers, ≥ 0.5 s between requests, no rate-limit events.
**Do not call Yahoo yourself. Load bars from here.**

- `OHLCV` = `C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/data/ohlcv`
- Scripts: `C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/P1_ohlcv/` (run with `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script>.py`)

## 0. TL;DR (read this even if nothing else)

1. **Live never resampled 4h.** The scanner passes `interval="4h"` straight to `yf.download`, so the bot used Yahoo's **native 4h bars**. `OHLCV/4h/` holds those native bars. `OHLCV/4h_from_1h/` is a cross-check only: it is exact except the last bucket of the day on Xetra/LSE.
   - **Levels verified** against all 659 intraday frames in the bot's own cache (`verify_levels.py`): 636 frames have a median close within 1 bp, and window-era frames (456, 144k common bars) are 94.8% exact OHLC and 97.1% close-within-1bp.
   - **Exceptions are corporate actions after May**, so our files carry today's adjusted levels and the bot and DB saw pre-adjustment prices: KLAC ×0.1, CRWD ×0.25, 8035.T ×0.2, TIT.MI ×10, HON ×1.0488 (§7).
2. **Timestamps** are tz-aware UTC and mark the **bar start**.
   - 1d bars are labelled with the exchange-local trading date at 00:00 UTC. That is a date label, not a session time.
3. **Live scored the forming (partial) last bar**, and that partial bar stayed frozen for up to the cache TTL (5m: 5 min, 1h: 1 h, 4h: **4 h**). Our files contain **final** bars only. See §4.
4. **Live window.** Each score was computed on a trailing Yahoo `range` of `60d` (1h/4h) or `5d` (5m), after `dropna()` and `_clean_bad_ticks()`. A replica is in `live_clean.py` (§4.4).
   - Asian 1h: live **dropped the zero-volume session-opening bar** (09:00 JST / 10:00 AEST). Live frames kept that bar on only 3–17% of days.
5. **5m does not cover the trade window.** Yahoo only serves the last 60 sessions (2026-07-30 → 10-22).
   - The only 5m bars inside the window are the bot's cached frames for **2026-05-18 → 05-22** (114 symbols) in `OHLCV/live_snapshot/5m/`.
   - For the rest of the window, US 5m-live symbols must be approximated with `1h/`.
6. **1d is split- and dividend-adjusted** (same as live, `auto_adjust=True`) and also carries `close_raw`, which is split-adjusted only. **Intraday bars are split-adjusted only**: Yahoo sends no adjclose intraday. Fill prices in the DB match intraday and `close_raw` levels (after undoing the post-May corporate actions in §7), not adjusted 1d closes.
7. **Coverage.**
   - Universe: 345 symbols / 337 unique Yahoo tickers.
   - Every live-interval file except 5m (114 symbols) and 4 lost symbols covers 2026-04-15 → 05-27: **227/345**.
   - **Failures:** ROG.SW and LC have no data at all. BEZ.L and SDR.L have no 1d data, and their 1h/4h only runs 2026-07-17 → 10-01. 1COV.DE only has 2026-10-19 → 22. Details in §7.
8. **Futures are Yahoo continuous front-month** series (`ES=F` and so on), the same series live used. Micro and full-size pairs share one file (MES→ES=F, MNQ→NQ=F, M2K→RTY=F, MYM→YM=F, MCL→CL=F, SIL→SI=F, M6E→6E=F, 10Y→ZN=F). Contract multipliers come from the registry, not from here.
9. **Units:**
   - `GBp` (pence): 31 LSE stocks, e.g. HSBA.L.
   - `USX` (cents): 8 cent-quoted CBOT/ICE futures.
   - Index tickers (CFD proxies `^GSPC`, `^GDAXI`, …, and `^VIX`) have volume 0 intraday.

## 1. Layout and schema

| path | content | request |
|---|---|---|
| `OHLCV/1d/<t>.parquet` | daily, all 337 universe tickers | `period="max"`, `auto_adjust=False`, then adjusted like yfinance (OHLC × AdjClose/Close) |
| `OHLCV/1h/<t>.parquet` | hourly, all universe tickers | `period="730d"` → ~730 sessions, back to Oct–Dec 2023 (`"max"` gives less) |
| `OHLCV/4h/<t>.parquet` | **native Yahoo 4h**, 4h-live tickers (193) | `period="730d"` |
| `OHLCV/5m/<t>.parquet` | 5m, 5m-live tickers (114) | `period="60d"` → 60 sessions (Yahoo rejects more) |
| `OHLCV/4h_from_1h/<t>.parquet` | 1h→4h using the Yahoo rule (§3) | derived, no download |
| `OHLCV/benchmarks/<t>.parquet` | 21 benchmarks, 1d max | same as 1d |
| `OHLCV/live_snapshot/{5m,1h,4h,1d}/<symbol>.parquet` | **the bot's own cached frames**, copied read-only from repo `data/ohlcv_cache/` | see §5 |
| `OHLCV/index.parquet` (`.csv`) | one row per (symbol, interval) incl. benchmarks: 1,227 rows | |
| `OHLCV/universe.parquet` (`.csv`) | 345 scanned symbols: `symbol, yahoo_ticker, live_timeframe, asset_class, market_group` | |
| `OHLCV/_meta/` | `ticker_meta.parquet` (exchange tz, currency, instrument type), `4h_resample_agreement.parquet`, `failures.csv`, `download_log_*.csv` | |

**File naming.** `<t>` is the **Yahoo ticker** with every character outside `[A-Za-z0-9._-]` replaced by `_` (`ES=F`→`ES_F`, `^GSPC`→`_GSPC`). Windows reserved names get a `_` prefix (`CON.DE`→`_CON.DE`). Always resolve files through `index.parquet`'s `path` or `file` column.

**Columns.**
- Price and volume columns are `open, high, low, close, volume`, all float64.
- 1d files and benchmarks also have `close_raw`.
- The index is named `ts` and is `datetime64[ms, UTC]`.

**Dropped incomplete bars.**
- Intraday bars were dropped when `start + interval > as_of − 20 min`. This also dropped the already-finished 2026-10-22 Xetra 17:00 stub.
- 1d bars dated ≥ 2026-10-22 were dropped, so every 1d series ends on **2026-10-21**.

**`index.parquet` columns.**
- Requested: `symbol` (internal bot symbol, or the benchmark ticker), `yahoo_ticker`, `live_timeframe` (`5m|1h|4h|benchmark`), `interval` (`1d|1h|4h|5m|4h_from_1h`), `file` (relative to OHLCV), `first_bar`, `last_bar`, `n_bars`, `n_gaps`.
- Extras: `path` (absolute), `is_live_interval`, `exists`, `asset_class`, `market_group`, `exchange_tz`, `currency`, `n_short_days`, `n_zero_volume`, `pct_zero_volume`, `covers_window_2026-04-15_05-27`, `n_bars_in_window`, `pct_ohlc_exact_vs_native4h`.

**`n_gaps` definition** (heuristic, `build_index.py:gap_stats`):
- **1d:** consecutive bars more than 4 calendar days apart. This includes long exchange holidays: Japan Golden Week and New Year, Swiss and Oslo closures, about 1.5/yr.
- **Intraday:** within one exchange-local date, a spacing greater than the interval that is *not* systematic. A (previous-bar time, spacing) pair seen on ≥ 20% of days counts as systematic, which excludes lunch breaks and the CME 17:00 halt.
- `n_short_days`: local dates with fewer bars than the modal count (half-days, the first or last partial day, holes).

## 2. Universe (exactly as the paper trader scans it)

Built by `build_universe.py`, replicating:
- `paper_trader_v4.py:959-961` → `load_validated_symbols(skip_crypto=True)` gives 413 symbols.
- `src/paper_trading/scanner.py:560-571` removes:
  - `IB_EXCLUDE_SYMBOLS` (29: HK/TW/SG and 4 UCITS .L; parsed from `src/ib_live/constants.py` with `ast`, not imported),
  - CRYPTO (`max_crypto=0`),
  - FOREX (`max_forex=0`, 39 pairs).
- Result: **345 symbols**.

Yahoo mapping replicates `HybridFetcher._to_yahoo_ticker` (`hybrid_fetcher.py:633-665`): only `-FUT/-FX/-CFD` are mapped via the registry, everything else passes through. It is identical to the registry's `yahoo` field for all 345.

| live tf | classes | n |
|---|---|---|
| 5m | US_STOCK 107, EMERGING (US-listed ADRs) 7 | 114 |
| 1h | ASIAN_STOCK 27 (.T, .AX, .KS…), EMERGING 3 (GGAL, BMA, MTN) | 30 |
| 4h | EUROPEAN_STOCK 148, FUTURES 42, CRYPTO_FUTURES 1 (MET-FUT), CFD_INDEX 10 | 201 |

CFD → Yahoo cash-index proxies: `IBUS500→^GSPC`, `IBDE40→^GDAXI`, `IBJP225→^N225`, and so on. Mapping in `universe.parquet`.

Market hours do **not** shrink the universe. They only gate when equity symbols are fetched (`scanner.py:597-603`); futures and CFDs are fetched at every scan.

## 3. How live builds its bars (code-verified, plus evidence against the bot's own cache)

**Path.** `scanner.scan_for_signals` groups symbols by timeframe. It then calls `HybridFetcher.fetch_batch(symbols, interval=tf, period="60d" if tf in ("4h","1h") else "5d")` (`scanner.py:609-617`), which calls `yf.download(tickers, period, interval, group_by="ticker", threads=False, progress=False)` (`hybrid_fetcher.py:421-431`). yfinance defaults apply: `auto_adjust=True, prepost=False, repair=False, keepna=False`, and the intraday index is converted to UTC.

Per symbol, the batch result is:
1. lowercase columns, keep OHLCV,
2. `df.dropna()`,
3. `_clean_bad_ticks()`,
4. write to the disk cache `data/ohlcv_cache/<symbol>_<tf>.parquet` (`hybrid_fetcher.py:545-583`).

Symbols that fail in the batch are refetched one by one via `Ticker.history` (`hybrid_fetcher.py:607-620`, 667-726). That path keeps the exchange-local tz index.

**Data source.** `config.yaml:915` has `data_source.primary: "yahoo"` (since commit ad83df5, 2026-01-15). The only code that resamples 1h→4h is IBKR-only (`hybrid_fetcher.py:741-759, 921-936`) and is not used in production.

**Yahoo native 4h rule** (empirical: `probe_4h.py`, `probe_ranges.py`, `verify_4h.py`):
- **Single-session instruments** (stocks, cash indices) are anchored at the **session open of each local day**. The last bucket of the day is a stub:
  - Xetra / Euronext / SIX / Milan / Madrid: 09:00, 13:00, 17:00 local (17:00–17:30 stub).
  - LSE: 08:00, 12:00, 16:00.
  - NYSE indices: 09:30, 13:30 (13:30–16:00).
  - Tokyo / ASX indices: session open, then +4h.
- **CME/NYMEX/COMEX/CBOT futures** are anchored at **America/New_York local midnight**: 00/04/08/12/16/20 NY time, DST-aware (UTC 01/05/09/… in winter, 00/04/08/… in summer). The 16:00 bucket therefore spans the 17:00–18:00 halt.
- The 1h bars are anchored the same way (US :30, Xetra :00, …).

**Proxy caveat for P&L rebuilds.**
- CFD rows are **cash-index proxies** (`^GSPC`, `^GDAXI`, …): session-only, volume 0. Live *signals* used them, but IB CFD fills trade nearly 24h and carry a basis.
- `=F` files are Yahoo **continuous front-month** series with roll jumps, while fills were in specific contract months.
- Bars from these files give signal-side truth, not fill-side truth.

**Evidence that live = native 4h** (`verify_4h.py`, output `verify_4h.out`). Completed bars in the bot's 2026-05-27 cache files were compared with today's native 4h download:
- 100% identical OHLC for SAP.DE (176/176), AIR.PA (178/178), ^GDAXI (178/178), ^N225 (119/119).
- 98.3–99.6% identical for HSBA.L, ES=F, GC=F, ZC=F, ^GSPC. The few differences are later Yahoo revisions.

**`4h_from_1h` vs native 4h** (`build_index.py`, `_meta/4h_resample_agreement.parquet`, medians over tickers):

| exchange / suffix | rule | OHLC exact, all buckets | first bucket | middle | last bucket of day |
|---|---|---|---|---|---|
| futures `=F` (33) | local-midnight | 100% | 100% | 100% | 100% |
| .PA .AS .MI .MC .SW .OL .ST .HE .LS .AT, indices `^` | session-anchored | 100% | 100% | 100% | 100% |
| **.DE (34)** | session-anchored | 68.8% | 100% | 100% | **6.4%** |
| **.L (33)** | session-anchored | 71.4% | 100% | 100% | **14.0%** |

Probable cause of the Xetra/LSE last-bucket mismatch: the closing auction is in native 4h (and 1d) but not in Yahoo's 1h bars. This is inferred from the HSBA.L 16:00 bucket on 2026-10-22: 4h volume 6.49M vs 1h 1.52M, and the close differs. **Use `4h/` for anything that should match live.**

## 4. What the scorer actually saw (forming bar, refresh cadence, window, cleaning)

### 4.1 Forming bar
- Yahoo returns the current interval's partial bar as the last row. yfinance merges Yahoo's separate "live" row into it (`yfinance/utils.py:640-726`).
- The scorer uses it: `UnifiedSignalScorer.generate_signal` takes `row = df.iloc[-1]` (`src/signals/unified_scorer.py:600`). All indicators include it, and `signal_price` = the forming bar's close (`scanner.py:139`).
- The only place that skips the last bar is the UI momentum/volume flag (`scanner.py:889-916`).
- The forming-bar drop is listed as an unshipped Tier-2 fix in CHANGELOG v3.141.0.
- Evidence from the bot cache, SAP.DE 4h bar 2026-05-27 11:00 UTC:
  - live (partial): H 150.22 / C 148.82 / V 106,183
  - final: H 152.00 / C 151.16 / V 756,356

### 4.2 Refresh cadence (data frozen by the disk cache)
- `OHLCVCache.get` returns the cached frame while its file mtime is younger than the TTL: 5m 300 s, 1h 3600 s, **4h 14,400 s** (`src/market_data/ohlcv_cache.py:21-27, 62-86`).
- Every scan inside that window reuses the **same frame, including its partial last bar**. A 4h symbol's score was computed on data up to ~4 h old, with the forming bar frozen at fetch time.
- The live tick (`PriceFetcher`: Yahoo 1m bars, `period="1d"`, 30 s cache; `src/utils/price_fetcher.py:62`) is only used for sizing and the stale-geometry drop (`scanner.py:673-702`). It does not change the score.
- Hint, unverified: per-symbol scores in `signals` should be piecewise-constant between refreshes. Score jumps would then reveal the fetch times.
- Caveat: file mtimes in `data/ohlcv_cache` are not reliable fetch times. The final 4h batch has mtime 14:26 UTC, but its content shows a fetch at about 11:50 UTC: the ES=F 08:00 bar was 96% of its final volume and there was no 12:00 bar.

### 4.3 Window length (Yahoo `range` counts sessions, not calendar days)

Bars in the bot's final cached frames (post-cleaning, including the partial bar; `snapshot_anchors.py`):

| class | live frame size (median, range) | first bar |
|---|---|---|
| EU stocks 4h | 179 (110–179) | ~2026-02-25…03-02 |
| futures 4h | 301 (121–304) | ~03-17 |
| CFD 4h (EU/Asia indices) | 179 | — |
| CFD 4h (US indices) | 120 | — |
| MET-FUT 4h | 302 | — |
| Asian 1h | 353 (285–365) | — |
| emerging 1h | 419 | — |
| US/emerging 5m | 389 = 5 sessions × 78 − last | — |

Recursive indicators (EMA, Wilder ATR/RSI) warm up from the window start. To reproduce live scores, truncate to the same N bars instead of using 3-year history.

### 4.4 Cleaning
`live_clean.py` is an exact replica of `hybrid_fetcher.py:960-1032`:
- zero-volume bars are removed **if they are < 30% of the window**;
- bars with |close − rolling-20 median| / median > 10% are removed, unless they are > 20% of the window.

The thresholds are fractions of the 60-session (or 5-session) window. **Never apply it to a multi-year series.** Use a rolling window ending at the decision time.

Verification (`verify_cleaning.py`, `verify_cleaning.csv`): rebuild each final live frame from today's native bars plus the bot's partial last bar, apply the replica, and compare timestamps.
- 4h: **164/191 frames exact**.
  - SAP.DE: the replica removes exactly 2026-04-17 07:00 and 2026-05-19 11:00, as live did.
  - The remaining 4h differences are 1 bar each (e.g. the 2026-03-20 20:00 futures roll-Friday bar, which live had removed).
  - BEZ.L differs completely because Yahoo lost its history.
- Excluding BEZ.L: 303 mismatching bars out of ~46.7k live bars (0.65%). *Inferred* cause: later Yahoo volume revisions (not verified).
- 1h: **0/27** Asian frames reproduce exactly; each is off by 1–4 bars, mostly opening bars whose volume is 0 today but was not at fetch time, or vice versa.
- **Asian 1h:** native session-opening bars (09:00 JST, 10:00 AEST) have volume 0 on 92–100% of days. Live therefore removed them, and only 3–17% of opening bars survive in live frames (`analyze_asia_1h.py`). Our raw `1h/` files still contain them, so apply `clean_bad_ticks` per window.

### 4.5 5m-live symbols in the trade window
- There is no Yahoo 5m before 2026-07-30.
- `live_snapshot/5m/` holds 114 frames covering 2026-05-18 13:30 → 05-22 19:50 UTC (5 sessions, 389 bars). That is the only 5m data inside the window.
- Otherwise use `1h/`, with US 1h bars anchored at :30.

## 5. Live snapshot (the bot's own cache, copied read-only)

`copy_live_snapshot.py` copies all 1,310 files from repo `data/ohlcv_cache/` into `OHLCV/live_snapshot/<tf>/`, indexed in `live_snapshot/index.parquet`: symbol, timeframe, file, mtime_utc, n_bars, first/last bar, index tz, note.

**Final-fetch content (universe symbols):**
- 4h: 192 frames ending 2026-05-27, covering ~03-02 → 05-27, i.e. **the whole trade window, exactly as live saw it** except that each frame's last bar is partial.
- 1h: 27 Asian frames ending 05-27.
- 5m: 114 frames, 05-18 → 05-22.
- Older 1h, 4h and 1d frames from Feb–May are present too. Several are useful for symbols Yahoo has since lost:
  - BEZ.L and SDR.L 4h, 2026-02-27 → 05-27;
  - CON.DE, renamed `_ON.DE` by OneDrive, with conflict copies flagged in `note`.

**Index tz.** UTC for batch-path frames. Exchange-local for 1d frames and for the few written by the single-fetch fallback.

## 6. Coverage (from `coverage_summary.py`, full output in `work/P1_ohlcv/coverage_summary.out`)

| interval | live tf | class | files | first bar (median) | bars (median) | covers 04-15→05-27 | zero-vol % (median) |
|---|---|---|---|---|---|---|---|
| 1d | all | stocks/futures/CFD | 341/345 | 1987–2004 (class medians) | 5,900–9,800 | 340 | 0–2% (CFD 33%) |
| 1d | benchmark | 21 tickers | 21/21 | 2000-09-18 | 6,561 | 21 | — |
| 1h | 5m/1h/4h | all | 343/345 | 2023-10-24…12-06 (futures 2024-05-31) | 5,070 (US) / 6,543 (EU) / 13,666 (fut) | 340 | US 0.06, EU 10.5, Asia 17.6, CFD 100 |
| 4h | 4h | EU 147/148, FUT 42, MET 1, CFD 10 | 200/201 | 2023-12-06 (EU) / 2024-05-31 (fut) | 2,181 (EU) / 3,690 (fut) / 1,458 (CFD) | 197 | EU 0.05, fut 0.19 |
| 5m | 5m | US 106/107, EM 7/7 | 113/114 | 2026-07-30 | 4,667 | **0** | 0.06 |

- 1d history: ≥ 10 years for 295/341 tickers. The 46 shorter ones are recent listings: ARM 2023, BMNR 2025, KVUE 2023, HLN.L 2022, P911.DE 2022, …
- Benchmarks 1d from:
  - SPY 1993, ^GSPC 1927, ^STOXX50E 2007, ^GDAXI 1987, ^FTSE 1984, ^N225 1965, ^VIX 1990;
  - CSPX.L 2010, IWDA.AS 2009, EUNL.DE 2009, VWCE.DE 2019, SXR8.DE 2010, IBTM.L 2008, IGLN.L 2011;
  - ES/NQ/GC/CL/ZN/6E=F 2000, RTY=F 2017.
- High-gap files:
  - BRK-A 5m (877 gaps), CTEV 5m (758): illiquid 5m.
  - CT-FUT (cotton) 1h/4h; IBTM.L 1h.
  - MET-FUT, HO-FUT, RB-FUT 1h (60–76).
  - Old index 1d histories (^N225 112, ^FTSE 79, ^GDAXI 72).
  - Everything else is near 0 intraday.

## 7. Failures and data holes (honest list)

| symbol | live tf | what is missing | evidence | fallback |
|---|---|---|---|---|
| ROG.SW | 4h | **everything** (1d/1h/4h): Yahoo "No data found, symbol may be delisted" | `_meta/failures.csv`; the bot's own 4h frame already stops at 2026-03-16 → live had **no fresh ROG.SW data during the window** | none |
| LC | 5m | **everything** (1d/1h/5m) | same error | live_snapshot 5m 05-18→22, 1h to 05-06 |
| BEZ.L, SDR.L | 4h | 1d (no data even for 5d); 1h/4h only 2026-07-17→10-01 (delisted later) | same | **live_snapshot 4h 02-27→05-27** (covers window) |
| 1COV.DE | 4h | only 2026-10-19→22 on Yahoo; bot's data already stopped 2025-12-22 | index | none (not tradeable in window) |
| NAS.OL | 4h | Yahoo now fine (window covered); the bot's last 4h frame ended 05-22 | snapshot index | — |

Retries (`retry_failures.py`: `start=1970-01-02`, `period=10y`, plain retry) did not recover any of these.

**Level changes after the live window** (`verify_levels.py`, output `verify_levels.out` / `verify_levels.csv`). These are today's cache levels relative to what the bot cached in Feb–May. Divide our prices by this factor to get live-era prices:

| symbol | factor (ours / bot) | interval(s) checked | probable cause |
|---|---|---|---|
| KLAC | 0.100 | 1h, 5m, 1d raw | 10:1 split |
| CRWD | 0.250 | 1h, 5m, 1d raw | 4:1 split |
| 8035.T | 0.200 | 1h, 1d raw | 5:1 split |
| TIT.MI | 10.000 | 1h, 4h, 1d raw | 1:10 reverse split |
| HON | 1.0488 | 1h, 5m | Yahoo re-basing (spin-off-type adjustment, unverified) |
| IBE.MC | 1.0137 | 1h frame from Feb only (the 05-27 4h frame matches) | scrip-dividend adjustment between Feb and May |

**1d adjusted closes re-base with every later dividend.**
- Adjusted `close` is within 1 bp of the bot's May-era adjusted close for only 201/343 frames.
- `close_raw` is within 1 bp of the bot's close for 273/343 frames. The remainder are frames where the bot's own 1d was already dividend-adjusted, plus the splits above.
- For price levels as traded, use `close_raw` (1d) or intraday files, after applying the factors above.

## 8. Ready-to-copy loader

```python
import sys
sys.path.append(r"C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/P1_ohlcv")
import ohlcv_loader as ol            # pure pandas, no network
from live_clean import clean_bad_ticks  # exact replica of the live cleaning

df4 = ol.load_bars("SAP.DE")               # live timeframe -> native Yahoo 4h, UTC, bar-start index
h1  = ol.load_bars("MES-FUT", "1h")        # shares ES=F data with ES-FUT
spy = ol.load_bars("SPY")                  # benchmarks: symbol == Yahoo ticker, 1d (+close_raw)
snap = ol.load_live_snapshot("SAP.DE", "4h")   # what the bot cached at its final fetch (last bar partial)

# Approximate the live frame at decision time t (no look-ahead):
t = "2026-05-04 10:15"
win = ol.visible_bars(df4, t, "4h", n=179)   # completed bars only; live also had the partial bar containing t
live_like = clean_bad_ticks(win)             # cleaning thresholds are per-window, as in live
```

Equivalent without the helper module:

```python
import pandas as pd
OHLCV = r"C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/data/ohlcv"
ix = pd.read_parquet(f"{OHLCV}/index.parquet")
row = ix[(ix.symbol == "SAP.DE") & (ix.interval == "4h") & ix.exists].iloc[0]
df = pd.read_parquet(row.path)   # columns open, high, low, close, volume; tz-aware UTC 'ts' = bar start
```

## 9. Reproduce

```
build_universe.py       -> universe.parquet (345)
download.py             -> 1d/1h/4h/5m/benchmarks (+ _meta/download_log_*.csv)
retry_failures.py       -> retries (none recovered)
copy_live_snapshot.py   -> live_snapshot/ (+ index)
build_index.py          -> 4h_from_1h/, _meta/4h_resample_agreement.parquet, _meta/ticker_meta.parquet, index.parquet
verify_4h.py / verify_cleaning.py / verify_levels.py / analyze_asia_1h.py / snapshot_anchors.py / coverage_summary.py -> evidence above
```

The repo is untouched: `git status --porcelain` was empty at the end (see the `P1_ohlcv` notes).
