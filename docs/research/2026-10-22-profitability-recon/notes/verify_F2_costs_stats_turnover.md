# verify_F2_costs_stats_turnover — adversarial STATISTICS check of the F2_costs turnover / fee-drag claim

Verifier lens: statistics (re-run; effective N, autocorrelation, multiple testing, CI method, alternative specs).
Status: IN PROGRESS. (notes/verify_F2_costs_stats.md belongs to a DIFFERENT verifier: F2 break-even claim.)
Work dir: recon/work/verify/F2_costs/stats/ (private). Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B.

## Claim under test (F2_costs)
4.25 RT/day/portfolio (~1,550/yr; CON 3.35 .. HYB 5.57 per cal-day); ledger fees 6.14% of capital/month (5.42-7.76%) vs
gross -12.95..+1.72%/month; ledger is a lower bound (accumulator 5,389.10 vs ledger 4,228.88, ~7.8%/month); median RT fee
23.7 bps [22.5, 25.5], mean 50.1; EU ex-UK 54.1 bps median, 89.9 mean, 57% of all fees.

## Step 1 — exact re-execution (DONE)
- Copied f2_common.py + f2_a_as_were.py into stats/ ; only change: f2_common.WORK -> recon/work/verify/F2_costs/stats.
  cd .../verify/F2_costs/stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f2_a_as_were.py > f2_a_as_were_output.txt
  exit 0, 22 s, output BYTE-IDENTICAL to F2's (diff against orig_f2_a_as_were_output.txt is empty).

## Step 2 — code facts on the fee accumulator (snapshots.fees_total = portfolio.total_commissions)
- Accumulator adds PAPER estimates: entry (entry_pipeline.py:1189), full exit (exit_pipeline.py:485 `commission` =
  calculate_commission paper estimate), partial exit (exit_pipeline.py:644).
- Ledger (trades.fees) uses _resolve_recorded_commissions (exit_pipeline.py:55): REAL IB commission when ib_execution has it
  (162 CARVER trades), paper estimate otherwise. Docstring: "Recorded commission diverging from portfolio.total_commissions
  ... is intentional". => accumulator - ledger contains (paper estimate - IB real) on CARVER's 162 IB trades, not only
  missing legs.
