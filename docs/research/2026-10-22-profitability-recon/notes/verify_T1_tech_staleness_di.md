# verify_T1_tech_staleness_di — adversarial check of T1 "4h score frozen for up to one bar" (data-integrity lens)

Status: IN PROGRESS
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/
(T1 scripts copied UNCHANGED first: score_staleness.py, yahoo_staleness.py)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script>

## Log
1. Re-ran `score_staleness.py` from my copy: output byte-for-byte the same numbers as T1 (96.5/96.4/96.6/98.0 %,
   price-moved 90.1/91.7/89.2/63.5 %, longest run 243/243/243/240 min, AAPL 0.7 %, 5 min). REPRODUCED.
2. Code read (HEAD 39e8faf; ohlcv_cache.py last changed 2026-04-17, hybrid_fetcher 2026-04-17, scanner 2026-05-13 ->
   same code as during 2026-05-18..22): OHLCVCache.get returns the parquet frame while time.time()-st_mtime <= TTL
   (4h = 14,400 s; ohlcv_cache.py l.21-27, 62-86); fetch_batch serves cached frames first (hybrid_fetcher l.390-397);
   scan path re-runs scorer.generate_signal(df) EVERY scan on that frame (scanner l.637-650) - no signal-level cache in
   this path (get_signal_smart's _signal_cache with TTL 2x30 s is a different path); signal["price"] is overwritten with
   the live tick (scanner l.669-671); save_signals logs timestamp = save time (signal dict has no "timestamp" key ->
   now_iso, state_manager l.1210/1245). Rows are only logged when score != 0, geometry valid at live tick, sizeable.
3. v1_integrity.py (same 5 symbols, same week, same UTC windows):
   - tz: 0 rows in signals with timestamp not ending +00:00; windows 07:05-15:25 UTC = XETRA/BME hours (CEST). OK.
   - duplicates per (symbol,timestamp) and per (symbol,minute): 0 for all 5 symbols.
   - EU symbols: only 14 distinct scores per symbol in the whole week (~3 snapshots/day).
   - gap distribution: EU median 5.4 min but 11-13 % of same-day pairs > 10 min; MES-FUT median 2.9 min;
     AAPL median 12.2 min, only 1/133 pairs <= 6 min -> AAPL "control" is NOT consecutive 5-min scans.
   - restricted to TRUE consecutive scans (same day, gap <= 6 min): score identical 99.3 % (DHL/SAP/SAN), 98.3 % MES;
     whenever score identical, signal_price (= df last-row close) also identical 100 %; whenever score changed,
     signal_price changed 100 % -> frozen DATA FRAME, not score quantisation.
   - run lengths with runs broken at gaps > 10 min: EU max 201 min (median 39-147), MES-FUT max 239 min; T1's 240-243
     uses any same-day gap.
4. v2_population.py (signals.parquet = whole table, 761,564 rows, 8,075 scan timestamps, 0 dup (symbol,timestamp)).
   Adjacency = consecutive GLOBAL scan index (each save_signals writes one timestamp), no gap threshold.
   - 4h (200 symbols, 648,739 adjacent pairs): (score,stop,target) identical 98.5 % pooled, per-symbol median 98.0 %,
     min 97.9 %; price moved 53.9 % (EU 85.4 %, futures 41.9 %, CFD proxies 18.2 %).
   - DOSE-RESPONSE vs TTL_MAP: run length of identical frame (adjacent scans) median 5 min (5m, TTL 300 s),
     57 min (1h, TTL 3600 s), 237 min (4h, TTL 14,400 s; p75 239, p90 242). 5m identical 2.8 %, 1h 95.8 %.
     => mechanism = OHLCV disk-cache TTL is better than "consistent with" (code path + per-TF run lengths).
   - T1 symbols full window, adjacent pairs: DHL 98.1 %, SAP 97.9 %, SAN 97.9 %, MES 98.6 %; AAPL/NVDA/MSFT 2.6 %.
   - 4h runs > 245 min (1,080/12,684) are weekends/closed sessions (FESX, US CFDs): no new data, not staleness.
5. v3_lastrow.py: WHAT is the frozen frame's last row? signal_price (= df.iloc[-1].close, unified_scorer l.600/655)
   of each snapshot vs FINAL native Yahoo 4h bars (recon/data/ohlcv/4h). 12,090 snapshots (EU 6,843, fut 5,247).
   - EU snapshots in the 07:00 UTC bin (n=2,387, median 4.7 min after open): 90.4 % signal_price == previous
     session's final 15:00 bar close (rel < 1e-6) -> frame ends with a COMPLETED bar, no forming bar.
   - EU 11:00 bin (n=2,246, 6.6 min after): 82 % "inside current bin range", 7.5 % == prev close; 15:00 bin
     (n=2,112, 14.6 min after): 62 % inside, 14 % == prev, 20 % other.
   - futures: 77.5 % inside current bin (partial), refresh phase drifts through the bin (TTL from mtime).
6. v5_partial_how.py (volume back-out: vol_last = volume_mult x mean(20 prior final bars), scanner l.906-913;
   + final 1h-bar range locator):
   - EU morning EQ_PREV: backed-out last-row volume / final volume of prior 15:00 bar = 1.000 (p25 1.000, p75 1.000);
     .DE n=521 p10 1.000 p90 1.066, volume_mult 1.54 (closing auction). => last row IS the completed closing bar.
   - EU 11:00-bin: price locator 'only older hour' 12.3 % vs 'only current hour' 0.4 % (69 % ambiguous) -> the
     frame's last price mostly PREDATES 11:00 (data lag); volume ratios inconsistent with a minutes-old 11:00 bar
     (frac_cur median 0.78) and > 1 vs the 07:00 bar (1.41; yfinance live-row merge adds volume, utils.py l.718).
   - EU 15:00-bin: last row = 11:00 bar at ~0.94-0.98 of final volume (not the 15:00 stub) in most cases.
7. v4_rows_entries.py: row-weighted, EU scan rows 07-10 UTC served by completed-bar frames 91-94 %; 11-14 UTC
   partial 76-83 %. 4h ENTRIES in DB window matched to a logged row <= 15 min before: 218 (EU 158 / 120 clusters,
   futures 60 / 48). EU clusters: EQ_PREV (completed prior close) 74/120 = 61.7 %, day-bootstrap 95 % CI
   [54.1, 71.7] % (14 days, v7_entry_ci.py); IN_CUR 43, OTHER 2, EQ_CUR 1. All 74 come from 07:00-bin frames;
   no EU entry used a 15:00-bin frame. Futures: IN_CUR 39/48, EQ_PREV 6/48 = 12.5 % [2.4, 21.7].
   Frame age at entry: EU median 45 min, p90 201, max 242; futures median 33, p90 182, max 240.
8. v6_examples.py: DHL.DE 05-19 07:03 signal_price 47.259998 == final 05-18 15:00 close 47.259998 (vol_mult 1.79);
   05-19 11:07 signal_price 47.43 == final 05-19 07:00 close. Repo cache DHL.DE_4h.parquet mtime 2026-05-27
   14:26:21 UTC, last row 11:00 bar V 29,823 = 9.7 % of final 307,359 and its 07:00 row V 625,386 = 1.13x final
   -> content = a fetch ~3 h before the mtime (01 manifest caveat holds); the mtime is not the fetch time.
9. B1 wording: notes/B1_fidelity.md does NOT contain "re-scores the forming bar each scan"; it says
   "score/stop/target stay anchored to the snapshot taken ~3.5 min after the bin opened (cache TTL 4h ...)" and
   "live every scan". So B1 and T1 agree on the freeze; the morning data contradict BOTH on the frame content.

## Verdict: WEAKENED
EFFECT confirmed and stronger than stated (98 % of adjacent scans, all 200 4h symbols, TTL dose-response).
OVERSTATED: "Live 4h entries use indicator values from a partially formed bar ... no bar-close backtest
reproduces". For EU stocks (72 % of matched 4h entries) ~62 % of entry clusters used a frame ending exactly in the
prior session's completed bar (score = a bar-close score, reproducible by a bar-close backtest; the live/backtest
gap there is EXECUTION TIMING: decision from t-1 close, filled up to ~4 h into the next session); the remaining EU
frames carry the just-closing bin nearly complete (data lag), not a minutes-old new bin. The claim fits futures
(81 % partial, drifting phase, newly closed bar invisible up to ~4 h). AAPL control rows are ~12 min apart
(1/133 pairs <= 6 min) but the 114-symbol 5m population (2.8 % identical) supports it.

