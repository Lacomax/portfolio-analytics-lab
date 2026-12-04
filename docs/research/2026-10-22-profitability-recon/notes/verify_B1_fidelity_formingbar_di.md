# verify_B1_fidelity_formingbar_di — adversarial check of B1 forming-bar / live-vs-completed score claim (data-integrity lens)

Status: FINAL — verdict WEAKENED (re-ran everything; code facts + headline numbers reproduce exactly, magnitudes are a pairing artifact)
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/forming_bar_di/
(B1 scripts copied UNCHANGED before anything else: forming_bar_score.py, entry_timing_and_divergence.py, forming_bar_volume.py,
forming_bar_pairs.csv -> also kept as forming_bar_pairs_ORIG.csv)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe"

## Log
1. Re-ran `python forming_bar_score.py 40` from my copy (114 s): symbols=40 pairs=2118, lag median 3.5 / p90 13.1 min,
   corr 0.949, |diff| median 2.8 p75 12.2 p90 25.0, live-eligible 413, live_only 50 -> 12.1%, CI [8.5%, 16.5%].
   Output CSV byte-identical to B1's (cmp). REPRODUCED. (rerun_forming_bar_score_40.txt)
2. Re-ran `python -I forming_bar_volume.py`: per-symbol ratio 0.82x, 95% CI [0.73, 0.91] (claim said 0.73-0.90: rounding /
   bootstrap noise), n_symbols 146; live median 0.78 vs completed 0.82. REPRODUCED. (rerun_forming_bar_volume.txt)
   DATA-INTEGRITY FLAW: its dedup key includes `price`, which is the LIVE TICK (scanner l.669-671 overwrites signal["price"]),
   so 192,920 of 224,644 rows survive as "distinct refresh events": the same 4h-cached snapshot is counted once per scan.
3. Code: 4h df is cached on disk with a 4h TTL relative to file mtime (ohlcv_cache.py l.21-27, hybrid_fetcher fetch_batch
   l.389-397); refresh happens at first scan after expiry, so snapshot timing is aligned to bins only "by accident"
   (07:0x open fetch -> 11:0x -> 15:0x). Scorer price = last-row close (unified_scorer l.600, 655) and stop/target/rr are
   logged, so the live df's last-row close can be backed out exactly: price = (target + rr*stop)/(1+rr) (l.97-113).
4. Bin alignment: live 4h cache UTC bins 07/11/15 (CEST, from 03-29) and 08/12/16 (CET, before); 15:00 bin is a 30-min bin
   (15:00-15:30 UTC close). Backtest cache production_v2_ohlcv.pkl (fetched 2026-05-06 10:12 UTC, 142 EU 4h symbols,
   from 2025-10-28) matches the live cache on 99.3% of overlapping bars (close and volume exact); the 1 mismatch per
   symbol is its own forming last bar -> revisions of SETTLED bars between the 05-06 and 05-27 fetches are ~nil
   (peek_btcache.py). Real-time-vs-settled differences of the live last row are NOT testable this way (see item 11).
5. Volume evidence RE-SPECIFIED (forming_bar_volume_dedup.py = B1 script with ONE change: dedup key = (score, stop, target,
   volume_mult), live tick excluded). 224,644 rows -> 7,323 distinct snapshots (B1 counted 192,920). Per-symbol ratio
   live/completed median = 0.94x, 95% CI [0.86, 1.03] (n=146) vs B1's 0.82x [0.73, 0.91]. Live median 0.83 vs completed 0.82.
   => the "0.82x" evidence item is an artifact of counting each 4h snapshot once per 5-min scan; after dedup the cited
   deficit is not significant. This only shows B1's 0.82x does not hold; it is NOT positive evidence that the last row is
   complete (completed side = Oct-May backtest cache, different period and bin mix). Per-pair vm_ratio (items 9/11) is the
   real evidence. (forming_bar_volume_dedup.txt)
6. Cadence claim: backtest_production_v2 run_unified -> _precompute_symbol_data(sym, interval, df, vix_daily=...) with
   default signal_every_n=6 (l.392-446, call sites l.869/879); CPCV default 6 too (cpcv_parameter_optimizer l.164,
   cpcv_multi_portfolio --signal-every-n default 6 l.1431-1433). CONFIRMED. But B1's report gloss "1 opportunity/symbol/24 h
   on 4h" is WRONG for EU: EU 4h has 2.97 bars/day -> one scored bar per 2.0 trading days, and because 6 is a multiple of
   3 the scored bar is mostly the SAME bin of the day (per-symbol share of the most-scored bin: median 75%, min 55%;
   pooled bin mix 38/25/37% first/second/closing). (every6_phase.py -> every6_phase.txt)
7. Re-ran entry_timing_and_divergence.py (my copy): (a) 33.5% / 58.6% / 20.8% REPRODUCED; (b) 249 EU entries, median 50 min
   into bin, 92% > 30 min. (rerun_entry_timing.txt)
