# F4_exits — did exits destroy edge?

Agent: F4_exits. Started 2026-10-22 ~22:05 local. Status: COMPLETE (TL;DR + caveats at the end; sections 2-7 appended as they finished).
Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/F4_exits/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that folder. Inputs: exports/trades.parquet,
F1's work/F1_trades/trades_f1.parquet (union clusters `ucl`, `day`, `venue`, `idx_key`), signals.parquet, OHLCV 1h/1d. No network, no repo writes.
Window-era config: `git show 0a877be:config.yaml` saved as work/F4_exits/config_window_0a877be.yaml (v3.141.0 changed
breakeven_buffer 1.2->1.0 and CARVER european breakeven 1.0->0.5 AFTER the window; the replay uses the window values).

## 0. Code facts that define the exit rules in the window (read, not inferred)
- Engine order per tick (`src/core/exit_engine.py:evaluate_exit`): (1) stop check vs PREVIOUS stop (trailing_stop if set,
  else stop_loss); fill = current tick (gap-through fills at the tick) -> STOP_LOSS if not at_breakeven else TRAILING_STOP;
  (2) time exits (crypto-like 96h; futures 720h; SMART/HYBRID 720h if pnl<1%); (3) tiered multiplier (>=tier1 2.0%: min(mult,1.2);
  >=4%: min(mult,0.85)); (4) dynamic breakeven: trigger = max(base_pct(pf,market), min(RT_cost%*1.2, 2.0)); on trigger stop ->
  entry + RT commission/unit; (5) trail = highest - ATR_entry*mult (only after breakeven; floor 5 bps); (6) target (fill AT target).
- MAE/MFE (`src/core/types.py:251`) = % from entry on the live tick at each ~5-min scan, only while the exchange is open
  (`exit_pipeline.update_position` returns early when closed). Bar extremes between scans are missed.
- Initial stop: scorer `_compute_stop_target` (`unified_scorer.py:89-110`): dist = max(mult*ATR_live, 0.5%*price), mult 1.5/2.0/2.5
  by ATR percentile; then `entry_pipeline.py:808-829` floors dist at stop_atr_minimum(pf,market)*ATR_live and resets target =
  entry + rr*dist. Floors (window): CON 4.5 (all stocks incl. US); HYB/SMT 3.0, US 0.0, EU 4.5, futures 6.0; CARVER 4.5, futures
  2.5; MAX 3.0, US 0.0, EU 4.5. ATR_live is on the LIVE timeframe (US 5m, Asia 1h, EU/futures 4h).
- Calendar exits (stocks only; futures/MET exempt): EOD_CLOSE 15 min before close iff NOT `_should_hold_overnight` =
  (Mon-Thu AND unrealized pnl >= -2% AND VIX <= 30) -> EOD_CLOSE is a "-2% at the close" loss rule Mon-Thu; FRIDAY_CLOSE fires
  in the Friday window (detail strings: after 15:30 local) for every stock regardless of P&L.
- MAX: stocks TIME_EXIT after 48h ex-weekend if pnl < 1%; MET (crypto-like) 24h if pnl < 1% (check_max_exits) and 96h core.
- Signal-aware trailing V2 (HYB/SMT/CVR): on a TRAILING_STOP breach with no opposing score >25, hold once; within the 30-min
  cooldown the next breach exits (`exit_pipeline.py:1141-1176`, called at 1282). Net effect = one-scan delay -> ignored at 1h.
- Partial exits (SMT/HYB/CVR/MAX, 50% at +1.0..2.0%) are not in DB trades; the final-close row is the remaining leg on the same
  price path, so the replays below are full-position, no-partial, and compare to the final-leg ret_gross_pct.

## 1. Pre-registration (written before computing any outcome)
- Unit: DB full-close trade (892). LC (1 trade) has no OHLCV -> dropped wherever bars are needed (891).
- Metric: `ret_gross_pct` (FX-free % of notional). Net = gross - recorded RT fee % (= ret_gross_pct - ret_net_pct, per trade).
  Sensitivity: flat 0.25% RT (IBIE-like, F2) for every trade.
