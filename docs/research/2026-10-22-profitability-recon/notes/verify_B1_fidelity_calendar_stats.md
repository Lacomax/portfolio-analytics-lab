# verify_B1_fidelity_calendar_stats — adversarial check of B1 calendar-exit claim (statistics lens)

Claim: No backtest engine models Friday or EOD forced closes, yet 255/892 live trades (28.6%, 14 label variants)
were FRIDAY_CLOSE or EOD_CLOSE; net -4,439.5 (54.6% of total net), mean -17.41 $/trade (95% CI -23.63..-11.56,
symbol-day cluster bootstrap). Not a causal cost: EOD closes partly select losers by rule.

Work dir (copies made unchanged from work/B1_fidelity/ before any change):
C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/calendar_stats/
(sibling verifier calendar_di uses work/verify/B1_fidelity/calendar_di/ — not touched)

## Log
- Step 1 RE-RUN AS CITED: `python -I q_calendar_exits.py` (copy in calendar_stats/, md5 identical to original) ->
  n=255 (28.6% of 892), gross -2,729.8, fees 1,709.7, net -4,439.5 (54.6% of -8,132.8), mean -17.41,
  CI [-23.63,-11.56], 137 clusters. REPRODUCED EXACTLY (output: calendar_stats/q_calendar_exits_rerun.txt).
- Step 2 LABELS [v_labels.py]: 25 distinct exit_reason values; the LIKE '%FRIDAY%' OR '%EOD%' filter catches exactly
  the 14 FRIDAY_CLOSE*/EOD_CLOSE* labels, nothing else; no calendar-forced exits hidden under other labels
  (others: TRAILING/STOP/TARGET/TIME_EXIT/RECONCILE_CLOSE/ROLL/MANUAL_TELEGRAM). pnl_net == gross - fees for all 892.
