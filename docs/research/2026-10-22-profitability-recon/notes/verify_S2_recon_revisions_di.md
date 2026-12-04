# verify_S2_recon_revisions_di — adversarial data-integrity check: revisions / timestamp alignment / CFD VIX

Status: FINAL
Claim (S2_recon): revisions of settled bars and timestamp/timezone misalignment are negligible. On complete-bar frames today's
final bars reproduce the live score within 0.5 pts on 90-100% of rows (EU 92.5, FUT 89.7, ASIA 92.6, CFD 99.6). Noise floor
(complete_current) |gap|>=15 0.11%, flips 0.38%. Only 0.49% of rows one bar ahead, never more than one. All timestamps +00:00,
no DST shift. CFD VIX overlay working and replicated (live never == VIX z=0 variant).
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/di_revisions/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe"

## Log
1. Copied s2_analyze.py / s2_replay.py / s2_extra.py. In s2_analyze.py only the OUTPUT paths changed (OW = di_revisions/out);
   inputs = S2's out/rows.parquet (md5 a10f40f3...) and runs.parquet (md5 38b3ff9c...). Ran
   `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_analyze.py > out/analyze.txt` -> byte-IDENTICAL to S2's
   analyze.txt (diff empty). Sections D/F reproduce: EU 0.925 / FUT 0.897 / ASIA 0.926 / EM 0.945 / CFD 0.996 within 0.5;
   CFD VIX z=0 exact 0.000; ahead rows 3,341 / 686,267; complete-run lag quantiles p01 -116.5, p10 12.7 min.
   (Siblings already showed the replay itself is deterministic for sections A, C-G, so I did not re-run the 4-min replay.)
2. v1_checks.py (`-I v1_checks.py > out/v1_checks.txt`, reads S2 out/rows.parquet + runs.parquet + exports/signals.parquet):
   - COVERAGE of Section D (rows whose frame matched today's bars = run_type complete): ASIA 21.7%, EM 12.0%, FUT 22.8%,
     EU 57.0%, CFD 77.5%. Unidentified + close-match/ER-mismatch: ASIA 44.95% (15,021 rows), FUT 8.1% (28,087), CFD 3.8%,
     EU 0.7%. A run only enters D if today's final close == c_live (1e-6) AND today's last-11-close ER == logged ER (1e-7):
     D is conditioned on the last 11 closes being UNREVISED (selection on the outcome for close revisions).
   - Re-rated D (within 0.5): rows EU .925 FUT .897 ASIA .926 EM .945 CFD .996 | distinct symbol-runs EU .909 FUT .858
     ASIA .915 EM .936 CFD .787 (CFD run max over VIX day changes, tiny) | FUT weekday rows only .854 (weekend frozen frames
     inflate FUT). complete_current .931/.911/.954/.940/.996; complete_stale .859/.784/.781; complete_ahead EU .054 (426 rows,
     BEZ.L/SDR.L cached-frame fallback), FUT .741, ASIA .494. FUT is below the claimed 90-100% under every weighting.
   - ATR identity on complete frames (high/low are NOT used in the identification -> non-circular revision probe):
     complete_current rows c_atr == atr_rep (1e-6): EU 84.1%, FUT 27.5%, ASIA 77.2%, EM 10.9%, CFD 49.7%; within 1e-3:
     EU 98.2, FUT 68.4, ASIA 90.5, EM 63.4, CFD 98.0; within 1%: FUT 87.1%. Rows with non-exact ATR reproduce the score
     within 0.5 far less often (FUT 86.9% vs 97.9%; ASIA 76.3% vs 99.0%; EU 82.1% vs 94.6%).
     -> high/low (or bar-set) differences on the last ~15 settled bars are common for FUT/ASIA/EM even on matched frames.
   - VIX (CFD complete rows 62,535): |S_live - S_rep_vix0| never < 2 (median 9.51 pts; overlay+vol component moves the score
     6.7-10.4 pts p10-p90; z in 0.756..1.273). Implied live z (linear back-out) == as-of replicated z: median |dz| 0.0000,
     p90 0.0007 on the 29,218 non-exact rows; only 0.9% closer to the previous day's z. Non-exact |S_live-S_rep|: median
     1e-4, p99 0.13, max 2.84. -> VIX overlay working and replicated: CONFIRMED (stale-cache episodes negligible).
   - 'Never more than one bar ahead': identification search is capped at kf+1 (s2_replay.py lines 266/272/282: hi =
     min(kf+1, n-1)) and complete_ahead pos-k == 1 for all 3,341 rows -> true by construction; anything further ahead
     would be 'unidentified'. Complete runs with fetch BEFORE our bar end: 142/4,309 (100 by > 30 min, min -1,150 min),
     concentrated in futures (ZC/ZS/ZB/ZN/10Y/6J/6E/6S/SB...) at 18 and 20 UTC = CBOT/CME session close inside the bar
     -> replication end_eff misses intra-bar session ends for futures (clock artifact on our side, not live misalignment).
3. NON-CIRCULAR revision test, v2_snapshot_revisions.py (`-B v2_snapshot_revisions.py > out/v2_snapshot.txt`; detail
   v2b_detail.py > out/v2b_detail.txt). The bot's own final cached frames (OHLCV/live_snapshot, post-cleaning: 0 zero-volume
   rows in 10,717 1h cache rows; fetched 05-27 03:52 UTC (1h) / 14:26 UTC (4h)) minus the partial last row, vs today's bars
   over the same span (S2 recipe: _load + clean_bad_ticks), both scored with the production scorer (CFD VIX z fixed = 0 on
   both sides). No identification step. 227 frames (skipped: ROG.SW, 1COV.DE stale; BEZ.L, SDR.L 'today' = the cache).
   |S_cache - S_today| < 0.5:  ASIA 2/27 = 7.4% [0, 18.5] (symbol bootstrap) | EU 71.5% [63.9, 78.5] (144) | FUT 100% (43) |
   CFD 100% (10) | EM 100% (3).  >= 5 pts: ASIA 44.4% (12/27, max 27.0, median 3.2), EU 12.5% (18/144, max 13.3).
   |score| >= 45 eligibility flips: ASIA 2/27, EU 3/144.
   Mechanisms (v2b): ASIA - the bar SET differs on 27/27 frames: 70 bars the bot had are dropped by today's cleaning,
   66 of them because their volume is 0 TODAY but was non-zero at fetch (61 are the 00:00 UTC session-opening bar, incl.
   the CURRENT day's 05-27 00:00 bar on the frames checked: e.g. 7267.T vol 2,145,700 at fetch -> 0 today; score 14.8 vs
   41.8). Holding the bar set fixed (S_align) gives 88.9% within 0.5 -> the Asian gap is a volume revision that flips the
   cleaning, not price revisions. EU - same bar set (0.7% differ), but the MOST RECENT settled bar's volume differs on
   135/144 frames (position 0 = 05-27 07:00 bar, ended 11:00, fetched 14:26; e.g. ENI.MI 2,841,618 at fetch vs 1,791,424
   today) -> volume component moves the score (steps of ~12.08 / ~5.37 pts). Close revisions are rare (EU 0.012% of bars,
   FUT 0.79% of bars but none affecting the score on this snapshot).
