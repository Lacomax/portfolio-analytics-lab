# S2_recon — forming-bar / data-fidelity, measured directly (1h + 4h symbols)

Status: FINAL (see the Conclusion section)
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/S2_recon/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe"

## Design (fixed before looking at results)
- Population: every `signals` row whose symbol is 1h or 4h live (universe.parquet): 687,614 rows (4h 652,237 / 200 symbols; 1h 35,377 / 30 symbols), 2026-04-28 17:22 -> 05-27 04:47 UTC. 5m (73,950 rows, 121 symbols incl. 7 EM ADRs) out of scope: no Yahoo 5m before 2026-07-30.
- S_live = logged `score`. S_comp(t) = production scorer (scanner._get_scorer_for_symbol replica: CfdIndexScorer for cfd, UnifiedSignalScorer.from_params(TradingConfig.get_indicator_params(market)) otherwise) on ONLY bars completed at the logged timestamp t, using the shared native Yahoo bars (OHLCV/4h, OHLCV/1h), live-like window (last 60 local session dates of bars started before t), then the live cleaning replica (live_clean.clean_bad_ticks).
- Bar completion: end_eff = min(start+interval, end of last 1h bar inside the 4h bucket, exchange session close + 10 min) (handles Xetra/LSE/index stubs and Friday futures close).
- CFD VIX overlay: live `_get_vix_zscore()` fetched daily ^VIX with yfinance end=today(UTC) (exclusive) -> replicated from OHLCV/benchmarks ^VIX 1d, closes dated < UTC date(t), 63-bar z, clip +-3, negated. yfinance blocked in-process (sys.modules['yfinance']=None) so nothing can hit the network.
- Price factors after the window (P1 verify_levels.csv): TIT.MI 4h /10, 8035.T 1h x5 (volume inverse).
- Frame identification per snapshot run (run = consecutive rows with identical score/stop/target): live last-row close c_live backed out exactly = (target + rr*stop)/(1+rr) (cross-checked vs components.signal_price), tested against hypotheses using the production ER (scanner.calculate_efficiency_ratio, last 11 closes) logged in components:
  H_complete(j): live frame ends with FINAL bar j (close match 1e-6 + ER match 1e-7);
  H_partial(p): live frame = final bars < p + one partial row with close c_live (ER match).
- Decomposition per row: total = S_live - S_comp(t); partial-bar effect = S_live - S_fin(p) (same bar set, final version of bar p); staleness = S_fin(p) or S_rep(j) - S_comp(t); replication/revision = S_live - S_rep(j) on complete frames.
- Entry eligibility (authoritative gate, entry_filters._common_entry_checks): quality in {EXCELLENT, GOOD} and |score - VIX penalty| >= 45 (CON/HYB/SMT/CVR) or 40 (MAX, entry_stock for all non-crypto), direction-aware.
- CIs: cluster bootstrap by UTC day (EU 4h refresh is one clock) and by symbol; report the wider.