- Winner: ret_gross_pct > 0. Loser: <= 0.
- Clusters: F1 union clusters `ucl` (cluster_id U scan_batch_id, 410 components) for all CIs; sensitivity: entry UTC day (30).
  Cluster bootstrap percentile CIs, B = 5,000, seed 20261022. Paired policy-minus-base differences are bootstrapped the same way.
- Prices: ONLY OHLCV bar prices inside the replays/forward returns (never mix DB prices with bars: post-May splits, static FX,
  stale EU paper entries). Replay entry = open of the first 1h bar whose start >= entry_ts. Part-2 anchor = close of the last
  completed 1h bar at/before exit_ts. DB-price vs bar-price gap reported separately as a diagnostic.
- Replay mechanics (1h bars, completed bars only): protective stops/targets = resting orders, checked on each bar vs the stop set
  from completed bars; fill = stop (target) or the bar open if gapped through; if one bar spans stop and target -> stop first
  (counted). Breakeven/tier/trail updated from the completed bar's high/low, effective from the next bar. Discretionary/time/
  signal exits fill at the next bar open. Scheduled calendar exits: EOD decided on the last completed bar ending <= close-15min,
  filled at the session's last bar close; Friday close filled at the open of the first bar starting >= 15:30 local.
- Policy grid (pre-specified):
  A. Live-replica family (trades with a known initial stop: entrydec stops (385) or signal rebuild stop_loss/c_atr + floor in the
     signal window): BASE (window rules), NO_FRIDAY, NO_EOD, NO_CALENDAR, NO_BREAKEVEN (no BE/trail; stop+target+calendar),
     STOPx0.5, STOPx0.75, STOPx1.5, STOPx2 (initial stop distance scaled, target unchanged), BASE+SIGREV (exit at next 1h open after
     the first logged score of opposite sign), SIGREV_ONLY (initial stop + reversal exit, 10-session cap, nothing else).
  B. All-trades family (891): fixed holds H in {1,3,5,10} sessions, no stop (= H-curve) and with a k x daily-ATR14 catastrophic stop,
     k in {0.5,1,1.5,2,3}; plus stop-only-in-1h-ATR units k in {2,4,8} with H=5.
  C. H-curve: forward return from replay entry at 1h, 4h, 1, 2, 3, 5, 10 sessions, gross and index-excess (F1 mapping, beta=1).
- Multiple testing: ~11 family-A + ~27 family-B contrasts; BH q=0.10 reported; everything else descriptive/indicative.
- Known limits stated up front: entries held fixed (no feedback from heat/cash/limits); per-trade expectancy, not portfolio P&L;
  futures on continuous =F series (results also shown ex-futures); 6-week single regime with SPY +8%.

## 2. Prep (f4_prep.py -> f4_prep.log; f4_params.py -> f4_params.log)
- 891/892 trades have 1h paths (LC dropped). Replay entry lag to the next 1h bar open: median 27 min, p90 54, p99 115.
- Initial stop known for 564 trades: entrydec 385 + signal rebuild 179 (rebuild = signals.stop_loss/c_atr + window floor; matches
  entrydec within 0.02pp on 99.2% of the 385 overlap, corr 0.999). 328 pre-04-28 trades have no stop information.
- Window breakeven trigger (median): US 0.75, EU 1.0, UK 1.41, APAC 0.52, futures 0.5; the 1.2x fee buffer lifts the trigger above
  the base on 22.5% of trades (EU 48%, UK 55%, US 8%).

## 3. Part 1 results (f4_part1.py -> f4_part1.log)
- MFE/MAE (recorded, scan-tick): winners MFE median 1.99% (q25 1.07), MAE median -0.09%; losers MFE median 0.33% (q75 0.84),
  MAE median -1.58% (q10 -4.53). Losers barely went green: 37% reached +0.5%, 17% +1%, 3% +2% (449 losers).
- The green-then-red losers are almost all TRAILING_STOP exits (105/105 trailing losers had MFE>=0.5): they armed breakeven and
  still closed <= 0 gross (gap/stale-tick fills below the BE stop, or post-partial stop at bare entry). STOP_LOSS: only 21/147
  (14%) ever reached +0.5%, 5 reached +1%, 0 reached +2%.
