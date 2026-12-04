# verify F3_signals: primary IC claim (lens: statistics)

Verifier agent, 2026-10-22 ~22:42-23:05 local. Status: COMPLETE (verdict at the end).
Work dir: `recon/work/verify/F3_signals/ic_stats/`. Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B`, `PYTHONIOENCODING=utf-8`.

Claim under test (F3_signals TL;DR 1): live score did not predict forward returns at >= 1h (entry next 1h open).
Primary: pooled Spearman IC(score, 1d total return demeaned by date x xs_group), non-overlapping mid-session daily set,
-0.037 [-0.084, +0.013], p = 0.16, n = 6,415 over 25 dates. XS IC ~0 at 1h/4h/1d/3d. 17-test grid min q_BH = 0.20.

## Step 1. Re-execution (exact reproduction)
- Copied `f3_common.py f3_skip_hourly.py f3_panel.py f3_ic.py` into the verify dir; only change: `f3_common.load_panel`
  reads the panel rebuilt in the verify dir (`work/verify/F3_signals/ic_stats/panel_hourly.parquet`).
- Ran, from the verify dir: `f3_skip_hourly.py > f3_skip_hourly.log` (502,238 rows, sum n 3,647,641 = DB SKIP total),
  `f3_panel.py > f3_panel.log` (66,315 panel rows, 340 symbols; identical to original log except runtime secs),
  `f3_ic.py > f3_ic.log`.
- Result: `f3_ic.log` is byte-identical to the original; `ic_summary.csv` and `ic_by_group.csv` max abs diff 0.0.
  So the quoted numbers are reproduced exactly (same seed). The question is whether they are robust.

## Step 2. Small-cluster inference, autocorrelation, data quality, spec variants
Script: `work/verify/F3_signals/ic_stats/v1_altspecs.py` -> `v1_altspecs.log`, `v1_altspecs.csv` (runtime ~19 s).
Inference per spec: pooled Spearman + day bootstrap (B=1000, L=1; primary also L=2,3); delete-one-date jackknife with t_{nd-1};
per-date IC series (Spearman within date, all groups) mean with t-CI, Newey-West lag 2, 200k random sign flips; lag-1 ACF.

Primary (1d, date x group excess, mid-session, 6,415 obs / 25 dates):
| inference | IC / mean | 95% CI | p |
|---|---|---|---|
| published day bootstrap L=1 | -0.037 | [-0.084, +0.013] | 0.162 |
| bootstrap L=2 / L=3 | -0.037 | [-0.081, +0.012] / [-0.081, +0.015] | 0.118 / 0.158 |
| delete-one-date jackknife (t_24) | -0.037 | [-0.091, +0.017] | 0.169 |
| per-date IC mean, t_24 | -0.045 | [-0.102, +0.011] | 0.112 |
| per-date IC, Newey-West lag 2 | -0.045 | | 0.085 |
| sign-flip randomisation | -0.045 | | 0.112 |
Per-date IC: sd 0.138, lag-1 ACF -0.14 (no positive serial dependence), 14/25 dates negative. Power: MDE(80%) ~ 0.08.
The upper bounds (+0.011..+0.017) exclude a positive 1d IC above ~+0.02 at 95% in this window.

Effective-N / data-quality findings (not addressed in F3):
- The 25 dates include 3 Sundays (futures only, 20-24 obs each), 05-25 holiday (103 obs, no US), 04-28 (no EU) and
  05-27 (no US). With L=1 each counts as a full independent block.
- 771 of 6,415 (12%) "1d" windows are < 20 h: holiday truncations (EU 04-30 -> 05-01 closed; US 05-22 -> Memorial Day)
  and open-entries where "+1 BDay same clock" lands on the previous close (EU 05-27: 141 rows), i.e. open-to-close only.
- Dropping those dates and the < 20 h windows: IC -0.050 [-0.099, +0.013] p=0.10 (jk [-0.111, +0.011]); 5,384 obs / 19 dates.

Spec variants (1d; full table in v1_altspecs.log):
| spec | IC | boot CI | jk CI | per-date t p |
|---|---|---|---|---|
| price return (no div) | -0.037 | [-0.084,+0.014] | [-0.092,+0.017] | 0.116 |
| demean by date only | -0.030 | [-0.085,+0.028] | [-0.092,+0.033] | 0.235 |
| vol-scaled excess (/symbol sd) | -0.043 | [-0.086,+0.007] | [-0.096,+0.010] | 0.052 (NW 0.048) |
| ATR-scaled excess (ex-ante) | -0.035 | [-0.076,+0.012] | [-0.086,+0.015] | 0.063 |
| stocks only EU+US | -0.040 | [-0.093,+0.014] | [-0.100,+0.020] | 0.205 |
| EU only / US only | -0.043 / -0.041 | span 0 | span 0 | 0.36 / 0.33 |
| ex futures & cfd | -0.033 | [-0.083,+0.018] | | 0.230 |
| drop futures roll-span windows | -0.034 | [-0.082,+0.018] | | 0.137 |
| first / last sample of day | -0.020 / -0.050 | [-0.067,+0.029] / [-0.104,+0.003] | | 0.30 / 0.061 |
| no Yahoo-ticker dedupe | -0.035 | [-0.083,+0.018] | | 0.178 |
| raw total return (no demeaning) | -0.040 | [-0.103,+0.027] | | 0.235 |
| gate-passing only (|s|>=45, GOOD+) | -0.074 | [-0.161,+0.016] | [-0.173,+0.025] | 0.446 |
| score>0 only / score<0 only | +0.027 / -0.084 | [-0.032,+0.092] / [-0.131,-0.038] | / [-0.135,-0.033] | 0.98 / 0.018 |
| within-symbol TS (full-window demeaned) | -0.094 | [-0.154,-0.030] | [-0.165,-0.023] | 0.006 |
OLS winsorised excess on score/10, day-clustered CR1: -0.017% per 10 pts [-0.045, +0.010], p=0.21.

No specification produces a positive IC with a CI excluding zero. Every point estimate except score>0 is negative.

## Step 3. The within-symbol negative IC is a Stambaugh/Nickell artifact
Script: `v2_ts_bias.py` -> `v2_ts_bias.log`.
- The score reacts to just-realised returns: within-symbol corr(score_{t+j}, y_t) = +0.29 (j=1), +0.16, +0.11, +0.04 (j=5).
  Score AR(1) is 0.50 and the median T per symbol is 20, so demeaning by the full-window symbol mean injects negative bias.
- Real-time demeaning (score minus its expanding PAST mean, k>=3): -0.028 [-0.105, +0.046] p=0.47 vs raw y;
  -0.028 [-0.082, +0.032] vs date x group excess.
- Placebo, same full-window estimator on returns starting 1/2/3 days later: -0.089 / -0.080 / -0.079 (p 0.001/0.024/0.12).
  Equally "significant" at horizons it should not reach -> bias, not prediction.

## Step 4. Cross-sectional IC per horizon (claim: about 0 up to 3d)
Day-averaged bucket ICs, t-test (df = days-1), vs the published bucket-weighted day bootstrap:
- 1h: -0.008 [-0.048, +0.032] p=0.68 (published -0.003 [-0.022, +0.015]).
- 4h, phase-dependent: bucket-weighted -0.010 / -0.049 / -0.041 / -0.004 for phases 0-3. Phase 1's published-method
  bootstrap CI [-0.093, -0.006] excludes 0; its day-averaged t p=0.066. So 4h is "zero to mildly negative", not
  exactly 0. F3 checked phases only for pooled_ex (section C), not for xs IC.
- 1d: -0.020 [-0.094, +0.055] p=0.59.
- 3d, phases 0/1/2: -0.004 / -0.038 / -0.007, t-CIs about +/-0.13-0.18 over 8-9 dates (uninformative).
- BH reproduced: min q = 0.012 x 17 = 0.204. The 3d grid p-values come from bootstraps over 8-9 dates
  (anti-conservative), so the true q values are, if anything, larger.

## Verdict: CONFIRMED (with sharpened wording)
Reproduced exactly. It is robust to inference method (jackknife, t, NW, sign-flip, L=2/3) and to 15 spec variants.
The robust statement is "no positive predictive power at >= 1h; point estimates uniformly zero-to-negative
(-0.02..-0.05 cross-sectional); positive 1d IC above ~+0.02 excluded at 95% in this window".
Caveats: the effective N is lower than 25 full dates, 12% of 1d windows are truncated, 4h xs IC is phase-dependent,
and the only robust significant negatives are a post-hoc subset (score<0) or a biased estimator (within-symbol TS).
One 4-week regime; MDE(80%) ~ 0.08.

Short-window check (one-liner over the daily set): EU 05-27 entries 07:00 -> exit 05-27 16:00 (9 h); US 05-26 13:30 -> 20:30 (7 h);
EU 05-25 07:00 -> 16:00 (9 h); US 05-22 16:30 -> 20:30 (4 h, Memorial Day); EU 04-30 11:00 -> 16:00 (5 h, May 1 closed).
So these "1d" returns are intraday-only: either open-entries after an overnight with no mid-session sample, or holiday truncations.

Repo hygiene: `git -C "<repo>" status --porcelain` -> empty output, exit 0 (~23:05 local). No repo imports; DB opened `?mode=ro`.
