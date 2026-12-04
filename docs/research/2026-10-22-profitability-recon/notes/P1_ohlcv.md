# P1_ohlcv — working notes (incremental; final manifest = notes/01_ohlcv_manifest.md)

Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/P1_ohlcv/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script> (yfinance 1.3.0, pandas 3.0.2)

## Findings so far (code reading + probes, 2026-10-22 ~18:50 UTC)

1. Live fetch path (src/paper_trading/scanner.py:609-617 -> src/market_data/hybrid_fetcher.py:367-631):
   scanner groups symbols by timeframe and calls HybridFetcher.fetch_batch(symbols, interval=tf, period='60d' if tf in (4h,1h) else '5d').
   fetch_batch -> yf.download(tickers, period, interval, group_by='ticker', threads=False, progress=False)
   (defaults: auto_adjust=True, prepost=False, repair=False, keepna=False; intraday index converted to UTC by yf.download).
   Per symbol: lowercase cols, keep OHLCV, df.dropna() (union index), _clean_bad_ticks(), cached to data/ohlcv_cache/<sym>_<tf>.parquet.
   config.yaml data_source.primary = "yahoo" since 2026-01-15 (commit ad83df5) -> IBKR path (the only code that resamples 1h->4h, hybrid_fetcher.py:921-936) is NOT used in production.
2. 4h bars: NOT resampled by the bot. interval='4h' is passed straight to Yahoo's chart API (yfinance 1.3 passes intervals through, scrapers/history.py:179).
   Yahoo native 4h rule (probe_4h.py, probe_ranges.py): single-session instruments anchored at the session open per local day (Xetra 09/13/17 local, LSE 08/12/16, Euronext same as Xetra, NYSE 09:30/13:30, last bucket of the day is a stub);
   CME/NYMEX/COMEX/CBOT futures anchored at America/New_York local midnight (00/04/08/12/16/20 NY time, DST-aware: UTC 01/05/.. in winter, 00/04/.. in summer).
   VERIFIED against the bot's own cache files (repo data/ohlcv_cache/*_4h.parquet, written 2026-05-27): completed bars match today's native 4h download with 100% exact OHLC for SAP.DE (176/176), AIR.PA (178/178), ^GDAXI (178/178), ^N225 (119/119); 98.3-99.6% for HSBA.L, ES=F, GC=F, ZC=F, ^GSPC (verify_4h.py, output verify_4h.out).
   1h->4h resample reproduces native 4h exactly for AIR.PA, ^N225 (session-anchored) and ES/GC/ZC (local-midnight), ~99.9% ^GSPC, but only ~67-71% for SAP.DE/^GDAXI/HSBA.L (TBD: break down by bucket position).
3. Forming bar: scorer uses df.iloc[-1] (src/signals/unified_scorer.py:600) -> last (partial) bar included. OHLCV disk cache TTL (src/market_data/ohlcv_cache.py:21-27): 5m=300s, 1h=3600s, 4h=14400s -> a 4h df (incl. its partial last bar) is reused up to 4h.
   Bot cache 2026-05-27: content shows fetch ~11:50 UTC (ES=F 08:00 bar nearly complete, no 12:00 bar) although file mtime says 14:26 UTC (OneDrive sync?) -> mtimes are not reliable fetch times.
4. Yahoo history limits (probe_ranges*.py): range '730d' (1h/4h) returns ~730 sessions (back to Nov/Dec 2023), MORE than period='max' (yfinance converts max to 730 calendar days); '60d' for 5m = 60 sessions (from 2026-07-30); 1h/4h > 730d and 5m > 60d are rejected by Yahoo.
   => 5m data does NOT cover the live trade window (2026-04-15..05-27). Only the bot's cache snapshot (5m, 2026-05-18..22, 114 US symbols) does.