## Refinements after review
- B1 "contradiction" is a reading error, not a factual conflict: the scan path DOES call generate_signal(df) every
  scan (scanner l.637-650, no signal cache there), so "re-scores each scan" is literally true; the INPUT frame is
  frozen by the OHLCV TTL. Both statements hold. (Only B1's notes file was checked; the phrase may come from B1's
  structured return.)
- Strength of counter-evidence: STRONG only for EU frames refreshed at 07:0x UTC (exact prior 15:00 close AND
  backed-out volume ratio exactly 1.000). The 11:00/15:00-bin frames are AMBIGUOUS: 'inside current-bin range' is not
  diagnostic (adjacent bins overlap), volume ratios fit neither a minutes-old new bin (0.78) nor a clean completed
  previous bin (1.41); the price locator leans to "price predates bin start" but do not assert it.
- Possible cause of the 07:0x result (consistent, NOT proven): final Yahoo 1h 07:00 bar for DHL.DE 05-19 has
  volume 0, and _clean_bad_ticks drops zero-volume bars when < 30 % of the window; and/or Yahoo feed lag at the open.
- Coverage: 245 4h entries inside the DB signal window, 218 matched to a logged row <= 15 min before entry
  (27 unmatched, excluded); 4h CFD symbols had 0 trades.
- Typical vs maximum age: frame age at entry median 45 min (EU) / 33 min (futures); "up to 4 h" is the max (242/240).
- 14:26 mtime example is not a fetch time (content ~3 h older) but this does not threaten the TTL mechanism:
  population run lengths cluster at the TTL (4h 237, 1h 57, 5m 5 min medians).
