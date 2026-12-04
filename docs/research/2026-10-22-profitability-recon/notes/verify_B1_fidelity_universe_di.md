# verify B1_fidelity — universe split claim (data-integrity lens)

Status: FINAL. Verdict: WEAKENED. `git status --porcelain` on the repo printed nothing (clean).
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/universe_di/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script>; DB read-only (?mode=ro). Bootstrap 4000 reps, seed 0.

## Bottom line
- "Neither group shows edge" HOLDS, and is stronger than stated. In FX-free % of notional, BOTH groups lose
  significantly after costs under all 5 clusterings: post -0.63%/trade [-0.97,-0.32], pre -0.60% [-1.03,-0.15]
  (symbol x day; entry-day-only k=27/30: [-1.08,-0.25] / [-1.17,-0.05]). Gross is about flat in both:
  -0.12% [-0.45,+0.20] vs -0.11% [-0.51,+0.31].
- The implied contrast is NOT supported: an "unvalidated" expansion that lost money vs a "validated" group that
  was about flat, with a pre CI that includes 0. That contrast depends on how the split is specified. It rests on
  6 MES-FUT trades, 61 FX-mislabelled rows and the choice of baseline commit:
  - Difference post - pre, FX-free net: -0.03 pp [-0.65,+0.57] (day-cluster). This is "no detectable difference",
    not proof of equality (the CI is about ±0.6 pp).
  - The USD gap depends on the specification. Point estimates run from +3.96 (S3) to -10.81 $/trade (S1 excl91).
    The joint day-bootstrap CI excludes 0 only in S1 excl91, [-22.01,-0.02], and only barely
    (v_universe_di4_diff.py).
  - Excluding the 31 futures trades (FX rows kept), $/trade is pre -9.49 vs post -9.41; difference +0.08
    [-8.24,7.90].
  - Excluding futures AND the 91 FX rows gives pre -5.33 vs post -9.30; difference -3.97 [-10.30,2.31].
  - With the last tracked pre-expansion list (5d481fd, 154 symbols), significance flips: pre is significant and
    post is not.
- Caveats:
  - ret_*_pct is an equal-weighted mean per trade.
  - Futures use full-contract notional, so their % understates return on capital.
  - MTN = Vail Resorts is inferred from the $121-135 price level and was not checked against a quote source.
  - The 452-symbol staged run is sourced from CHANGELOG v3.80.0 only; no artifact is on disk. The 02-27 report
    is on disk.

## Step 1 — reproduce (exact)
- `git show 542650e:data/validated_watchlist.json > watchlist_pre_expansion_542650e.json` (byte-identical to B1's copy)
- `python -I q_universe_split_orig.py` (verbatim copy of the B1 script):

| Group | Trades | Symbols | Clusters | Gross | Fees | Net | Mean $/trade | 95% CI |
|---|---|---|---|---|---|---|---|---|
| pre | 403 | 67 | 203 | -410.5 | 1926.4 | -2336.9 | -5.80 | [-13.40, 2.91] |
| added | 489 | 97 | 277 | -3493.4 | 2302.5 | -5795.9 | -11.85 | [-18.91, -4.75] |

- Reproduces exactly.
- Integrity checks (v_universe_di.py):
  - DB == trades.parquet (max diff 0).
  - All 892 entry_ts are in one ISO format with +00:00, so `[:10]` == UTC date for 892/892.
  - 0 duplicates on (portfolio, symbol, entry_ts, exit_ts).
- No join, timezone or duplicate defect.

## Step 2 — git provenance of the "pre-expansion" list
- Commits that touched data/validated_watchlist.json:
  - 542650e (02-17, first commit, 160 symbols)
  - 5d481fd (02-18, 154: removed MES/MNQ/10Y/NG/FESX/VX/SIL-FUT for margin > $1,500, added M2K-FUT)
  - 0058e50 (02-19, file untracked/deleted from git)
  - c5d3289 (02-20, 452; its message and CHANGELOG v3.69.0 say "154 -> 452")
  - 7631a42, 56cc7d5, f730f50 (431), 2b4193a (424)
  - ab44ebf and a9830a7 (unreadable: "mmap failed")
  - 0ad106d (421)
- `git show c5d3289^:data/validated_watchlist.json` fails because the file was not tracked in the parent. Edits
  made between 02-19 14:23 and 02-20 cannot be seen.
- The 542650e notes field reads: "2026-02-15: Added Yahoo most-active stocks. US +23, Europe +45, Asia +15,
  Emerging +14."
  - Only 63/160 symbols are in trading_profiles (the "CPCV selected top 15"-style core).
  - 75/160 have trading_profiles or performance_summary evidence.
  - About half of the "validated" group were liquidity-based adds made 5 days earlier.

## Step 3 — re-specifications (v_universe_di2.py -> v_universe_di2.out.txt)

Labels:
- BMA.BA->BMA (ab44ebf) is the same company, so it moves to pre (4 trades, -162.8).
- MTN.JO->MTN is NOT the same instrument: the traded "MTN" printed $121-135 = NYSE:MTN (Vail Resorts); MTN Group's
  ADR is OTC MTNOY. MTN therefore stays post (20 trades, -235.0). This is a repo symbol-mapping bug.

Splits (USD as booked, symbol x day CI):

| Split | Group | Trades | Net | Mean $/trade | 95% CI |
|---|---|---|---|---|---|
| S1 = B1 (542650e raw) | post | 489 | -5795.9 | -11.85 | [-18.80, -4.58] * |
| S1 | pre | 403 | -2336.9 | -5.80 | [-13.30, 2.89] |
| S2 = 542650e + same-instrument renames | post | 485 | -5633.1 | -11.62 | [-18.89, -4.64] * |
| S2 | pre | 407 | -2499.7 | -6.14 | [-13.56, 2.59] |
| S3 = 5d481fd (the real 154-symbol baseline) | post | 483 | -3525.8 | -7.30 | [-15.59, 1.44] |
| S3 | pre | 409 | -4607.0 | -11.26 | [-17.45, -5.74] * |

S3 reverses S1. The cause:
- MES-FUT: 6 trades, gross +1,414.1, net +1,406.7. It was removed 02-18 and re-added by the expansion.
- M2K-FUT: 8 trades, -700.6. It was added 02-18.

Clustering (S1):
- The post CI excludes 0 under symbol x day, cluster_id (336), scan_batch_id (285), entry_day (27) and symbol (97).
- The pre CI includes 0 under all of them.
- So clustering is NOT the issue.

FX: 61 of the 91 native_ccy_booked_as_usd rows sit in B1's pre group (AUTO.OL, VAR.OL NOK@1.0; EDP.LS, EUROB.AT,
NOKIA.HE EUR@1.0), with -1,961.9 "USD".