5. Universe (paper_trader_v4.py:959-961 + scanner.py:560-571): load_validated_symbols(skip_crypto=True), minus IB_EXCLUDE_SYMBOLS (src/ib_live/constants.py, parsed with ast, not imported), minus FOREX (max_forex=0), minus CRYPTO (max_crypto=0). MET-FUT (crypto futures) stays.
   Yahoo mapping = HybridFetcher._to_yahoo_ticker: only -FUT/-FX/-CFD via registry; stocks pass through unchanged.

## Progress log
- [x] universe built (build_universe.py): 413 validated (skip_crypto) -> minus 39 forex, 29 IB_EXCLUDE -> 345 active symbols, 337 unique Yahoo tickers
      (5m: 107 US + 7 emerging ADRs = 114; 1h: 27 Asia + 3 emerging = 30; 4h: 148 EU + 42 futures + 1 MET-FUT + 10 CFD = 201).
      8 many-to-one futures pairs share a Yahoo ticker (MES/ES->ES=F, MNQ/NQ->NQ=F, M2K/RTY->RTY=F, MYM/YM->YM=F, MCL/CL->CL=F,
      SIL/SI->SI=F, M6E/6E->6E=F, 10Y/ZN->ZN=F). Hybrid mapping == registry mapping for all 345.
- [x] downloads (download.py 19:06-19:16 UTC, 1002 tasks, 605 s, no rate limits; retry_failures.py recovered nothing).
      FAILURES: ROG.SW and LC have NO data at all on Yahoo (all intervals; the 'negative epoch' hypothesis was WRONG).
      BEZ.L, SDR.L: no 1d; 1h/4h only 2026-07-17..10-01 -> window only in live_snapshot 4h. 1COV.DE: only 2026-10-19..22.
- [x] live_snapshot copied (copy_live_snapshot.py) -> data/ohlcv/live_snapshot/{5m,1h,4h,1d}/, index.parquet. Final fetch content:
      4h 192 universe files last bar 2026-05-27 (EU median 179 bars from ~03-02; futures median 301 from ~03-17; US-index CFDs 120);
      1h Asia 27 files median 353 bars from ~02-26; 5m 114 files 2026-05-18 13:30 -> 05-22 19:50 (389 bars = 5 sessions).
      ROG.SW live 4h stops 2026-03-16, 1COV.DE stops 2025-12-22, NAS.OL 4h to 05-22 only.
- [x] 4h_from_1h (build_index.py): exact vs native for futures (local midnight) and all session exchanges except the LAST bucket of the day on .DE (6.4% exact) and .L (14.0%) -> closing auction.
- [x] clean replica (verify_cleaning.py): 4h 164/191 frames exact (SAP.DE removes exactly 04-17 07:00 & 05-19 11:00); excl. BEZ.L 303 mismatching of ~46.7k live bars (0.65%). Asian 1h: opening bar zero-volume -> removed live (kept 3-17% of days).
- [x] index.parquet (1227 rows) + notes/01_ohlcv_manifest.md written; loader work/P1_ohlcv/ohlcv_loader.py tested.
- [x] level check (verify_levels.py, advisor request): 636/659 intraday bot-cache frames have median close within 1 bp of our files;
      window-era frames (456; 144k common bars) 94.8% exact OHLC, 97.1% close within 1 bp. Post-May corporate actions (ours/bot):
      KLAC x0.1, CRWD x0.25, 8035.T x0.2, TIT.MI x10, HON x1.0488. 1d: adjusted close within 1 bp 201/343 frames (dividends re-base), close_raw 273/343.
- Note: build_universe.py imports src.utils.watchlist.load_validated_symbols -> safe_read_json takes a transient filelock
  (data/validated_watchlist.json.lock, created and removed by filelock). Nothing persisted; git status --porcelain empty.
- Final: manifest at notes/01_ohlcv_manifest.md; loader work/P1_ohlcv/ohlcv_loader.py; cleaning replica work/P1_ohlcv/live_clean.py.
