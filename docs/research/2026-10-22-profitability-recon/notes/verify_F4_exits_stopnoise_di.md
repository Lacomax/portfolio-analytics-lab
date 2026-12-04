# verify_F4_exits_stopnoise_di — adversarial data-integrity check of the F4 "stops vs noise" claim

Verifier lens: data integrity (re-run, joins, windows, duplicates, tz, labels, survivorship, look-ahead). Started 2026-10-22 ~22:56 local.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F4_exits/stopnoise_di/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script> run from that folder.

## Claim under test (F4_exits §3 / TL;DR 4)
US stop 1.48% = 0.34x daily ATR14 (5.10%); 101/147 STOP_LOSS are US, median loss -1.25% after 1.3 h. EU stop 7.23% = 2.3x daily ATR;
16 EU STOP_LOSS at -7.0% each; EOD -2% rule acted as the real EU stop. 0.5%-of-price floor binds on 1% of US trades (US 5m ATR_live 0.61%).
Stop-width terciles: no monotone effect on mean gross.

## Step 1 — exact re-run (DONE)
- Copied f4_common.py / f4_prep.py / f4_params.py / f4_part1.py / config_window_0a877be.yaml into my dir; only change: f4_common.W -> my dir
  (so nothing in work/F4_exits is overwritten). Ran f4_prep.py (regenerates paths.pkl + trade_vol.parquet), f4_params.py, f4_part1.py.
- All three logs are byte-identical to the originals (diff empty). Section 1e numbers reproduce exactly.

## Step 2 — join / window / look-ahead integrity (v1_integrity.py -> v1_integrity.log) (DONE)
- entrydec join (P2: same portfolio+symbol, |dt|<=120 s, closest): 385 rows, |entrydec_ts - entry_ts| max 0.08 s; entrydec_price == entry_price
  (ratio q01..q99 = 1.0000); 0 duplicated decision ids; stop on the correct side 100%. Stop% vs fill price == vs decision price.
- Signal rebuild (179 rebuild-only, entries 04-28 17:22 -> 05-07 05:06): entry - signal lag median 0.15 min, max 25.6 min, 0 signals after
  entry; score sign == trade direction 179/179. Overlap with entrydec: sign agreement 385/385.
- Daily ATR look-ahead: 1d bars are 00:00-UTC date labels (checked IONQ, SAP.DE, 7203.T, ES-FUT, HSBA.L); for all 891 trades the last
  daily bar used is strictly before the local entry date (0 look-ahead rows); gap to entry date median 1 day, max 4 (weekends/holidays).
- Labels: raw DB exit_reason containing STOP_LOSS = 147 = normalized STOP_LOSS 147 (both 'STOP_LOSS' 85 and 'ExitReason.STOP_LOSS' 62).
  holding_hours == exit_ts - entry_ts exactly (max diff 0.0). No duplicate trade ids.
- Config/code drift inside the window: git diff 4e137c7..0a877be on config.yaml shows no change to stop_atr_minimum / overnight /
  EOD keys; window-era code: scorer dist = max(mult*ATR, 0.5%*bar_close) (unified_scorer.py _compute_stop_target), entry floor
  = stop_atr_min*ATR vs the LIVE tick (entry_pipeline.py ~808-829); _should_hold_overnight: Mon-Thu (UTC weekday) AND gross price
  pnl >= -2.0% AND VIX <= 30 (VIX getter failure -> 35 -> force close).

## Step 3 — STOP_LOSS / EU exit structure (v2_stops_exits.py -> v2_stops_exits.log) (DONE)
- US STOP_LOSS 101 = 70 union clusters; 61 have a known stop. Hold q10/q25/q50/q75/q90 = 0.31/0.56/1.33/3.16/20.7 h; <1 h 36%, <2 h 63%,
  overnight 21%. Cluster-level median hold 1.36 h, ret -1.28%. By portfolio: MAX 0.80 h (stop 0.64%), SMART 1.08 h (0.74%),
  HYBRID 1.53 h (1.07%), CARVER 2.97 h (1.45%), CON 20.7 h (n=5).
- Realized STOP_LOSS loss / initial stop (known stops): EU 1.03, APAC 1.04, CME 1.05 (stop measure validated on the hits);
  US 1.16 median (q75 1.43): US stops overshoot by ~16% of the distance (5-min scan sampling vs 5m-ATR stops).
- EU STOP_LOSS 16 = 12 clusters, 5 symbols (EDP.LS, ENI.MI, REP.MC, NESTE.HE, WKL.AS), ALL entered 04-29..05-05 and exited on just
  two days (05-05 x3, 05-06 x13), ALL held overnight (EOD rule let them through at > -2%), ret range -5.06..-10.25 (median -7.04).
  All 16 are rebuild-stop trades; zero EU STOP_LOSS exits in the entrydec period (05-06 entries onward).
- EU losers (132): EOD_CLOSE 58 (44%), FRIDAY 31 (23%), STOP_LOSS 16 (12%), TRAILING 15 (11%). EU gross <= -2% (85): EOD 58 (68%),
  STOP_LOSS 16 (19%). EU loser $ gross: EOD -2,518, STOP_LOSS -1,515, FRIDAY -384. All 58 EU EOD exits < -2% (median -2.95, q10 -5.56).
  Known-stop subset only (67 EU losers): EOD 21, FRIDAY 21, STOP_LOSS 16.
