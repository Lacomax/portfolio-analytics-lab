# Verify F1_trades POOLED claim — data-integrity lens (WIP)

Claim: pooled gross -0.115%/trade, CI [-0.379,+0.137] union clusters, [-0.494,+0.236] 30 day-clusters; both upper bounds < cost floor ~0.32%
(US median fee 22 bps + median IB RT slippage 9.5 bps) and < booked mean cost 0.50%; net -0.616 [-0.889,-0.349]; index excess -0.248 [-0.524,+0.022];
>=0.5% edge excluded for pooled, HYBRID, MAX, SMART; not for CON/CARVER (MDE 0.56-0.60).

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/pooled_di/
(subfolder; other verifiers write into verify/F1_trades/ and verify/F1_trades/stats_lens)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir.

## Step 1 — exact re-run (DONE)
- Copied f1_common.py, slices.py, decomp.py, ib_compare.py (md5 identical to F1 originals); ONLY change: `W` in f1_common.py -> pooled_di (outputs there).
- Ran: slices.py > slices.log ; decomp.py > decomp.log ; ib_compare.py > ib_compare.log (27 s total, empty stderr).
- slices.log, decomp.log, ib_compare.log, slices_all.csv are BYTE-IDENTICAL to F1 originals (cmp). All cited numbers reproduce
  (Overall: -0.115 [-0.379,+0.137]; day [-0.494,+0.236]; net -0.616 / ci_hi -0.349; excess -0.248 [-0.524,+0.022]; MDE 0.331;
  US med fee 22.467 bps; RT slippage median 9.5 bps).

## Step 2 — per-portfolio day-cluster bounds (from re-run slices_all.csv) (DONE)
- Day-cluster 95% upper bounds: HYBRID +0.117, MAX -0.172, SMART +0.398 (all < 0.5) -> ">=0.5% excluded" holds under day clusters too.
  CON day hi +0.571, CARVER +0.712 (not excluded, as claimed). Net CI [-0.889, -0.349] confirmed (ci_lo_net in CSV).
- Note: SMART day hi +0.398 and US-venue day hi +0.304 sit near/above the 0.32 floor; the claim only uses 0.5 for portfolios, so OK.
- Already covered by sibling verify_F1_trades_slices_di.md (not redone): 892/892 ids tie to DB ?mode=ro, 0 dup ids, 0 dup (portfolio,symbol,entry_ts),
  0 overlapping holds, ret_gross_pct == price ratio, no score look-ahead, no NaN cluster keys.
- Index excess data: index files map exactly to ^GSPC/^STOXX50E/^FTSE/^N225/^AXJO/ES=F, tz-aware UTC bar-start, 100% coverage of the
  idx_key rows (US 365, EU 288, UK 49, AU 86 (.AX), JP 23 (.T), ESF 18); 63 rows (13 commodity fut + 50 MET) get no adjustment (v0_index_meta.py/.log).

## Step 3 — dividends are NOT credited in paper P&L (v1_dividends.py -> v1_dividends.log) (DONE)
- Repo grep: no dividend handling in src/ or paper_trader_v4.py (only a comment in src/utils/ib_baseline.py about IB NLV). Paper gross = raw price return.
- Window 04-15..05-22 is EU ex-div season. Dividend term per stock trade = sign*(f_exit/f_entry-1), f = close/close_raw from OHLCV 1d (div-only factor;
  splits cancel), f taken as-of the exchange-local entry/exit dates (venue tz as f1_common). Futures/MET excluded; LC has no 1d (1 trade, 0 credit).
- 154 trades get a non-zero term but most are float noise; material ones: EDP.LS x4 (+4.67 each; ex 05-05; raw -5.25% that day), RWE.DE (+1.97),
  KVUE (+1.21), LGEN.L x2. Sum +21.99 pp -> mean +0.025 pp over 892.
- Yahoo UK dividend factors are 100x too small (GBp/GBP unit bug): LGEN.L ex 04-23 factor 0.058% vs raw drop -5.57%; REL.L 0.018% vs -5.26%.
  Only LGEN.L (HYBRID, MAX; 04-22->04-23, gross -8.08% each) crosses a UK ex-date -> true credit ~5.8% each, adds ~+0.013 pp more.
- Pooled (fresh rng(SEED) per CI; baseline day boot = [-0.501,+0.235] vs 0.236 in slices.log, same spec, different rng stream):
  baseline -0.115 union boot [-0.379,+0.137] CR-t [-0.377,+0.146]; day boot [-0.501,+0.235] CR-t(G=30) [-0.500,+0.269]
  +dividends (Yahoo factors) -0.091 union boot [-0.352,+0.161] CR-t [-0.351,+0.170]; day boot [-0.474,+0.263] CR-t [-0.478,+0.296]
- Per portfolio +div day-boot hi: HYBRID +0.129, MAX -0.171, SMART +0.423 (still < 0.5).

## Step 4 — dependence/weighting alternatives (v2_dependence.py -> v2_dependence.log) (DONE)
Upper 95% bound (max of CR-t and cluster-bootstrap) for pooled gross; baseline | +dividends (UK GBp x100 fixed, mean -0.078):
- union (G=410) 0.146 | 0.180 ; entry-day (30) 0.269 | 0.294 ; exit-day (32) 0.276 | 0.307 ; symbol (164) 0.162 | 0.190
- two-way day x symbol 0.284 | 0.304 ; two-way exit-day x symbol 0.285 | 0.313 ; moving-block bootstrap over days L=3/5: 0.240/0.194 | 0.269/0.220
- collapse to 1 obs per union cluster (mean -0.060 | -0.014): iid 0.175 | 0.215 ; day-clustered 0.303 | **0.357 (CR-t), 0.325 (boot)** >= 0.32
- entry ISO-week (G=6): CR-t **0.546 | 0.558** (>= 0.32 and >= 0.5), boot 0.307 | 0.324. One-sided test of H0 mean=0.32 with week CR-t: t=-1.69, df 5, p~0.08.
=> Under the claim's own two specs the bounds stay < 0.32 even with dividends; crossings only with G=6 weeks or per-decision weighting + dividends.

