# verify_R3_fees73_stats — adversarial check of R3 cost-arithmetic claim (lens: statistics)
Claim: fees 4,229 USD = 8.5% of 50K capital in 42-day window (04-15..05-27) -> ~73%/yr annualised; 4.74 USD/trade
fees vs gross expectancy -4.38 USD/trade; no family earns gross returns of that order (best ~2-4%/yr excess).
Work dir: recon/work/verify/R3_evidence/fees73_stats/ ; Python: tradebot env for parquet, base for repro.
(Another verifier uses fees73/ and verify_R3_fees73.md — not touched.)

## Step 1 — re-run of the cited one-liner (DONE)
- Copied to fees73_stats/repro_cmd.py; ran `"C:/Users/user/anaconda3/python.exe" -I repro_cmd.py`
- Output: `0.08458 0.7350404761904762 -4.376681614349776 4.74103139013453` (repro_cmd_stdout.txt) -> arithmetic reproduces.

## Step 2 — inputs re-derived from the read-only DB (s1_db_totals.py -> s1_db_totals_stdout.txt)
- trades: 892 rows, gross -3,903.95, fees 4,228.88, net -8,132.83; first entry 2026-04-15T05:37, last exit 2026-05-27T04:10 (41.94 d).
- Per portfolio fees: CARVER 746.48, CON 774.50, HYBRID 888.03, MAX 848.10, SMART 971.78. 19 open positions, entry fees 142.63 (not in ledger).
- Snapshot fees_total (= portfolio.total_commissions: += entry fee, += full-exit fee, += partial-exit fee; entry_pipeline.py:1189,
  exit_pipeline.py:485/644) is monotone (0 drops, s2_fees_total_check.py). Increment 04-28 16:19 -> 05-27 12:04 = 4,174.20 vs ledger
  fees exiting in that interval 3,421.01 (+22%: partial-exit commissions + open-position entry fees). Level at 04-28 NOT used
  (CARVER 452.73 vs 158.52 ledger, ~170 unexplained) -> increments only.

## Step 3 — annualised drag under alternative specs (s3_stats.py Part A -> s3_stats_stdout.txt)
| spec | annual % |
|---|---|
| claim 365/42 | 73.5 |
| exact span 41.94 d | 73.6 |
| weekdays (31) x 252 | 68.8 ; excl 05-01/05-25 holidays (29) 73.5 ; active exit days (32) 66.6 |
| drop 91 FX-mislabelled rows (lower bound) | 57.7 (FX-corrected instead: sibling verify_R1_reddit_fees.md total fees ~3.87-3.92K -> ~67-68) |
| avg ledger-equity denominator (46,372) | 79.3 |
| per portfolio /10K | CARVER 64.9, CON 67.3, MAX 73.7, HYBRID 77.2, SMART 84.5 |
| ledger 04-15..04-28 only | 43.9 |
| ledger 04-28..05-27 run-rate | 86.6 |
| snapshot fees_total increment 04-28..05-27 (incl partial+open) | 105.7 |
- NON-STATIONARY: weekly run-rate (exit week, x52 on 50K): W16 17.8, W17 50.1, W18 56.1, W19 99.9, W20 85.4, W21 130.0 %/yr;
  fee/trade 2.8 -> 5.0-7.8. Cause (s4_regime.py): EU stock fee/trade 3.06 (median 21 bps) for entries <04-29 vs 13.51 (median 124 bps)
  for entries >=04-29 = new paper european_stocks tier (8b49cc7), which includes modelled spread+slip (~45% of fee per sibling
  verify_R1_reddit_fees.md; that sibling found the paper total close to CARVER's IB all-in cost on identical trades). Other asset classes flat.
- Turnover: notional 1.707M = 34x capital in 42 d (~297x/yr) x 24.8 bps/round trip.
- Reading: every spec 58-106 %/yr; 73.5 is a two-regime blend that understates the late-window (pre-v3.141.0) run-rate; forward
  drag under v3.141.0 (EU blocked) has zero live sample.

## Step 4 — break-even test (s3_stats.py Part B; B=10,000, seed 20261022; ratio-mean group bootstrap)
- All 892, USD: gross -4.38/trade; 95% CI iid [-8.68, 0.13], cluster_id (609) [-9.06, 0.43], scan_batch (461) [-9.07, 0.72],
  entry-day blocks (30) [-10.78, 1.55]. Upper bounds all < fee/trade 4.74. Net -9.12, CI upper -4.5 .. -2.8; P(net>=0) <= 0.0021.
- Scale-free (% notional): gross -0.115% [day: -0.50, +0.23] vs fee 0.50%; P(net>=0) <= 0.0005.
- Excl FX-bad (801): gross -3.15 [day: -9.03, 2.73] vs fee 4.15; P(net>=0) <= 0.008.
- Stocks only excl FX-bad (720): gross -3.57 [day: -7.17, -0.36] -> significantly negative gross.
- + unvalidated partial legs (153 legs, +1,664 gross, +548 est fees), excl FX-bad, day blocks: gross -1.56 [-7.66, 4.37] vs fee 4.65,
  P(net>=0)=0.023 -> break-even still excluded, narrowly (most favourable combination tried).
- Week blocks (6 only, unreliable): net CI [-20.0, +1.07], P(net>=0)=0.038.
- Gross < 0 NOT significant two-sided in aggregate: P(gross>=0) 0.028 iid, 0.037 cluster, 0.073 day; daily NW t=-1.89. Median gross
  trade 0.00; 10% trimmed -2.96; top-5 trades +2,865, bottom-5 -2,398 (heavy tails). "-4.38 gross expectancy" = point estimate.
- Per portfolio, 99% (Bonferroni x5): HYBRID, SMART net < 0 robustly; MAX net < 0 (99% upper -0.09 iid, -0.70 day); CON P(net>=0)
  0.036-0.067 (not sig. after Bonferroni); CARVER gross +1.32/trade, net -2.85, P(net>=0)=0.36-0.37 -> indistinguishable from break-even.

## Step 5 — autocorrelation (Part C; 31 weekdays, exit-day sums, zero-filled)
- daily gross lag1 +0.04, lag2 -0.28; SE_NW(5) 63 < SE_iid 98 -> no variance inflation; daily net t_NW5 = -3.22; daily fees mean
  136/day -> 68.7%/yr, CV 0.93.

## Not tested
- "No family earns gross returns of that order / best ~2-4%/yr excess" is a research statement (R3 table); not re-tested here.
  Arithmetic only: break-even needs 58-106 %/yr gross on capital, 15-50x the cited 2-4 %/yr.

## Verdict (statistics lens): CONFIRMED with precision caveats (range, regime blend, gross sign not significant, CARVER/CON per-portfolio).

## Final-review corrections (after advisor check)
- NOT "upper bound < fees at every level": at 6 week blocks gross upper = 5.19 > 4.74 and net CI [-20.0, +1.07]. Treated as
  uninformative (6 clusters; daily lag1 +0.04, lag2 -0.28, NW SE < iid SE -> no evidence of weekly dependence). Dependence-robust
  check = daily Newey-West t(net) = -3.22.
- P(net>=0) values are one-sided bootstrap tail probabilities from a ~29 spec x level search for a refuting case, not
  multiplicity-controlled p-values; worst case found P = 0.023 (partials added + FX-bad dropped + day blocks).
- "Recorded fees" = commissions + (for EU stocks entered >= 04-29) modelled spread/slippage: an all-in cost blend of two regimes
  (~44 %/yr before 04-28, 87-106 %/yr after), not commission alone.
