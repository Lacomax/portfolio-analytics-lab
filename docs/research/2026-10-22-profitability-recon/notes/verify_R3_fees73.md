# verify_R3_fees73 — adversarial check of R3_evidence fee-drag claim (lens: data-integrity)
Claim: fees 4,229 USD = 8.5% of 5x10K in 42 days (04-15..05-27) -> ~73%/yr; 4.74 USD fees/trade vs gross -4.38/trade;
no family in the evidence table earns gross of that order; best-fitting earn ~2-4%/yr excess.
Work dir: recon/work/verify/R3_evidence/fees73/ ; Python: envs/tradebot/python.exe -I ; DB opened ?mode=ro only.

## Step 1 — re-run cited command (DONE)
- repro_claim.py = verbatim copy of `python -c "print(4229/50000, 4229/50000*365/42, -3904/892, 4229/892)"`
- Ran: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I repro_claim.py` -> `0.08458 0.7350404761904762 -4.376681614349776 4.74103139013453` (identical to the -c one-liner). Arithmetic reproduces exactly.

## Step 2 — inputs from the read-only DB (a1_db_totals.py, log a1_db_totals.log)
- trades: N=892, gross -3,903.95, fees 4,228.88, net -8,132.83; pnl_gross - fees = pnl_net on all rows; 0 dup (portfolio,symbol,entry_ts) / (…,exit_ts); 0 non-UTC ts; 0 zero/null fees.
- Window: first entry 2026-04-15T05:37Z, last exit 2026-05-27T04:10Z = 41.94 d (claim 42). Entries on 30 UTC dates, exits on 32; 31 weekdays in window -> no idle stretch inflating the annualisation.
- 19 positions open at shutdown carry 142.63 of entry fees NOT in trades.fees.

## Step 3 — alternative specifications (a2_sensitivity.py -> a2_sensitivity.log; a3_denominator.py -> a3_denominator.log)
Cmd: `cd work/verify/R3_evidence/fees73 && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I a2_sensitivity.py` (same for a3).
Annualised fee drag (fees / capital x 365 / days unless stated):
| spec | fees USD | drag/yr |
|---|---|---|
| claim (365/42, 50K) | 4,228.88 | 73.5% |
| 365/41.94 exact span | 4,228.88 | 73.6% |
| 252/31 weekdays | 4,228.88 | 68.8% |
| 252/30 entry days | 4,228.88 | 71.0% |
| avg total paper equity 46,103 (29 days with all 5) | 4,228.88 | 79.8% |
| capital-time from each portfolio's own first entry (HYB/MAX start 04-22) | 4,228.88 | 79.9% |
| ledger + open-position entry fees | 4,371.51 | 76.1% |
| bot fee accumulator snapshots.fees_total (last row, sum 5) | 5,389.10 | 93.8% |
| commission-only (paper rows x base share 0.581; IB-real as recorded) | ~2,727 | ~47.5% |
| drop 91 FX-mislabelled rows (still 50K) | 3,321.37 | 57.8% |
| non-EU-stock trades only (EU stocks blocked by v3.141.0 0.70% gate) | 1,327.02 | 23.1% |
| exits before 04-29 (old EU schedule) / from 04-29 | 823 / 3,406 | 43.7% / 88.2% |
- Completeness: accumulator - ledger - open fees residual = CON 0.00 (exact), MAX 68.24, HYB 233.00, SMT 255.49, CVR 460.85 -> sits only in partial-taking portfolios
  (partial exit fee + pro-rated entry fee never reach DB trades: exit_pipeline.py partial_exit_position ~L583-648 / L464 comment) plus
  paper-vs-real IB difference (IB-real rows recorded 645.51 vs HEAD paper estimate 1,126.26). => recorded 4,229 is a LOWER bound on booked cost.
- What "fees" contains (code path verified): calculate_commission (src/core/commission.py) books spread + slippage into "commission".
  Recompute vs recorded on 350 post-04-29 paper rows w/o partials: 342 within $0.02, sums 2,346.09 vs 2,349.47.
  HEAD schedule: EU stock paper rows only 52% base commission (rest = 20 bp spread + 10 bp slippage per side); non-EU 80%.
  Median fees: paper EU 105 bps RT, IB-real EU 37 bps (n=48), non-EU ~21-22 bps both bases.
- FX/currency: 91 native-ccy rows (21% of fees) — excluding them -> 57.8%/yr. .L IB-real rows: median 1.06 bps (n=6, $3.25) vs paper .L 121 bps ->
  consistent with IB GBP commission x pence rate 0.0127 in ib_executor.py (~L751-757/L325-331): understated, does not hurt the claim.
- Regime non-stationarity: weekly run-rate 18%->56%/yr (weeks to 05-03) then 86-130%/yr; non-EU fees flat (23.1%/yr both before and after 04-29).
  The 73% is an average over two cost-model regimes (european_stocks tier added 04-29).
- Per trade (cluster bootstrap on 609 cluster_id, 10,000 reps, seed 20261022):
  gross -4.377 [95% CI -8.98, +0.59] (spans 0); fees 4.741 [4.28, 5.25]; net -9.118 [-13.93, -4.11].
  With 153 partial legs mapped to parents (all est., unvalidated): gross -2.51 [-7.45, +2.42]; validated-only (+196.46): -4.24 [-9.06, +0.79].
  => "-4.38 gross expectancy" is a point estimate indistinguishable from 0; the fees/trade figure is robust (and understated).
- "2-4%/yr excess" for best-fitting families: taken from R3 sec. 3/5 (vol-target 4-6% reading); NOT re-checked (outside lens).
  Consistency only: R3 table's highest quoted figures (HOP TSMOM 11% excess net of costs) are still far below every drag spec above.

## Verdict (draft)
confirmed (reran). Lowest reasonable spec = 23%/yr (non-EU only), still ~6-10x the 2-4%/yr band; all other specs 47-94%/yr.
Caveats for corrected_claim: historical-config scope; recorded fees are a lower bound on booked cost (accumulator ~94%/yr);
~42% of paper "fees" are modeled spread/slippage; gross/trade ~0 to negative (CI spans 0), not a precise -4.38.

## Step 4 — caveats after review (a4_floor_split.py -> a4_floor_split.log; `-I`)
- Accumulator is NOT clean booked cost: exit_pipeline.py ~L396-403 documents a pre-04-29 CARVER total_commissions double count (~$250);
  CARVER residual/leg 12.5 vs 4.1-6.8 elsewhere fits it. Net of 250: 89.4%/yr. Report accumulator as upper reference ~89-94%/yr.
- Pre/post-04-29 split re-done on capital-days (each portfolio from its own first entry; HYB/MAX 04-22, CON 04-17):
  pre 57.4%/yr, post 88.2%/yr (the raw 43.7% was partly ramp-up). Non-EU only: pre 30.4%, post 23.1%.
- Floor = non-EU x commission-only: 1,095.49 x 0.797 + 231.53 IB-real = 1,104.63 -> 19.2%/yr (still >= ~5x the 2-4%/yr band).
  This is a historical subset, NOT a v3.141.0 forecast (that release also raised min_profit_fee_ratio to 10; zero live sample).
- Commission-only ~47.5% applies HEAD base share to rows partly booked under the old schedule -> state as ~45-50%.
- git status --porcelain on repo: empty (clean).

## Final verdict: confirmed (reran=true), with scoped corrected_claim.