- Breakeven arming (window rule) on the 147 STOP_LOSS exits: 137 had MFE < base trigger (never got going, -6,796 USD); only 9
  sat in [base, fee-inflated trigger) (-442 USD) -> the v3.141.0 rationale "145 losers reached +0.5-1.0% then took the full stop"
  is not what the DB shows for STOP_LOSS exits (16 STOP_LOSS exits had MFE in [0.5,1.0)). On 1h-bar MFE (bar highs incl.
  between-scan extremes, replay-entry anchored) 36 STOP_LOSS exits had MFE >= trigger: the scan-tick sampling, not the trigger
  level, is what kept them from arming (indicative: bar MFE is anchored at a different entry price/time).
- Giveback (trades with MFE >= 0.5%): TRAILING_STOP median MFE 1.62% -> exit +0.19% (gives back 83%); TARGET gives back 11%;
  FRIDAY_CLOSE 22%. All winners: 38% median giveback.
- Stop distance vs noise (564 trades with known stop; medians): US stop 1.48% = 0.34x daily ATR(14) (5.10%) = 1.0x 1h ATR;
  101/147 STOP_LOSS exits are US, median loss -1.25% (0.29x daily ATR) after a median 1.3 h. EU stop 7.23% = 2.3x daily ATR
  (4.5x 4h-ATR floor) -> EU STOP_LOSS is rare (16) but -7.0% each; the binding EU loss rule is EOD_CLOSE (-2% at the close).
  APAC 2.19% (0.97x), futures 1.75% (0.95x), MET 4.45% (1.0x). Scorer 0.5%-of-price floor binds on only 1% of US trades (US
  5m ATR_live median 0.61% of price), so it is NOT what sets US stops.
- Stop-width terciles (stop/daily ATR 0.29 / 0.98 / 2.33): STOP_LOSS share 30% / 10% / 9%; mean gross +0.04 [-0.26,+0.33] /
  +0.15 [-0.22,+0.56] / -0.19 [-0.82,+0.52] -> no monotone width effect (confounded with venue: tight = US, wide = EU).
- Time-to-MFE (1h path to the actual exit bar): winners median 3 h (q75 22 h); losers 0 h (50% peak in the first bar);
  STOP_LOSS 64% peak in the first bar. Median holds 5.8-7.6 h. Recorded vs 1h-bar MFE medians 0.99% vs 1.09%.

## 4. Part 2 results (f4_part2.py -> f4_part2.log; per-trade output part2_forward.parquet)
Forward return after the forced exit, direction-signed (+ = the exit cut a further gain), from the last completed 1h close at
exit; union-cluster CIs (day-cluster CI in the log). Index excess = minus the regional index over the same window (beta 1).
- FRIDAY_CLOSE (173; 65% were ENTERED that Friday, median hold 5.7 h; gross at exit +0.26% [-0.13,+0.64], 54% winners):
  rest of Friday +0.12 [+0.03,+0.22]; weekend gap -0.26 [-0.58,+0.02]; +1 session +0.32 [-0.08,+0.73] (excess +0.44 [+0.06,+0.83]);
  +5 sessions +0.88 [-0.35,+2.19] (excess +0.63 [-0.54,+1.85]).
  * Winning at exit (93): +5 sessions +1.39 [+0.07,+2.80], excess +1.69 [+0.41,+3.07] (day-CI +0.27..+3.22) -> the Friday rule
    cut winners that kept running (indicative: one of ~40 cells, ~55 clusters; US drives it: US Friday exits +3.68% raw at +5).
  * Losing at exit (80): weekend gap -0.58 [-1.22,-0.04] (the rule did save the Monday gap on losers), then ~0: +5 +0.29
    [-1.89,+2.56], excess -0.61 [-2.52,+1.51].
  * Churn: 31/173 (18%) Friday-closed positions were re-entered by the SAME portfolio within 4 days, all same direction
    (one wasted round trip each; 141 USD of fees on those forced legs).
