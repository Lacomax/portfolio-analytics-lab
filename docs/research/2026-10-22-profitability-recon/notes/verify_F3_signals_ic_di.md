# verify F3_signals — primary IC claim, data-integrity lens

Verifier: adversarial, data-integrity lens (joins, windows, duplicates, tz alignment, labels, survivorship, look-ahead).
Claim under test (F3_signals TL;DR 1): live score did not predict forward returns at >= 1h (entry next 1h open);
primary pooled Spearman IC(score, 1d total return demeaned by UTC date x xs_group), non-overlapping mid-session daily set
= -0.037 [-0.084, +0.013], p = 0.16, n = 6,415 / 25 dates; xs IC ~0 at 1h/4h/1d/3d; Q5-Q1 -0.25%; hit_ex 47.6%; min q_BH 0.20.

Work dir: `recon/work/verify/F3_signals/di_ic/` (copies of the F3 scripts; originals untouched; `orig_outputs/` = copies of F3 outputs).
Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>` with `PYTHONIOENCODING=utf-8`, run from the work dir.

## Step 1 — re-execution (DONE)
- Only change to the copies: `f3_common.load_panel` reads `panel_hourly.parquet` from the script's own folder (the original hard-codes
  `work/F3_signals/panel_hourly.parquet`, so running the copy in place would have silently read F3's panel instead of the rebuilt one).
- Ran `f3_skip_hourly.py > f3_skip_hourly.log`, `f3_panel.py > f3_panel.log`, `f3_ic.py > f3_ic.log` (86 s total).
- Result: `f3_ic.log` byte-identical to F3's; `ic_summary.csv`, `ic_by_group.csv` identical; `f3_panel.log` differs only in elapsed seconds.
- Every number in the claim matches the rerun (1d pooled_ex -0.0370 [-0.0839, 0.0131] p=0.162; xs IC 1h -0.0031, 4h -0.0098,
  1d -0.0174, 3d -0.0167; Q5-Q1 -0.2517 [-0.6932, 0.2160]; hit_ex 0.4761 [0.4499, 0.5057]; hit_raw 0.4847 vs 0.5051; min q_BH 0.2040).

## Step 2 — data-integrity checks (in progress)
Script: `di_checks.py > di_checks.log` (all numbers below from that log unless noted).
- **Timestamp semantics OK.** `signals.timestamp` = one save time per scan (`state_manager.save_signals` sets `now_iso` once; the scanner's
  signal dict has no `timestamp` key, `scanner.py:116-143`). Empirically 8,075 distinct timestamps, median 62 rows each, 100% of rows on a
  timestamp shared by >= 10 symbols; 0 duplicate (symbol, ts).
- **No look-ahead / tz misalignment.** Median |log(signal price / 1h close)| is smallest at the bar containing ts (4h-live 11 bp, 1h-live 16 bp)
  or the one before it (5m-live US, :30-anchored, 21 bp); FUTURE bars are worse (k+1: 25-50 bp). Signal price lies inside the H-L range of the
  bar containing ts in 96-98% of D rows. Entry = first 1h bar starting strictly after ts (code-verified in f3_panel.py).
- 76 D rows have signal price > 300 bp from every nearby bar: all CRWD/TIT.MI/HON/KLAC/8035.T (post-window corporate-action level factors,
  uniform over the window, no in-window jump > 15% for them) + 4 stray rows. Returns unaffected (same series at entry and exit).
- **Time-window defect (new): 771 / 6,415 D rows (12.0%) have a realized "1d" window < 20 h** (4-11 h). Two causes:
  (a) holidays: T = entry + 1 BDay lands on a closed day -> exit falls back to the entry day's close (EU 04-30 -> May 1, US 05-22 -> Memorial
  Day, UK 05-01/05-22, CH/Nordics 05-13, Japan 05-01 Golden Week, futures 05-22);
  (b) **session-open entries**: for an entry at the first bar of the session (07:00 EU, 13:30 US) the rule "last bar ending <= entry + 1 BDay"
  has no next-day bar ending at 07:00/13:30, so the exit is the SAME day's last bar (open-to-close, 7-9 h). Whole buckets hit:
  EU 05-25 (97), EU 05-27 (141), US 05-26 (110). 377 D rows have entry delay > 12 h (overnight/weekend-carried stale score entered at the open).
  Bucket-wide truncation keeps within-bucket comparisons consistent, so the expected effect on the IC is small; tested below.
- Zero-volume entry bars: CFD 71% (cash-index proxies, volume always 0, expected), EU 8.1%, futures 5.4%; flat O=H=L=C bars <= 2.7%.
- Extreme 1d returns are real-looking earnings/theme moves (FSLY -40%, DDOG +29%, NET -23%, HUBS -21%, RGTI/QBTS +30%) plus CTEV (+-45%,
  illiquid; 36% intrabar move). UK 07:00 bars show spike-and-revert OPEN prints (BA.L gap 22%/intrabar 23% on 05-26, LLOY.L, RIO.L,
  GLEN.L, ULVR.L, RR.L, AZN.L 16-20%): bad opening prints in Yahoo 1h data -> entries at a UK session-open bar can carry a bad entry price.
- Buckets: 107 (date x group) buckets, 1 of size 1. Labels: market_group = universe for all symbols, no symbol in > 1 group.
- Near-duplicates kept as separate observations: AIR.DE/AIR.PA (1h-return corr 0.997), GOOG/GOOGL (0.995), GC-FUT/MGC-FUT (0.9996),
  EXS1.DE/IBDE40-CFD (0.981, different groups). Negligible weight (4 extra symbols of 332); tested below.
- Minute-level alignment (`di_align5m.py > di_align5m.log`): 14,993 US 5m-live signal rows (05-18..05-22) vs the bot's own cached 5m frames.
  Signal price is closest to the close of the 5m bar BEFORE the bar containing ts (median 6.1 bp; k=0 12.9 bp; future k+1 18.3, k+2 22.5 bp).
  The score saw data up to ~5 min before ts, never after: no look-ahead, UTC alignment correct.

## Step 3 — alternative specifications of the primary test (`di_alt.py > di_alt.log`, `di_alt2.py > di_alt2.log`, `di_alt3.py > di_alt3.log`)
Same machinery as F3 (pooled Spearman of score vs (date x group)-mean-demeaned return; day bootstrap B=1000, seed 12345).

| spec (1d unless stated) | n | pooled excess IC [95% CI] | p | xs IC [95% CI] |
|---|---|---|---|---|
| S0 baseline (= F3 primary) | 6,415 | -0.037 [-0.084, +0.013] | 0.16 | -0.017 [-0.085, +0.056] |
| S1 price return instead of total | 6,415 | -0.037 [-0.084, +0.014] | 0.16 | -0.018 |
| S2 drop realized window < 20 h | 5,644 | -0.051 [-0.100, +0.004] | 0.07 | -0.029 |
| S3 drop entry delay > 4 h (stale/overnight) | 6,027 | -0.046 [-0.093, +0.006] | 0.09 | -0.022 |
| S4 drop session-open entry bars | 5,945 | -0.046 [-0.092, +0.010] | 0.09 | -0.019 |
| S5 open-to-open 1d (fixes truncation) | 6,415 | -0.033 [-0.079, +0.020] | 0.22 | -0.007 |
| S6 stocks only | 5,419 | -0.033 [-0.083, +0.018] | 0.22 | -0.005 |
| S7 drop futures roll-span windows + CFD | 6,174 | -0.036 [-0.083, +0.017] | 0.19 | -0.015 |
| S8 drop corporate-action symbols + near-duplicates | 6,232 | -0.037 [-0.087, +0.016] | 0.19 | -0.018 |
| S9 median-demeaned | 6,415 | -0.021 [-0.067, +0.029] | 0.40 | -0.017 |
| S10 drop bad-open entry prints (5 rows) | 6,410 | -0.036 | 0.19 | -0.016 |
| S11 fresh-score rows only | 3,376 | -0.005 [-0.071, +0.066] | 0.93 | +0.015 |
| S12 clean combo (S2+S3+S8+S10, no CFD) | 5,288 | -0.053 [-0.101, +0.005] | 0.08 | -0.031 [-0.100, +0.048] |
| C1 first sample of the date | 6,415 | -0.020 | 0.48 | -0.023 |
| C2 last sample of the date | 6,415 | -0.050 [-0.104, +0.003] | 0.07 | -0.035 |
| A1 ALL hourly samples, bucket entry bar x group, L=2 | 50,964 | **-0.065 [-0.097, -0.026]** | **0.001** | -0.053 [-0.118, +0.020] p=0.16 |
| A2 same, open-to-open 1d | 50,964 | -0.052 [-0.093, +0.005] | 0.08 | -0.033 |
| A3 same, drop window < 20 h & delay > 4 h | 42,658 | **-0.076 [-0.113, -0.032]** | **0.001** | -0.063 [-0.136, +0.015] p=0.12 |
| A4 same, stocks only | 37,673 | **-0.042 [-0.064, -0.017]** | **0.001** | -0.013 p=0.56 |

- Construction check (`di_alt3.py`): F3's pooled statistic ranks globally; the between-bucket leak is tiny (-0.004 to -0.007 of the
  total at every spec). Clean within-bucket percentile-rank IC: D 1d -0.034 [-0.085, +0.019] p=0.23; D cleaned -0.047 p=0.12;
  ALL hourly samples 1d **-0.051 [-0.085, -0.009] p=0.02**; cleaned **-0.061 p=0.01**; stocks only **-0.038 p=0.006**.
- 1h / 4h with integrity filters (drop session-open, bad-open, zero-volume, delay > 1h): pooled -0.007 to -0.009 (1h), -0.010 to -0.016 (4h);
  xs IC -0.017 to +0.007; nothing significant. 3d within-bucket rank IC -0.020 [-0.081, +0.041].
- No specification out of 26 gives a positive 1d IC with a CI excluding 0; the largest 1d point estimate is +0.015 (xs, fresh-score rows).

## Step 4 — cluster-robust check of the negative all-samples result (`di_cluster.py > di_cluster.log`)
Per entry date: size-weighted within-bucket rank IC (one value per date), one-sample t-test (plain and Newey-West lag 1, since
1d windows overlap the next date), negative-day count, leave-one-day-out jackknife of F3-style pooled IC and of within-bucket IC.

| spec | days | per-date mean IC | t-test p (NW1 p) | neg days | F3-pooled jackknife [min, max] | within IC (jk-t) |
|---|---|---|---|---|---|---|
| D 1d tr (F3 primary sample) | 25 | -0.039 | 0.16 (0.15) | 13/25 | -0.037 [-0.050, -0.028] | -0.034 (-1.26) |
| D 1d open-to-open | 25 | -0.037 | 0.17 (0.13) | 14/25 | -0.033 [-0.046, -0.023] | -0.033 (-1.24) |
| D 1d, drop window<20h & delay>4h | 23 | -0.053 | 0.12 (0.07) | 15/23 | -0.051 [-0.067, -0.041] | -0.047 (-1.61) |
| A1 all hourly samples | 25 | -0.044 | 0.10 (0.09) | 15/25 | -0.066 [-0.075, -0.056] | -0.051 (-2.14) |
| A2 all samples, open-to-open | 25 | -0.040 | 0.15 (0.14) | 17/25 | -0.053 [-0.067, -0.042] | -0.042 (-1.48) |
| A3 all samples, cleaned | 23 | -0.061 | 0.09 (0.06) | 16/23 | -0.077 [-0.089, -0.067] | -0.061 (-2.14) |
| A4 all samples, stocks only | 22 | -0.024 | 0.25 (0.25) | 13/22 | -0.042 [-0.049, -0.034] | -0.038 (-1.98) |

- Per-date t-tests never reach p < 0.05 (best 0.06-0.09); the day-bootstrap p of 0.001-0.02 for A1/A3/A4 is anti-conservative with
  22-25 clusters. Jackknife never crosses 0, i.e. the sign is stable, but the magnitude is not significant under a cluster-robust test.

## Verdict (data-integrity lens): CONFIRMED (with caveats)
- Reproduced byte-for-byte (f3_ic.log identical). No look-ahead (code + hour- and minute-level price alignment), timestamps/tz aligned,
  joins and labels clean, duplicates / corporate actions / survivorship negligible.
- Window defect is real and code-level (f3_panel.py kd rule "last bar ending <= entry + k BDay"): session-open entries (07:00 EU,
  13:30 US) and holiday-crossing entries get the SAME-day close -> 4-11 h windows for 771/6,415 (12.0%) of the "1d" primary rows;
  377 (5.9%) "mid-session" rows are overnight-carried entries at the open. Dropping those rows moves the 1d IC to -0.046..-0.053
  (p 0.07-0.09); repairing them with an open-to-open exit gives -0.033..-0.039 (p 0.18-0.22). Either way the conclusion is unchanged.
- Across 26 specs no 1d IC is positive with a CI excluding 0 (largest point estimate +0.015, fresh-score rows). The score shows a
  stable but not significant (cluster-robust) contrarian tilt at 1d (-0.03 to -0.08); xs IC ~ 0 at 1h/4h/1d/3d holds under all filters.
- Caveats: one 4-week bull regime, 22-25 day clusters, ~26 related specs without multiplicity correction.
