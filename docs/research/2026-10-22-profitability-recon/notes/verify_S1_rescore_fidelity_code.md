# verify_S1_rescore_fidelity_code — adversarial code-reading verification of S1 "production scoring path replicated exactly"

Verifier lens: code-reading (open every cited file:line, trace flags/modes/config overrides/callers). 2026-10-22 ~23:20-23:50 local.
Work dir: recon/work/verify/S1_rescore/code_fidelity/ (other verifiers use verify/S1_rescore/ root, di/, di_r45net/ — untouched).
Python: C:/Users/user/anaconda3/envs/tradebot/python.exe -B. Repo read-only (git log / diff-tree / diff only).

## Claim under test
124/140 price-matched cached frames reproduce the logged live score exactly (US 5m 106/106, Asian 1h 13/13, EM 1h 3/3,
EU 4h 2/2); 16 misses = US 1h frames live never scored; TradingConfig() default drops us_stock overrides, production factory
is TradingConfig.from_config_yaml() (paper_trader_v4.py:516; trading_config.py:259; scanner.py:77-113).

## VERDICT: CONFIRMED (reproduced; alternative specifications agree), with the scope limits listed at the end.

## What I ran (all in code_fidelity/, outputs in code_fidelity/results/)
1. e2e_check.py / e2e_check_4h.py = S1 copies (md5 identical before edit) with only the output path changed.
   -> 5m: frames 115, matched 106, exact 106, price-equal 106. 4h/1h: asian 13/13, emerging 3/3, european 2/2,
   us_stock 0/16 (max |diff| 87.5). Both CSVs byte-identical to S1's results/ (diff after CR strip).
2. e2e_extended.py -> results/e2e_extended_fields.csv, results/us1h_anymatch.csv:
   a) ALL scorer outputs vs the logged row on the same matched frames: direction, entry_quality, stop_loss, target,
      risk_reward, signal price -> identical on all 124 score-exact frames (0 rows with any field mismatch). So the R45 inputs
      (quality, RR) are reproduced too, not only the score.
   b) Alternative config TradingConfig() (default ctor): 5m us_stock exact 0/106 (max |diff| 27.5); asian/EM/EU still exact
      (no overrides for those groups). us_stock params: prod ema 12/22/38, macd_fast 6, rsi 26, bb 11 vs default ctor
      9/21/50, 12, 14, 20; per_market keys prod [cfd, forex, us_stock] vs default []. => the ctor claim is correct and the
      overrides were live.
   c) US 1h: all 114 frames vs ALL logged scans of the symbol within +-2h: 1 exact score match = GE at the +100.0 clamp
      (logged c_signal_price 301.66 vs frame 304.93) -> coincidence; 0 genuine matches. 13 frames have an exact price
      coincidence somewhere in +-2h (tick grid).
3. e2e_check_nofuture.py (pandas future.infer_string left at default): still 106/106 exact -> the match does not hinge on it.
4. us1h_exact.py, us1h_timing.py, inspect_snap.py, inspect_wl.py, inspect_fut.py: provenance checks below.

## Code reading (cited lines + other paths)
- paper_trader_v4.py:516 `self.config = config or TradingConfig.from_config_yaml()`; main() (:2371, :2398) passes no config.
- trading_config.py:259 `per_market_indicators ... = field(default_factory=dict)`; get_indicator_params (:500-533) always returns
  the hard-coded global dict (+ overrides) -> never empty -> the scanner fallback `self.strategy = UnifiedSignalScorer()`
  (paper_trader_v4.py:541) is dead for scoring.
- scanner.py:77-113 `_get_scorer_for_symbol`: cfd -> CfdIndexScorer(), forex -> ForexScorer(), else
  from_params(config.get_indicator_params(group)). S1 score_grid.py `_scorer` (lines 85-93) is the same dispatch (no forex
  branch; live skipped forex because max_forex=0). Same function serves evaluate_signal (:306) and the scan loop (:649).
- Logged score = raw signal_obj.score: _build_signal_dict_from_obj (:116-143) -> save_signals (state_manager.py:1160-1259)
  float(sig["score"]); no in-place score mutation anywhere in src/paper_trading or paper_trader_v4.py (grep).
