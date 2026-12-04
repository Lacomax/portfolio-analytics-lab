# S1_rescore — does the production UnifiedSignalScorer predict forward returns (~2y intraday, 10y daily)?

Agent S1_rescore. Started 2026-10-22 ~22:00 local. Work dir: recon/work/S1_rescore/. Python: tradebot env, `-B`.
Status: COMPLETE (all four experiments + checks; finished ~23:10 local).

## TL;DR (S1_rescore)
What was run: the PRODUCTION scorer (UnifiedSignalScorer / CfdIndexScorer through the scanner's dispatch, config from
TradingConfig.from_config_yaml) on COMPLETED bars only (= the forming-bar fix applied; live scored a partial bar frozen up to
the cache TTL), live-length windows + the P1 live-cleaning replica (P1 verify_cleaning: 164/191 4h frames exact), at the live
timeframe: 117,546 decisions on 4h/1h over 2023-10..2026-10 (EU 147, futures 35, CFD 10, Asia/EM 30 series); 39,896 on US 5m
(only ~60 sessions exist); 71,140 on daily bars over 10 years (332 series); plus a labelled non-live US-on-1h run (Results D).
Fidelity: my dispatch reproduces the bot's LOGGED live score exactly (|diff| = 0.0) on 124 of 140 price-matched cached frames
(5m 106/106, Asian 1h 13/13, EM 1h 3/3, EU 4h 2/2); the 16 misses are US 1h cache frames that live never scored (US was scored
on 5m). Futures/CFD frames could not be matched; CFD's VIX input is approximated from local ^VIX closes.
1. Predictive power: none detectable. Pooled rank IC of the composite (non-overlapping, block-bootstrap 95% CI):
   intraday ALL 1b +0.003 [-0.013,+0.021], 4b -0.005, 24b -0.022, 1d -0.001 [-0.023,+0.019], 3d -0.017, 5d -0.011,
   10d -0.011, 20d -0.014 [-0.079,+0.050]; daily 10y 1d -0.005 [-0.033,+0.025], 3d -0.023, 5d -0.025, 10d -0.023,
   20d -0.044 [-0.087,+0.001]; US 5m 1b -0.039 [-0.068,-0.011]. The IC-vs-horizon curve is flat at ~0 (slightly negative);
   there is no peak. BH over exploratory cells: intraday 0/184, daily 0/175, US 5m 6/48 significant at q=0.10 — the 6 are
   reversal-consistent 5-minute cells (composite/trend/momentum/volatility/volume negative, reversion +0.045) and are
   untradeable (|IC| ~0.04 vs break-even IC 0.38 at 1 bar with a 0.20% round trip).
   US stocks on 1h over 2y (non-live timescale, Results D): pooled IC +0.003..-0.049, all CIs span 0, BH 0/48.
2. Magnitude vs costs, horizon by horizon (actual entry gate R45 = |score - VIX penalty| >= 45, EXCELLENT/GOOD, RR >= 1.2,
   ER >= 0.2, validate_signal, VIX < 35; signed return per signal; regime/sector/cash filters omitted):
   - Gross edge >= realistic cost is RULED OUT (net CI upper bound < 0): intraday at 1b, 4b, 1d, 3d (net -0.23%, -0.21%,
     -0.23% [-0.29,-0.17], -0.23% [-0.41,-0.02]); daily at 1d, 3d, 5d, 10d (net -0.22% [-0.29,-0.15] ... -0.30% [-0.59,-0.03]);
     US 5m at 1b..24b and 1d.
   - NOT ruled out (insufficient evidence, wide CIs, point estimates ~0 or negative): intraday 24b, 5d, 10d, 20d (gross upper
     bounds +0.39/+0.37/+0.58/+0.86% vs ~0.24% cost); daily 20d (gross [-0.98,+0.42]%). For a cross-sectional book, break-even
     ICs at daily 10-20d (US 0.011/0.008, EU 0.026/0.020) lie inside the observed CS-IC CIs; the one residual is US daily CS
     IC, positive at all 5 horizons (+0.009..+0.018, none significant; overlapping horizons on the same data, so not 5
     confirmations).
