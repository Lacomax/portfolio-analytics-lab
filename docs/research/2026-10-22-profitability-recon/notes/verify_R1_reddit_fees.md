# Verify R1_reddit claim: "~1% EU RT is mostly paper cost model" (data-integrity lens)

Verifier scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R1_reddit/

## Step 1 - re-run as-is
- Copied work/R1_reddit/fees_by_market.py -> work/verify/R1_reddit/fees_by_market_copy.py; ran
  "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I fees_by_market_copy.py > fees_by_market_copy_output.txt
- Output byte-identical (after CRLF strip) to work/R1_reddit/fees_by_market_output.txt. Headline numbers reproduce:
  EU ex-UK n=288 $2,457.94 (58.12% of $4,228.88); paper_estimate 235 $2,049.8 med 104.1 bps; ib_real_both 42 $373.7 med 38.4 / mean 102.1 bps.

## Step 2 - integrity checks (v1_fee_basis_integrity.py -> v1_output.txt; v1b_debug_basis.py -> v1b_output.txt)
- Export vs raw DB (read-only): 892 = 892 rows, same ids, fees identical (sum 4,228.88), 0 duplicate (portfolio,symbol,entry_ts).
- P2 fee_basis re-derived independently from raw ib_execution JSON: identical (ib_real_both 136, paper 730, entry-only 26).
  (v1 printed 177/892 agreement - that was MY bug: SQL NULL -> float NaN -> json parse fail; fixed in v1b.)
- **LABEL != CONTENT**: fee_basis says what ib_execution holds, NOT what trades.fees holds. Code: trade-record fees use
  IB commissions only since PR #55 (commit 197db1b, 2026-04-30 21:33 +0200, `_resolve_recorded_commissions`,
  src/paper_trading/exit_pipeline.py:55). Before that, fees = paper estimate even when ib_execution has commissions.
- EU ex-UK ib_real_both (n=42, ALL CARVER, 42 distinct IB parent orders):
  - closed before PR55: 24 rows, recorded fees $65.67 vs IB commission fields $427.20 -> 0/24 fees==IB.
    (22 carry the OLD paper model, ~$1.7-2.8 RT; 2 carry the new PR52 model: TTE.PA $10.62, NESTE.HE $6.17)
  - closed after PR55: 18 rows, fees == IB sum 18/18 ($308.00).
  => only 18 of 288 EU ex-UK trades have real IB commissions on both legs in `fees`, not 42.
- IB commission values are flat per-side minimums: EUR venues 3.24 (=EUR 3.00 x 1.08 registry fx) or 3.00 (.HE/.AT, EUR
  booked as USD at fx 1.0), EDP.LS 6.00, CFR.SW 5.60 (=CHF 5 x 1.12), .OL/.ST 49.00 (NOK/SEK 49 booked as USD at fx 1.0).
  => consistent with IBKR Fixed pricing minimum tickets (EUR 3), not Tiered.
- Zero-commission IB records: 3 entry + 2 exit overall, 0 in EU ex-UK (no downward bias from missing commission reports in EU).
- 2 IB parent order ids shared by different symbols (45564: M2K-FUT/SNOW; 46074: MBG.DE/NOW) - order-id reuse; commissions distinct, immaterial here.

## Step 3 - corrected provenance + alternative specs (v2_corrected_provenance.py -> v2_output.txt)
- EU ex-UK by what is IN `fees`: paper (no IB) 235 / $2,049.81 (83.4%, med 104.1 bps); paper despite IB fields (pre-PR55)
  24 / $65.67 (2.7%, med 24.9 bps); entry-IB/exit-paper 11 / $34.47 (1.4%); real IB both legs only **18 / $308.00 (12.5%, med 69.9 bps)**.
  => paper share of EU fee $ >= 86%; >= 259/288 rows (90%) fully paper. Provenance half of the claim is, if anything, understated.
- Observed IB commission (ib_commission+ib_exit_commission)/notional_recorded, unit-consistent, cluster bootstrap by symbol (23 clusters, B=5000):
  all 42: median **77.0 bps [53.2, 90.6]**, mean 181.7 [90, 305]  vs R1's recorded-fee metric 38.4 [27.8, 42.3] -> CIs disjoint.
  post-PR55 18: median 69.9 [39.9, 107.5]; excl .OL/.ST fx=1.0 tiny tickets (n=37): median 75.2 [43.4, 82.7], mean 87.2 [65, 105];
  incl 11 entry-only x2 (n=53): median 77.8 [69.9, 87.2].
- IB EUR 3.00/side min = 52-56 bps RT at $1,234; 32-35 bps at $2,000.
- "paper 104 bps" is a blend of two paper models: 112 rows fit OLD stocks tier (entries 04-15..04-29, med 21 bps), 115 fit NEW
  european_stocks tier (entries >= 04-30, med 125 bps), 8 mixed; 182/235 reproduced within $0.05.
  New-tier rows: commission part 55% of fee (med 66 bps), modelled spread+slip 45% (med 61 bps).
- IB fill slippage EU (bps adverse vs paper price): entry med 10.5 / mean 57.6 [6.5, 110]; exit med 6.8 / mean 27.5; RT med 28.2 / mean 102.5 (heavy tail; e.g. IFX.DE +597 bps entry -> likely stale paper price / timing, not spread).
- FX-corrected (NOK 27 rows, SEK 3 rows booked local-as-USD): EU ex-UK share 58.1% recorded -> 54.2-54.8% true USD (low/mid/high FX); total fees ~$3.87-3.92K not $4.23K.
- "median true USD notional ~$1,234" is over 197/288 rows (91 native-ccy rows NaN); FX-filled median ~$1,032 (native rows median ~$691).
- Bucket sanity: R1's 1-trade "CFD" bucket is IBM (startswith "IB"), immaterial. All 288 EU ex-UK rows registry region=european; none leaked.

