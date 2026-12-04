# verify_S1_rescore_components_di — adversarial data-integrity check of S1 "components vs composite" claim

Verifier lens: data-integrity (re-run, joins, windows, duplicates, tz alignment, labels, survivorship, look-ahead).
Started 2026-10-22 ~23:30 local. Work dir: recon/work/verify/S1_rescore/components_di/ (own subdir; root, di/, di_r45net/,
stats/, code_fidelity/ belong to other verifiers and are not touched). Python: tradebot env, -B.

## Claim under test
No single component beats the composite; trend/momentum/volatility/volume ICs weakly negative, reversion weakly positive
(Asia, CFD, US 5m, daily EU/emerging); every cell |IC| < 0.07; only US 5m cells survive BH (6/48): composite -0.039
[-0.068,-0.011], reversion +0.045; untradeable: |IC| ~0.04 vs break-even 0.38 at 1 bar (0.20% RT).

## Log
- Copied S1 analyze.py, summarize.py, extra_metrics.py, score_grid.py into components_di/ (md5 identical before edits).
- 23:35 RE-EXECUTION (exactly what I ran): cd work/verify/S1_rescore/components_di && PY -B analyze.py us5m (reads S1's
  scores/us5m/*.parquet read-only; RES redirected to components_di/results) && PY -B summarize.py us5m && PY -B
  extra_metrics.py us5m. All 10 outputs (us5m_ic, cs_ic, decile, rule, half, bucket, ts_ic, summary.txt, breakeven_ic,
  r45_persistence) are BYTE-IDENTICAL to S1's results/. Claimed numbers reproduce: score 1b -0.0394 [-0.0693,-0.0121],
  reversion +0.0448 [+0.0166,+0.0747], 6/48 BH cells (all at 1b: reversion, trend, volume, score, volatility, momentum),
  n=39,896, 55 daily blocks; IC_be 1b = 1.5126 legs x 0.002 / (2 x 1.755 x 0.00226) = 0.381.
- Counter-evidence already in S1's OWN component tables (results/<exp>_summary.txt, "components vs composite"):
  * "every cell |IC| < 0.07" is FALSE as worded (holds only for the ALL rows, max |IC| 0.046). Per-group cells:
    US 5m score 10d -0.165, 20d -0.149; volatility 20d -0.199; reversion 20d +0.184; trend 10d -0.177.
    intraday Asia 10d score -0.098, volume -0.117; CFD score 5d -0.125, 20d -0.207, trend 20d -0.170;
    futures 10d trend +0.101, volatility +0.084; daily emerging 20d trend -0.177, score -0.175; daily CFD 20d trend -0.126.
    (all thin cells: few non-overlapping obs / 3-10 series; none BH-significant -> noise, but the bound is wrong.)
  * "consistent sign pattern" is OVERSTATED: EU intraday (147 series, largest group) has momentum POSITIVE and reversion
    NEGATIVE at 1b/4b/24b (+0.011/-0.004, +0.008/-0.005, +0.023/-0.017), volatility positive at 6/8 horizons; futures
    intraday 10d trend/momentum/volatility +0.101/+0.080/+0.084 with reversion -0.074; daily futures reversion -0.000/-0.009.
  * "no single component beats the composite": at US 5m 1b reversion +0.045 (CI excl. 0) vs composite -0.039 (CI excl. 0)
    -> in signed terms the reversion component beats the composite in exactly the cells the claim highlights;
    |IC| of volatility (0.046) and reversion (0.045) also exceed |composite| (0.039). Paired test below.
- 23:38 Launched score_next.py (production scorer on bar i+1 for every 6th unique S1 us5m key x 113 symbols, 4 workers)
  to measure per-5-minute decile turnover (S1's 1.51 legs is measured between grid keys 12 bars = 1 hour apart).
- 23:45 table_audit.py (S1 results/<exp>_ic.csv, read-only; cmd: PY -B table_audit.py; log components_di/table_audit.log):
  * |IC| >= 0.07 in 42 of 407 per-group exploratory cells (9 with CI excluding 0: intraday CFD 3d trend -0.099, 5d score
    -0.125, 20d score -0.207 / trend -0.170; intraday Asia 10d score -0.098, volume -0.117; daily emerging 10d trend -0.118,
    20d score -0.175 / trend -0.177). Bound holds only for intraday ALL (max 0.031) and daily ALL (max 0.046) rows.
  * Sign shares (trend/mom/vol/volume negative | reversion positive): EU intraday 0.31 | 0.25 (REVERSED), futures intraday
    0.66 | 0.62, daily futures 0.75 | 0.60, intraday Asia 0.91 | 1.00, CFD 0.96 | 0.75, daily EU/emerging/CFD 1.00 | 1.00,
    us5m 0.88 | 0.88.
  * BH q=0.10: per-experiment families 6 (S1 bootstrap p) / 7 (normal-approx p, adds us5m 20d volatility, 2 blocks);
    JOINT family of all 407 cells (intraday+daily+us5m): 0 with either p.
- 23:50 di_us5m.py (S1 us5m_scored_with_fwd + raw 5m parquet; cmd: PY -B di_us5m.py; log di_us5m.log, results/us5m_di_alt.csv):
  * J1 raw.index[raw_i]==ts: 0 mismatches / 39,896; 0 duplicate (symbol, ts); f_1b recomputed open[i+1]->close[i+1]: max
    |diff| 0.0. Bars 09:30-15:55 ET only (regular session; Yahoo tz OK); 96.6% of sessions have 78 bars; 1b exits crossing a
    session: 5 rows (4b: 26), from sessions with missing bars; last session 2026-10-22 partial (65 bars). 55 sessions.
  * Near-duplicates: GOOG/GOOGL 5m return corr 0.994, score corr 0.969; BRK-A/BRK-B 0.728 (BRK-A sparse, 2,812 bars).
  * 1b alternative specs (composite | reversion, 95% day-block CI, B=2000):
    base -0.039 [-0.070,-0.011] | +0.045 [+0.015,+0.076]   (reproduces S1)
    drop GOOG+BRK-A -0.039 | +0.044 ; drop 8 micro-caps -0.042 | +0.046 ; drop median price < $10 -0.046 | +0.050
    excess (minus key x-section mean) -0.037 [-0.061,-0.013] | +0.042 ; cc close[i]->close[i+1] -0.046 | +0.060
    ONLY rank-0 (09:30 bar) decisions, n=3,014: -0.122 [-0.211,-0.032] | +0.124 [+0.026,+0.220]
    EXCL rank-0, n=36,882: -0.027 [-0.055,+0.000] | +0.031 [+0.004,+0.058]; 10:00-12:30 -0.029 [-0.069,+0.013] (all comps span 0)
    SKIP-1 (one-bar delay, open[i+2]->close[i+2]): +0.006 [-0.026,+0.036] | -0.011 [-0.036,+0.012]  -> effect vanishes.
  * BH over the 48 us5m cells with 1b cells replaced: excl rank-0 -> 0 of 48; skip-1 -> 0 of 48 (bh_excl_rank0.log).
  * Paired bootstrap (same day draws) us5m 1b: |IC(comp)| - |IC(score)|: volatility +0.007 [-0.009,+0.023], reversion +0.005
    [-0.010,+0.021], others ~0 -> no component significantly stronger; signed reversion - score +0.084 [+0.027,+0.144]
    (trivial: opposite sign).
- 23:55 paired_all.py intraday|daily (S1 non-overlap selection copied verbatim; composite ICs reproduce S1 exactly, e.g.
  intraday 1b +0.0035, daily 20d -0.0436): |IC(comp)| significantly > |IC(score)| in 0 of 40 intraday and 0 of 25 daily ALL
  cells; signed comp > score significant in 2 of 40 intraday (momentum 24b +0.023 [+0.000,+0.046], 5d +0.024 [+0.002,+0.043])
  and 0 of 25 daily. -> "no component beats the composite" HOLDS in magnitude.
- 23:58 Break-even re-specification (score_next.py + turnover_bar.py; production scorer on bar i+1 for 60 sampled keys x 113
  symbols = 6,710 rows, 6,687 exactly 5 min after the base bar; results/us5m_turnover_per_bar.csv):
  score autocorr bar->bar 0.910 (reversion 0.564). Decile turnover per 5-min bar: composite 0.624 legs [0.585,0.662]
  (S1 used 1.513 legs measured between grid keys 1 hour apart) -> per-bar IC_be = 0.157 [0.147,0.167] (reversion-only book
  1.335 legs -> 0.336; volatility 0.276). Observed |IC| 0.039 pooled / 0.030 CS is still ~4-5x below. Direct: reversal decile
  book gross +0.023%/bar (S1 1b spread -0.00023 [-0.00043,-0.00002]) vs cost 0.624 x 0.20% = 0.125%/bar -> net -0.10%/bar.
  A hold-1-bar-and-exit book (2 legs) would need 0.50. => "untradeable" holds; "break-even 0.38" is mis-specified (2.4x high
  for a per-bar rebalanced book).
- Re-score determinism: PY -B score_grid.py us5m --workers 4 --every 16 (8 symbols: AAPL BMNR DNN IE META PANW SNAP ZS,
  2,836 rows) vs S1 score files: 0 cell mismatches, max numeric diff 0.0 (compare_rescore_us5m.log).
- Labels/code: components dict keys trend/momentum/volatility/volume/reversion (unified_scorer.py:755-759) = S1's c_* columns;
  composite = weighted sum incl. +reversion (630-636) -> reversion is bullish-positive; sign interpretation valid.
- Survivorship/look-ahead: score window ends at bar i (score_grid.py:136), entry open[i+1]; universe = today's watchlist over
  the last 55 sessions (survivorship negligible for 2.5 months; validator selection would favour the score, IC is negative).
- git -C <repo> status --porcelain: empty (0 lines, exit 0).

## Verdict: WEAKENED
Pipeline is clean and exactly reproducible; the core message (no component is a usable signal; nothing tradeable; US 5m
1b reversal is real in-sample but untradeable) survives. Overstated/wrong parts: (1) "every cell |IC| < 0.07" is false
(42/407 per-group cells >= 0.07, 9 with CI excl. 0; only the intraday/daily ALL rows obey it); (2) "consistent sign
pattern" fails in EU intraday (largest group, reversed) and futures; (3) the 6/48 BH result is fragile: 0/407 in a joint
family, 0/48 without the 09:30 opening-bar decisions or with a one-bar delay (the 1b IC is an opening-bar /
next-bar-only microstructure effect); (4) break-even 0.38 uses hourly turnover for a 5-minute hold; per-bar rebalanced
break-even is 0.157 [0.147,0.167] (still ~4x the observed |IC|).
- Wording refinements (final): (a) "no component beats the composite" HOLDS in magnitude (0 of 70 paired cells) - not a
  weakener; (b) the reversion-positive bullet is scoped to Asia/CFD/US 5m/daily EU+emerging and holds there (shares
  0.75-1.00); the objection is to the UNSCOPED "trend/momentum/volatility/volume weakly negative" bullet: EU intraday (largest
  group) only 31% negative, intraday ALL 0.69/0.75 -> no real pooled pattern; (c) excl-rank-0 BH 0/48 is approximate (only the
  six 1b cells replaced; the other 42 cells still contain rank-0 rows); (d) bid-ask bounce not tested directly: the 1b effect
  is CONSISTENT WITH an opening-bar / next-bar microstructure effect (strongest at rank 0, stronger close-to-close, gone after a
  one-bar delay); (e) none of the 42 cells with |IC| >= 0.07 is BH-significant under S1's bootstrap p.