3. Longs vs shorts: R45 longs earn exactly the unconditional drift. Excess vs the cross-sectional mean of all scored symbols at
   the same timestamp: daily ALL longs +0.007% (1d), +0.007% (5d), +0.003% (10d) [CI about +/-0.15%]; intraday +0.003% (1b),
   +0.013% (1d); shorts likewise ~0 excess, so their negative raw return is drift. Daily futures longs UNDERPERFORM other
   futures (10d -0.43% [-0.75,-0.11]). The score adds nothing on either side beyond being long a rising market.
4. Stability: half-year ICs flip sign (6 intraday, 21 daily half-years); no regime where the composite works consistently.
   Score buckets are flat (intraday) or inverted (daily 20d: score <= -60 +1.95% vs score >= 60 +0.56%). The live window
   (04-15..05-27) replay is descriptive only (7 weekly / 2 monthly blocks).
5. Components: none beats the composite robustly. Consistent sign pattern: trend/momentum/volatility/volume weakly negative,
   mean-reversion weakly positive (Asia, CFD, US 5m, daily EU/emerging); |IC| < 0.07 per cell, only the 5-minute US cells
   survive BH. The trend-following core is, if anything, mildly contrarian-predictive.
6. Isolated positive cells (futures 10d decile +2.7% [+0.6,+5.0], daily US 3d decile +0.40% [+0.01,+0.78], Asia daily 20d
   decile +2.6%) are not supported by the pooled IC CIs and do not survive multiple testing: noise, not leads.
7. Gate is not selective: R45 passes 31% of intraday and ~32% of daily decisions; only ~50% (intraday, next grid point) /
   ~30% (daily, +10 business days) of passing signals still pass in the same direction -> short-lived signals, high turnover.
Verdict: no evidence of a monetisable edge anywhere; at 1 bar to 10 trading days an edge large enough to pay realistic IBIE
costs is excluded by the data; at 20 days the data cannot exclude it but the point estimates are zero-to-negative. The live
loss is what zero gross edge minus costs looks like, not a regime-specific failure.

