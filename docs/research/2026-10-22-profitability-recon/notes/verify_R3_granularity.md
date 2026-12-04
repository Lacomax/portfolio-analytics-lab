# verify_R3_granularity — adversarial check of R3 micro-futures granularity claim (lens: data-integrity)

Claim under test (R3_evidence sec. 4B): at EUR 10K, one MES = EUR 32.3K notional (3.2x) and 52% of account vol;
MNQ 114%, MGC 62%, SIL 185%, MCL 28%, M2K 28%, FDXS 45%; only 1OZ 6%, M6A 6%, M6E 9%, 10Y-yield 8%, FSXE 11% fit,
as 0-or-1 contract => diversified futures trend following ruled out; trend exposure "has to come through UCITS"
(iMGP DBi MF ETF, or long/flat trend on ETFs).

Work dir: work/verify/R3_evidence/granularity/  (all scripts below live there)

## Step 1 — re-run (DONE)
- Copied work/R3_evidence/{last_fut_prices.py,cost_model.py} -> verify dir; md5 identical
  (e9ccbd7f17d1315e1f9649241e61c1f8 / 0e8d81db2190c8ac1af7374241dd6ef2).
- Ran (tradebot env, -I):
  `python -I last_fut_prices.py <recon/data/trading.db>` -> rerun_last_fut_prices.txt
  `python -I cost_model.py` -> rerun_cost_model_stdout.txt
- Both outputs byte-identical to the originals (diff empty). Arithmetic of part B reproduces exactly.

## Step 2 — SQL / data-integrity checks on the price input (DONE)
Script: work/verify/R3_evidence/granularity/sql_integrity.py ; cmd: `python -I sql_integrity.py <recon/data/trading.db>`
(read-only URI). Output: sql_integrity_output.txt
- Timestamp layout: all 426,087 futures/CFD signal rows have length 32 and offset +00:00 -> lexicographic MAX(timestamp) valid.
- Exactly 1 row at MAX(timestamp) per symbol (no duplicates -> SQLite bare-column pick is deterministic). No NULL/<=0 prices.
- Last scan = 2026-05-27T04:47:04Z for all 66 symbols in that scan (same instant for every future -> no cross-symbol skew).
- Last price vs 7-day median: within +-4% for all used symbols except CL/MCL -6.6% (oil fell 104 -> 92 during the week;
  24h median 92.06 agrees, so a real move, not a bad tick). Alt spec "last price at/before 2026-05-26 21:00Z" differs < 1%.
- Label mapping (repo data/symbol_registry.json): MES/ES->ES=F, MNQ/NQ->NQ=F, M2K/RTY->RTY=F, MYM/YM->YM=F, MCL/CL->CL=F,
  SIL/SI->SI=F, M6E/6E->6E=F, MGC->MGC=F, FESX->^STOXX50E (cash index, used for FSXE), IBDE40-CFD->^GDAXI (cash, used for FDXS),
  10Y-FUT->ZN=F (note price, NOT used: micro-yield row uses DV01 USD 10 x 90bp assumption). Registry multipliers match the
  model (MES 5, MNQ 2, M2K 5, MYM 0.5, MGC 10, SIL 1000, MCL 100, M6E 12500). Micro contracts carry their parent's price -> correct.
- EURUSD 1.1652 = 6E front-month future (includes ~0.3% forward points vs spot) -> negligible.
=> No join/dup/timezone/label defect in the price input. Part B arithmetic is exact.

## Step 3 — alternative specifications: realized vols + today's prices (DONE)
Script: realized_vol_reprice.py ; cmd: `python -I realized_vol_reprice.py <recon/data/ohlcv>` -> realized_vol_reprice_output.txt
(daily =F continuous / cash-index closes from the shared 1d cache; prices at 2026-05-27 and 2026-10-21).
% of EUR 10K vol per single contract, spec A (R3 assumption) / R1 (realized 1y to 05-27) / R5 (5y) / N1now (1y to 10-21, prices 10-21):
  MES 52/39/55/44  MNQ 114/83/117/106  M2K 28/24/28/22  MGC 61/103/70/104  SIL 179/426/254/351  MCL 27/39/31/49
  FDXS 45/40/43/41  1OZ 6/10/7/10  M6A 6/5/6/5  M6E 9/8/10/7  FSXE 11/9/11/10 ; micro 10Y yield 8 (A) vs 5-6 (realized ZN vol / dur 6-7).
- Direction robust: big contracts stay 22-426% of account vol under every spec (metals/oil get WORSE with realized vols).
- Today's prices: MES = 5*7800.25/1.1236 = EUR 34.7K notional (3.5x), not 3.2x; EURUSD now 1.1236 (6E=F) vs 1.1652 used.
- Realized vols are real moves, not roll/bad ticks (jump_check.py -> jump_check_output.txt): SI -37.6% and GC -11.4% on
  2026-01-30, CL +-10-18% days in Mar-Apr 2026; ES max daily 2.8%.