## Step 5 — outliers and cost-floor provenance (v3_outliers_costs.py -> v3_outliers_costs.log) (DONE)
- ret_gross_pct range -10.25..+19.13, no unit artifacts in top-20 |ret| (prices vs 1h bars in local units). Trim/winsor 5-20 per tail: -0.114..-0.152.
- BUT the top positive outliers are stale paper ENTRY prices below the 1h bar low: NOKIA.HE x2 (+19.13%, entry 9.41 vs bar [9.55,10.05]),
  STMPA.PA (+8.12%, 39.94 vs [42.72,44.28]), IFX.DE CARVER (+8.30%, 52.8 vs [53.4,55.24]) -> paper gross is inflated on these (opposite sign to dividends).
- Cost floor: US real-IB rows (ib_real_both, n=57) median fee 23.95 bps ($2.24/RT, median notional $859) vs paper_estimate 22.02 -> 22.5 bps is real at the
  bot's sizing; US IB RT slippage median 9.4 bps (n=57; all-venue 9.5; stocks-only 13.1). Floor ~0.32-0.33% confirmed at ~$0.9-1.2K notional.
  Size dependence: US fee median 19.2 bps at $1-2K, 15.9 bps at $2-5K (n=8) -> floor ~0.25% at $2-5K.

## Step 6 — net of both integrity corrections (v4_clamp_net.py -> v4_clamp_net.log; v5_clamp_div_altspecs.py -> .log) (DONE)
- Minimal stale-price fix: clamp paper entry/exit (local units, post-May CA factors) into the [low,high] of the containing 1h bar (stocks; LC no bars).
  133 entries clamped (EU 100, APAC 21, UK 9, US 3), 30 exits. Effect on mean only -0.011 pp (EU -0.06/trade, APAC +0.04, UK +0.06) but trims outliers.
- clamp+div: mean -0.088; union CR-t [-0.319,+0.142]; day [-0.417,+0.240] (p H0 mean>=0.32: 0.008); exit-day [-0.455,+0.278] (p 0.015);
  week G=6 CR-t [-0.647,+0.470] boot [-0.513,+0.272] (p 0.060); collapse 1/ucl + day CR-t [-0.348,+0.336] boot [-0.352,+0.305] (mean -0.006).
- Weekly means (baseline): W16 +0.72 (63), W17 -0.68 (173), W18 +0.27 (186), W19 -1.38 (111), W20 +0.26 (165), W21 +0.15 (194):
  4 of 6 weeks positive; the negative pooled mean comes from W17 and W19 (05-05 EU stop-loss cluster). Week-level dependence is what makes
  the 0.32 floor not rejectable at 5% (p 0.06-0.08 across baseline/clamp+div).
- Censoring/omissions not re-estimated (cannot move the mean): 19 open positions at shutdown, 1 missing CARVER UNH full close (+15 USD), 2 legacy partial legs;
  partial-leg position-level sensitivity already in decomp.log (-0.112 [-0.363,+0.128]).

## (superseded) tentative verdict was WEAKENED — see FINAL VERDICT below

## FINAL VERDICT: CONFIRMED (reran: true), with integrity corrections and scope caveats
- Decision rule (set before the checks): a sub-claim fails only if it breaks on the claim's own estimand (per-trade mean) under a spec with >= 30 clusters.
  None does. After dividend credit (+0.037 pp, incl. fix of Yahoo's GBp/GBP 100x dividend unit bug on LGEN.L) and the minimal stale-entry clamp (-0.011 pp):
  pooled gross -0.088; union [-0.32,+0.14]; entry-day [-0.42,+0.24]; exit-day [-0.46,+0.28]; all >=30-cluster specs < 0.32 (max 0.278; +div without
  clamp max 0.313 two-way exit-day x symbol). The >=0.5% exclusion survives every spec after correction (week G=6 CR-t 0.470).
- Only crossings: 6 week clusters (0.32 not rejectable, p 0.06-0.08; uncorrected week CR-t 0.546 > 0.5) and per-decision collapse + day clusters (0.30-0.36),
  which is a different estimand (costs are paid per trade). Recorded as fragility, not a verdict change.
- Index excess (-0.248 [-0.524,+0.022]): index tickers/tz/coverage verified (v0); benchmarks are price indices, so the dividend omission cancels on a
  price-vs-price basis; not re-estimated with dividends (do not credit dividends to trades only when quoting excess).
- Cost floor: 22.5 bps US median fee is real at the bot's sizing (57 real-IB US rows: 23.95 bps, $2.24/RT, median notional $859); US IB RT slippage median 9.4 bps.
  Floor ~0.32-0.33% at ~$0.9-1.2K notional; ~0.25% at $2-5K (n=8) -> scope the claim to the bot's sizing.
- Caveat (statistics lens, not this one): weekly means W16 +0.72, W17 -0.68, W18 +0.27, W19 -1.38, W20 +0.26, W21 +0.15 -> sign driven by 2 of 6 weeks.
- Repo: git status --porcelain EMPTY (checked after all runs).