- config.yaml per_market (lines 620-660): forex, us_stock, cfd only. No indicator/scoring change since a987184 (2026-04-17)
  (git diff a987184 HEAD -- config.yaml), i.e. stable across the 04-28..05-27 signal window. In-window commits touching the
  path (9977295 04-29 signal_price; f00d5d5 05-13 STALE_GEOM drop; 0a877be 05-13 unsizeable drop) change WHICH signals
  pass/log, not the score. The scorer refactor (Task #7, 04-19/20) predates logging but lies inside the post-mortem window
  (04-15..): trades of 04-15..04-20 were scored by pre-refactor code (not checked).
- Scorer has only FOREX branches (unified_scorer.py:490-519, 678) + MacroScorer (returns 0.0 for non-AUDUSD,
  macro_scorer.py:145-148) -> futures run the identical code path as european/asian/EM (globals): verified by code, not e2e.
- CFD VIX overlay: live `_fetch_ticker_data` = yf.download(start, end = UTC today as YYYY-MM-DD, end exclusive), daily, then a
  pure rolling-63 z (macro_scorer.py:59-73, 80-100), 15-min module cache -> last value = prior day's close. S1's "closes
  strictly before the decision's UTC date" mirrors this by construction; equality of local ^VIX data not checked.
- Watchlist (data/validated_watchlist.json, git-tracked, mtime 2026-04-17; loader src/utils/watchlist.py, later keys win):
  all 114 us_stock-group symbols -> 5m (incl. the 16 misses; emerging ADRs BBD/GGB/HDB/VALE/WIT/INFY/IBN are group us_stock,
  5m); only BMA/GGAL/MTN are emerging 1h; asian 52 -> 1h; european 152, futures 43, cfd 10 -> 4h.

## Provenance of the 16 misses (supports the claim)
- All 114 US 1h cache frames: mtime 2026-05-06 15:09:45-48 UTC (one 3-second batch), first bar 2025-11-06 (~6 months,
  680-853 bars) -> not the live scan (live 1h period is 60d: matched asian frames 347-365 bars, EM 416-419).
- The 16 "price matches" are tick-grid coincidences: matched scans lie -93..+197 min from the frame mtime (1h TTL 60 min);
  BBD's matched scan (13:54) precedes the frame's forming bar (14:30); LRCX's frame is stale (last bar 05-05 19:30).

## Futures/CFD non-match (the claim's reason holds)
- 43/45 futures and 10/10 CFD snapshot symbols exist in signals.parquet under identical names (not a naming issue). Only the
  ZF-FUT/ZT-FUT 4h frames (mtime 04-17, before logging began; deactivated) predate the last logged signal
  (2026-05-27 04:47 UTC); all other futures/CFD 4h frames have mtime 05-27 14:26 (content ~11:50 UTC per P1).

## Scope limits (do not refute; they narrow what "exact" covers)
1. Sample is concentrated: 5m = one end-of-window snapshot (05-18..22 frames, matched ~05-22 19:55); asian = one scan
   (05-27 03:55); EM = one scan (05-22 19:09); EU = 2 atypical frames (CON.DE 05-15; ROG.SW stale 54-bar frame, last bar
   03-16). The "globals" path (EU/Asia/EM, and by code futures) rests on 18 exact frames; futures/CFD not end-to-end.
2. It proves scorer+dispatch equivalence on frames live actually scored. It does NOT validate S1's grid data path (Yahoo
   history, completed bars, window N, cleaning replica). Code paths can put non-scan frames into the shared disk cache
   (key <symbol>_<tf>.parquet, no period in the key; TTL 5m 300 s / 1h 3600 s / 4h 14400 s): (a) exit re-evaluation
   get_signal_smart -> evaluate_signal -> HybridFetcher.fetch(period=60d, IBKR-first when connected) [exit_pipeline.py:1070,
   scanner.py:297-354, hybrid_fetcher.py:283-330]; (b) non-live tools (the 6-month US 1h batch; 1h EU frames 632-1141 bars;
   futures 1h ~2,657 bars). Live scans would score such frames within TTL. None in the final 5m snapshot (max 389 bars);
   frequency during the window unknown.
3. Config hot-reload (paper_trader_v4.py:2203-2211) refreshes the entry/exit pipeline configs but not Scanner.config, and
   scanner._scorer_cache is never invalidated -> indicator edits needed a restart (irrelevant here: no edits in the window).

## ER / ATR gate inputs (advisor request)
er_atr_check.py -> results/er_atr_check.csv: efficiency_ratio_from_df(df,10) and atr_scalar(df,14) (scanner.py:361-368
delegates to exactly these; S1 score_grid.py uses efficiency_ratio_from_df) vs logged c_efficiency_ratio / c_atr on the same
124 matched frames: ER exact 124/124, ATR exact 124/124, ER>=0.2 gate agreement 124/124.
=> every per-signal R45 input S1 takes from the scorer/scanner (score, direction, quality, stop, target, RR, ER) is reproduced
exactly on the frames live scored. Not covered: VIX level/penalty, regime/sector/cash filters (S1 omits or approximates them).

## Side finding (for the data-integrity thread)
ROG.SW was scored live on 2026-05-19 from a 54-bar 4h frame whose last bar is 2026-03-16: the live bot kept producing
signals (logged score -64.13, i.e. EXCELLENT-short territory) on two-month-old data for a symbol Yahoo no longer served.

## Repo check
git -C "<repo>" status --porcelain -> 0 lines, exit 0 (repo clean), run 2026-10-22 ~23:50 local.