- SHARED-DATA DEFECTS found (not used by R3): 1d/MGC_F.parquet 10x scale error 2012-04-27 (164.1 -> 1664.8, pre-2012 prices
  at 1/10 scale) -> full-history MGC vol 61% (16% without); 1d/6J_F.parquet 10x glitch 2001-12-17/18 -> full-history vol 65%.

## Step 4 — omitted small contracts (counter-evidence to "only 1OZ, M6A, M6E, 10Y, FSXE fit")
Sizes from web (2026-10-22): CME micro FX M6B 6,250 GBP, MJY 1.25M JPY, MSF 12,500 CHF (CME Micro FX page), MCD 10,000 CAD
(broker page); CME micro ags MZC/MZW/MZS 500 bu, launched 2025-02-24 (CME FAQ); Micro Ether MET 0.1 ETH (repo registry);
CME Spot-Quoted futures (mid-2025) QSPX $1xS&P, QNDX $0.10xNDX, QRTY $1xR2K, QDOW $0.10xDow (metrotrade table citing CME;
not confirmed on cmegroup.com, which timed out); CME E-nano index futures launched 2026-08-24: S&P $0.50/pt, NDX $0.20/pt
(financemagnates 2026-09-14). Micro yield futures DV01 $10, no delisting notice found. IBIE availability for EU retail
(PRIIPs KID) of these products: NOT verified. IBIE futures commission page: HTTP 403, not re-verified (irrelevant to granularity).
Per-contract vol (realized_vol_reprice.py, N1now): MET 1%, MCD 3%, M6B 5%, MJY 6%, MSF 10%, MZC 4%, MZW 8%, MZS 10%;
NES(E-nano S&P) 4.4%, QNDX 5.2%, QRTY 4.4% (binary_portfolio_vol.py daily spec). => >= 16 contracts <= ~10% account vol,
spanning equity idx / rates / FX / gold / grains / crypto (no small energy, copper or silver future).

## Step 5 — does granularity really rule out a diversified book? (binary_portfolio_vol.py -> binary_portfolio_vol_output.txt)
cmd: `python -I binary_portfolio_vol.py <recon/data/ohlcv>`; window 2025-10-21..2026-10-21, notionals at 10-21 prices.
- 16 instruments, +-1 contract each: all-long vol 52% (daily) / 50% (weekly) of EUR 10K; random signs (2,000 draws)
  median 24.9% (p5 18.9, p95 35.8) daily, 23.4% (p5 16.8, p95 34.9) weekly.
- Smallest-k fitting a 6% vol budget (owner's DD<10% -> R3 MC 5-6% vol): only k = 3 (MET, MCD, MZC/QRTY: 5.3%);
  k = 4 already 6.7-6.8%. => at the owner's risk budget a DIVERSIFIED futures book is indeed infeasible (claim holds).
- At a CTA-typical 20-25% vol target a crude binary (0/+-1, no per-instrument vol scaling) 16-instrument book IS mechanically
  feasible (median ~24%) -> "rules out" is conditional on the risk budget, not absolute. Carver min-capital (4 contracts,
  tau 20%, R1 vols) for the small set is EUR 2.4K (MET) .. 21K (MSF) -> most near/above 10K: rounding error large.
- "Has to come through UCITS" overstated: IBIE CFDs (index incl. US/UK crude, London gold/silver; FX CFDs) are fractional
  (R3 itself: "CFDs ... not evaluated"); plus the small futures above. Cost comparison vs UCITS: not done here.

## Verdict: WEAKENED
Reproduced exactly, inputs clean; big-contract numbers robust (direction and order of magnitude). But (1) the "only five fit"
list is materially incomplete (>= 11 further contracts at 1-10% account vol, incl. US equity index via Spot-Quoted / E-nano),
(2) "rules out" holds only for the owner's ~5-6% vol budget, not for a standard 20-25% CTA budget, (3) "has to come through
UCITS" ignores CFDs (not evaluated) and the small futures. Prices are 5 months stale (MES now 3.5x).

## Lens closure
- Selection/survivorship: R3's contract universe = symbols present in the bot DB (signals table) + a few hand-added Eurex micros
  -> structurally omits micro FX (M6B/MJY/MSF/MCD), micro ags, Spot-Quoted and E-nano index futures. Input selection bias.
- Look-ahead: not applicable (point-in-time prices at 2026-05-27; vols are stated assumptions).
- Timezone/joins/dupes: clean (Step 2).
- Framing for synthesis: the OPERATIONAL conclusion (no diversified futures trend book at the owner's DD<10% ~ 5-6% vol budget)
  HOLDS and is reinforced by Step 5 (16 smallest contracts at +-1 -> median ~24% vol; only ~3 fit in 6%). The 20-25%-vol
  binary-book feasibility is a footnote, NOT a green light (no per-instrument vol scaling = not a proper trend system).
- Caveat: IBIE/PRIIPs-KID availability of E-nano, Spot-Quoted, micro ags NOT verified; without a KID the practical set may be
  close to R3's list.

## Guardrail
`git -C <repo> status --porcelain` -> empty (exit 0) at end of run. Repo untouched; only read data/symbol_registry.json.