- Step 3 CODE (HEAD 39e8faf): grep -rniE "eod|friday|weekend|weekday|should_close|is_market_open" backtests/*.py ->
  only docstrings (backtest_production_v2 l.35 "EOD_CLOSE: Market-aware exit", unified_engine l.7), a dead helper
  `_get_market_for_symbol` (backtest_production_v2 l.165, zero callers), MarketParams.eod_close field (never read),
  and weekend ENTRY blocking (cpcv_parameter_optimizer l.1117-1120, unified_engine l.712). Same at a0cc613 (git_blobs).
  Older legacy backtest_production_v2 (84ac557 2026-02-05, 41515ae 2026-02-13) had `_should_close_for_eod`, but it
  fires on `bars_from_end = total_bars - bar <= 1-2` = END OF DATA SERIES, not end of day/Friday (mislabelled).
  => code half of the claim CONFIRMED (no engine models daily-EOD or Friday closes, at HEAD or Feb-validation code).
- Step 4 LIVE RULE (exit_pipeline.py l.682-800, config l.1116-1146): Mon-Thu EOD_CLOSE fires only if
  _should_hold_overnight is False: unrealized pnl < -2% OR VIX > 30 OR VIX getter missing/failing (fail-close 35).
  FRIDAY_CLOSE always runs for non-futures/forex/crypto (no P&L condition). So EOD_CLOSE is selected on outcome by rule.
- Step 5 DECOMPOSITION [v_calendar_stats.py -> v_calendar_stats_out.txt]:
  FRIDAY_CLOSE* n=173 gross +202.5 fees 1,148.4 net -945.9 (mean net -5.47, mean gross +1.17)
  EOD_CLOSE*    n=82  gross -2,932.3 fees 561.3 net -3,493.6 (mean net -42.60) = 78.7% of calendar net
    of which Mon-Thu exchange-close ("protective") n=64 net -3,366.1 (= 75.8% of the -4,439.5); 100% had sign-adjusted
    price return < -2% at exit (range -6.93%..-2.07%, median -2.95%) => selected on outcome BY RULE, not "partly".
    EOD on a Friday n=6 net -24.3; EOD "Market closed" stale-price path n=12 net -103.2.
  Not-rule-selected calendar exits (173 FRIDAY + 18 other EOD = 191): gross +123.3, fees 1,196.7, net -1,073.4.
  Reference: STOP_LOSS n=147 net -7,994.6 (= 98.3% of total net); TARGET +3,005.1; TRAILING +888.5.
- Step 6 CI SPECS (mean net $/trade, calendar n=255; percentile cluster bootstrap B=4000 seed 3 | CR1 t, df=G-1):
  iid                 [-21.43,-13.45]
  symbol x exit-day   [-23.63,-11.56] (G=137, = original)  | [-23.57,-11.25]
  symbol x entry-day  [-23.37,-11.82] (G=154)
  symbol              [-24.77,-10.77] (G=91)
  exit-day            [-33.51, -7.06] (G=24)                | [-30.47, -4.35]
  2-way CGM symbol+exit-day                                  | [-31.02, -3.80]
  day-jackknife                                              | [-31.60, -3.22]
  Design effect (CR var / iid var): symbol-day 2.38 (N_eff 107), exit-day 9.77 (N_eff ~26).
  Trade series ordered by exit_ts: lag-1 ACF +0.568 (2SE 0.125) = batch exits at the same instant; daily-sum ACF +0.01.
  Bonferroni for the 8 B1 gaps (99.375%): symbol-day [-26.1,-8.8]; exit-day boot [-42.7,-3.5], CR-t [-36.4,+1.6] (incl 0).
  Seeds 0-19: lower -23.80..-23.34, upper -11.61..-11.23 (stable). Median -13.29, 20%-trim -14.78, drop worst 20 -11.75.
  % of notional (size-normalised): calendar -1.35%/trade (CI excl 0 all specs); FRIDAY -0.38% (CI incl 0 for
  symbol, symbol-day, exit-day specs); EOD -3.38%.
  FRIDAY_CLOSE alone: mean net -5.47 CI symbol-day [-11.35,+0.09], exit-day (G=6!) [-15.1,+6.1]; mean GROSS +1.17, CI
  includes 0 under every spec.
- Step 7 COMPARISONS [v_calendar_stats2.py -> v_calendar_stats2_out.txt] (clusters resampled jointly):
  calendar - non-calendar net -11.61: symbol-day [-21.3,-2.1], exit-day [-28.7,+0.3]; gross -8.86: CI incl 0 both.
  FRIDAY_CLOSE - non-calendar net +0.33 [-9.4,+9.8] / [-11.1,+14.5]; gross +3.01 incl 0.
  not-rule-selected calendar - non-calendar net +0.18 [-8.8,+9.3] / [-11.3,+13.2].
  EOD protective - STOP_LOSS net +1.79 [-17.0,+22.5] / [-18.4,+26.1]  => protective EOD closes look like stop-outs.
- Step 8 SHARE "54.6% of total net": cluster bootstrap over all 892 trades: symbol-day [30.7%, 141.1%], exit-day
  [26.5%, 155.6%]. Per portfolio, calendar net / portfolio net ranges 44% (CON) to 164% (CARVER). Not an attribution.
- Step 9 EXPOSURE (robust): 28.6% of trades; 32.1% of symbol x entry-day signals (154/480); 28.1% of symbol x exit-day.
  Per portfolio 25.8%-35.3%. No duplicate trade rows (v_dupes.py: 0 dup by pf/symbol/entry_ts or exit minute).
- Step 10 FIXTURE: `python -B -I fixture_unified_engine.py` (copy; -B so no .pyc lands in repo) -> CONSERVATIVE and CARVER:
  SAP.DE long entry Thu 2026-05-07 15:00, bars Fri 07/11/15:00 pass, exit Mon 2026-05-11 15:00 END_OF_PERIOD
  (net -$14.42, gross +0.300%, comm $20.42). Short fixture -> 0 trades. REPRODUCED (output fixture_out.txt).

## VERDICT: WEAKENED (re-ran everything; facts reproduce exactly, framing/CI fragile)
1. Code half CONFIRMED: no engine (unified_engine, cpcv_parameter_optimizer, backtest_production_v2) models daily-EOD or
   Friday closes at HEAD or a0cc613; legacy `_should_close_for_eod` (84ac557, 41515ae) = end-of-data close, mislabelled.
2. Counts CONFIRMED and robust to unit: 255/892 = 28.6% of trades, 32.1% of symbol x entry-day signals, 25.8-35.3% per pf.
3. "EOD closes partly select losers" UNDERSTATES: 64 Mon-Thu protective EOD closes are 100% < -2% by rule and carry
   -3,366.1 = 75.8% of the -4,439.5; per trade indistinguishable from STOP_LOSS (+1.79 $/trade, CI ~ +/-20).
4. The other 191 calendar exits: gross +123.3 (~0), net -1,073.4 = fee drag; vs non-calendar trades net diff +0.18
   (CI ~ +/-9..13), gross diff +2.49 (CI incl 0). Fees/trade: calendar 6.70 vs non-calendar 3.95 -> suggests EU/UK-heavy
   mix (gap 2); market split NOT run here.
5. CI method: symbol x exit-day ignores same-day batch dependence (trade lag-1 ACF +0.57; exit-day deff 9.8, N_eff ~26).
   Exit-day / 2-way / day-jackknife 95% CIs ~[-31,-4] (still < 0); Bonferroni-8 exit-day CR-t [-36.4,+1.6] includes 0.
   FRIDAY-only exit-day inference rests on G=6 clusters: insufficient either way.
6. "54.6% of total net" not identified: CI [27%,156%]; STOP_LOSS alone 98.3%; CARVER calendar = 164% of its net.
7. Counterfactual (backtest holding over weekend / overnight) unmeasured here.
Repo: git status --porcelain EMPTY at end.