- Portfolio mix drives the US pooled stop: CARVER 2.78%/0.52x, CON 2.85%/0.53x, HYB 1.34%/0.31x, SMART 1.29%/0.25x, MAX 0.82%/0.14x
  daily ATR. Cluster de-dup: US 1.31%/0.32x (115 ucl), EU 7.16%/2.29x (72 ucl). entrydec-only: US 1.42/0.33x, EU 7.06/2.32x;
  rebuild-only: US 1.81/0.37x, EU 7.73/2.26x. Median(stop/ATR) 0.34 vs ratio of medians 0.29 (US).

## Step 4 — scorer 0.5% floor anchored on the bar close; alt noise; within-venue terciles (v3_floor_terc_noise.py, v4_us_width.py)
- Floor test redone vs c_signal_price (the scorer applies max(mult*ATR, 0.5%*bar_close); F4 tested the final stop vs the live tick with a
  +-0.02 pp band). 237 US signal-window trades (pre-04-28 US trades cannot be tested): scorer distance = exactly 1.5/2.0/2.5 x c_atr on
  199 (k_bar counts 83/36/82 -> c_atr IS the scorer ATR), = 0.5% floor on 25 (10.5%), 13 lack c_signal_price.
  Entry floor (4.5 x ATR_live) overrides on CARVER/CON 100%, HYB 14%, MAX 11%, SMART 13%.
  FINAL setter: ATR multiple 127 (54%), entry floor 97 (41%), scorer 0.5% floor 7 (3.0%; <= 13 = 5.5% if all 6 unknown were floor-set).
  F4 band test at +-0.02/0.05/0.10 pp: 0.8% / 3.8% / 6.3%. Bounds: scorer ATR% < 0.20% on 0.4%, < 0.333% on 16.9%; median 0.603%.
  -> conclusion "floor is not what sets US stops" holds; the "1%" figure is understated (~3% final, ~11% at scorer level).
- EU stops: stop/ATR_live = 4.50 median, entry floor binds on 99% -> EU stop = 4.5 x 4h ATR. US: stop/ATR_live 2.65 (1.5-2.5x 5m ATR for
  HYB/SMT/MAX, 4.5x for CON/CARVER). The ~7x venue gap follows mechanically from the ATR timeframe (5m vs 4h).
- Alternative noise (median daily H-L over 14 sessions, no gaps): US stop 0.40x (62% of US trades < 0.5x), EU 2.63x (100% > 2x);
  SMA-13 TR: US 0.33x, EU 2.36x. The US/EU contrast is robust to the noise measure.
- Terciles WITHIN venue (union-cluster CIs, B=5000): US tight/mid/wide (0.14/0.35/0.63x) gross -0.12 [-0.41,+0.22] / -0.04 [-0.51,+0.41] /
  +0.69 [+0.07,+1.38]: MONOTONE; wide - tight +0.81 [+0.08,+1.58]; Spearman +0.15. EU: -0.07 / -0.60 / -0.01, Spearman -0.02 [-0.20,+0.16].
  Pooled quintiles: -0.07/+0.32/+0.14/-0.25/-0.17 (non-monotone, as F4 said).
  US terciles are portfolio-sorted (tight = MAX/SMART/HYB 79/80, wide = CARVER/CON 50/79). Within groups: CON+CARVER wider-narrower
  +0.31 [-0.64,+1.23]; HYB+SMT+MAX +0.45 [-0.26,+1.17]. Same symbol & entry moment (28 clusters with both groups): wide-stop pf minus
  tight-stop pf +1.05 [+0.21,+1.96], median +0.21 (also differs in trail/partials; mean driven by a few large values).
  -> "no monotone effect" holds only for the venue-confounded pooled split; within US the data lean toward wider stops doing better.
  Honest wording: insufficient evidence of a width effect (and F4's own 1h replay STOPx0.5..x2 is low-fidelity for 5m-scale US stops).

## Verdict: WEAKENED (directionally right; all cited numbers reproduce exactly; several parts overstated)

## Step 5 — partial-exit check on the within-US width pattern (v5_us_width_nopartial.py -> v5_us_width_nopartial.log)
- Partial legs are missing from DB trades (final leg only). US known-stop trades with a partial: CARVER 16/36, HYB 27/64, SMART 29/61, MAX 2/36, CON 0/39.
- Excluding partial-exit trades: US tight/mid/wide gross -0.43 [-0.71,-0.11] / -0.47 [-0.98,+0.06] / -0.50 [-0.98,+0.06]; wide - tight
  -0.07 [-0.65,+0.53] (terciles re-cut within subset: +0.09 [-0.47,+0.68]). The +0.81 within-US difference does not survive; it was one
  barely-significant CI among ~6 tercile/quintile/half-split contrasts. Tercile conclusion: insufficient evidence of a width effect.
- Note: v3's US Spearman line printed NaN (one US known-stop trade lacks daily ATR); superseded by v4 (+0.154 on 236 trades).

## Final verdict: WEAKENED, reran = true
Numbers reproduce byte-for-byte; data integrity of joins / tz / labels / look-ahead is clean. Overstated: "0.5% floor binds on 1%"
(measurement artifact: ~3% final, 10.5% scorer-level), "hit within about an hour" (median 1.3 h; 36% < 1 h), "-7.0% each"
(-5.1..-10.3; 12 clusters, 5 symbols, two exit days), "EOD -2% = real EU stop" (main EU loss exit, but fills at -2.95% median and
let 16 overnight stop-outs through), "no monotone effect" (pooled only; insufficient evidence either way).
Repo: git status --porcelain empty (checked after all runs). Only change to the copied F4 code: f4_common.W repointed to my folder.