- git log -1 2fb763c (2026-04-29, PR #51): before the fix, IB exit commissions were added TWICE to the accumulator;
  "data/paper_trading_v4.json still carries ~$264 of pre-fix inflation in CARVER's total_commissions. Manual one-time
  correction (optional)". => CARVER accumulator residual (460.85) contains a known ~$264 double count unless corrected.

## Step 3 — alternative specifications (DONE)
Scripts (stats/): v_turnover_fees.py -> v_turnover_fees_output.txt ; v_followup.py -> v_followup_output.txt
Cmd: cd recon/work/verify/F2_costs/stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v_turnover_fees.py > v_turnover_fees_output.txt
     && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v_followup.py > v_followup_output.txt
Paper-fee recomputation (src.core.commission, OLD schedule before EU tier 8b49cc7 2026-04-29 21:58Z, HEAD after) matches the
ledger exactly on 91.6% of 606 paper-only/no-partial trades (residual sum $19.99, early-HYBRID rows ~$0.47 each).

### A. Accumulator vs ledger (the "lower bound, ~7.8%/month" sub-claim)
- snapshots.fees_total never steps down (0 drops in any portfolio) => the PR #51 inflation was never corrected.
- CARVER phantom double count = 56 IB exits before the fix, raw ib_exit_commission sum 250.57 (commit: ~$264 on 56 of 112).
- Residual 1,160.22 = REAL missing legs 774.38 [observable partial legs 525.15 (exit 352.98 + paper-basis entry portion
  172.17) + open-position entries 142.63 + pre-04-28 partials inferred 106.60] + ARTIFACTS ~386 [phantom 250.57 + paper-vs-IB
  swap on 162 CARVER IB trades 74.44 + recompute/unexplained ~61].
- All-legs fees (ledger + real missing legs) 5,003.26 = 7.26%/month common window (7.88% pooled own windows).
  Accumulator raw 7.82% common; minus phantom 7.46%; minus phantom and swap 7.35%.
  => "ledger is a lower bound" TRUE (+18%). "Accumulator 5,389 ~ 7.8%/month" is INFLATED by a documented double count; the
  coincidence 7.8 ~= 7.88 comes from two offsetting errors (inflated numerator, common-window denominator).
- Gross side: partial legs (unvalidated, +1,735.66 gross) are missing from the gross too. Gross incl. partials per own window:
  CARVER +5.51, CON -4.92, HYB -8.53, MAX -6.61, SMART -4.01 %/month (vs ledger -12.95..+1.72). All-legs fees: 6.08..9.88%/month.

### B. Denominators
- F2's "ALL" figures divide by 5 x 41.94 d although CON ran 39.74 d and HYB/MAX 34.85 d: 4.25 RT/day and 6.14%/month UNDERSTATE.
  Own windows: mean 4.63 RT/cal-day (pooled 4.62), 6.24/weekday (x252 = 1,572/yr); fees 6.72% mean / 6.66% pooled per month.
  All-5-live window (entries >= 04-22): 4.45 RT/day, 6.81%/month. End at bot shutdown instead of last exit: -1%.
  Entries incl. 19 open positions: CON 3.50, HYB 5.77. Orders incl. partial exits: 9.24/day/portfolio.
- True-USD fees 4,042.95: 5.87%/month common, 6.37% own windows.
- CARVER on the paper basis used for the other four: 6.04%/month (ledger 5.42; 162 trades record IB commission with no modelled
  spread/slip) => consistent-basis per-portfolio range 5.93..7.76%.
- Uptime proxy: only 78.1% of weekday 5-min bins (04-28..05-27) have a snapshot -> per running-day turnover even higher.

### C. Day-level dependence (moving-block bootstrap over calendar days, all portfolios jointly, B=4000)
- Daily counts: lag-1 ACF 0.22, lag-7 0.58 (weekly cycle; weekend ~0 trades); AR(1) N_eff ~28 of 43 days; ~6 full weeks;
  weekly totals [62,170,172,123,165,196,4] = stable.
- 7-day blocks: ALL RT/port-day 4.48 [3.94, 5.54]; ALL fees 6.47 [5.24, 8.73] %/month; per portfolio fees CON 5.75 [3.67,8.89] ..
  HYB 7.51 [5.89,10.11]. 14-day blocks similar ([4.02,5.35]; [5.31,8.31]).
- Gross %/month CIs are huge: CARVER 1.68 [-19.06, 19.01], CON -4.77 [-16.81,3.47], HYB -12.54 [-24.41,-4.82], MAX -7.37
  [-17.23,0.18], SMART -8.10 [-15.77,-3.85]. Fee drag is precise; gross is not.
- Lowest 95% bound of fee drag (5.24%/month ~ 63%/yr) is still ~60x the 0.68-1.12%/yr budget => "extreme" is robust.

### D. Median / mean fee bps
- Median 23.7 robust to cluster unit: trade-iid [22.8,24.8]; cluster_id 609 [22.5,25.5]; scan batch 461 [22.5,25.8]; symbol 164
  [22.0,26.6]; entry day 30 [21.2,27.5]. Robust to sample: ex-futures 25.0, ex-FX-bug 22.8, no-partial 21.5, paper-only 23.5,
  IB-only 24.0, one-per-cluster 24.1; pre-EU-tier 21.0, post 27.1.
- Mean 50.1: CI widens to [41.7,59.2] (symbol) / [38.0,62.9] (day) from F2's [44.9,56.4]. Ex-FX-bug mean 43.5.
- Dollar-weighted sum(fees)/sum(notional): ALL 24.8 [16.3,39.5] (futures' huge notional pulls it down); stocks 44.0 [37.3,51.4].
- Right skew: p75 45.5, p90 123.7. Median = mostly US $1-min tickets (~22 bps).

### E. EU ex-UK
- BIMODAL by fee-model regime (commit 8b49cc7 added the european_stocks tier 2026-04-29): pre-tier n=155 median 23.3 [21.1,26.1],
  mean 31.4; post-tier n=133 median 124.3 [121.5,134.4], mean 158.2. Histogram: 134 trades < 40 bps, 128 trades in 100-300 bps,
  only 12 in 40-60 bps. The pooled median 54.1 [34.9,104.6] sits in the trough between the modes -> describes neither regime.
- 57% = EU EUR + FX-bug (n=280): 56.8% [44.0,68.1] symbol-cluster CI; bps figures use n=288 incl. CH -> 58.1% [45.3,69.2].
  True-USD share 54.8% / 56.2%.

## Verdict (statistics lens): WEAKENED
Every number reproduces exactly, and the headline holds under every spec (turnover 4.2-4.6 RT/day/portfolio, CI 3.9-5.5; fee drag
5.9-7.9%/month, CI 5.2-8.7). Under F2's common window it is actually conservative. Three sub-claims are mis-specified:
(1) the ~7.8%/month accumulator figure includes a documented $250.57 double count plus a $74 basis swap, and the all-legs figure is
7.26% (common window) / 7.88% (own windows); (2) the EU ex-UK median of 54.1 is a bimodal-mixture artifact (23 vs 124 bps by regime);
(3) the gross range leaves out the partial-leg gross, which shifts it to -8.5..+5.5%/month, and the gross is very noisy (CARVER CI +-19%/month).
The mean-fee CI is about 1.5-2x too narrow under symbol or day clustering.
