# Verify F1_trades "Where the money went" — data-integrity lens (WIP)

Claim: gross -3,904 [-3,426 FX-corr], fees 4,229 [4,097]; gross by venue EU -1,857 (48%), US -927 (24%), APAC -815 (21%),
UK -357 (9%), CME +64, MET -13; stocks ~-3,956; ~10 futures trades swing USD total ~+-1.3K; by exit STOP_LOSS -7,416,
EOD_CLOSE -2,932, TARGET +3,277, TRAILING_STOP +2,356; by portfolio HYB -1,483, SMT -1,145, MAX -871, CON -642, CVR +237;
fees EU 2,458 (58%) + UK 444 (10%) = 69% on 38% of trades; median fee bps UK 118 / EU 54 / US 22; EU/UK paper-estimate
median 127 bps for entries >= 04-29 vs 21 before; near-scratch |gross|<0.25% = 18% of trades, $581 fees (14%), -$24 gross.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/money_di/
(own subfolder: other verifiers already write into verify/F1_trades/ directly)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir.

## Step 1 — exact re-run (DONE)
- Copied f1_common.py, slices.py, decomp.py (md5 identical); ONLY change: `W` in f1_common.py -> money_di.
- Ran: slices.py > slices.log (15 s) ; decomp.py > decomp.log (7 s); stderr empty.
- decomp.log and slices.log are BYTE-IDENTICAL to the F1 originals (cmp). All cited numbers reproduce as printed.

## Step 2 — independent recompute from raw DB (v1_db_recompute.py -> v1_db_recompute.log) (DONE)
- DB opened ?mode=ro; own venue rule by symbol suffix only (no registry); own exit normalization (strip `ExitReason.` + ` (...)`).
- 892 rows, ids 953-1844, 0 dup ids; totals -3,903.95 / 4,228.88 / -8,132.83; pnl_net==gross-fees exactly; ret identity 1e-14.
- Venue: 0 disagreements with F1 venue on 892/892; exit: 0 disagreements. All venue/exit/portfolio sums identical.
- Stocks gross -3,955.49 (n=811). EU+UK fees 2,901.86 = 68.6% on 337 trades = 37.8%. Near-scratch n=161 (18.0%), gross -24.12, fees 580.99 (13.7%).
  Near-scratch is threshold-sensitive in gross sign (|ret|<0.2: +78; <0.3: -36; <0.5: +55) but fees always ~ proportional. Fine.
- Near-duplicates: 0 pairs (same portfolio+symbol with entries <=15 min apart, identical prices, or overlapping holds).
  Backfill (476) exits end 05-06 15:24; live (416) exits start 05-07 00:31 -> no double insertion across the cutover.
- Raw labels: 25 distinct; normalization complete. NB "EOD_CLOSE (NO closes 16:20)" 13 trades = -746 gross = NOK rows booked at fx 1.0.

## Step 3 — fee integrity (v2_fees.py -> v2_fees.log) (DONE)
- Formula replicated from src/core/commission.py + config.yaml (EU tier: $4 min, 20 bps spread, 10 bps slippage per side; old 'stocks' tier $1 min, 1+1 bps).
  NB "fees" are modelled all-in costs (commission + spread + slippage) on paper_estimate rows (730/892), not broker commissions.
- EU tier commit 8b49cc7 = 2026-04-29T21:58 UTC (git log, read-only). Fee-fit classification of 277 EU/UK paper_estimate rows:
  OO (old/old) 125, last entry 04-29 07:33; ON 9; NN 143, first entry 04-30 07:31 => daemon picked the tier up overnight 04-29/30.
- '127 vs 21 bps' re-split: F1 (entry<04-29 00:00 UTC) 21.03 / 126.80; at commit time 21.15 / 126.94; by exit time 20.97 / 125.80;
  by fit OO 20.97 / NN 126.85. ROBUST. F1's date split mislabels only 10 of 277 rows.
- Venue medians WITHIN tier period: post-commit entries EU 124.3, UK 124.1, US 23.4, APAC 20.4 bps; pre-commit EU 23.3, UK 20.8, US 20.6.
  => "UK 118 vs EU 54 bps" is a TIME-MIX artifact (63% of UK vs 46% of EU trades entered after the tier change), not a venue cost difference.
  EU+UK fee concentration (69%) is driven by a mid-window fee-MODEL change; post-tier EU/UK paper_estimate rows alone = $2,072.
- FX-corrected fees: F1 scales the whole fee by k (also the fixed USD minimum). Re-evaluating the bot's own formula at true USD value
  gives 4,074.49 vs F1 4,096.91 (NOK rows 137 vs 33, EUR rows lower) -> aggregate bracket robust (~0.5%). EU+UK share 67.2% vs 67.1%.
- ib_real rows: EUR IB commission fields 234 vs booked 158 (36 CARVER trades); NOK fields 392 (NOK) vs booked 106. Small vs 4,229 total.