| Variant | Group | Net | Gross | Mean $/trade | 95% CI |
|---|---|---|---|---|---|
| Excl. the 91 rows (S1) | pre | -375.0 | +944.9 | -1.10 | [-8.65, 8.41] |
| Excl. the 91 rows (S1) | post | -5466.4 | | -11.91 | [-19.38, -4.18] |
| Approx FX rescale (NOK 0.095, SEK 0.10, EUR 1.08) | pre | | | -3.37 | [-10.35, 5.13] |

FX-free % of notional (`ret_net_pct`, `ret_gross_pct`):
- S1 net: post -0.630 [-0.97,-0.32]*, pre -0.598 [-1.03,-0.15]*.
- S3 net: post -0.600 [-0.93,-0.28]*, pre -0.635 [-1.06,-0.20]*.
- Day-cluster CIs exclude 0 for both groups in S1, S2 and S3.
- Gross: S1 post -0.118 [-0.45,0.20], pre -0.113 [-0.51,0.31].
- Difference post - pre (joint day bootstrap, 30 days):

| Split | Outcome | Difference | 95% CI |
|---|---|---|---|
| S1 | ret_net | -0.032 pp | [-0.649, 0.571] |
| S1 | USD | -6.05 | [-18.4, 5.5] |
| S1 | USD excl91 | -10.81 | [-22.01, -0.02] |
| S3 | USD | +3.96 | [-7.42, 14.95] |

Provenance (S4, FX-free net %, symbol x day):

| Group | Trades | Net USD | Mean | 95% CI |
|---|---|---|---|---|
| Backtest core (trading_profiles 542/5d4) | 154 | -1691.6 | -0.54% | [-0.98, -0.13] * |
| Other pre (02-15 most-active etc.) | 255 | | -0.69% | [-1.31, -0.05] * |
| MES-FUT (removed/re-added) | 6 | | +0.66% | |
| Added at c5d3289 | 442 | | -0.60% | [-0.95, -0.24] * |
| Added later (INFY, WIT, MTN) | 35 | | -0.83% | |

-> Backtest selection made no visible difference.

Futures artifact (v_universe_di3_futures.py):
- Futures trades:
  - pre: MES-FUT +1,406.7, MCL-FUT -6.0
  - post: MYM-FUT -1,401.0, M2K-FUT -700.6, ZC-FUT +698.9
- Excluding asset_class=futures:

| Group | Trades | Mean $/trade | symbol x day | entry_day | symbol |
|---|---|---|---|---|---|
| pre | 394 | -9.49 | [-14.76, -4.78] | [-16.26, -3.24] | [-15.84, -4.38] |
| post | 467 | -9.41 | [-14.04, -5.46] | [-15.65, -4.40] | [-14.15, -4.88] |

Pre gross:
- excl. MES-FUT: -1,824.7
- FX-rescaled: +291.8
- FX-rescaled excl. MES: -1,122.4

Partial legs (unvalidated estimate, gross, no commissions): pre 74 legs +810.9, post 81 legs +924.7. Same under S1
and S3.

## Step 4 — other sub-claims
- "160 -> 452": the commit message, the CHANGELOG and the last tracked list all say 154 -> 452. 160 is the 02-17
  state.
- "Feb CPCV ran on 91 symbols": true only for data/cpcv_results/comparison_2026-02-22.md (standard mode,
  n_symbols=len(data)). Two other runs used the expanded universe:
  - CHANGELOG v3.80.0: the 9 live params came from a staged run on "513 min, 452 symbols".
  - data/cpcv_results/comparison_2026-02-27.md: standard CPCV on 452 symbols, CONSERVATIVE only. OOS Sharpe
    -0.049 (CI -0.056..-0.042), labelled ROBUST.
- So the expanded universe WAS run through CPCV in February, and failed (negative OOS Sharpe), rather than being
  untested. "Without validation" is true only for symbol-level selection: the 298 symbols were added wholesale.

## Commands
```
cd "C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/universe_di"
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I q_universe_split_orig.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_universe_di.py  > v_universe_di.out.txt
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_universe_di2.py > v_universe_di2.out.txt
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_universe_di3_futures.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_universe_di4_diff.py
```
wl_versions/ = `git show <c>:data/validated_watchlist.json` for each commit in
`git log -- data/validated_watchlist.json`.