- EOD_CLOSE (82; loss-selected, gross at exit -2.74% [-3.41,-2.01], 7% winners): next-open gap +1.08 [+0.08,+2.31] (EU +1.28),
  +1 session +1.06 [-0.27,+2.48], +3 -0.19 [-1.52,+0.95], +5 +0.30 [-1.77,+2.32] -> it sold near the local low (about +1% bounce at
  the next open) but there is no multi-day reversal; neither "cut a recovery" nor "saved further loss" is established beyond day 1.
  14/82 EOD rows were NOT the -2% path: two batch events (US Thursday 20:03 local "Market closed (US)" x7; JP Friday 14:45 "JP
  closes 08:00" x7) closed whole books regardless of P&L (6 of them positive).
- TIME_EXIT (29, MAX 22): +3 sessions excess -1.58 [-3.40,-0.07] (n=13 with an index) -> the MAX 48 h exit, if anything, saved
  losers; tiny sample.
- Reference: after NON-forced exits the symbols kept drifting in the trade direction too: +5 sessions +1.37 [+0.34,+2.40] raw,
  excess +0.86 [-0.24,+1.96] -> most "would have kept going" is market beta in a +8% SPY window, not exit-specific.

## 5. Part 3 results — counterfactual exits replayed on 1h bars (f4_replay.py -> f4_replay.log, replay_famA_summary.csv,
##    replay_famB_summary.csv; per-trade replay_famA.parquet / replay_famB.parquet)
- Replica check (family A, 563 trades with a known stop): corr(replay BASE, DB ret_gross) 0.68; mean replay -0.044% vs DB -0.004%
  on the same trades; median |diff| 0.52 pp. Exit-reason agreement: STOP_LOSS 68/93, FRIDAY 74/106, TRAILING 181/237, TARGET
  32/72 (30 live TARGETs become replay TRAILING: next-bar-open entry is later/higher). 6 bars spanned stop and target (stop first).
- Family A (paired policy - BASE, % per trade, union-cluster 95% CI; BH over 10 contrasts):
  NO_FRIDAY -0.04 [-0.17,+0.08] | NO_EOD -0.01 [-0.05,+0.04] | NO_CALENDAR -0.12 [-0.30,+0.05] | NO_BREAKEVEN -0.16 [-0.37,+0.04]
  STOPx0.5 +0.05 [-0.04,+0.15] | STOPx0.75 +0.02 [-0.04,+0.08] | STOPx1.5 -0.00 [-0.08,+0.07] | STOPx2 -0.04 [-0.13,+0.05]
  BASE+SIGREV -0.08 [-0.16,-0.00] (p 0.046, q_BH 0.46) | SIGREV_ONLY -0.04 [-0.49,+0.42]. No contrast survives BH (min q 0.46).
  Absolute: BASE gross -0.04 [-0.28,+0.19], net(recorded fees) -0.68 [-0.93,-0.43], net(0.25% RT) -0.29. Every family-A policy
  is net negative at both cost levels (best: STOPx0.5 gross +0.01 [-0.18,+0.20], net 0.25%-RT -0.24). Removing the calendar rules
  hurts UK (-1.9 pp) and helps EU (+0.14); the signal-reversal exit fires on noise (score sign flips) and slightly hurts.
  => Within the bot's own exit family, no rule change moves the per-trade expectancy by more than ~0.15 pp; the exits did not
  destroy a gross edge, because the replayed gross is ~0 under every variant.
- Family B (all 891 trades; fixed holds H sessions, optional k x daily-ATR catastrophic stop): gross rises with H:
  H1 +0.22 [-0.12,+0.61], H3 +0.71 [+0.10,+1.35], H5 +1.21 [+0.39,+2.02], H10 +2.92 [+1.82,+4.08] (no stop); stops tighter than
  1x daily ATR cut it (H10 0.5xATRd +1.01; 1x +2.00; 3x +2.70). Net at 0.25% RT: H5 +0.96 [+0.14,+1.77], H10 +2.67 [+1.57,+3.83]
  (q_BH <= 0.02). Live realized on the same 891: gross -0.11 [-0.38,+0.14]. SEE §6: this is market/symbol drift, not edge.

## 6. Part 4 — holding time vs the horizon where the score predicts (f4_replay.py §4, f4_placebo.py -> f4_placebo.log)
- Holding time (DB): median 5.7 h; <1 h 13%, <4 h 40%, <1 day 74%, <3 days 94%, >=5 days 2%. Medians: US 2.0 h, APAC 5.2,
  EU 19.1, futures 28.7, UK 30.9.
- H-curve from the replay entry (gross, direction-signed): 1h +0.05 [-0.04,+0.14], 4h +0.24 [-0.02,+0.54], S0 +0.10, S1 +0.22,
  S2 +0.61 [+0.16,+1.06], S3 +0.71, S5 +1.21, S10 +2.92 [+1.82,+4.08]; regional-index excess (beta 1): S5 +0.62 [-0.27,+1.50],
  S10 +2.02 [+0.85,+3.20]. Driven by US (S10 +6.3%); APAC -1.6, CME futures -1.0, UK -0.5.
- Placebo controls with the identical construct (f4_placebo.py):
  * same symbol + direction, entered at EVERY 1h bar in the window: +0.52 / +1.26 / +2.15 / +4.15 at H = 1/3/5/10 ->
    timing excess of the actual entries -0.29 [-0.65,+0.10] / -0.54 [-1.14,+0.09] / -0.94 [-1.76,-0.16] / -1.23 [-2.09,-0.35]
    (day-cluster CI at H10 [-2.30,-0.25]): the bot's entry moments were WORSE than random moments in the same names.
  * random same-venue universe stock at the SAME bar (stocks, n=799): selection+timing excess +0.05 / +0.03 / -0.02 / +0.99
    [-0.14,+2.14] -> indistinguishable from a random pick in the same market at the same time (US H10 +2.35 = high-beta names).
- F3_signals.md (now available): live-score IC <= 0 at 1h, 4h, 1d, 3d (1d pooled excess IC -0.037 [-0.084,+0.013]); 5d/10d
  insufficient N. S1_rescore.md: still in progress, no results yet.
- Verdict on "the signal predicts at horizon H but exits never let trades reach H": REJECTED for the live window. There is no
  horizon with signal edge (F3 IC, my timing/selection placebos). Exits did cut the holding short of where the price drift
  accumulated (94% of trades out within 3 days), but that drift was market/symbol beta in a +8% SPY window, which a
  buy-and-hold of the same markets captures without the signal or the 4,229 USD of fees.

## 7. Checks (f4_checks.py -> f4_checks.log)
- The v3.141.0 figure "145 losers reached +0.5-1.0% then took the full stop (-$2,666)" reproduces EXACTLY as NET losers with
  recorded MFE in [0.5,1.0): 145, net -2,666 USD. But their exits were TRAILING_STOP 91, FRIDAY 19, STOP_LOSS 16, EOD 12,
  TIME 7 -> only 16 took the full stop; 91 had already armed breakeven and closed via the trailing/BE stop, net-negative because
  of fees and fills below the BE level. The breakeven-arming change in v3.141.0 therefore targets a mechanism that applies to
  ~16 trades, not 145 (and the replay shows NO_BREAKEVEN vs BASE moves expectancy by only -0.16 [-0.37,+0.04] pp anyway).
- TRAILING_STOP exits with gross <= 0 (105): median -0.33%, 8 exactly flat, 26 after a partial (stop moved to bare entry),
  46 held overnight (opened below the BE stop), US 58.

## TL;DR (F4_exits)
1. Exits did not destroy an edge: replaying the bot's own exit family on 1h bars (563 trades with known stops), every variant
   (no Friday close, no EOD, no calendar, no breakeven, stops x0.5..x2, signal-reversal exit) changes expectancy by <= 0.16 pp
   per trade, none survives BH (min q 0.46), and all stay net negative (gross ~0, net -0.24..-0.45% at a 0.25% RT).
2. Longer fixed holds of the same entries earn more (H10 +2.92% gross [+1.82,+4.08]) and 94% of trades were out within 3 days,
   BUT the same symbols entered at random moments earned more (+4.15%): entry timing was WORSE than random (timing excess
   H10 -1.23 [-2.09,-0.35]) and no better than a random same-venue stock at the same moment (H<=5 ~0; H10 +0.99 [-0.14,+2.14]).
   With F3 (IC <= 0 at 1h..3d), the "signal predicts at H but exits cut before H" hypothesis is rejected; the drift was beta.
3. Losers never got going: STOP_LOSS exits peaked in the first hour (64%), only 14% reached +0.5%; breakeven arming was not
   the problem (9 STOP_LOSS trades in the fee-inflated trigger zone). The v3.141.0 "145 losers" premise conflates trailing exits
   (91) with full stops (16).
4. Stops vs noise: US stops 1.48% = 0.34x daily ATR, hit after a median 1.3 h (101 of 147 STOP_LOSS); EU stops 7.2% = 2.3x
   daily ATR, so the EU loss rule in practice was EOD_CLOSE at -2%. The 0.5%-of-price floor is not what sets US stops (1%).
5. Calendar exits: FRIDAY_CLOSE (65% entered the same Friday) cut winners that kept running (winners-at-exit +5 sessions excess
   +1.69 [+0.41,+3.07], indicative) and saved the weekend gap on losers (-0.58 [-1.22,-0.04]); 18% were re-bought within 4 days.
   EOD_CLOSE sold near the low (+1.08 [+0.08,+2.31] next-open bounce) with no multi-day effect. Net effect in the replay: ~0.

## Caveats
- Entries are held fixed: no feedback from heat/cash/position limits (portfolio heat was the top SKIP reason) -> per-trade
  expectancy, not portfolio P&L. Partials excluded from all replays (final-leg comparison).
- Replica fidelity is moderate (corr 0.68): 1h bars miss sub-hour paths (40% of trades held < 4 h, 13% < 1 h); replay entry is
  the next 1h open (median 27 min after the live entry); US 5m-live stops/ATR are taken from logged signals, the path is 1h.
- Signal-reversal uses logged scores (04-28 onward), so it applies to the 563 signal-window trades only; scores are the live
  forming-bar scores (F2/P1 staleness applies).
- Futures use continuous =F series; H-curve excess uses beta 1 (understates beta of the high-vol US names, daily ATR ~5%).
- Horizon overlap: 10-session holds over a 5.5-week window give few independent periods (F3: 2-3 at 10d); the placebo
  contrasts difference out the common market path, but the H5/H10 CIs are still optimistic. Single rising regime (SPY +8%).
- Repo: `git status --porcelain` empty after all runs (checked 2x).

## 8. Addendum after review (f4_placebo.py rerun -> f4_placebo.log)
- Date-matched symbol placebos (controls for WHEN in the 6-week window entries happened, which heat/cash/loss limits shaped):
  * same entry session only: timing excess -0.32 [-0.43,-0.22] (H1), -0.32 (H3), -0.33 [-0.44,-0.23] (H5), -0.35 [-0.46,-0.23]
    (H10); day-cluster CIs equally tight -> within the very day of entry, the bot bought ~0.33 pp worse than the session's
    average bar (it entered after the intraday move; consistent with scoring the forming bar).
  * entry session +-2 sessions: -0.82 [-1.16,-0.46] (H1) ... -1.19 [-1.53,-0.87] (H5), -1.06 [-1.50,-0.62] (H10) -> also bought
    after multi-day run-ups relative to neighbouring days. The "worse than random timing" claim survives date matching.
- Longs only (756) vs a random same-venue stock at the same bar: H1 -0.02 [-0.36,+0.32], H3 -0.11, H5 -0.03 [-0.88,+0.83],
  H10 +1.11 [-0.06,+2.29] (day CI [+0.05,+2.17]); H10 rests on 2-3 independent periods (F3) -> insufficient evidence.
- Reconciliation: Part 2 shows Friday winners kept running (+1.69 excess at +5 sessions), yet NO_FRIDAY changes expectancy by
  only -0.04: without the Friday rule those positions mostly exit on their trailing/BE stops within the next sessions (NO_FRIDAY
  exit mix: TRAILING 59% vs 50%), so the continuation is not captured by the bot's own exit family either.
- Qualifier: "STOP_LOSS peaked in the first bar (64%)" is at 1h resolution with a ~4 h median replay hold; read it as "within
  the first hour".
- Family-B q_BH <= 0.02 for H5/H10 is NOT evidence of edge: the symbol/universe placebos and F3's 2-5 effective periods show it
  is common drift.
