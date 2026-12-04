# verify F3_signals — "no discontinuity at the 45 score gate" (lens: data-integrity)

Verifier agent, 2026-10-22 ~22:50 local. Status: IN PROGRESS.
Work dir: `recon/work/verify/F3_signals/di_threshold/` (copies of F3's `f3_common.py`, `f3_filters.py`; F3 originals untouched).
Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B`, `PYTHONIOENCODING=utf-8`, run from that folder.

## Claim under test
F3 TL;DR 4 / §4 reading 7: "The min-score gate (45) and the quality gate (the same cut) selected signals no better than
those just below the threshold. There is no discontinuity at 45." Evidence: `filters_score_bands.csv` (f3_filters.py §C):
1d signed raw |score| 35-45 -0.18% [-0.33,+0.01] vs 45-55 -0.12% [-0.26,+0.06]; 1d excess -0.15% vs -0.11%.

## Step 1 — exact re-run
`cd recon/work/verify/F3_signals/di_threshold && PYTHONIOENCODING=utf-8 python -B f3_filters.py > f3_filters.log` (20 s, exit 0,
empty stderr). Inputs: F3's `panel_hourly.parquet` + `skip_hourly.parquet` (read in place), exports/trades.parquet, DB positions (ro).
Result: `f3_filters.log` and `filters_score_bands.csv` are **byte-identical** to F3's (cmp). Numbers reproduce exactly (seeded bootstrap).
(Other verifiers — ic_stats, di_gate — independently rebuilt `panel_hourly.parquet` from exports + OHLCV and got identical logs.)

## Step 2 — what the gate actually was (code + DB, read-only)
- `src/core/entry_filters.py:_common_entry_checks` (l.546-587): quality check first (`check_quality`, min GOOD), then
  `abs(penalized_score) < min_score` rejects; penalized = VIX penalty (-10 at VIX 25-30, -20 at 30-35).
- `config.yaml` l.43-57: min_score 45 for CON/HYB/SMT/CVR; l.1242-1244: **MAX stock min_score 40**. `entry.us_stocks.min_score: 50`
  is only read by a Telegram command (`commands_market.py:730`), not by the entry filter.
- DB (`di_sql_checks.py` > `di_sql_checks.log`, SQL LIKE aggregates on decisions type='SKIP'): score-gate SKIP reasons
  'below 45' = 74,905 (CON 18,929 / HYB 25,545 / SMT 22,202 / CVR 8,229), 'below 40' = 14,256 (all MAX), **0 with
  "VIX penalty"**. snapshots.vix is NULL on every row. => effective cut was exactly |score| >= 45 (MAX: 40). No VIX distortion.
- Quality: `unified_scorer._classify_quality` (l.543-561): EXCELLENT = conf>=0.8 & |s|>=40; **GOOD = conf>=0.6 & |s|>=25**.
  Data (section-C sample U, 54,191 rows): GOOD/EXC share by band [15,25) 0%, [25,35) 96.3%, [35,40) 99.1%, [40,45) 99.9%,
  >=45: 17,300 of 17,301 (1 FAIR). => the quality gate is a **separate cut at |score|~25**, NOT "the same cut" as 45; above
  45 it is redundant. The combined gate in this window = the |score|>=45 cut (MAX: 40).

## Step 3 — integrity checks on the section-C sample (`di_threshold.py` > `di_threshold.log`)
- Look-ahead: entry_start > signal ts on all 54,191 rows (min delay 0.0003 h); bars are UTC bar-start (01 manifest). No NaN returns
  at 1h/4h/1d/3d; signal window 04-28 17:22 -> 05-27 04:47 UTC; last 3d exit 06-01 (inside OHLCV coverage).
- Duplicates: section C does NOT apply f3_common's Yahoo-ticker dedupe: 6,454 rows (11.9%, 8 tickers e.g. ES/MES) are exact
  duplicates (identical scores and bars). Deduping changes nothing material (below).
- Fuzzy assignment: the band uses the LAST score of the hour; the gate ran every 5-min scan. 17.0% of rows in [35,55) had scans
  on both sides of 45 within the hour (11-26% by sub-band). Tested a clean-hour subset (below).
- Composition [35,45) vs [45,55): EU 38% vs 40%, futures 32% vs 30%, US 27% vs 26%, CFD 0.3% vs 0%; long share 0.52 vs 0.51;
  closed-market entries 9.7% vs 9.4%; roll_span_1d 3.1% vs 2.4%; 4h-timeframe 70.5% vs 70.8%. Bands are comparable.
- Survivorship: 4 symbols with no 1h data dropped by F3 (557 of 66,872 hourly rows, 0.8%) — immaterial.

## Step 4 — jump tests (paired day-block bootstrap of mean(upper band) - mean(lower band), B=2000, L as F3)
F3 sample, [45,55)-[35,45): 1h -0.008 [-0.032,+0.015]; 4h +0.048 [-0.017,+0.121]; **1d raw +0.059 [-0.087,+0.196] p=0.39**;
1d excess +0.034 [-0.113,+0.192]; 3d raw +0.097 [-0.088,+0.269].
Narrow [45,50)-[40,45): 1d +0.033 [-0.174,+0.246]; [45,47.5)-[42.5,45): 1d +0.050 [-0.209,+0.339].
Local-linear RD at 45 (triangular): bw 10, 1d raw -0.022 [-0.329,+0.313]; bw 15 +0.074 [-0.176,+0.337]; bw 5 -0.078 [-0.411,+0.307].
Robustness (all CIs span 0): Yahoo-deduped 1d +0.041 [-0.097,+0.174]; clean hours 1d -0.008 [-0.179,+0.156]; excl. roll spans
1d +0.058 [-0.081,+0.190]; long-only 1d raw +0.109 [-0.062,+0.301] (excess +0.075); short-only 1d -0.025 [-0.190,+0.127];
EU 1d -0.021; futures -0.031; Asia +0.252 [-0.27,+0.96]; **US 4h +0.171 [-0.013,+0.401] p=0.08, 1d +0.179 [-0.08,+0.47]**
(only hint of a positive jump; 1 of ~16 group cells, not significant); non-overlap daily set 1d -0.033 [-0.361,+0.322],
RD bw10 -0.502 [-1.158,+0.129].

## Step 5 — other cuts and specs (`di_threshold_extra.py` > `di_threshold_extra.log`, same paired bootstrap)
- Quality gate at its OWN cut (~25): [25,35) GOOD+ minus [15,25) FAIR, 1d raw -0.020 [-0.143,+0.110], excess +0.020; narrow
  [25,30)-[20,25) 1d +0.018 [-0.173,+0.211]. Confidence component at the same |score| [25,45): GOOD+ minus FAIR (n=280)
  1d -0.144 [-0.572,+0.320]. => the quality gate also selected nothing better, at its own cut.
- MAX's 40 cut: [40,50)-[30,40) 1d +0.014 [-0.116,+0.149]; [40,45)-[35,40) 1d +0.107 [-0.085,+0.317].
- 45 cut, unwinsorized: 1d +0.045 [-0.115,+0.188]; 3d +0.107 [-0.104,+0.287].
- Context: all >=45 minus all <45 (deduped): 1d raw **-0.214 [-0.360,-0.041] p=0.02**, excess -0.147 [-0.252,-0.023] —
  gated signals were worse than the ungated population as a whole (F3's "contrarian" pattern), not better.

## Verdict: CONFIRMED (with two precision corrections)
- Re-executed byte-identically; no data-integrity defect found that moves the result (no look-ahead, UTC bar-start alignment ok,
  no NaN/window truncation, VIX penalty never fired, duplicates/straddling/rolls/winsorization/composition all checked).
- Every alternative spec gives a jump at 45 indistinguishable from 0 (point estimates -0.08..+0.11 at 1d, all CIs span 0).
- Correction 1: the quality gate is NOT "the same cut": GOOD = conf>=0.6 & |score|>=25; it is redundant above 45 (1 FAIR in
  17,301) and its own cut at 25 is also null. Correction 2: "no discontinuity" means "none detectable": the 1d jump CI
  [-0.09,+0.20] (RD bw10: [-0.33,+0.31]) cannot exclude a jump of about one stock round trip (~0.2%). Also: MAX's gate was 40.

## Step 6 — join check: is signals.score the value the gate compared? (`di_gate_link.py` > `di_gate_link.log`; `_600s` variant)
- Pulled only the 89,161 score-gate SKIP rows (SQL filter `type='SKIP' AND reason LIKE '%Score % below%'`), parsed X from
  "Score X below N", asof-joined to exports/signals.parquet by symbol (nearest ts).
- +-60 s: 92.4% matched (median lag 6.3 s); |abs(logged score) - X| < 0.01 in **100.00%** of matches (N=45 and N=40);
  logged |score| >= N in 0.00%. +-600 s: 99.8% matched, 99.95% exact (44 mismatches = adjacent-scan neighbours).
  => the logged score IS the gated value; band assignment is valid up to within-hour timing.
- F3's "|score|>=45 among entered 0.834" (`di_entered_below45.py`): of 97 entered hours with last |score|<45, 12 are MAX@40 and
  84 had a scan >= threshold earlier in the hour (straddle); 1 unexplained (WMT HYBRID 05-13). Not a score mismatch.
- Label: the "all >=45 vs all <45: -0.21% at 1d" result in Step 5 is the cross-band SLOPE (driven by the 65+ band), not a
  jump at 45; RD/adjacent-band tests show no jump at 45.
- Cosmetic: F3_signals.md section 3.4 quotes the [35,45) 1d CI as [-0.37,+0.01]; the CSV and the claim say [-0.33,+0.01].

## Repo hygiene
`git -C ".../Personal/Tradebot" status --porcelain` -> empty (exit 0) at ~23:05 local. Status: COMPLETE.