## Step 4 — futures, partial legs, FX shares (v3_futures_partials.py -> v3_futures_partials.log) (DONE)
- Futures roll artifacts: booked entry/exit prices sit inside the cached 1h continuous-series bars; no roll gap inflates the big CME holds.
  ZC +785 (id 1315) has one -1.86% gap (04-20 00:00) inside the hold -> negative for the long, cannot inflate it. MES/MYM/M2K: no roll in window.
  => "top-5 |gross| = +1,220, all CME" CONFIRMED; CME long +1,365 / short -1,301; STOP_LOSS -7,416 includes -2,945 from 7 CME trades (40%).
- CME +64 includes id 1319 (CARVER ZC RECONCILE_CLOSE, 19 min, +100) whose paper entry 472.00 is outside the 1h range (472.25-475.50) and
  equals the prior trade's entry price (stale); separate IB order (45816), so not a pure duplicate. Ex-1319 CME = -36: sign fragile, $ immaterial.
- FX-corrected shares (decomp fx_k): EU 47.6% -> 37.3% (-1,857 -> -1,278); US 23.7 -> 27.1; APAC 20.9 -> 26.1; UK 9.2 -> 11.1. Order unchanged.
  EOD_CLOSE -2,932 -> -2,457 (13 NOK EOD closes -746 booked = -75 true). Stocks -3,955 -> -3,477.
- Partial legs (153 merged to closed trades, +1,664 gross, 14 validated): US +591, EU +735, APAC +203, UK +62, MET +74.
  Incl. legs: venue EU -1,122 / APAC -612 / US -336 / UK -295; portfolio HYB -1,005, MAX -757, CON -642, SMT -595, CVR +760
  (SMART moves from 2nd-worst to 4th). FX-corrected + legs: APAC -676 (largest), EU -449, US -336, UK -314.

## Step 5 — fee completeness + ZC + FX level + labels (v4_fees_snap_zc.py, v5_fx_labels.py, v6_fx_target.py) (DONE)
- snapshots.fees_total is an exact cumulative fee counter: CONSERVATIVE (no partials) reconciles TO THE CENT
  (bootstrap 142.88 = 136.73 ledger + 6.15 entry fees of 4 open; delta 681.55 = 637.77 - 6.15 + 49.93 open-position entry fees).
  Sum of final fees_total = 5,389.10 vs ledger 4,228.88: +142.63 open-position entry fees + ~1,017.6 NOT in the ledger, all in the
  4 partial-taking portfolios (post-bootstrap gap CVR 167, HYB 205, SMT 184, MAX 61, CON -6). => ledger fees understate window fees ~24%.
  (CARVER part may include pre-04-29 IB exit-commission double count fixed in 2fb763c; HYB/SMT/MAX have no IB -> partial-exit fees.)
- EURUSD independent check: ASML / ASML.AS (93 matched hourly closes) median 1.1722 vs 6E-FUT 1.1734 (ratio 0.998); registry 1.08 stale 8.5%. CONFIRMED.
- Exit-label semantics: STOP_LOSS 147/147 losers (consistent). TARGET has 16 LOSERS (-547.5), all longs: NOKIA.HE x4 (EUR booked as USD)
  and BHP.AX/RIO.AX x12 with the TARGET exit printed BELOW entry (only 2/16 have a joined entrydec_target: RIO.AX entry 119.776, target
  118.575 = exit). Mechanism UNVERIFIED; consistent with the stale paper entry prices in F1 Results 6. TARGET +3,277 total still reproduces.

## VERDICT: WEAKENED (reran = true)
Every number in the claim reproduces exactly (byte-identical re-run + independent raw-DB recompute with own venue/exit labels; 0 dups;
EURUSD level independently confirmed; 127-vs-21 bps robust to the real deploy boundary; top-5 = +1,220 all CME, no roll artifacts).
Three framings do not hold as stated:
1. Fees $4,229 is LEDGER-ONLY, not window fees. snapshots.fees_total (exact counter: CON reconciles to the cent) shows ~$610 more fees
   accrued after the 04-28 bootstrap than ledger + open-position entry fees, all in the 4 partial-taking portfolios (consistent with
   partial-exit commissions; cause not verified), plus $142.63 entry fees of the 19 open positions. Full-window counter: 5,389 vs 4,229
   (includes pre-DB bootstrap state that cannot be decomposed).
2. "Median fee UK 118 / EU 54 bps" is a fee-MODEL timing effect: within the same tier period UK = EU (post-tier 124 vs 124; pre 21 vs 23).
3. "EU -1,857 (48%)" depends on the NOK fx=1.0 units bug: FX-corrected EU -1,278 = 37% (EOD_CLOSE -2,932 -> -2,457). Sensitivity only
   (14/157 legs validated): adding partial legs, APAC becomes the largest gross loser and SMART ranks better than CON.
Minor: CME +64 sign hinges on a +100 stale-entry RECONCILE_CLOSE; 16 TARGET exits are losers (-547), mechanism unverified.

## Repo check
git -C "C:/Users/user/OneDrive/Dokumente/13_Claude.ai/Personal/Tradebot" status --porcelain -> EMPTY (0 lines, exit 0).