## Log
1. Code facts re-read (HEAD 39e8faf): logged `signals.score` = scorer.generate_signal(df).score on the batch-fetched frame (scanner.py:649-650), `timestamp` = save time at scan end (state_manager.save_signals: sig dict has no timestamp -> now_iso), `price` = live tick, components.signal_price = last-row close. Scorer inputs = (df, symbol) only, except CfdIndexScorer which adds a daily ^VIX z-score fetched by yfinance (end=today UTC, exclusive; cfd_scorer._get_vix_zscore). No scorer/indicator code change after 2026-04-20 (Task #7 refactor, claimed bit-identical); config changes after 04-20 did not touch indicators/scoring.
2. Smoke test (6 symbols): backed-out c_live == components.signal_price to 2e-16. Window calibration: EU 4h and CFD windows reproduce the bot's own 05-27 frames exactly (60 sessions); futures do NOT (Yahoo '60d' = 50-58 NY dates for futures) -> window length calibrated per symbol = number of local dates in the bot's final cached frame. CFD VIX: live matches the as-of ^VIX replication (S_live == S_rep exact 92% IBAU200, 57% IBDE40) and never the VIX=0 variant (0%) -> the live VIX overlay was working and is replicated.
3. ROG.SW (rog_check.py): Yahoo has no ROG.SW data now; live scored ONE frozen frame ending 2026-03-16 16:00 UTC (54 bars) for 1,347 rows 04-29 -> 05-19 (c_live and live tick both constant 322.30; score -64.0..-64.5 STRONG_SHORT EXCELLENT; logging stops 05-19 when the shrinking 60-session window fell below 50 bars). 0 trades on ROG.SW. Pure misaligned-data case, 0.2% of 1h/4h rows, no P&L impact.
4. Full replay (s2_replay.py 4 -> out/rows.parquet, runs.parquet, trades_comp.parquet; 276 s, 17,095 scorer calls): 686,267 rows (all 1h/4h rows except ROG.SW's 1,347), 229 symbols, 28 days, 14,695 snapshot runs, 551 trade entries. BEZ.L/SDR.L scored from the bot's own cached frame (Yahoo lost their history); TIT.MI /10, 8035.T x5. VIX >= 25 never occurred (equity_5min.vix is NULL; ^VIX daily 15.61-21.58 low-high 04-10..05-28), so the VIX score penalty never applied.
5. Analysis (s2_analyze.py -> out/analyze.txt; s2_extra.py -> out/extra.txt). Bootstrap B=1000 (rows) / 4000 (entries), seeds 12345 / 7.

## Results

### A. Row level, full population (686,267 rows; row-weighted = scan-time-weighted)
| class | rows | Pearson [day CI] | mean / median abs diff | abs diff >= 15 [day CI] | sign agree | live-eligible(45) not eligible on completed [day CI] | completed-eligible not live |
|---|---|---|---|---|---|---|---|
| ALL 1h+4h | 686,267 | 0.978 [0.974, 0.981] | 4.27 / 0.76 | 7.6% [6.5, 8.7] | 96.0% | 7.1% [5.6, 8.9] | 8.9% [7.4, 10.5] |
| EU 4h | 224,803 | 0.994 [0.992, 0.996] | 1.90 / 0.03 | 2.1% [1.5, 2.9] | 98.5% | 2.6% [1.8, 3.7] | 2.9% |
| FUT 4h (incl. MET) | 345,436 | 0.970 [0.964, 0.976] | 6.04 / 2.61 | 11.3% [8.8, 13.8] | 94.4% | 10.1% [7.3, 13.0] | 13.0% |
| ASIA 1h | 33,413 | 0.942 [0.922, 0.957] | 9.09 / 3.14 | 17.9% [15.1, 20.6] | 93.0% | 11.7% [9.3, 14.8] | 12.1% |
| EM 1h (BMA, GGAL, MTN) | 1,964 | 0.954 | 8.06 / 5.06 | 18.4% | 92.9% | 12.1% | 23.0% |
| CFD 4h | 80,651 | 0.914 | 1.17 / 0.00 | 2.3% | 97.3% | never eligible (CFD scores never pass the gate) | - |
Threshold 40 (MAX) gives the same picture: 6.6% / 7.9% overall. Symbol-cluster CIs are similar or narrower.

### B. Stratified sample (as instructed)
20,000 rows, 32 strata = class x live-score bucket (<=-40, -40..-15, -15..15, 15..40, 40..45, 45..60, >=60), equal allocation capped by availability, seed 12345; strata and weights in out/sample_strata.csv. Unweighted: Pearson 0.968 [0.962, 0.974], abs diff >= 15 10.9%, sign agreement 96.5%, live-eligible not completed-eligible 9.2% [7.9, 10.7], completed-eligible not live 13.7% [11.9, 15.6]. By live bucket: 45..60 -> 13.7% of live-eligible rows fail on completed bars, >=60 -> 3.4%, <=-40 -> 10.5%; 27% of 40..45 rows would have qualified on completed bars.

### C. What the live frame was (exact identification; runs.parquet)
Rows by frame type, share of class rows:
- complete_current (live frame = completed bars at t): ALL 38.3% (EU 54.7, FUT 20.5, ASIA 19.4, EM 9.3, CFD 77.5)
- partial_forming (last row = bar still forming at t): 18.5% (EU 4.6, FUT 29.0, ASIA 27.9, EM 51.0, CFD 7.5)
- partial_completed_since (last row = incomplete version of a bar that had completed by t): 34.2% (EU 37.7, FUT 40.1, ASIA 5.5, EM 36.0, CFD 11.2)
- complete_stale 1.5%; ahead-by-one (forming bar whose close already equalled its final close) 0.5%; unidentified 5.5% (ASIA 36.4%); close-match/ER-mismatch 1.5% (ASIA 8.5%).
=> Incomplete last bar (partial_forming + partial_completed_since + ahead): EU 42%, FUT 70%, ASIA 34%, EM 87%, CFD 19% of class scan-time; pooled 53% is row-weighted and includes frozen weekend futures rows.
Per-type gaps (mean abs diff / >= 15 pts / live-eligible flips): complete_current 0.23 / 0.11% / 0.38% (= replication noise floor); partial_forming 9.16 / 18.3% / 14.3%; partial_completed_since 5.47 / 8.3% / 8.9%; unidentified 7.76 / 16.5% / 13.7%; complete_stale 5.62 / 13.7% / 5.5%.
Decomposition: on partial_forming rows S_drop (frame minus the partial row) == S_comp (mean abs 0.000004), so the whole gap there IS the forming bar. On partial_completed_since rows abs(S_fin - S_comp) is only 0.35 while abs(S_live - S_fin) = 5.3, so the gap is the incomplete version of the bar, not missing bars.
Share of all live-only eligibility flips: partial_completed_since 48.7%, partial_forming 34.5% (+1.1% ahead), unidentified 11.2%, replication noise (complete_current) 1.8%, stale 1.3%, close-mismatch 1.4%.

### D. Yahoo then vs now
- Revisions of settled bars: immaterial for scoring. On frames whose last row was a complete bar, S_live vs S_rep (today's final bars) is within 0.5 pts on 92.5% (EU), 89.7% (FUT), 92.6% (ASIA) and 99.6% (CFD) of rows; >= 15 pts on 0.11% of complete_current rows. CFD live never matches the VIX=0 variant (0%), so the VIX overlay was live and is replicated.
- Late bars: YES, systematic for EU 4h. 83.9% of EU partial frames were fetched AFTER the bar's nominal end but still held an incomplete version of it (fetch a median 247.8 min after bar start, p10 66.6, p90 255.6, i.e. ~7 min after the 4h bar ended: Yahoo publication delay). Futures 13.9%, CFD 6.0%, ASIA 2.5%, EM 2.7%.
- Asian 1h: the partial bar was captured a median 5.4 min after it started (p10 3.0, p90 33.3) and frozen for the 1h TTL, i.e. a ~5-minute stub as the last row. EM 1h 26.2 min; futures 122.7 min (drifting phase).

### E. Timestamp / timezone alignment
- Logged timestamps are UTC save-times (+00:00 on every row). Live frames line up with the UTC bar clock: only 3,341 rows (0.49%) show a live frame one bar ahead of our completion clock (forming bars whose close already equalled the final close; S_live vs S_rep within 0.5 pts on 64%), none by more than one bar; complete runs were fetched >= 12.7 min after bar end at p10. No DST/timezone shift.
- ROG.SW (item 3): frozen 2026-03-16 frame for three weeks, 0 trades.

### F. Entries (the money question): 551 trade entries on 1h/4h symbols (04-15 -> 05-22)
- The logged entry score passes the gate for 551/551 (sanity). abs(signal_score - S_comp(entry)): median 0.01, p90 10.4, >= 15 on 7.1%.
- 38/551 = 6.9% [4.1, 10.2] (cluster bootstrap, 365 clusters; day CI [3.5, 10.8]) would NOT have qualified on completed bars at entry time. EU 4h 2/337 = 0.6% [0.0, 1.5]; FUT+ASIA+EM 36/214 = 16.8% [9.9, 24.3] (ASIA 19/109, FUT 13/81 of which 11 MET-FUT, EM 4/24).
- P&L: the 38 non-qualifying entries net -400.26 (gross -286.02, fees 114.23), mean ret_net -0.35%; the 513 qualifying entries net -6,296.77 (gross -3,024.69, fees 3,272.08), mean ret_net -0.91%. Pooled difference (not-ok minus ok) +0.56 pp [-0.28, +1.46], but it is class-confounded (36/38 not-ok are non-EU; 335/513 ok are EU 4h, the worst class at -1.11%) and within-class directions disagree (ASIA not-ok +0.105% vs ok -0.756%; FUT -0.555% vs +0.066%; EM -0.31% vs -1.42%). => INSUFFICIENT EVIDENCE on whether forming-bar entries were better or worse (N = 38 in 23 clusters). Non-qualifying entries = 6.0% of the 1h/4h net loss (-6,697.03) and 4.9% of the total ledger (-8,132.83).
- 6.9% is a LOWER BOUND on entries touched by incomplete bars: only the score/quality gate was re-evaluated; other live gates also read the partial last row (ER >= 0.2 filter computed on the live frame, R:R from last-row ATR, SMART/HYBRID A2/A3 momentum/volume checks) and were not re-run.
- In-window entries (348) by frame in force: complete_current 170 (0 not-ok), partial_forming 70 (19 not-ok = 27%), partial_completed_since 64 (1), unidentified 30 (8), stale 5 (0), ahead 4 (1), close-mismatch 1 (1), no row within 30 min 4. Typical case: Asian 1h entries at 01:03-01:04 UTC (10:03 JST / 11:03 AEST) on a ~3-5 min stub, e.g. BHP.AX 2026-05-12 live 99.7 vs completed 42.1. Largest not-ok loss: CARVER MES-FUT 2026-04-20 00:00 UTC, live 63.7 vs completed 40.8, -338.74.
- Pre-window entries (203, no frame info): not-ok 3.9%; in-window 8.6%.

## Conclusion
- Incomplete-bar data was pervasive in TIME: share of scan-time on a frame ending in an incomplete bar EU 4h 42%, FUT 4h 70%, ASIA 1h 34%, EM 1h 87%, CFD 19% (pooled 53%, row-weighted, includes frozen weekend futures rows). The EU 4h midday/afternoon frames hold late, nearly complete bars (Yahoo delay); Asian 1h frames hold ~5-min stubs.
- It was small in DECISIONS: at least 6.9% [4.1, 10.2] of 1h/4h entries (38/551; lower bound, score/quality gate only) would not have qualified on completed bars, worth -400 USD net (4.9% of the -8,133 ledger). Whether those entries were better or worse than the rest: insufficient evidence (class-confounded, within-class signs disagree, N = 38 in 23 clusters).
- Misaligned data proper (timezone/timestamp errors, revised history) is negligible: no clock shift, settled-bar revisions immaterial; one feed-dead symbol (ROG.SW) was scored on a 2026-03-16 frame for 3 weeks without trading.
- Robust fact: 94% of the 1h/4h net loss (-6,297 of -6,697) came from entries that ALSO qualify on completed bars; EU 4h, the biggest loser (-5,116), was essentially unaffected (2/337). So the forming bar cannot explain the loss. (Not claimed: what a bar-close bot would have earned; it would also have taken other trades: 8.9% of completed-eligible row states were not live-eligible, at times and prices not priced here.)
- 5m (US + 7 EM ADRs: 341 trades, -1,436 net, 73,950 rows): NOT measurable. Yahoo 5m history starts 2026-07-30 and the bot's own 5m cache covers only 2026-05-18..22 as one final frame per symbol, so nothing was guessed.

## Caveats
- Row metrics are scan-time-weighted; futures rows include weekends (frozen frames). Units of evidence: 28 days, 229 symbols; EU 4h refreshes are one clock, so day-cluster CIs are the honest ones.
- Replication noise floor (complete_current rows): >= 15 pts 0.11%, eligibility flips 0.38%. Exactness is only 11-63% because futures windows (Yahoo '60d' = 50-58 NY dates, calibrated per symbol on the bot's final frame) and the cleaning of revised volumes differ by a bar or two.
- Unidentified frames (5.5% of rows, 36% of Asian 1h rows) are not attributed; most likely the zero-volume Asian opening-bar cleaning (P1: 0/27 Asian frames reproduce exactly), not verified. They are included in every total.
- Entry test = score/quality gate only (quality GOOD+, |score| >= 45, MAX 40; VIX penalty inactive). Other gates (R:R, ER, correlation, cash) and signal-aware exits that also read the score were not re-evaluated.
- The 38 non-qualifying entries sit in 23 clusters, so the P&L comparison is underpowered (CI spans zero).

## Reproduce (READ-ONLY; cwd = work dir; tradebot python)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B s2_replay.py 4   (~5 min; out/rows.parquet, runs.parquet, trades_comp.parquet, meta.csv, replay_full.log)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_analyze.py > out/analyze.txt   (~15 s; also out/sample_strata.csv, rows_eval.parquet, trades_eval.parquet)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_extra.py > out/extra.txt
- rog_check.py (ROG.SW), peek_window.py (window calibration check), peek_smoke.py _6 (smoke test)
No sampling in the replay (all rows); the 20K stratified sample is drawn in s2_analyze.py and logged.
Final `git -C <repo> status --porcelain`: empty.

Status: FINAL