## Log
- 22:05 Read manifests 01/02, F2_costs (cost hurdles), scorer code (unified_scorer.py, scorers/*, indicator_pipeline.py,
  cfd_scorer.py, macro_scorer.py), scanner.py, timeframe.py, config.yaml (indicators/per_market, scoring, entry, max).
- Code facts (production path, scanner.py:77-113, 609-667):
  * scorer per market group: `cfd` -> CfdIndexScorer() (own params 3/16/98, rsi6, macd 4/15/6, bb 9/1.21, atr/adx 10,
    roc 3/8/20, vol 14, obv 14; weights trend .15 mom .25 vol .20 volu 0 rev .40; no choppy/counter-trend penalty;
    VIX z-score overlay from yfinance ^VIX daily (network) -> replaced here by the same z-score computed from local ^VIX
    1d closes strictly before the decision date).
    every other group -> UnifiedSignalScorer.from_params(TradingConfig.get_indicator_params(group)): hard-coded globals
    (ema 9/21/50, macd 12/26/9, rsi 14, bb 20/2.0, roc 5/10/20, obv 20, vol 21, er 10, kama 2/30/5) + per_market
    override only for us_stock (ema 12/22/38, macd 6/18/5, rsi 26, bb 11/2.352). european/asian/futures/emerging = globals.
  * MacroScorer returns 0 for every non-AUDUSD symbol (no network).
  * scanner skips score == 0 exactly; validate_signal rejects RR outside [0.5, 10] and broken stop/target geometry.
  * Quality is classified BEFORE the trend/momentum confidence boost (unified_scorer.py:648-651 vs 693-698).
- 22:08 Speed: production generate_signal = 42-46 ms/call (pandas-3 overhead in IndicatorPipeline.calculate: column
  inserts on arrow-string index; `future.infer_string=False` only -> 34 ms, outputs identical). Full grid would need
  ~2M calls -> infeasible in the timebox. Plan: exact numpy replica (lockstep per-window recursions for EMA/MACD/ATR/KAMA/OBV-EMA,
  window-exact ATR- and BB-width percentiles), VALIDATED against production generate_signal on random windows per market.
- 22:20 Advisor: run the PRODUCTION scorer in 8 processes on a coarse, calendar-aligned grid instead of a replica. Done.
  FIDELITY BUG AVOIDED: `TradingConfig()` (default ctor) has empty per_market_indicators -> us_stock overrides silently lost.
  Production factory is `TradingConfig.from_config_yaml()` (paper_trader_v4.py:516); asserted us_stock ema_fast == 12.
- Scoring job: work/S1_rescore/score_grid.py (exp intraday | us5m | daily), outputs scores/<exp>/*.parquet,
  tasks/grids in scores/<exp>_tasks.csv. Per decision bar i: raw window ceil(1.35N) bars -> dropna -> clean_bad_ticks
  (P1 live replica, per window) -> tail(N) -> OHLCVValidator error rules -> production generate_signal. N = live frame
  length (P1 4.3): EU 4h 179, futures 301, CFD 179 (US indices 120), Asia 1h 353, EM 1h 419, US 5m 389, daily 179 (my choice).
  Grid: key = local calendar day * B + bar-of-day, keep key % g == 0 (aligned across symbols, holiday-proof):
  EU 4h g=4, futures 4h (NY hour//4 slots) g=5, Asia/EM 1h g=5, CFD own calendar g=2, US 5m g=12 (coarsened), daily
  every 10th business day (coarsened). Futures micro/full pairs deduped by Yahoo ticker (35 series). Throughput ~160 calls/s.
- 22:55 END-TO-END CHECK (e2e_check.py, e2e_check_4h.py -> results/e2e_check_5m.csv, e2e_check_4h1h.csv): scoring the
  bot's own cached frames with my dispatch reproduces the score the bot LOGGED in signals.parquet EXACTLY (|diff| = 0.0):
  5m US 106/106 frames, Asian 1h 13/13, emerging 1h 3/3, EU 4h 2/2. Futures/CFD 4h: no cached frame matched a logged scan
  (final 4h fetch was after signal logging stopped) -> futures dispatch = same code path as EU (global params);
  CFD path (CfdIndexScorer + VIX z from local ^VIX closes before the decision date) is NOT verified end-to-end.
  (us_stock 1h cached frames do not match: live scored US on 5m; the 1h frames were not the scored ones.)

## Results A — intraday at the live timeframe (4h EU/futures/CFD, 1h Asia/EM), 2023-10/12 -> 2026-10-22
Scored 117,546 completed-bar decisions (222 series: EU 147, futures 35, CFD 10, Asia 27 + EM 3) in 659 s
(run_intraday.log). Analysis: analyze.py intraday -> results/intraday_*.csv; summarize.py -> results/intraday_summary.txt.
Cmd: cd work/S1_rescore && python -B score_grid.py intraday && python -B analyze.py intraday && python -B summarize.py intraday
- Pooled rank IC of the composite (non-overlapping, 95% weekly-block bootstrap, ~140 blocks), ALL groups (ranks within group):
  1b +0.003 [-0.013,+0.021] | 4b -0.005 [-0.024,+0.016] | 24b -0.022 [-0.064,+0.018] | 1d -0.001 [-0.023,+0.019] |
  3d -0.017 [-0.052,+0.016] | 5d -0.011 [-0.053,+0.033] | 10d -0.011 [-0.073,+0.044] | 20d -0.014 [-0.079,+0.050].
  => no horizon has predictive power; point estimates are ~0 or slightly negative everywhere.
- By group: european ~0 at all horizons (|IC| <= 0.018); futures ~0 (10d +0.088 [-0.025,+0.179] n.s.); asian negative
  (-0.012..-0.098; 1d -0.034 [-0.067,-0.004]); CFD negative (5d -0.125 [-0.230,-0.012], 20d -0.207 [-0.351,-0.041]; 10 indices).
- Cross-sectional IC (mean per timestamp): all |IC| <= 0.03 except Asia 10d -0.114 and futures 10d +0.100 (k=34-40 x-sections).
- Components: no component beats the composite meaningfully; BH over 184 exploratory pooled-IC cells (6 comps x 4 groups x 8
  horizons, NaN CFD-volume cells excluded): 0 significant at q = 0.10. Pattern: trend/volatility components weakly NEGATIVE,
  reversion weakly POSITIVE in Asia and CFD (contrarian), i.e. the trend-following core is, if anything, anti-predictive.
- Stability: half-year pooled ICs flip sign (ALL 1d: 2024H1 -0.000, 2024H2 -0.030, 2025H1 +0.049, 2025H2 -0.021, 2026H1 +0.018,
  2026H2 -0.050). Live window 04-15..05-27 replay: ALL 3d -0.107 [-0.21,-0.03], others n.s.
- Score buckets: forward returns flat across buckets (20d: score<=-60 +1.44%, score>=60 +1.42%; 1b all buckets 0.00-0.02%).
- Entry rule R45 (|score - VIX penalty| >= 45, EXCELLENT/GOOD, RR >= 1.2, ER >= 0.2, validate_signal, VIX < 35), signed,
  ALL groups, pre-declared PRIMARY: gross per signal ~0 at every horizon (1b +0.004%, 1d +0.013%, 5d +0.13% [-0.13,+0.37],
  10d +0.18% [-0.25,+0.58]); NET of realistic IBIE cost: 1b -0.23% [-0.25,-0.21], 4b -0.21%, 1d -0.23% [-0.29,-0.17],
  3d -0.23% [-0.41,-0.02], 5d -0.11% [-0.35,+0.13], 10d -0.06% [-0.46,+0.31], 20d -0.21%. As-run cost: -0.3..-0.5%.
  Longs slightly > shorts (5d long gross +0.32% [+0.04,+0.61]; shorts negative) = equity drift, not skill.
- Pass rate: R45 fires on ~31% of all grid decisions (core45 ~37%) -> the gate is not selective.
- Decile long-short (top-bottom decile of composite per timestamp): gross spreads ~0 (|spread| <= 0.1% at <= 1d, CIs span 0)
  except futures 10d +2.7% [+0.6,+5.0] (34 x-sections; isolated, not supported by IC CI). Turnover 1.1-1.9 legs/period
  (55-95% of each leg replaced per period) -> net spreads negative everywhere except that futures cell.

## Results B — US stocks at the live 5m timeframe, ONLY ~60 sessions (Yahoo limit): 2026-08-06 -> 2026-10-22
Scored 39,896 decisions (113 series, every 12th 5m bar; run_us5m.log, 219 s). Daily blocks (55) -> CIs optimistic for >= 3d.
- Pooled composite IC: 1b (5 min) -0.039 [-0.068,-0.011] (BH-significant), 4b -0.019 [-0.044,+0.007], 24b +0.012
  [-0.021,+0.045], 1d -0.048 [-0.110,+0.010], 5d -0.089, 10d -0.165, 20d -0.149 (CIs span 0; 10d/20d have 5/2 x-sections).
  Cross-sectional IC 1b -0.030 [-0.050,-0.009]. Reversion component +0.045 at 1b, trend/momentum/volatility/volume negative:
  at 5-min horizons the score is mildly ANTI-predictive (short-term reversal), the opposite of what it is used for.
- Entry R45 gross per signal: 1b -0.019% [-0.040,+0.002]; 24b +0.015%; 1d -0.34% [-0.73,+0.04]; net of 0.20% RT: -0.22%
  (1b), -0.19% (24b), -0.54% (1d). Pass rate 17.5% of decisions.
- Score distribution sanity (live_vs_replay.py -> results/live_vs_replay.csv): replay over the live window vs logged live
  scores: median |score| / share passing core45: european 36.3/0.416 vs live 36.0/0.399; futures 32.3/0.356 vs 31.3/0.324;
  asian 37.6/0.444 vs 37.2/0.423; CFD 9.8/0.000 vs 9.0/0.000 -> completed-bar replay produces the same signal mix as live.
  CFD scorer essentially never reaches |score| >= 45 (core45 share 0.000-0.002) -> CFDs are untradeable under R45.

## Results C — daily bars, all symbols, last 10 years (2016-10-31 -> 2026-10-19)
Scored 71,140 decisions (332 series; every 10th business day; N = 179 daily bars = my choice, no live analog; adjusted
OHLC as live 1d). Monthly blocks (119). run_daily.log 356 s; results/daily_summary.txt.
- Pooled composite IC: 1d -0.005 [-0.033,+0.025], 3d -0.023 [-0.059,+0.012], 5d -0.025 [-0.057,+0.006], 10d -0.023
  [-0.047,+0.004], 20d -0.044 [-0.087,+0.001]. European 5d/10d/20d -0.032/-0.031/-0.068 (CI excl. 0); US ~0; BH: 0 of 175
  exploratory cells significant at q = 0.10.
- Cross-sectional IC ~0 everywhere (|IC| <= 0.023; US +0.009..+0.018 n.s.).
- Score buckets INVERTED at 10-20d: score <= -60 -> +0.90% (10d) / +1.95% (20d); score >= 60 -> +0.39% / +0.56%.
- Half-years: 21 half-years, pooled IC sign flips; worst 2018H2 (-0.15..-0.20), best 2020H2 1d +0.099. No stable edge.
- R45 primary (ALL, both sides): gross 1d -0.00%, 3d -0.06%, 5d -0.09%, 10d -0.08% [-0.34,+0.18], 20d -0.26%; net realistic
  -0.22% [-0.29,-0.15] (1d), -0.28%, -0.31%, -0.30% [-0.59,-0.03] (10d), -0.49% (20d). Longs gross 10d +0.36% [-0.01,+0.71]
  (market drift), shorts gross 10d -0.81% [-1.26,-0.36], 20d -1.37% [-2.69,-0.10].
- Deciles: scattered cells (US 3d +0.40% [+0.01,+0.78], Asia 20d +2.6%, futures 5d -0.65%), no consistent sign.

## Break-even IC and persistence (extra_metrics.py <exp> -> results/<exp>_breakeven_ic.csv, <exp>_r45_persistence.csv)
- IC needed for a top-bottom decile book to cover turnover x realistic RT (normal approx): EU 4h 1d 0.065, 5d 0.039, 20d 0.019;
  Asia 1h 1d 0.073; futures 1d 0.010; US 5m 1b 0.38, 1d 0.038; daily US 1d 0.042, 20d 0.008; daily EU 1d 0.091, 20d 0.020.
  Observed cross-sectional ICs are 0.00 +/- 0.03 at every one of these horizons.
- R45 persistence: of signals passing R45, only 48-57% still pass in the same direction at the next grid point (4-5 bars,
  intraday) and ~30% after 10 business days (daily) -> short-lived signals, high implied turnover.

## Excess-return test (advisor request) — excess_test.py <exp> -> results/<exp>_r45_excess.csv
R45 signal return minus the mean forward return of ALL scored rows in the same (group, timestamp) cross-section (>= 5 names),
winsorized per group/horizon, block bootstrap. R45-long is the variant closest to live (live traded mostly long; regime /
sector filters omitted here).
- daily ALL long: raw +0.051% / +0.039% / +0.114% / +0.367% (1/3/5/10d) vs unconditional mean +0.047/+0.123/+0.221/+0.529%;
  EXCESS +0.007% [-0.034,+0.046], +0.007%, +0.007% [-0.102,+0.115], +0.003% [-0.140,+0.156]. Shorts excess +0.000..+0.081%.
- intraday ALL long excess: 1b +0.003% [-0.011,+0.017], 4b -0.002%, 24b +0.010%, 1d +0.013% [-0.019,+0.047].
- futures daily long excess: 3d -0.23% [-0.42,-0.04], 5d -0.32% [-0.53,-0.11], 10d -0.43% [-0.75,-0.11] (anti).
- US 5m long excess 1b -0.022% [-0.038,-0.004] (anti, reversal).
=> The long side's positive raw return is market drift; the score's selection adds ~0.

## Results D — US stocks on 1h bars over ~2 years (NOT the live timeframe; labelled timescale approximation)
score_grid.py us1h (113 series, N = 179 1h bars, grid key day*8+rank, g=5; 106,345 decisions, 539 s) -> analyze/summarize us1h.
- Pooled composite IC: 1b +0.003 [-0.014,+0.020], 4b -0.012 [-0.030,+0.005], 24b -0.004, 1d -0.004 [-0.033,+0.022],
  3d -0.023, 5d -0.030, 10d -0.024, 20d -0.049 [-0.161,+0.061]. CS IC |.| <= 0.023, all CIs span 0. BH 0/48.
- R45 net (0.20% RT): 1b -0.19% [-0.22,-0.17], 4b -0.20% [-0.27,-0.14], 1d -0.11% [-0.22,+0.01], 3d -0.29% [-0.59,+0.04].
- Long excess vs cross-section: 1b +0.002%, 4b +0.038% [-0.008,+0.083], 1d +0.068% [+0.005,+0.134] (p 0.04, one cell of many;
  does not survive multiple testing; < 0.20% round trip in any case).
=> Same picture as the live-timeframe runs: no usable predictive power.

## Repo check
git -C "<repo>" status --porcelain -> see final line below.
Result (2026-10-22, end of S1): `git status --porcelain` printed nothing (0 lines, exit 0) -> repo clean.
All Python ran with -B (multiprocessing spawn children inherit it); no .pyc/.lock written under src/ or data/ during this
session (find -mmin -150). The only recently touched repo files are backtests/__pycache__/*.pyc, which this agent never
imported (another agent's imports; gitignored).

## Caveats (S1)
- Completed-bar replay = forming-bar fix applied; live scored the partial last bar (frozen up to the 4h cache TTL). The
  replay's score mix matches live closely (live_vs_replay.csv), but the exact live signal sequence is not reproduced.
- Entry rule is signal-level only: regime (SPY), sector-regime, correlation, cash, position-limit, cooldown and circuit-breaker
  filters are omitted; exits are fixed horizons, not the bot's stops/targets/trailing/partials.
- Grids were coarsened for the timebox (EU 4h every 4th bar, futures/Asia every 5th, CFD every 2nd, US 5m every 12th, daily
  every 10th business day); non-overlap enforced per horizon. US 5m: only ~55 usable sessions (2026-08-06..10-22), daily
  blocks -> CIs optimistic beyond 1d. Daily window N = 179 bars is my choice (no live analog). US-on-1h is not a live timeframe.
- Forward returns: intraday bars are split- but not dividend-adjusted (ex-dividend drops count against longs, ~0.2% over 20d
  for EU payers); futures are continuous front-month with roll jumps (winsorized 0.5/99.5% per group for means); CFDs are
  cash-index proxies (no basis, financing modelled as 0.02%/day).
- Costs are approximations from F2_costs (realistic IBIE Tiered + ~5 bps/side; UK SDRT / FR-IT FTT on buys not added).
- CFD dispatch not verified end-to-end; VIX z-score input approximated from local ^VIX closes dated before the decision.
- Futures micro/full pairs deduped by Yahoo ticker (35 series); 4 symbols without data (ROG.SW, LC, 1COV.DE; BEZ.L/SDR.L 1d).