8. PAIRING / TIME-WINDOW FLAW (fb_di_check.py 40 -> fb_di_pairs_40.csv; fb_di_analyze.py 40 -> fb_di_analyze_40.txt).
   B1 pairs bar k with the FIRST logged live row inside bar k+1 (~3.5 min after open). Because the 4h df is cached with a TTL
   counted from file mtime (fetched ~3-7 min after each bin opens), that first row is, for 1,133/2,118 pairs (53.5%), still the
   PREVIOUS bin's snapshot (snapshot start median -229 min vs open(k+1)). Backing out the live last-row close exactly from
   stop/target/rr: hour_k=07 bars -> 542/673 have last row == close[k-1] exactly (snapshot fetched at 07:0x, before Yahoo had
   today's 07:00 bin) => live score = S(bars<=k-1) compared with S(bars<=k): a ONE-BAR misalignment, not a forming bar.
   Divergence is concentrated there: stale pairs ident 2.6%, >=15 pts 37.2%, flip 17.6%; fresh pairs ident 69.0%, >=15 1.8%,
   flip 4.1% [1.6, 6.9].
   History start (B1 window from 2026-03-02 vs live-like trailing 60 trading days spliced from the backtest cache):
   |s_comp - s_long| identical 91.0%, median 0.01, p90 0.3, >=15 0.0% -> immaterial. When the live last row IS complete bar
   k (exact close and volume_mult; 663/707 of the overnight 15:00-bin cases) live == completed-bar score in 99.4% vs s_long
   (90.6% vs B1 window): scorer+config reproduce live exactly when data match.
9. FIRST-FRESH-SNAPSHOT pairing (fb_fresh_pairing.py 40 -> fb_fresh_pairing_40.txt): the snapshot the bot traded on for the
   rest of bar k+1 (fresh lag median 6.6 min, p90 19.6; 2,039/2,118 pairs have one): corr 0.995, identical 50.4% [48.0, 52.9],
   within 5 pts 85.7%, >=15 pts 1.9% [1.3, 2.7], live-eligible-not-completed 20/410 = 4.9% [2.6, 7.6], completed-eligible-
   not-live 30/420 = 7.1% [4.5, 10.1] (symbol-cluster bootstrap, 40 clusters). By bin: hour 07 flip 6.7%, 11 4.9%, 15 3.0%.
   Last row of fresh snapshots: complete bar k 670 (overnight case), only 21 == close[k-1], "other" 1,199. The pooled
   "other" vm_ratio median 0.973 MIXES two regimes (item 11): hour-11 refreshes ~0.95 (looks like a nearly complete bar k,
   consistent with a delayed feed) and hour-07 refreshes ~1.40 (unresolved). The close-vs-open[k+1] distance carries no
   information (EU bins are contiguous, close[k] ~ open[k+1]) and is not used. "other" share is ~0.56-0.69 for every
   suffix (no .L/GBp anomaly).
10. Live entries (entry_snapshot_state.py): 129 EU entries inside the signals window; 99.2% were made on a FRESH snapshot
   (1 stale); entry signal_score == in-effect snapshot score in 100% -> B1's stale pairs describe states that ~never traded.
11. Fresh "other" last rows split by volume ratio (fresh_other_vm.txt): hour 11 bins (refresh ~15:05) vm_ratio median 0.946,
   82.7% in 0.8-1.05 -> bar k nearly complete (delayed feed); hour 07 bins (refresh ~11:06) vm_ratio median 1.40 (72.5% > 1.2):
   last-row identity NOT resolvable from the logs (price within ~0.1% of close[k]; volume field inconsistent with a partial
   bar k or a short stub). Stub-like rows (vm_ratio < 0.5) = 136/2,039 fresh pairs (6.7%): THIS is where a genuine partial-bar
   effect shows (>=15 pts 17.6%); elsewhere >=15 pts is 1.3-1.5%. Cause therefore still only partly isolated (as B1 said).
12. Counterfactual of a naive df.iloc[:-1] (drop_last_row_counterfactual.txt): on 628 overnight decisions where the fresh live
   last row IS the complete bar k, as-is live == completed (>=15 pts 0.0%, long-eligibility mismatch 1/628); dropping the last
   row would score bars<=k-1: >=15 pts 29.0%, mismatches 62/628. => for this overnight third (only), a blanket "drop the
   forming bar" change (v3.141 Tier-2 list) would REDUCE fidelity. Intraday two-thirds: ambiguous, not generalised.
13. Robustness, ALL 136 EU symbols (fb_di_check_fast.py 136 fast -> fb_di_pairs_136.csv; fb_fresh_pairing.py 136 ->
   fb_fresh_pairing_136.txt; b1spec_136.txt): B1 spec: 7,088 pairs, corr 0.954, identical 34.0%, >=15 pts 20.1%, live-only flip
   135/1,295 = 10.4% [8.8, 12.3], completed-only 218/1,378 = 15.8%; stale first-row share 53.5%.
   First-fresh-snapshot pairing (6,822 decisions; 266 bins had no fresh snapshot before close): corr 0.994, identical 50.8%
   [49.3, 52.2], within 5 pts 86.4%, >=15 pts 2.3% [1.9, 2.8], live-only flip 41/1,274 = 3.2% [2.2, 4.4], completed-only
   69/1,302 = 5.3% [4.0, 6.8]. Same decisions under B1's first-row pairing: identical 35.1%, >=15 19.8%, flip 10.2%.
   Complete-bar-k last rows (2,248, overnight case): >=15 0.2%, flip 1/377. 'other' (4,011): >=15 3.7%, flip 4.7%.

## Verdict: WEAKENED
- CONFIRMED (code): scanner.py l.637-650 scores the fetched df with no last-bar drop; ohlcv_cache TTL 4h=14400 s; backtest
  scores every 6th bar (backtest_production_v2 l.392-446 default, call sites l.869/879; CPCV default 6).
- REPRODUCED exactly (numbers): corr 0.949, 33.5% identical, 20.8% >=15, 12.1% [8.5, 16.5] on B1's 40-symbol sample.
- BUT the magnitude is mostly a time-window/pairing artifact: B1 pairs bar k with the first logged row inside bar k+1, which in
  53.5% of pairs is still the PREVIOUS bin's cached snapshot (4h TTL counted from file mtime; refresh lands ~3-7 min after bin
  open). For 07:00 bins 542/673 of those have last row == close[k-1] exactly -> one-bar misalignment. 99.2% of the 129 EU
  entries in the signals window were made on FRESH snapshots, so the stale states essentially never traded.