## Step 4 - like-for-like on the same 42 CARVER EU IB trades (v3_paired_paper_vs_ib.py -> v3_output.txt)
- paper model (current EU tier) predicted RT: median 147 [115, 162]; its commission part: 87 [54, 102]
- observed IB commission 77 [53, 91]; paired (paper comm part - IB comm) median +15.7 [9.4, 19.5] bps (excl FX-bug +17.8 [10.0, 21.2])
- observed IB all-in (commission + fill slippage): median 125 [72, 329]; excl FX-bug 102 [69, 218]
- paper total - IB all-in: median +34 [-84, +58] (all), +44 [16, 64] excl FX-bug; mean -121 [-276, -0.3] (all), -15 [-77, 52] excl.
=> on identical trades the paper model's commission part is only ~16 bps above IB's real commission; the "~1%" is roughly what
   CARVER's IB-executed EU trades cost all-in (median), not a paper artifact.
- Side note: pre-PR55 EU IB sum $427.20 / 24 = **$17.80/RT** = the config.yaml:559-561 "real IB ~$18/RT" calibration; it includes
  3 AUTO.OL trades at "$98" = NOK 98 (~$9) booked as USD. FX-corrected ~$6.7/RT (EUR 3/side min), ~3x old paper $2.24, not 8x.

## Step 5 - denominator robustness (advisor check) (v4_denominator_check.py -> v4_output.txt; v5_position_level.py -> v5_output.txt)
- ib_fill_shares / DB shares: median 1.0, but 18/42 rows ~2.0 (CARVER partial exits: DB row keeps remaining half; IB entry ticket
  was full size; the partial leg's own IB ticket is NOT stored anywhere in the row). P2 had_partial_exit flags only 9 (no linkage data before 04-28).
- Observed IB commission bps is denominator-dependent (all are commission-only, cluster bootstrap by symbol):
  - on paper-row notional (v2/v3): median 77.0 [53, 91-102]
  - on IB fill notional, entry + final exit only: median 43.6 [40.4, 68.1]
  - clean full-size round trips (no partial, excl .OL/.ST fx=1.0), n=19/14 symbols: **42.3 [39.3, 69.3]** at IB notional median ~$1,546
  - position-level incl. assumed partial-exit ticket: **61.4 [52.6, 76.5]** (excl FX-bug 60.3 [47.6, 68.1], mean 75.1 [58.6, 89.8])
  - **paired paper commission part - IB commission, same tickets/notional: +13.7 [9.4, 16.0] bps** (robust: +14..+18 across specs)
  => R1's 38 bps is built on mislabeled rows, yet lands near the clean-ticket figure (42) by coincidence; the robust statement is
     "IB charged the flat Fixed-plan minimum per order (EUR 3 / NOK 49 / SEK 49 / CHF 5 / EUR 6 LS), so RT bps = tickets x min / ticket size".
- IB account = IBKR PAPER (config.yaml ib_executor port 7497 'TWS Paper', unchanged since 2026-03-02 per git blame) -> commissions are
  IBKR-simulated per the account's pricing plan (Fixed-looking EUR 3 min), fills simulated from top of book.
- UK side note: IB commissions on .L rows are GBP x 0.0127 (pence rate) -> 100x too small (EQQQ/GLEN 0.0381 = GBP 3; REL/RIO/DGE entry
  ~GBP 8.6-9.4 = GBP 3 + SDRT). Paper model has no SDRT term -> recorded UK cost excludes stamp duty entirely; UK 10.5% share is a floor.
- "IB slippage" (IB-paper fill vs bot reference price) is timing-contaminated (IFX.DE +597 bps); treat all-in 102-125 bps as indicative only.

## Verdict: WEAKENED
- Holds: recorded EU ex-UK fees are mostly paper-model estimates (>=259/288 rows, >=86% of EU fee $; claim's 235 understates);
  EU ex-UK 58.1% of recorded fees (54-55% FX-corrected); "1.02% on $2K" in CLAUDE.md is exactly the PR52 paper model output at $2K
  ((4 + 0.002*2000 + 0.0011*2000) x 2 = $20.4).
- Fails: "42 EU trades with real IB commissions on both legs, median 38 bps (mean 102)": 24/42 have pre-PR55 paper fees in `fees`
  (fee_basis describes ib_execution, not fees); only 18 have IB fees (median 69.9 bps on row notional). Paper "104 bps" blends
  old tier (112 rows, ~21 bps) and new tier (115 rows, ~125 bps).
- Implication overstated: like-for-like, paper commission part is only ~14 bps above IB's actual commission; the ~60 bps rest of the
  paper estimate is modelled spread+slippage that IB-paper data cannot cleanly confirm or refute.

## Guardrail
- git -C "<repo>" status --porcelain -> empty (repo untouched), checked 2026-10-22 at end of verification.
- Commands run (all from work/verify/R1_reddit/, python = "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I): fees_by_market_copy.py, v1_fee_basis_integrity.py, v1b_debug_basis.py, v1c_peek_ibexec.py, v2_corrected_provenance.py, v3_paired_paper_vs_ib.py, v4_denominator_check.py, v5_position_level.py (outputs *_output.txt alongside).
