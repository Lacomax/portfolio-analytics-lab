# verify/R1_reddit — adversarial check of the EU fee-provenance claim (statistics lens)

Claim under test (R1_reddit Q1): "~1% EU RT is mostly the paper cost model, not observed IBKR commissions. EU ex-UK = 58% of
recorded fees; 235/288 paper estimates (median 104 bps); 42 ib_real_both median 38 bps (mean 102 bps)."

Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R1_reddit/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I

## Step 1 — straight re-run (done)
- Copied fees_by_market.py unchanged; ran `python -I fees_by_market.py > fees_by_market_rerun.txt`; output byte-identical
  (after CRLF strip) to work/R1_reddit/fees_by_market_output.txt. All headline numbers reproduce.

## Step 2 — code facts (read-only repo)
- Paper fee = src/core/commission.py calculate_commission(): base(per-share, min_usd) + spread_pct*value + slippage
  (slippage_pct + (value/2000)^2*1e-4)*value, per side. european_stocks tier (min $4, spread 20 bp, slip 10 bp) added in
  commit 8b49cc7 2026-04-29 23:58 +0200; before that EU stocks used the US `stocks` tier (min $1, 1 bp + 1 bp).
  => at $2,000/side the EU model gives 2*(4+4+2.2)= $20.4 = 1.02% RT: CLAUDE.md's "EU RT ~1.02% on $2K basis" IS the model.
- Recorded fee per leg = IB commissionReport sum (converted by registry get_fx_rate) if present, else paper estimate
  (exit_pipeline.py:55 _resolve_recorded_commissions). Real-IB legs carry commission only; recorded gross P&L uses paper
  prices (exit_pipeline.py ~412), so IB spread/slippage is in NEITHER fees nor gross for ib_real rows.
- IB commission FX: ib_executor.py:325-331 multiplies commission by registry fx (static). For GBp .L symbols fx=0.0127
  (pence rate) while IB commission is in GBP -> ~100x understated; for fx=1.0 anomalies (.OL NOK, .ST SEK) both notional
  and fee are in local units (bps invariant, dollar sums inflated ~10x).

## Step 3 — peek_ibreal.py (output peek_ibreal_output.txt)
- All 42 EU ib_real_both rows are CARVER (single portfolio -> 42 clusters, 23 symbols, 14 entry dates; entries 04-15..05-18).
- CONTAMINATION: recorded `fees` != ib_commission + ib_exit_commission in many rows (max abs diff $95.6). E.g. AUTO.OL
  id 1313 fees 2.41 vs IB 49+49 (NOK); ADS.DE 1284 fees 2.19 vs IB 3.24+3.24; IFX.DE 1303 fees 1.67 vs 6.48. These are
  old (pre-04-30) paper estimates even though ib_execution holds the real commissions. P2's fee_basis = "IB commission
  fields present", NOT "recorded fee is the IB commission".
- Real IB commission per side in ib_execution: EUR 3.00 (x1.08 registry = 3.24) on .DE/.PA/.MI/.AS; 3.00 on fx=1.0 EUR
  venues (.HE/.AT); EUR 6.00 on .LS; CHF 5 (x1.12=5.60) on .SW; 49 NOK/SEK on .OL/.ST. EUR 3.00 = IBKR **Fixed** SMART
  minimum (not Tiered EUR 1.25).
- ib_fill_shares != shares in 18/42 rows (often ~2x: partial-exit remnant rows); 9 flagged had_partial_exit.

## Step 4 — stat_ib_recompute.py (output stat_ib_recompute_output.txt; 5,000 cluster-bootstrap resamples, seed 20261022)
Command: cd work/verify/R1_reddit && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I -B stat_ib_recompute.py
Recorded-fee source = match of `fees` to IB sum / OLD paper tier (pre-8b49cc7) / NEW paper tier, tol max($0.02, 0.5%).
- A) On R1's own groups, ratio-of-sums (86.5 vs 72.8 bps) and means (102.1 vs 90.3) point the other way from the medians
  (38.4 vs 104.1). This is an ARTEFACT, not evidence against R1: NOK/SEK fx=1.0 rows are weighted ~10x (VAR.OL + ABB.ST = $196
  of the $373.7 numerator) and the paper group mixes the old (~20 bps) and new (~122 bps) tiers. On one consistent spec
  (stat_consistent_spec.py: exits >= tier change, NOK/SEK dropped, real = IB sum / notional_recorded, cluster bootstrap by symbol):
  REAL 18 rows ratio-of-sums 58.1 [47.2,75.5], median 55.1 [39.4,77.0]; excl partial remnants (12) 49.0 [39.8,67.0] / 39.7;
  PAPER new-tier 77 rows 123.3 [119.2,127.9] / 121.5; all post-change paper 111 rows 128.3 / 127.3; MODEL on the same 12 real
  trades 114.5 [109.4,125.2]. => R1's direction holds on a consistent spec.