4. v3_ext_ident.py (`-B v3_ext_ident.py > out/v3_ext_ident.txt`): S2's 1,358 unidentified + close_match_er_mismatch runs re-tested
   with a WIDER search (complete kf-60..kf+10, partial kf-30..kf+10) and, for 1h, with the current local day's opening bar put back.
   - ASIA (870 runs, 15,021 rows = 45% of Asian rows): S2 cleaning + wide search identifies 7.5% of runs; putting back the
     current-day opening bar identifies 97.2% of runs / 97.4% of rows, 96.9% within S2's own offset limits (partial 0: 472+,
     partial +1: 298, complete 0/+1: 74). -> the Asian 'unidentified' block is a REVISION effect (opening-bar volume), not noise.
   - FUT (410 runs, 28,087 rows): wide search identifies 8.3% (7.6% stale beyond S2's -15/-3 limits; 0.73% best match >= +2
     ahead); 91.7% (~26K rows, 7.5% of FUT rows) remain unexplained. EU/CFD/EM: 0 re-identified.
   - S2 Section D by fetch lag (distinct complete runs, within 0.5): EU 0-60 min after bar end 79.0% (518 runs) vs 240-960 min
     95.3% (1,876) / >960 89.4%; FUT 89.8 / 79.8 (60-240) / 83.1 / 96.6; CFD 40.5 / 72.7 / 95.1 / 93.4. 73% of complete rows
     were fetched >= 240 min after the bar ended -> D is dominated by frames whose bars were already final.
