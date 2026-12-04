# verify_F2_costs_di — adversarial data-integrity check of F2_costs claim (gross edge + IBIE re-pricing)

Verifier: verify/F2_costs (lens: data-integrity). Started 2026-10-22 ~22:28 local. Status: COMPLETE (verdict: WEAKENED, see end).
Work dir: recon/work/verify/F2_costs/ (orig_copy/ = untouched copies of the F2 scripts+outputs; rerun/ = re-execution;
own checks in di_*.py). Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B.

## Claim under test
Mean gross -0.127%/trade [-0.348,+0.097] (869 ex-JP, 595 clusters); IBIE EUR-base @EUR 2,000: Tiered -0.335 [-0.558,-0.109],
Tiered+slip -0.444, Fixed -0.420, recorded -0.633; position-level incl. 153 partial legs -0.338 [-0.547,-0.129];
p* 0.63 (0.68 recorded) vs realized 0.50; futures only positive gross point estimate +0.115 [-0.255,+0.526], ~0 after costs.

## Step 1 — re-execution (exact)
Copied f2_common.py, f2_a_as_were.py, f2_b_breakeven.py, f2_e_sensitivity.py, f2_e_check.py to rerun/; ONLY change:
f2_common.WORK -> recon/work/verify/F2_costs/rerun (so the original parquet/outputs are not overwritten).
Cmd: cd rerun && python -B f2_a_as_were.py > f2_a_as_were_output.txt; python -B f2_b_breakeven.py > f2_b_breakeven_output.txt;
python -B f2_e_sensitivity.py > f2_e_sensitivity_output.txt; python -B f2_e_check.py > f2_e_check_output.txt
Result: all three outputs IDENTICAL (diff) to work/F2_costs/*_output.txt; stderr empty.
f2_e_check: n 153 parents (148 ex-JP), final-row mean ret_gross 1.927% -> position 1.945%; aggregate 1.936% -> 1.965%. Reproduced.

## Step 2 — integrity of the trade rows (di_checks.py -> di_checks_output.txt)
- ret_gross_pct == dir*(exit/entry-1) to 1e-14 on 892/892; pnl_gross == dir*(exit-entry)*shares*mult exactly; pnl_net = gross - fees
  exactly (no double-fee rows). 0 duplicate ids / (portfolio,symbol,entry_ts) / overlapping holds. Window 04-15 05:37 -> 05-27 04:10 UTC.
- No unit outliers: |gross| max 19.1% (NOKIA.HE 143h trailing), 11 rows > 8%, all plausible.
- EOD_CLOSE: 82 trades, mean gross -2.74% (sum -2,932 USD) — larger than STOP_LOSS mean (-2.45%). 81/82 long; 55 EU (EUR+FX-bug),
  63/82 in the backfill era. Without EOD_CLOSE the ex-JP mean gross would be ~+0.15% (sign flip) -> checked whether these are data errors.
- Gross by era: backfill rows (entries 04-15..05-06, n=476) -0.301%; live inserts (05-01..05-22, n=416) +0.097%.

## Step 3 — are recorded prices real prints? (di_prices.py -> di_prices_output.txt; per-leg table di_prices_legs.parquet)
Each price/fx_registry vs cached Yahoo 1h bar containing the timestamp (and the previous bar), tolerance 5 bp.
- Exits: 97.3% inside the containing bar, 99.8% inside 2-bar range; EOD_CLOSE exits 100% inside 2-bar range -> the EOD losses are REAL
  price moves (exit structure: winners leave via breakeven/trailing, losers that never hit the stop survive to EOD), not data errors.
- Entries: 85.5% / 95.0%; EU entries worst (70.9% / 84.1%) but outside-range entries are on balance FAVOURABLE to the paper trade
  (EU EUR mean -17.8 bps adverse). Only level mismatch: CRWD x4 (post-May split, known per 01 manifest). LC has no bars (2 legs).
- Clipping every checkable price into its 2-bar range: mean gross ex-JP -0.153% [-0.370, +0.063] vs recorded -0.127% -> price data
  errors do not hide a gross edge; if anything recorded paper prices flatter gross slightly.
- Two NOKIA.HE TARGET exits filled at the static target 10.678 while the market traded 11.27-11.91 (paper books target level on gaps:
  conservative, 2 trades).

## Step 4 — alternative specifications (di_alt.py -> di_alt_output.txt)
Cmd: cd work/verify/F2_costs && python -B di_alt.py > di_alt_output.txt (cost replica of F2 ibie_rt_pct matches to 5.6e-17).
V1 cluster definition (same estimand, ex-JP n=869): gross / net Tiered / net Tiered+slip / net Fixed, 95% percentile CI
  cluster_id (F2)      -0.127 [-0.348,+0.097] / -0.335 [-0.558,-0.109] / -0.444 [-0.666,-0.217] / -0.420 [-0.645,-0.195]
  scan_batch_id (450)  [-0.342,+0.102] / [-0.556,-0.104] / [-0.665,-0.214] / [-0.642,-0.188]
  symbol (161)         [-0.418,+0.153] / [-0.630,-0.046] / [-0.739,-0.156] / [-0.721,-0.124]
  entry_date (30)      [-0.525,+0.212] / [-0.740,+0.006] / [-0.843,-0.102] / [-0.827,-0.072]   <- Tiered CI touches 0
  exit_date (32)       [-0.516,+0.205] / [-0.723,+0.000] / [-0.833,-0.110] / [-0.807,-0.085]
V2 estimands: cluster-mean gross -0.080 [-0.281,+0.115], net T -0.283 [-0.485,-0.092]; median gross 0.000 [-0.132,+0.102];
  trim10 -0.116; winsor2.5 -0.157; true-USD-notional-weighted gross -0.195 [-0.442,+0.064], net T -0.317 [-0.568,-0.055].
  Futures notional-weighted gross +0.007 (equal-weight +0.115 is carried by small-notional MET trades).
V3 sub-samples: incl JP gross -0.115; excl RECONCILE/ROLL/MANUAL -0.149; excl FX-bug rows -0.068 (net T -0.283);
  backfill era gross -0.299 (net T -0.481); live-insert era gross +0.071 [-0.181,+0.296], net T -0.168 [-0.425,+0.058] (CI incl 0);
  entries >= 05-07: gross +0.070, net T -0.170 [-0.414,+0.077]. EOD_CLOSE ablation (not legit, selection on path): gross +0.141, net T -0.065.
  Per portfolio (gross / net T): CARVER +0.256 [-0.174,+0.692] / +0.074 [-0.359,+0.510]; CON +0.101 / -0.104; SMART -0.073 / -0.283;
  HYBRID -0.356 / -0.573; MAX -0.532 / -0.760. -> pooled claim hides heterogeneity; CARVER ~0 net (CI wide, 5 tests).
  Finer buckets with POSITIVE gross point estimates: US stock 5m +0.104, EU stock EUR +0.053, MET +0.200, JP +0.312; CME futures -0.022.
  At F2's own bucket2 level US-listed stocks = +0.007 (positive). => "Futures had the ONLY positive gross point estimate" is false
  (immaterial in size, but the futures positive is entirely MET).
  Weekly gross: +0.70, -0.68, +0.27, -1.40, +0.24, +0.12 -> time variation dominates a 6-week sample.
V4 cost side: ticket EUR 1,000/2,000/3,000/5,000 Tiered (auto-FX): net -0.425/-0.335/-0.312/-0.306; USD held (no auto-FX) adds ~+0.025.
  ACTUAL position sizes (true EUR, median 1,005): RT 0.429% -> net -0.556. EUR 2,000 is generous vs how the bot actually sized.
  US stock 5m only, Tiered USD held: net +0.018 [-0.239,+0.299]; with measured US slip -0.100. (US 5m is ~break-even before slippage.)
V5 p*: ex-JP, Tiered 0.598, Tiered+slip 0.629, recorded 0.684; zero-aware 0.592/0.624/0.678; realized 0.496. Claim's 0.63 = Tiered+slip.

## Step 5 — survivorship / completeness (di_surv.py -> di_surv_output.txt)
- 19 positions open at shutdown (DB positions, all from the EU scan batch 2026-05-26 08:34; CON 6, HYB 7, SMT 6): mean unrealized
  +0.713% (sum +109.77 bot-USD at current_price). Adding them: pooled mean gross ex-JP -0.127% -> -0.109%. Immaterial.
- Per-portfolio POSITION-level (E1 logic, incl. linked partial legs; net Tiered without split cost):
  CARVER gross +0.191 [-0.194,+0.565], net T +0.009 [-0.383,+0.386]; CON +0.101 / -0.104; HYBRID -0.265 / -0.482;
  MAX -0.507 / -0.735; SMART -0.101 / -0.311.  => CARVER is ~0 after IBIE Tiered, not negative.
- partial_legs: 153 closed_trade-linked (148 ex-JP parents), 2 unmatched (NUAI/MTN, no price), 2 on open IFX.DE positions (+71 USD).
- 69 pre-04-28 partial legs unobservable: WORST-case bound (all on losing final rows, 50% of shares, leg +1.97%) lifts pooled gross to
  +0.026% — still below every IBIE cost level; realistic effect ~+0.005 (E1: partials sit on winners).

## Step 6 — provenance (di_batch.py -> di_batch_output.txt)
- Entry-price print quality differs by provenance: backfill-migrated rows (entries 04-15..05-06) 75.3% inside the containing 1h bar /
  91.1% inside 2 bars, vs live inserts 97.1% / 99.5%. Exits fine in both (98.1/99.6 vs 96.4/100).
- But the deviations FAVOUR the paper trades: clipped gross backfill -0.299 -> -0.349; live +0.071 -> +0.070.
- Stop/trailing exits in the first 10 min of their bar: 86 of 489; 21 recorded fills >10 bps better than the bar open (gap-through filled
  at the stop level) -> recorded gross is, if anything, optimistic (fidelity, not integrity; supports the claim's direction).

## Guardrail
git -C ".../Personal/Tradebot" status --porcelain -> EMPTY (clean). No new *.pyc under repo src/core after the runs (-B).
Repo touched only via `sys.path.append(REPO)` + import of pure src.core.commission inside the copied f2_a_as_were.py.

## VERDICT: WEAKENED (directionally right, core conclusion robust; two sub-claims overstated/false)
Reproduced exactly: every headline number (gross -0.127 [-0.348,+0.097]; Tiered -0.335 [-0.558,-0.109]; Tiered+slip -0.444;
Fixed -0.420; recorded -0.633; position-level -0.338 [-0.547,-0.129]; p* 0.63/0.68 vs 0.50; futures +0.115 [-0.255,+0.526]).
Robust (survives every spec I tried):
- No gross edge: mean gross never distinguishable from 0 (cluster-mean -0.080, median 0.000, trim10 -0.116, winsor -0.157,
  notional-weighted -0.195, incl JP -0.115, ex FX-bug -0.068); prices are real prints and clipping them into the observed bars makes
  gross WORSE (-0.153); open positions -> -0.109; worst-case unobservable partials -> +0.026 (< any cost).
- Costs do not rescue the pool: net Tiered+slip and Fixed exclude 0 under all 5 cluster definitions; most favourable cost case
  (EUR 5,000 ticket, USD held) -0.281 [-0.505,-0.055]; actual bot sizing (median ~EUR 1,005) -0.556.
Weakened:
1. "Futures had the only positive gross point estimate" is FALSE at F2's own bucket2 level (US-listed stocks +0.007); finer buckets
   US stock 5m +0.104, EU stock EUR +0.053, JP +0.312, MET +0.200 are positive; CME futures alone -0.022; futures notional-weighted +0.007.
2. Net Tiered "CI excludes 0" is fragile: day clustering gives entry_date [-0.740,+0.006], exit_date [-0.723,+0.000] (30-32 clusters;
   percentile bootstrap with few clusters under-covers, so true uncertainty is wider). Also includes 0 in the live-insert half
   (gross +0.071, net T -0.168 [-0.425,+0.058]) and for entries >= 05-07.
3. Pooling hides heterogeneity: CARVER position-level net Tiered +0.009 [-0.383,+0.386] (~0, not negative); US 5m Tiered USD-held
   +0.018 before slippage (-0.100 after measured slip); weekly gross +0.70/-0.68/+0.27/-1.40/+0.24/+0.12 (time variation dominates).
4. Labelling: p* 0.63 is the Tiered+slip figure (Tiered alone 0.598); "153 linked partial legs" -> 148 parents ex-JP in the replay.
Not used as evidence: EOD_CLOSE ablation (gross +0.141 without EOD exits) conditions on the price path; diagnostic of the exit rule only.