- B) 42 "ib_real_both": recorded fee = IB sum in 18; old paper model 10; unmatched (partial remnants, old model) 13; mixed 1.
  All 24 non-IB rows exited before the tier change (04-29 21:58 UTC) except 2; 22 of them are the 05-06 backfill.
  235 "paper_estimate": OLD model 90 rows (median 19.5 bps), NEW model 89 rows (median 121.5 bps), unmatched 54, mixed 2
  -> bimodal; "median 104" describes neither. Paper rows exiting after the change: median 125.1 bps [121.5,134.4].
- C) Real IB numerator (ib_commission+ib_exit_commission), median [95% CI, clusters=symbol]:
  all 42 / recorded notional 77.0 [53.2,102.2]; all 42 / IB entry notional 43.6 [40.4,68.1];
  clean 19 (no NOK/SEK fx=1.0, no partial remnant; 14 symbols, 10 days) 42.5 [39.4,69.2], trim20 49.7, mean 65.9,
  ratio-of-sums 52.7 bps (median ticket $1,538). Per-side IB commission: EUR 3.00 (25+10 rows), 49 NOK/SEK (5), EUR 6 (.LS), CHF 5.
  Mean 102 is driven by 5 NOK/SEK FX-bug rows (VAR.OL, ABB.ST, 3x AUTO.OL: 618-1057 bps, ~$90-150 true-USD positions paying
  49-unit minimums) -> excl. them mean 57 (recorded) / 61-87 (IB numerator).
- D) Same 19 clean trades: NEW paper model 113.6 [109.7,143.7] (commission base 52.0) vs real IB commission 42.5;
  IB fill slippage RT median 14.0 [-9.3,33.2], mean 24.2 [-22.7,93.0] (heavy tail: WKL.AS exit 474 bps);
  real all-in median 66.8 [44.6,88.9], mean 90.0 [42.9,159.6]; paired model-minus-real-commission 71.2 [70.3,73.2];
  paired model-minus-all-in median 54.8 [22.8,66.0], mean 44.8 [-23.2,93.7] (CI includes 0).
  Note: for IB rows gross P&L uses paper prices, so IB slippage is in neither `fees` nor `pnl_gross`.
- E) Ticket size confound: EU notional median CARVER $889 vs CON $1,803, HYB $1,194, MAX $1,280, SMART $930.
- F) FX-unit correction (NOK 0.09-0.10, SEK 0.095-0.105, EUR(fx=1) 1.08-1.17, UK IB GBP legs un-scaled from x0.0127):
  EU ex-UK share 53.5-54.0% (recorded 58.1%); UK .L 12.6-12.7%; EU-member venues only (drop .SW/.OL/.ST/.CO): 46.5%.
- stat_model_at_ticket_output.txt: paper model RT = 102.0 bps at $2,000 (== CLAUDE.md "EU RT ~1.02% on $2K basis"),
  125.6 bps at $1,234; real IB Fixed EUR 6.00 RT = 32-35 bps at $2,000, 52-56 bps at $1,234.

## Verdict (statistics lens): WEAKENED
Directionally right: the "~1%" is literally the paper model (1.02% at $2K) and observed IB commissions alone are ~40-55 bps
at typical tickets (Fixed-plan EUR 3/side). But the cited evidence is mis-measured/fragile: 38 bps uses recorded fees that are
old paper estimates in 24/42 rows; 104 bps is a bimodal two-model mix (on a consistent post-change spec R1's direction holds:
real ~49-58 vs paper ~123-128 bps); the mean 102 is FX-bug driven (5 NOK/SEK rows at 6-10% RT, a real cost of the sizing bug);
adding real IB fill slippage gives all-in median 66.8 [44.6,88.9]; the paired model-minus-all-in median 54.8 [22.8,66.0] is the
robust number, while the mean test is underpowered (n=19, 14 symbols; CI [-23,94] driven by one stop-gap exit, WKL.AS 474 bps).
N_eff <= 14-23 (one portfolio, CARVER). 58% -> ~54% after FX-unit correction. Real IB = Fixed-plan EUR 3/side (~EUR 6 RT):
~52-56 bps at the $1,234 median ticket, ~32-35 bps at $2K.
- git -C <repo> status --porcelain: empty (clean) at end of run.
