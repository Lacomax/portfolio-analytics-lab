# verify_S2_recon_entries_di — adversarial data-integrity check of the S2 entry claim

Status: FINAL
Claim: 38/551 (6.9%) 1h/4h entries would NOT pass the score/quality gate on completed bars; they lost -400.26 (4.9% of -8,132.83);
the 513 others lost -6,296.77 (94% of 1h/4h loss) => incomplete-bar data cannot explain the loss.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/di_entries/
(copies of s2_replay.py [identical], s2_analyze.py / s2_extra.py [only the O output path changed])

## Log
1. Copied scripts; started `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B s2_replay.py 4` (out/replay_full.log).
2. Re-run (231 s): rows=686,267 runs=14,695 trades=551, identical notes/memo counts. rows.parquet and trades_comp.parquet are
   IDENTICAL to S2's after sorting by id (max |diff| 0). analyze.txt section G and extra.txt reproduce exactly:
   38/551 = 0.069, CI cluster [0.042,0.102], day [0.035,0.108]; not-ok net -400.26 (gross -286.02, fees 114.23);
   ok net -6,296.77; 1h/4h total -6,697.03; ledger -8,132.83 (not-ok = 4.9% of ledger; ok = 94.0% of 1h/4h loss).
   Only diff: section B (20K stratified sample) is NOT bit-reproducible (rows come from imap_unordered, sample depends on
   row order); irrelevant to the entry claim.
3. Population/joins: trades 892 unique ids; universe 345 unique symbols, every trade has a universe row; registry
   timeframe at HEAD == universe live_timeframe for all 892; 1h 133 + 4h 418 = 551 (net -6,697.03), 5m 341 (-1,435.80).
   trades_comp ids == the 551 1h/4h ids; no dup (portfolio,symbol,entry_ts). Labels clean: direction long/short;
   signal_quality EXCELLENT 534/GOOD 17; q_comp EXCELLENT 516/GOOD 29/FAIR 6; no NaN s_comp. No trades on the
   noted symbols (BEZ.L, SDR.L frame fallback; TIT.MI, 8035.T factor; ROG.SW, 1COV.DE no data) -> no survivorship hit.
   Gate spec checked in code: _common_entry_checks rejects abs(score) < min_score (so >=); CON/HYB/SMT/CVR 45, MAX
   entry_stock 40 (is_c only for AssetClass.CRYPTO; MET-FUT is CRYPTO_FUTURES -> 40). Matches S2.
   Observation: 6 same-portfolio same-day re-entries at the IDENTICAL entry price and IDENTICAL signal_score hours apart
   (AUTO.OL 07:42 & 10:29 x3 portfolios, IFX.DE 09:35 & 14:12, NESTE.HE 08:09 & 09:29, ZC-FUT 15:02 & 17:22; all backfill,
   04-27..04-29, before 9977295 "separate signal_price from entry_price" 2026-04-29 20:03 CEST) -> frozen live frames.
4. Alternative specs (v2_entry_specs.py -> out/entry_specs.parquet, 44 s; v3_spec_analysis.py). V0 reproduces S2 s_comp_entry
   exactly (max diff 0). not-ok / P&L not-ok / ok share of 1h/4h loss:
   V0 base 38 / -400.26 / 94.0% | V1 bar usable only 15 min after end 54 / -643.59 / 90.4% | V2 5-min lag 42 / -497.08 / 92.6% |
   V3 t=entry-5min 42 / -497.08 / 92.6% | V4 nominal bar end 38 (same) | V5 fixed 60-session window 38 (same) |
   V6 drop newest completed bar (stress, one-bar-stale) 118 / -1,326.65 / 80.2%.
   Union V0-V5: 55 not-ok, -982.33 (12.1% of ledger); entries ok under ALL V0-V5 carry 85.3% of the 1h/4h loss.
   Intersection V0-V5: 37 not-ok, only -61.52.
   Threshold margins (V0): 3 not-ok within 1 pt below thr, 3 ok within 1 pt above (symmetric noise); 6 not-ok are FAIR-quality.
   ER gate (min_efficiency_ratio 0.2) re-evaluated on completed bars: +7 entries -> 45/551 = 8.2% [5.0,11.7], P&L -389.13;
   remaining 94.2% of 1h/4h loss. Live ER of matched in-window rows: 0/332 below 0.2 (gate was in force).
   KEY: the single CARVER MES-FUT 2026-04-20 00:00:49 trade (-338.74 = 85% of the not-ok P&L) is not-ok only because V0
   counts the Sunday 20:00-24:00 UTC bar that ended 49 s before entry; live score 63.72 == score of the Friday-close COMPLETE
   frame (S_V1 63.72, last bar 04-17 20:00). So it is a stale-complete-frame / boundary case, not an incomplete-bar case.
