# verify_T1_tech_score_staleness_stats — adversarial check (statistics lens) of T1 claim "4h live score frozen for up to one bar"

Status: DONE (verdict: WEAKENED)
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/stats_lens/
(T1 originals copied unchanged first: score_staleness_ORIG.py, yahoo_staleness_ORIG.py)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I

## Log
1. Re-ran `python -I score_staleness_ORIG.py` from my copy (2.7 s): output byte-identical to T1's score_staleness.out.txt
   (DHL.DE 96.5%/90.1%/243, SAP.DE 96.4%/91.7%/243, SAN.MC 96.6%/89.2%/243, MES-FUT 98.0%/63.5%/240, AAPL 0.7%/0.7%/5).
   REPRODUCED. (rerun_score_staleness_ORIG.txt)
2. Code path read (not my lens, but needed to design specs): batch scan path scanner.py l.~590-671 calls
   HybridFetcher.fetch_batch -> OHLCVCache.get(sym, interval) first (hybrid_fetcher.py l.389-397); get() returns the
   parquet if time.time()-st_mtime <= TTL_MAP[tf] (4h=14400 s, 1h=3600, 5m=300; ohlcv_cache.py l.21-27, 62-70).
   The batch path re-runs scorer.generate_signal(df) every scan (it does NOT read _signal_cache), so "re-scores each
   scan" is literally true but on an identical frame. The signal-level-cache alternative mechanism does not apply to
   this path (_signal_cache is only read in get_signal_smart).
   P1 manifest caveat: repo cache mtimes are not reliable fetch times (P1 §4.2: MES/ES=F final frame content ~11:50 UTC
   vs mtime 14:26 UTC) -> the "written 14:26 UTC, ends with 11:00 bar" evidence item is weak on its own.
3. stats_staleness.py (my script, sections A-E ran; F crashed on a ts-unit issue, fixed later) -> stats_staleness.out.txt
   Spec changes vs T1: equality on FRAME FINGERPRINT (score, stop, target, rr, components.signal_price/atr/er/volume_mult);
   consecutive = dt <= 6.5 min same day; ALL symbols by universe.parquet live_timeframe; full window 04-28..05-27.
   - Coincidental equality: score-equal-but-frame-different pairs = 0.0% for all 4 symbols -> score equality == same frame.
   - Claim week, consecutive spec: DHL 98.7%, SAP 99.0%, SAN 98.7%, MES-FUT 98.3% (T1 96-98% used non-consecutive pairs
     in the denominator). AAPL: only 2 consecutive (<=6.5 min) pairs in the week -> T1's AAPL "control" (138 rows) is
     computed over ~10-15 min gaps (5m class median same-day dt 9.35 min); valid direction, weak as stated.
   - Scan cadence is NOT 5 min for 4h names: median same-day dt 3.51 min (4h class), MES-FUT 2.86 min in the claim week.
   - Universe (all 200 4h symbols): unchanged 99.0% (day-cluster bootstrap CI 98.9-99.2%, 28 days, 587k pairs);
     per-symbol min 98.8%, max 100%. 1h (30 Asian/EM): 96.4% [96.0, 96.8] (prediction 1-s/T = 95.3%); 5m (114 US):
     11.9% [3.9, 25.1]. Dose-response matches pure TTL prediction 1 - s/T (4h pred 98.7% vs obs 99.0%).
   - Closed inter-refresh intervals: 1h median 61.3 min (756 runs, 100% in 55-70), 4h median 242.1 min (3,116 runs,
     87.2% in 230-255; all closed runs are futures/CFD), 5m median 5.8 min (10,529 runs). => TTL+scan-latency signature.
   - Effective N: EU 4h refreshes are ONE clock: all 541 intraday EU 4h frame changes in the claim week (144 symbols)
     fall within +-3 min of a DHL.DE change. DHL.DE had only 4 intraday (consecutive-scan) changes in the week, all
     ~11:06-11:09 UTC; 15 frame-runs total. So DHL/SAP/SAN = 1 observation x3; independent units ~ days (5) not pairs.
   - Falsification search: 244 4h runs span >255 min with live price moving; 226 contain internal gaps >30 min (bot
     down). Remainder includes Yahoo-side stale frames longer than one bar: RHM.DE 2026-05-11 and 05-12 frozen
     07:0x->15:3x (~510 min, 100+ rows, price moving), EUROB.AT frames carried across days. => "up to one bar" is
     not an upper bound for every symbol; a second staleness source (feed) exists.
   - Entry staleness (decisions ENTRY, as-of join): 4h n=175 entries / 98 unique (symbol, frame-run) events:
     median age 34.7 min (CI 32-42, symbol-day cluster bootstrap), p90 191 min, max 226-240; share >60 min 29.6%
     [20.9, 38.4]; >120 min 21.4%; <10 min 25.5%; 52/98 events in the open-refresh run. 1h median 30 min; 5m 0.4 min.
     => "up to 4 h" is a true upper bound but the typical 4h entry used a ~35-min-old frame.