- On the snapshot the bot actually traded on (first fresh snapshot in bar k+1): >=15 pts 2.3% [1.9, 2.8] (not 20.8%),
  live-only eligibility 3.2% [2.2, 4.4] (not 12.1%), completed-only 5.3% (136 symbols).
- Volume evidence (0.82x, CI 0.73-0.90/0.91) is a duplicate-counting artifact (dedup key included the live tick): proper
  snapshot dedup gives 0.94x [0.86, 1.03], not significant.
- Settled-bar revisions ~nil (99.3% exact agreement between the 05-06 and 05-27 Yahoo fetches); real-time vs settled is not
  testable from logs. History start immaterial (|s_comp - s_long| identical 91%, >=15 0%). The residual cause is only PARTLY
  isolated: stub-like last rows (vm_ratio < 0.5, ~7% of fresh decisions) carry most of the residual >=15-pt gaps; hour-11
  refreshes look like a nearly complete bar k (delayed feed); hour-07 refreshes (vm_ratio ~1.40) remain unexplained.
- Scoped to the overnight third only (628 decisions, 40 symbols): there the live last row IS the complete bar k, so the
  forming-bar premise is false and a blanket df.iloc[:-1] would raise >=15-pt gaps from 0.0% to 29.0% and eligibility
  mismatches from 1/628 to 62/628. For the intraday two-thirds the evidence is ambiguous: do not generalise. (Observation,
  not a fix design: any drop rule would have to know whether the last row is settled.)
- Disclosures: 266/7,088 decisions (3.8%) never got a fresh snapshot before the close and are excluded from the fresh pairing
  (the bot ran on the stale snapshot for those whole bins; at most 1 of 129 entries happened in a stale state, so this bounds
  rather than biases the result). The 129 entries are spread over 5 portfolios sharing one scanner (clustered), so 99.2% is
  directional, not a precise rate.
- Cadence gloss in B1's report ("1 opportunity/symbol/24 h on 4h") is wrong for EU: one scored bar per 2.0 trading days,
  phase-locked to mostly one bin of the day (median 75% of a symbol's scored bars fall in one bin).
- B1's own conclusion "second-order next to gaps 1-4" is strengthened.

## Reproduce (all from the work dir above; tradebot python)
python forming_bar_score.py 40                  (B1 original, unchanged; output byte-identical CSV)
python -I forming_bar_volume.py                  (B1 original) ; python -I forming_bar_volume_dedup.py (1-line dedup fix)
python -I entry_timing_and_divergence.py         (B1 original)
python fb_di_check.py 40 ; python -I fb_di_analyze.py 40 ; python -I fb_fresh_pairing.py 40
python fb_di_check_fast.py 136 fast ; python -I fb_fresh_pairing.py 136   (all EU symbols with cache + live signals)
python -I entry_snapshot_state.py ; python -I every6_phase.py ; python -I peek_btcache.py ; python -I peek_bins.py
python -I fresh_other_vm.py ; python -I drop_last_row_counterfactual.py ; python -I b1spec_136.py  (saved after first inline run; outputs re-checked identical)
Sampling: B1 sample = first 40 of 136 EU symbols alphabetically (suffixes .DE/.PA/.L/.AS/.MC/.MI/.SW/.CO/.ST); full run = 136.
Live window 2026-04-28..05-27 only; live side is selected (signals logged only if score != 0 and they pass validate/STALE_GEOM/UNSIZEABLE).
