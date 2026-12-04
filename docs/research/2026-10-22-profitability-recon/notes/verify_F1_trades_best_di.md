# verify_F1_trades_best_di — data-integrity check of F1 claim "The 'best' portfolio (CARVER) is not evidence of edge"

Claim: CARVER +237 USD gross comes entirely from CME futures (+725 on 21 trades; 3 TARGET trades ZC +785, MES +770, MES +760);
ex-futures CARVER gross -489. CARVER|EU +0.57%/trade on paper vs -0.49% at real IB fills; halves +0.76/+0.04; drop-top-3
clusters +0.04. Partial legs (153, +1,664) do not change the verdict: pooled -0.112% [-0.363,+0.128], CARVER +0.195% [-0.19,+0.59].

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/carver_di
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir.

## Step 1 — exact re-run (DONE)
- Copied f1_common.py, slices.py, decomp.py, ib_compare.py (+ ib_verify.py, stale_entry.py); ONLY change: `W` in f1_common.py -> carver_di.
- Ran in order: slices.py > slices.log (15 s); decomp.py > decomp.log (8 s); ib_compare.py > ib_compare.log (8 s). stderr empty.
- All three logs are BYTE-IDENTICAL to the F1 originals (diff -q). Every cited number reproduces as printed:
  CARVER|CME_FUT n=21 gross 725.408; top-10 |gross| list (ZC 785.03, MES 770.40, MES 759.98, all CARVER TARGET);
  CARVER|EU n=58 mean +0.574 [-0.427,+1.639], H1 0.761 (n=43) / H2 0.040 (n=15), drop-top3 0.037, median +0.381;
  ib_compare EU (42 CLOSED) ret_paper +0.54 / ret_ib -0.49; partial legs 153 / +1,664.22; ALL -0.112 [-0.363,+0.128]; CARVER +0.195 [-0.193,+0.587].

## Step 2 — data-integrity probes (DONE)

### 2a. CARVER CME futures (v1_cme.py -> v1_cme.log) (DONE)
- 21 CARVER CME rows, sum gross 725.41; pnl_gross recomputes from prices x shares x multiplier exactly (max diff 0.0).
- The 3 TARGET trades are REAL at the broker: IB both-leg fills give MES 1267 +832.50 (paper +770.40), ZC 1315 +750.00 (paper +785.03;
  IB traded another contract month, basis ~9-10 cents on both legs), MES 1479 +756.25 (paper +759.98). Sum IB +2,338.75 vs paper +2,315.41.