5. Bar-availability lag grid (v4_lag_grid.py -> out/entry_lag_grid.parquet): bar counted complete only if end_eff + L <= entry_ts.
   L(min): not-ok / not-ok P&L / share of ledger / ok share of 1h/4h loss
   0: 38 / -400.26 / 4.9% / 94.0%   1: 37 / -61.52 / 0.8% / 99.1%   2: 38 / -397.76 / 4.9% / 94.1%   5: 42 / -497.08 / 6.1% / 92.6%
   10: 50 / -566.01 / 7.0% / 91.5%  15: 54 / -643.59 / 7.9% / 90.4%  20: 54 (same)                    30: 58 / -677.85 / 8.3% / 89.9%
   -> count fairly stable (37-58 = 6.7-10.5%), but the not-ok P&L swings 0.8%..8.3% of the ledger on a 1-2 minute convention:
   two lumpy futures trades sit ~1 min after a bar end (CARVER MES-FUT 04-20 00:00:49, -338.74, 0.8 min; MAX MYM-FUT
   04-30 00:01:09, -336.24, 1.2 min) and flip in opposite directions at L=1 and L=2.
   Minutes from newest completed bar end to entry: EU median 960 (164/337 EU entries at 07:xx UTC = first Xetra hour on
   yesterday's complete frame; in-window EU frames: complete_current 117/179), ASIA p10 4.5, FUT p10 3.9.
6. FX/weighting robustness of the 94% split (v5_fx_weighting.py): 91 of the 551 rows are FX-mislabelled (EUR 61, NOK 27, SEK 3),
   89 of them in the ok group. ok share of loss: ledger 94.0%; excluding the 91 rows 92.4%; approx FX fix (NOK/SEK x0.095,
   EUR x1.13) 92.9%; equal-notional sum of ret_net_pct 97.2%. Direction of the conclusion is robust.
7. Side findings (not changing the verdict): (a) registry "MTN" = "MTN Group" (market_hours ZA, suffix .JO) but Yahoo/IB
   ticker MTN is NYSE Vail Resorts (entry prices 121-135 USD; entries 14-18 UTC): 20 trades -235.01, part of the "EM 1h"
   class. (b) frozen live frames pre-04-29 (identical entry price + score hours apart, item 3). (c) No timeframe edits in the
   registry/watchlist commits inside the window (93d7dd8, 458ef13, 72055da, 0ad106d); 04-20 timeframe refactor preserved semantics.

## Verdict (data-integrity lens): WEAKENED
- Reproduced exactly (re-ran replay + analyze + extra): 38/551, CIs, -400.26 / -6,296.77 / 94% / 4.9%.
- Joins, duplicates, labels, timezones, survivorship: clean for this claim (no dropped trades, no NaN, UTC throughout).
- Robust: entries that qualify on completed bars carry 85-99% of the 1h/4h loss under every spec tried (lags 0-30 min,
  nominal end, fixed window, ER gate added, FX fixes, equal weighting) -> the score/quality gate on forming bars cannot
  explain the loss.
- Fragile/overstated: the not-ok P&L "-400.26 = 4.9% of ledger" is 85% ONE trade (CARVER MES-FUT -338.74) that is not-ok
  only because a bar that ended 49 s before entry is counted; its live score 63.7249 is within 0.01 (replication noise) of the previous COMPLETE (Friday)
  frame score 63.7152 vs 40.79 on the completed-at-t frame (23 pts away), so it is most likely a stale/boundary case, not an incomplete-bar case (S2 cites it as the largest incomplete-bar loss). Inferred from the score match only: the trade (04-20) predates the signals log (04-28), so no logged frame exists.
  With a 1-min availability lag the not-ok P&L is -61.52 (0.8%); across 0-30 min lags -61.52..-677.85 (0.8-8.3%).
  "At least 38" is not a strict floor under timing conventions (37 at 1-min lag) and rises to 42-58 with 5-30 min lags.
- Scope: only the score/quality gate (+ER here) was re-run; ATR-based stops/targets, R:R and entry timing also read the
  partial row, so "incomplete-bar data cannot explain the loss" is established for gate selection only.
- Reading guide: "weakened" does NOT mean the loss might be a forming-bar artifact. Removing the mis-attributed MES-FUT trade
  makes the incomplete-bar P&L SMALLER (-61.52), which strengthens "incomplete bars cannot explain the loss". The weakness is
  only the fragility of the not-ok P&L figure and of the illustrative example. The 37-at-1-min point is a boundary artifact
  (one trade), not evidence against S2's "at least" (which refers to other gates not re-run; adding the ER gate gives 45/551).
- V6 (drop newest completed bar) is a stress test, not an alternative spec: 118/551 flip, ok share 80.2%.
- Side findings are observations: MTN is likely a mis-mapped instrument (price-level evidence 121-135 USD vs an MTN Group ADR);
  frozen pre-04-29 frames are an observation only.

## Reproduce (READ-ONLY; cwd = work/verify/S2_recon/di_entries; tradebot python)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B s2_replay.py 4   (231 s; identical copy of S2's)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_analyze.py > out/analyze.txt ; -I s2_extra.py > out/extra.txt  (O path only changed)
- -I v1_population.py ; -I v1b_dups.py ; -I v1c_meta.py   (population, joins, dups, labels, noted symbols)
- -B v2_entry_specs.py (V0-V6, out/entry_specs.parquet) ; -I v3_spec_analysis.py (counts, P&L, margins, ER gate, in-window alignment)
- -B v4_lag_grid.py (0-30 min availability lag, out/entry_lag_grid.parquet) ; -I v5_fx_weighting.py (FX/weighting robustness, frame x class)
Final `git -C <repo> status --porcelain`: empty (0 lines, exit 0).