4. eu_runs_probe.txt (inline probe): DHL.DE claim week = 3 frame-runs/day starting ~07:03-07:07, ~11:06-11:10,
   ~15:10-15:29 UTC; afternoon scan spacing ~14-16 min (why EU runs never count as "closed" under dt<=6.5).
   MES-FUT: refresh at 00:00, 03:54, 07:57, 12:01, 16:04, 20:05, 00:07 ... 17:03 -> phase drifts ~+3 min per cycle
   (TTL-from-mtime + scan latency; not bar-aligned).
5. Section F (stats_staleness.py, refresh_phase.csv): captured close = components.signal_price vs FINAL native 4h bars
   - EU open refresh (first row of day, n=2,678 runs): phase median 5 min after bar start; captured close == previous
     COMPLETED bar close (2 bp) in 80.8%; median distance 0.0 bp (vs 59 bp to the new bar's open = overnight gap).
     => ~81% of EU morning frames contain NO forming bar: they are yesterday's completed bars, frozen ~4 h.
   - EU intraday refresh (n=1,947): phase median 7 min (p10 6, p90 8); == prev completed close 10.7%.
   - futures intraday refresh (n=3,466): phase p10/med/p90 15/76/381 min; partial last bar at drifting phase.
6. entry_frame_type.py -> entry_frame_type.out.txt (uses refresh_phase.csv). volume_mult = vol[-1] / mean(vol[-21:-1]>0)
   on the scored _df (scanner.py l.906-916), i.e. it measures the LAST row.
   - EU midday refresh (~11:07 UTC, n=1,947): last-row volume_mult median 0.87 (p10 0.34) -> the last row is NOT a
     ~7-min stub of the 11:00 bar (would be ~0.03-0.1) but the 07:00 bar nearly complete (consistent with a ~10-15 min
     Yahoo delay); captured close == its final close only 10.7%. So midday frames = nearly-complete partial bar,
     frozen ~4 h; the 11:00-15:00 bar stays invisible until ~15:1x.
   - EU open refresh (n=2,678): vm median 0.54; 80.8% end on yesterday's completed bar (no forming bar at all).
   - 4h ENTRY events (98 unique / 175 entries): EU open-run with completed last bar 42 events (74 entries, 42%),
     age median 35 min, p90 104; EU open-run partial/other 9 (21); EU midday-run 26 (38), age median 73, p90 191;
     futures 21 (42), age median 39, p90 182. => ~42% of 4h entries used indicator values from COMPLETED bars only
     (stale by the morning session, but the same values a bar-close evaluation of yesterday's close would produce).

## Verdict: WEAKENED (core measurement confirmed and robust; consequence and control overstated)
Confirmed / stronger than stated:
- Re-run byte-identical. No coincidental equality for the 4 cited symbols in the claim week (score-equal-but-frame-different = 0.0%); universe-wide eq_score exceeds eq_frame by ~0.1 pp in 1h (96.4 vs 96.3) and 5m (12.0 vs 11.9), 4h equal at 3 dp.
- Universe-wide: all 200 4h symbols unchanged 99.0% of consecutive scans [98.9, 99.2] (day-cluster bootstrap),
  per-symbol min 98.8%; dose-response with TTL: 1h 96.4% / inter-refresh median 61.3 min (756 runs, 100% in 55-70);
  4h 242.1 min (3,116 runs, 87% in 230-255); 5m 11.9% / 5.8 min. MES-FUT refresh phase drifts ~+3 min/cycle.
  With the code path (fetch_batch reads OHLCVCache first; batch scan does not read _signal_cache) the TTL mechanism
  is effectively established, not merely "consistent with".
Overstated / fragile:
- Effective N: DHL/SAP/SAN are one EU batch-refresh clock (541/541 EU intraday changes within +-3 min of DHL's);
  claim week = ~15 frame-runs per EU symbol, not 375 independent pairs. The effect is large enough that this does
  not threaten the existence claim, but "4 symbols" is ~2 independent clocks (EU, MES).
- AAPL control: T1's 138 AAPL rows are mostly 10-15 min apart (2 pairs <=6.5 min in the week); like-for-like 5m
  class: 11.9% unchanged [3.9, 25.1]. Direction holds; 99.3% is not a same-spacing comparison.
- "Frozen up to one bar": TTL bound holds for the typical run, but feed-stale symbols exceed it (RHM.DE frozen whole
  sessions 05-11/05-12 ~510 min with price moving; EUROB.AT frames carried across days).
- "Live 4h entries therefore use indicator values from a partially formed bar captured up to 4 h earlier":
  median frame age at 4h entries 35 min [32, 42], 70% < 60 min, 21% > 120 min, max ~240; and 42% of 4h entries
  (74/175) used frames whose last row was yesterday's COMPLETED bar (no partial bar). The partial-bar statement
  fits EU midday runs (~94%-formed 07:00 bar) and futures (drifting-phase partial bar), ~58% of 4h entries.
- "Contradicts B1": only partially; the batch path DOES re-score every scan, on an identical cached frame.
- mtime evidence item (14:26 UTC): weak per P1 §4.2 (mtimes not reliable fetch times).

## Reproduce (all READ-ONLY; cwd = work dir above)
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I score_staleness_ORIG.py      (-> rerun_score_staleness_ORIG.txt)
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I stats_staleness.py > stats_staleness.out.txt   (~45 s; writes refresh_phase.csv)
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I entry_frame_type.py > entry_frame_type.out.txt  (~10 s)
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I eu_runs_probe.py > eu_runs_probe.txt   (DHL.DE / MES-FUT frame-runs 2026-05-18..22)
No sampling: all 761,564 signal rows, all 344 symbols, all 404 ENTRY decisions. Bootstrap B=2000, seed 12345.

## Addendum: entry robustness (entry_frame_type.py section 3, day-cluster bootstrap B=2000, seed 7)
- 7 of the 9 "EU open-run partial/other" events are ONE scan: the 2026-05-26 08:34 restart (19 entries, the 19 open
  positions at shutdown). 4h entries come from only 15 days (05-18 alone = 42 of 175 entries), so the CIs below
  cluster by DAY; the earlier symbol-day CIs were too narrow.
- All 4h entries (175 / 98 unique events, 15 days): completed-bar-frame share 42.3% [27.0, 55.2]; median frame age
  35 min [27, 43]; >60 min 30.9% [21.2, 40.6]; >120 min 21.7%.
- Excluding the 05-26 restart scan (156 / 91, 14 days): completed-bar share 47.4% (74/156) [36.6, 58.2]; median age
  37 min [34, 49]; >60 min 34.6% [27.7, 43.5]; >120 min 24.4%.
- Framing: the completed-bar frames are NOT a mitigation. They end on yesterday's 15:00 UTC stub bar, so they hold
  no information from today's session: information age = overnight + up to ~4 h, not 35 min. What is wrong in the
  claim is the mechanism wording ("partially formed bar"), not the severity. For these entries the live indicator
  values equal a bar-close frame of the prior session; live entry timing and price (tick at ~07:35+) differ from a
  next-bar-open fill.
- Scan cadence: the claim says "consecutive 5-min scans". Measured median same-day spacing is 3.5 min for the 4h
  class, 2.9 min for MES-FUT in the claim week and ~15 min for EU afternoons (13:30-15:30 UTC).