- 17 CME rows have both IB legs: paper 521.91 vs IB 582.00. The other 4 rows are operational exits, not strategy exits, all on 04-15/04-28:
  1318 ZC MANUAL_TELEGRAM +112.50 (55 min hold, IB status OPEN), 1319 ZC RECONCILE_CLOSE +100.00 (19 min, entry 472.00 = 1318's entry, IB OPEN),
  1321 ZC ROLL 0.00 (IB FAILED), 1251 M2K RECONCILE_CLOSE -9.00. => +203.50 of CARVER's +725 futures gross (and of its +237 total) is
  manual/reconcile bookkeeping. Strategy-exit-only CARVER gross = 237 - 203.5 = +33.
- No duplicate keys, no near-duplicates (same pf+symbol within 15 min), no overlapping holds within CARVER on any symbol.
- Raw labels: CARVER TARGET = 8 'TARGET' + 5 'ExitReason.TARGET' -> normalization correct; the 3 big trades are genuine TARGET exits.

### 2b. CARVER|EU paper vs IB, halves, trimming (v2_eu.py -> v2_eu.log; stale_entry.py re-run byte-identical) (DONE)
- Unit sanity on the 42 CLOSED rows: IB fill / paper price ratio median 1.0014 (entry) and 0.9993 (exit), range 0.98-1.06 -> same unit basis,
  no FX/pence artefact in the paired comparison. The >3% entry ratios are all stale paper entries (IFX.DE x3, SPM.MI, NESTE.HE, NOKIA.HE).
- Reproduced: 42 CLOSED paper +0.539 / IB -0.486 (diff -1.025 pp, CI -1.55..-0.54). Non-CLOSED 16 rows paper +0.668 (no selection effect).
- KEY: CARVER|EU's positive paper mean is produced by STALE paper entry prices (entry price outside the 1h market bar at entry):
  stale entries n=24 paper mean +1.953% (median +2.394) vs in-range entries n=34 paper mean -0.399% (median -0.308).
  On IB fills: stale-entry rows +0.220%, in-range rows -1.015%. ALL 5 rows of the top-3 clusters have stale entries.
- Halves are split-point dependent and the F1 split is a data-provenance split: entry<05-07 == created_batch backfill (43/15 identical partition).
  Equal-count halves: +0.784 / +0.364 (both positive); split at first logged signal 04-28 17:22: +0.641 / +0.516; calendar midpoint 05-03:
  +1.113 / -0.623. Stale-entry share H1 51% vs H2 13% explains the F1 H1/H2 gap better than "decay".
- Trimming is asymmetric by construction: drop top-3 clusters +0.037, drop bottom-3 +1.100, drop both +0.572. Median +0.381.
  So "drop-top-3 leaves +0.04" is a fragility heuristic, not evidence by itself; the stale-entry split is the decisive integrity finding.
- CARVER overall halves do NOT decay: H1 +0.192 (n=116), H2 +0.390 (n=63); CARVER|US H1 -0.235 / H2 +1.307.

### 2c. Partial legs + CARVER USD alternative specs + equity cross-check (v3_partials.py -> v3_partials.log) (DONE)
- Leg arithmetic exact (est_notional = entry x shares x mult; est_pnl = sign x (px-entry) x shares x mult; max diff 0); 1 leg per parent;
  parent linkage 100% (same portfolio/symbol, leg ts inside parent hold, parent_entry_price == trade entry_price).
- Leg prices are market-consistent: 152/153 inside the contemporaneous 1h bar (local = price / fx_registry); CARVER 35/36.
  CARVER's 36 legs (+522.93) are ALL 'unvalidated' (0 decision_match): EU 13 legs +267, US 16 +178, APAC 4 +45, MET 2 +16, UK 1 +16.
- Position-level means are robust to leg filters: CARVER +0.195 (all legs) / +0.193 (legs inside bar) / +0.199 (excl suspect) / +0.261 (validated
  only = no CARVER legs); CIs ~[-0.20,+0.60]; ALL -0.108..-0.113, CI upper <= +0.15. CARVER|EU with legs +0.457 [-0.43,+1.33].
- CARVER USD gross (total / CME / ex-CME):
  as booked full closes +236.67 / +725.41 / -488.73 (claim);  FX-corrected +344.23 / +725.41 / -381.18;
  as booked + CARVER legs +759.61 / +725.41 / **+34.20**;  FX-corrected + legs FX-corrected +906.40 / +725.41 / **+180.99**;
  strategy exits only (drop MANUAL/RECONCILE/ROLL, 13 rows) **-57.40** / +521.91 / -579.31.
  => "ex-futures -489" holds only on the full-close-only ledger; with the partial legs ex-futures gross is ~0 to +181, still far below
  CARVER ex-CME fees (~$696 booked, before unbooked leg commissions).
- In % terms CARVER's positive mean is NOT from futures: ex-CME +0.285% (n=158) vs CME +0.083% (n=21).
- Equity cross-check (snapshots): CARVER 04-28 16:15 -> 05-27: equity -1,480.80, fees_total +754.60 -> equity-implied gross -726.20 vs
  ledger+legs in window -43.83 (gap ~ the -703 7267.T step artifact F1 documented; fees counter +167 above ledger).

### 2d. IB-by-venue, stale-entry direction, IB-independent re-pricing, bootstrap gap (v4_reprice.py -> v4_reprice.log) (DONE)
- CARVER on IB fills (136 both-leg rows, gross %, union-cluster CIs): all -0.063 [-0.59,+0.47]; ex-CME -0.080; EU -0.486 [-1.73,+0.78];
  US +0.268 [-0.42,+0.99] p=0.23; CME +0.056. Booked fee drag 0.485%/trade -> clearly negative net on real fills.
- CARVER|EU stale entries by direction: 14 FAVOURABLE (long below the bar low) paper mean +4.11%; 10 adverse -1.07%; 34 in-range -0.40%.
- Conservative IB-independent fix (clip paper entry into the 1h bar range = best price that hour): CARVER|EU +0.574 -> +0.281 [-0.63,+1.25],
  median +0.381 -> -0.007, drop-top-3 -> -0.181; H1 +0.761 -> +0.363, H2 +0.040 -> +0.049. CARVER|US unchanged (+0.319 -> +0.328; US entries
  are in range). CARVER stocks +0.308 -> +0.191.
- Bootstrap residual (UNEXPLAINED, kept out of the verdict): CARVER equity at the first snapshot (04-28 16:15) = 10,962.60; ledger net before
  = +644.92; unrealized only +9.88 -> residual +307.80. Possibly pre-DB partial legs (snapshot total_trades 94 vs 68 DB rows), but other causes
  are open (pre-04-29 IB exit-commission double count fixed in 2fb763c, cash reconciles; see verify_F1_trades_money_di). Unverified; it
  would not change the verdict in either direction.

## VERDICT: WEAKENED (reran = true). The conclusion holds and is stronger on real fills; three of the four supporting lines are fragile.
- Every cited number reproduces byte-identically. The conclusion "CARVER is not evidence of edge" survives every alternative spec and gets
  STRONGER under the integrity corrections:
  - Real IB fills, 136 rows: -0.06% gross per trade [-0.59, +0.47] before about 0.49% of fees.
  - The EU paper edge is a stale-entry artefact: clipping entries into the market bar takes it from +0.57 to +0.28; the median falls to ~0
    and drop-top-3 to -0.18.
  - $203.50 of the futures gross is manual/reconcile bookkeeping; strategy exits alone give a CARVER total of -57.
- Fragile supporting lines:
  1. "Ex-futures -489" holds only on the full-close ledger. With CARVER's 36 legs it is +34, or +181 FX-corrected. In % terms CARVER's
     positive point estimate is a stocks effect: ex-CME +0.285 vs CME +0.083.
  2. The halves +0.76/+0.04 use a split identical to backfill vs live, with a stale-entry share of 51% vs 13%. Equal-count halves are
     +0.78/+0.36, and CARVER overall is H1 +0.19 / H2 +0.39.
  3. Drop-top-3 is asymmetric (drop-bottom-3 gives +1.10).
  - Also: "the same trades at IB fills" is 42 of 58; the paper mean on those 42 is +0.54.
- The partial-leg sensitivity reproduces and is robust to the leg-integrity filters.

## Repo check
git -C "C:/Users/user/OneDrive/Dokumente/13_Claude.ai/Personal/Tradebot" status --porcelain -> EMPTY (0 lines, exit 0).