5. v6_asia_runvariant.py (all 1,755 Asian runs, S2's exact limits): live frame reproduced by BOTH bar sets 50.3% of runs
   (54.9% rows; ambiguous), ONLY with the current-day opening bar 48.1% (43.7% rows), ONLY with S2's cleaning 0.17% (3 runs),
   neither 1.5%. Where the hypotheses are distinguishable, 283:1 in favour of 'the bot HAD the opening bar'.
6. v5_asia_keepopen.py (impact): restoring the current-day opening bar moves S2's completed-bar benchmark for Asian rows by
   mean 8.10 pts (median 2.46; >= 5 on 34.9%; >= 15 on 15.0%). Live vs completed: |gap| >= 15 17.9% -> 5.5%; mean 9.09 -> 4.22;
   live-eligible not completed-eligible 11.7% -> 4.1%. (Applied to all rows; over-corrects the 21.7% S2-'complete' rows, whose
   gap rises 0.68 -> 2.42.) ENTRIES: all 19 Asian 'not-ok' entries qualify once the bar is restored (19 -> 0; S2's headline
   BHP.AX 05-12 01:04 live 99.7 vs S2 completed 42.1 -> 87.4). Run evidence for those 19: 6 keep_open_only (proven: 7267.T, WDS.AX x4 03:09, ANZ.AX), 8 both
   (ambiguous; S2's reading = a 4-min 01:00 stub with the opening bar absent; INFERENCE, not verified: Yahoo TSE/ASX delay makes
   that unlikely), 5 pre-window (no frame info, 04-21).
7. v4_tz.py: raw DB signals.timestamp 761,564/761,564 end '+00:00' (read-only SQL). zoneinfo: no UTC-offset change between
   2026-04-01 and 06-01 in Berlin/London/New York/Chicago/Tokyo/Hong Kong; Sydney only on 04-05 (before both windows) ->
   'no DST shift' is UNTESTABLE in this data (vacuous), not confirmed. '+00:00' is a format fact. Sibling di_rows: logged t
   is the save time 1-4.5 min after the fetch.

## Verdict: WEAKENED (refuted for Asian 1h revisions; VIX part confirmed; timestamp part holds but DST untestable)
- Reproduced exactly: s2_analyze.py re-run is byte-identical (D: EU .925 FUT .897 ASIA .926 EM .945 CFD .996; F: 3,341 ahead rows).
- FUT 89.7% is below the stated 90-100% (85.8% per distinct run, 85.4% weekday rows).
- D is selected on unrevised closes (identification requires today's last close + last-11-close ER to equal the live ones):
  it covers ASIA 21.7%, FUT 22.8%, EM 12.0%, EU 57.0%, CFD 77.5% of class rows.
- Non-circular test (bot's own cached frames vs today): ASIA 2/27 within 0.5, 12/27 >= 5 pts (max 27), 2 eligibility flips;
  EU 71.5% within 0.5, 12.5% >= 5 pts (max 13.3), 3/144 flips; FUT/CFD/EM 100%.
- Mechanisms: Asian current-day opening-bar volume non-zero at fetch, 0 today -> cleaning drops it (explains 97% of S2's
  unidentified Asian runs); EU most-recent-settled-bar volume revised (135/144 frames).
- Consequence for S2: the Asian completed-bar benchmark is biased (mean 8.1 pts); the 19 Asian 'not-ok' entries are
  revision artifacts (0 under the restored bar set); S2's Asian frame-type shares (unidentified 36%) are misattributed.
- 'Never more than one bar ahead' is true by construction (search capped at kf+1); with a wide search, >= +2 matches are rare
  (ASIA 0.34% of re-identified runs, FUT 3 runs) -> substantively OK. Complete runs fetched before our bar end (142/4,309)
  are futures session-close clock artifacts on the replication side.
- VIX: implied live z == as-of replicated z (median |dz| 0, p90 7e-4); z=0 variant never within 2 pts (median 9.5): CONFIRMED.

## Addendum (after review): restricted Asian impact + delay check (v7_asia_restricted.py > out/v7_asia_restricted.txt)
- Correction: of the 19 Asian not-ok entries, 6 are keep_open_only (proven), 8 'both' (ambiguous), 5 pre-window (assumed).
  Non-EU not-ok therefore falls from 36 to between 30 (proven only) and 17 (all); the money involved is only -45.34 (rate changes,
  P&L does not).
- Restricted to keep_open_only rows (43.7% of Asian rows, PROVEN the bot had the current-day opening bar): restoring it moves
  the completed-bar benchmark by mean 5.45 pts (median 3.11; >= 5 on 33.2%; >= 15 on 9.0%); live vs completed |gap| >= 15
  13.3% -> 5.8%, live-eligible-not-completed 11.6% -> 5.0%. 'both' rows (54.9%, ambiguous): shift mean 10.16, >= 15 on 19.9%;
  |gap| >= 15 21.5% -> 5.2%, flips 11.9% -> 3.3%.
- Delay check from the data: the 472 keep_open_only runs read as 'partial at kf' started 4.6-12.0 min (p5-p95; median 7.0)
  after the nominal end of the incomplete bar (100% within 0-25 min) -> a publication-delay pattern (same order as EU's ~7.8 min),
  which supports the keep-open reading of the 8 ambiguous 01:04 UTC entries (4 min after the opening bar ended). This also
  means S2's 'Asian ~5-min stub of the new bar' is, on those runs, an incomplete version of the bar that just ended.
- EU is NOT a selection problem (volume is not used in identification); D's EU figure is fair but weighted to old frames.
  The snapshot is one fetch moment (05-27 14:26), so its symbol-bootstrap CI overstates precision; cross-day support = lag
  table (79% within 0.5 at 0-60 min vs 95% at 240-960 min). Sibling: ~half of EU entries used yesterday's complete frame,
  so EU decision impact is probably small.
- FUT: no snapshot effect; ~7.5% of FUT rows (unidentified) remain unexplained and are not attributed.
- git -C <repo> status --porcelain: empty.
