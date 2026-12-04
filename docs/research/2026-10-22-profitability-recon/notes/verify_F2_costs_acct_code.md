# verify_F2_costs_acct_code — adversarial CODE-READING check of F2_costs "accounting and code findings"

Verifier lens: code-reading (open every cited file:line; trace callers, flags, config overrides, history).
Started 2026-10-22 ~22:35 local. Status: COMPLETE (final verdict at end).
Work dir: recon/work/verify/F2_costs/acct_code/ (orig/ = untouched copies of F2's f2_a_as_were.py, f2_common.py, outputs).
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B. DB opened only with ?mode=ro.

## Claim under test (4 parts)
1. IB_LIVE snapshots: total_commissions = fees_total = 0 on 5,840/5,840 rows -> cannot reconcile IB costs.
2. Accumulator (snapshots.fees_total last) 5,389.10 > ledger 4,228.88; residual only in partial-taking portfolios;
   CON residual 49.93 = entry fees of its open positions -> ledger is a lower bound.
3. src/core/commission.py:279-289 routes only European suffixes to EU tier -> AU and JP priced on US per-share schedule.
4. Registry 10Y-FUT carries ZN specs (ZN=F, mult 1000, comm 0.85), not CME micro 10Y yield specs.

## Step 1 — exact re-execution (DONE)
Copied f2_a_as_were.py + f2_common.py into acct_code/; ONLY change: f2_common.WORK -> recon/work/verify/F2_costs/acct_code.
Cmd: cd acct_code && python -B f2_a_as_were.py > f2_a_as_were_output.txt  -> exit 0, stderr empty,
output BYTE-IDENTICAL to work/F2_costs/f2_a_as_were_output.txt (diff clean). Accumulator table and IB_LIVE dict reproduce.

## Step 2 — code reading (IN PROGRESS)
- Part 1: src/paper_trading/state_manager.py:1042-1113 `_save_ib_snapshot` HARDCODES fees_total=0.0 (L1100) and
  total_commissions=0.0 (L1111), realized_pnl=0.0, total_trades/wins/losses=0. Zeros are structural, not missing data.
- Part 2: accumulator = Portfolio.total_commissions (state_manager.py:1028/1039), incremented by PAPER estimates at entry
  (entry_pipeline.py:1189), full exit (exit_pipeline.py:485) and partial exit (exit_pipeline.py:644); hydrated across
  restarts from latest snapshot (state_manager.py:183) -> never reset in-window.
  * Ledger fees use REAL IB commissions when ib_execution carries them (exit_pipeline.py:55-89, PR #55 197db1b,
    2026-04-30 21:33 +0200), while the accumulator keeps PAPER estimates (CHANGELOG L1580: "intentional").
    => accumulator - ledger includes a paper-vs-IB BASIS difference on IB-backed trades, not only missing fees.
  * Double-count bug fixed 2fb763c (#51, 2026-04-29 21:50 +0200): before it, IB exit commission was added to the
    accumulator ON TOP of the paper estimate. Commit message: "data/paper_trading_v4.json still carries ~$264 of
    pre-fix inflation in CARVER's total_commissions ... Without correction, the inflation persists in the accumulator."
  * Partial exit: partial Trade carries pro-rated entry commission + exit commission; position.entry_commission is
    reduced (exit_pipeline.py:583-648). Partials are NOT persisted to DB trades (L462-468). So ledger misses partial-leg
    exit commission AND the pro-rated entry slice.
- Part 3: commission.py L279-289 at HEAD: leveraged ETF -> EU suffix tuple (L38-55: .DE .L .PA .MI .HE .LS .SW .OL .AT
  .MC .AS .BR .VI .ST .CO .IR) -> else schedule.stocks. No .AX/.T -> US schedule. File last changed 8b49cc7
  (2026-04-29 23:58); before that no EU tier at all -> AU/JP on US schedule for the WHOLE window.
- Part 4: data/symbol_registry.json "10Y-FUT" = {name "10Y Treasury", yahoo ZN=F, ib_symbol ZN, ib_exchange CBOT, multiplier
  1000, margin 2000, commission 0.85} = exact duplicate of "ZN-FUT" (same ib_symbol ZN). Registry last changed 93d7dd8 (04-29).

## Step 3 — re-execution with alternative specs (acct_code/v_acct.py -> v_acct_output.txt; v_acct2.py -> v_acct2_output.txt)
Cmd: cd acct_code && python -B v_acct.py > v_acct_output.txt ; python -B v_acct2.py > v_acct2_output.txt (exit 0 both).
- Part 1 (SQL, ?mode=ro): IB_LIVE n=5,840; total_commissions: 0 NULL, 5,840 zero; fees_total: 0 NULL, 5,840 zero; also
  realized_pnl=0, total_trades=0, peak_equity=equity on 5,840/5,840 (all hardcoded fields); equity has 1,800 distinct values,
  unrealized_pnl nonzero on 5,556. Only writer of IB_LIVE rows: state_manager.py:1094 (grep src/ scripts/ paper_trader_v4.py).
  => CONFIRMED; scope = snapshots only (IB commissions exist per leg in trades.ib_execution: 298 legs, F2 A3 used them).
- Part 2 accumulator path (raw DB, not the export): fees_total == total_commissions on every paper row; ZERO negative steps
  in any portfolio (no correction ever applied in-window). Boot (04-28 16:19) values: CVR 452.73, CON 142.88, HYB 150.15,
  MAX 132.72, SMT 336.44. End: 1207.33 / 824.42 / 1167.64 / 916.34 / 1273.38 (= F2 table).
- Every post-boot accumulator increment maps to a position_event of the same save (snapshot ts is stamped ~46 ms BEFORE
  the events of its save; nearest-match within 2 s: 1,372/1,374 events). Only 1 increment (1.26) has no event.
- PARTIAL_EXIT-only saves: acc step == calculate_commission(paper) on 134/134 (sum 321.17 = 321.17) -> model validated.
- FULL_EXIT-only saves: acc step == EXIT-decision paper commission on all CON/HYB/MAX/SMT and CARVER post-PR#51 saves,
  EXCEPT 7 CARVER exits before 2026-04-29 19:50Z where step - paper == the IB exit commission TO THE CENT
  (NUAI 1.144, NESTE.HE 3.00, SPM.MI 3.24, NESTE.HE 3.00, MCL-FUT 0.77, QCOM 1.017; UNH 1.016) -> PR#51 double count observed
  in-window. (Plus 9 HYB/SMT/MAX saves with step ~= 2x paper exit: exit + same-save re-entry, ~9 USD, irrelevant.)
- CARVER exits before the PR#51 commit carrying ib_exit_commission: n=56, sum 250.57 (= commit's "56 of 112", "$250+");
  238.40 of it before boot (inferred inside A_boot), 12.17 after boot (observed).
- Boot check: G_pre = A_boot - ledger(closed pre-boot) - paper entry fees of the bootstrap positions (OLD schedule):
  CON 0.00 (exact -> accumulator was reset at the ledger-window start, model OK), MAX 1.81, HYB 19.09, SMT 61.24, CVR 284.39.
  Pre-boot partial legs implied by snapshot total_trades: MAX 1, HYB 11, SMT 31, CVR 26 -> 1.81, 1.74, 1.98 USD/leg; CARVER
  (284.39-238.40)/26 = 1.77/leg -> consistent with the ~238 pre-boot double count.
- CARVER ledger basis: 80 rows whose ledger fee matches IB-real identities; paper - ledger on them = +61.77 net
  (+245.08 where paper > IB: EUR 120, GBp 79 [IB UK commission recorded x0.0127 pence bug], JPY 24, USD 23;
   -183.30 where IB > paper: NOK -84.47, SEK -84.26 [49 NOK/SEK booked as 49 USD at fx 1.0], AUD -5.18, EUR -1.31, USD -8.08).

### Residual decomposition (bot-USD; v_acct2_output.txt)
| portfolio | residual | open entry fees | partial legs post-boot (exit comm + missing entry slice) | partial legs pre-boot (inferred) | PR#51 double count (phantom) | CARVER basis paper vs IB-real | UNH missing close | remainder |
|---|---|---|---|---|---|---|---|---|
| CARVER | 460.85 | 0 | 96.97 | 45.99 | 251.59 | 61.77 | 2.16 | 2.37 |
| CONSERVATIVE | 49.92 | 49.93 | 0 | 0 | 0 | 0 | 0 | -0.01 |
| HYBRID | 279.61 | 46.60 | 202.47 | 19.09 | 0 | 0 | 0 | 11.45 |
| MAX | 68.24 | 0 | 61.37 | 1.81 | 0 | 0 | 0 | 5.06 |
| SMART | 301.60 | 46.10 | 183.25 | 61.24 | 0 | 0 | 0 | 11.01 |
| TOTAL | 1160.22 | 142.63 | 544.06 | 128.13 | 251.59 | 61.77 | 2.16 | 29.88 |
Genuinely missing from the ledger (real paper-charged fees): ~817 = +19.3% of the 4,228.88 ledger (ledger + missing ~5,046,
not 5,389). Phantom PR#51 double count 251.59 = 21.7% of the residual and 54.6% of CARVER's. Basis 61.77 is a measurement
difference (paper estimate vs IB-real recorded, itself carrying the UK pence and NOK/SEK FX bugs), not missing fees.

- Part 3 re-executed: production schedule = CommissionSchedule.from_config_dict(config.yaml commissions) (trading_config.py:724),
  which == from_production() (checked). Same shares/price: BHP.AX 1.5901 = 8306.T 1.5901 = AAPL 1.5901; CBA.AX 1.6000 =
  7203.T 1.6000 = MSFT 1.6000; SAP.DE / NESN.SW 10.1341 (EU tier). Traded: 7 .AX (ANZ BHP CBA FMG NAB RIO WDS), 3 .T
  (6902 7267 9432). Both call sites (entry_pipeline.py:1023/1049, exit_pipeline.py:389/569) pass config.commissions.
  symbol_registry.get_region() knows 'asian' but commission routing does not use it. Effect not one-directional:
  AU understated (paper/IB 0.26, IB AUD 6 min), JP overstated (paper/IB 6.0, small n) per F2 A3. => CONFIRMED.
- Part 4: no 10Y-FUT or ZN-FUT trades (futures traded: M2K MCL MES MET MYM ZC). BOTH 10Y-FUT and ZN-FUT are in
  validated_watchlist.json and were scanned: 8,074 signal rows each with IDENTICAL prices 108.64-111.08 (note prices, not
  yields ~4%) -> 10Y-FUT is a live duplicate of ZN in the scanner. CME micro 10Y yield (code 10Y): contract unit
  "$1,000 x Index points ($10 DV01)", tick 0.001 = $1 (CME rulebook CBOT ch. 82, cmegroup.com Yield futures specs, fetched
  via Exa 2026-10-22) -> multiplier 1000 is NOT a ZN-distinguishing spec; ZN=F feed, ib_symbol ZN and commission 0.85 are.
  => CONFIRMED in substance (entry = ZN, not the micro); "multiplier 1000" is not evidence; latent (no trades), affects only
  modelling that reads the registry as if 10Y-FUT were the micro (F2 Part D priced the micro separately, so not F2 itself).

## Verdict (draft)
Part 1 confirmed; Part 3 confirmed; Part 4 confirmed with a wording fix; Part 2 WEAKENED: numbers reproduce, CON identity
exact, "ledger is a lower bound" holds (~817 genuinely missing, +19%), but the residual is not a measure of missing fees:
~252 (22%) is the PR#51 double-count phantom never removed from CARVER's accumulator (2fb763c), ~62 is paper-vs-IB basis.
The "only in partial-taking portfolios" wording is literally false for CON (49.92 residual = open fees) and the CARVER
residual is mostly NOT partial fees.

## Final verdict: WEAKENED (bundle = weakest part; Parts 1, 3 confirmed; Part 4 confirmed in substance; Part 2 weakened)
- Phantom split: 13.19 OBSERVED (7 CARVER exit saves, step - paper = IB exit commission to the cent) + 238.40 INFERRED
  (pre-boot; corroborated by commit 2fb763c "56 of 112 / $250+" = our n=56 / 250.57, CON G_pre exactly 0.00 -> reset at
  window start, CARVER leftover 1.77 USD per pre-boot partial leg vs 1.74/1.98/1.81 in HYB/SMT/MAX).
- "Lower bound" holds in aggregate (+~817, +19%), not row by row: the ledger's IB-real rows understate UK (pence bug x0.0127,
  ~+79 hidden) and overstate NOK/SEK (49 local booked as 49 USD at fx 1.0, ~-169).
- Does not change F2's downstream conclusions (Parts B/E use the ledger + IBIE repricing, not the accumulator). It changes the
  upper reference: ~5,046 (ledger + genuinely missing), not 5,389 -> fee drag ~6.1% to ~7.3% of capital/month, not ~7.8%.
  The 142.63 open-position entry fees are incurred window costs, but they are not round-trip costs of closed trades.
- Repo check: git -C <repo> status --porcelain -> empty (clean).
