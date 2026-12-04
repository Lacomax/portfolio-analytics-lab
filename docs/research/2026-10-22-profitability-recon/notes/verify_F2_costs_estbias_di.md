# verify F2_costs — paper fee-ESTIMATOR BIAS + slippage claim (lens: data-integrity, adversarial)

(Other F2 verifiers: verify_F2_costs_di.md = gross edge/IBIE; *_microfut_*; *_turnover_*; *_stats*. This file is ONLY the
A3/A4 estimator-bias + slippage claim.)

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F2_costs/estbias_di
(orig/ = pristine copies of F2's f2_common.py, f2_a_as_were.py, f2_a_checks.py + their outputs; md5 equal to work/F2_costs.)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from the work dir. DB only via ?mode=ro.

## Claim under test
US/EM ADR commission bias 0.0 bps (n=118 legs); EU EUR +5.2 bps/leg [4.9,8.1] (USD 4 paper min vs EUR 3; ~+3 bps at live FX);
AU paper comm 0.26x IB (n=11 legs, 3 symbols); UK paper omits SDRT; futures ZC 1.50 vs 3.02, MET 0.25 vs 0.32, MCL 0.62 vs 0.77;
all-in US -3.2 bps/leg [-5.0,-0.8]; EU +34 median but mean 73 vs 127 -> inconclusive; slippage: signal->paper 0 by construction
(ratio 1.0000; signal_id empty 892/892); scan-to-entry drift mean +7.5 bps CI spans 0; IB paper fills median 4.8 entry / 4.0 exit.

## Step 1 — exact re-execution (DONE)
Only change: f2_common.WORK -> recon/work/verify/F2_costs/estbias_di (so F2's parquets are not overwritten).
Cmd: cd estbias_di && python -B f2_a_as_were.py > f2_a_as_were_output.txt ; python -B f2_a_checks.py > f2_a_checks_output.txt
Result: exit 0 both, stderr empty, BOTH outputs BYTE-IDENTICAL to work/F2_costs/*_output.txt (diff clean). 22 s.

## Step 2 — data-integrity checks (IN PROGRESS)
### 2a. Which estimator RAN per leg (di_asrun.py -> di_asrun_output.txt)  ** MAJOR **
- Code: config.yaml `commissions` == CommissionSchedule.from_production() (HEAD), quadratic impact 0.0001 default. The EU tier
  (`european_stocks`, min USD 4, 20+10 bp) was ADDED by 8b49cc7 (2026-04-29 23:58 +0200 = 21:58 UTC; commit msg: before it EU
  stocks were priced on the US tier, "$2.24 vs IB $18.04 per RT"). F2's A3 applies HEAD to ALL legs.
- Empirical switch: 239 paper_estimate EU/UK trades w/o partials, recorded fees vs {OLD,HEAD} x {entry,exit}: OLD+OLD 122,
  OLD+NEW 5, NEW+NEW 112 (220/239 match within $0.02). Last OLD-priced leg 2026-04-29 15:24 UTC; first HEAD-priced leg
  2026-04-30 07:31 UTC -> consistent with deploy right after the commit.
- IB legs by as-run schedule: EU EUR 36 OLD / 19 HEAD; EU FX-bug 23/14; UK 3/10; CH 1/2; AU 9/2; US 47/49; EM 5/17.
- EU EUR commission bias AS-RUN: median -14.4 bps [-18.4, +4.4], mean -12.5 [-16.7, -7.0] (n=55, 15 symbols) — vs F2 +5.2
  [4.9, 8.1] (HEAD counterfactual). OLD-priced legs: -18.4 bps (UNDER); HEAD-priced legs: +4.8 (matches the claim).
- EU EUR all-in AS-RUN (paper full - IB comm+slip): median -7.4 [-19.0, +17.7] vs F2 (HEAD) +34.2 [26.0, 48.7].
- EU ex-UK MEANS: paper-full AS-RUN 36.1 [27.3, 45.0] vs HEAD 73.0 vs IB all-in 126.5 [68.7, 199.2].
=> The claim's EU numbers describe the HEAD estimator applied counterfactually, not the estimator that produced the recorded
   fees for ~2/3 of these legs (and ~half of all EU paper-estimate trades). As-run, EU commissions were UNDER-stated.

### 2b. Paired EU stats + non-EU lines (di_checks2.py -> di_checks2_output.txt)
- EU EUR (n=55, 15 sym), paired per-leg paper-full minus IB all-in (comm + adverse fill), cluster=symbol:
  AS-RUN median -7.4 [-19.0, 17.7], mean -40.3 [-85.1, 2.6]; HEAD median +34.2 [26.0, 48.7], mean -2.3 [-43.6, 37.4].
  excl IFX.DE (n=47): AS-RUN median -3.4 [-13.8, 20.9], mean -18.3 [-47.9, 10.7]; HEAD median +34.2, mean +16.8 [-13.4, 45.9].
  Comm-only by era: OLD-priced legs -18.4 [-25.2, -14.7] (36 legs/12 sym); HEAD-priced +4.8 [4.6, 8.1] (19/9).
- EU ex-UK all (n=95, 24 sym): AS-RUN median -12.5 [-34.0, 8.0], mean -90.4 [-165.2, -32.1] (excl IFX.DE -83.1 [-164.3, -23.6]);
  HEAD median +29.9 [6.4, 34.8], mean -53.5 [-127.2, 4.7]. (FX-bug NOK/SEK rows drive the tail: paper min applied to NOK booked as USD.)
- POPULATION MISMATCH in the claim: "+34 median" is EU EUR (n=55) while "73 vs 127 means" are EU ex-UK (n=95, unpaired means).
- US/EM/AU/JP: as-run == HEAD exactly (max diff 0.0000; tiers unchanged). Recorded paper fees match HEAD within $0.02:
  AU 67/67, EM 38/38, US 176/205, JP 14/17. Unmatched rows (US 29, EU 19) are all <= 04-29 with err ~0.21-0.50 = consistent with
  pro-rated entry commission of pre-04-28 (unobservable) partials; not blocking.
- US+EM "exact": n=118 (96+22) OK; median 0.0; mean -0.14 bps [-0.16, -0.12]; exactly equal on 62/118 legs; IB charged USD 1.01-1.08
  on 56 legs (32/63 entries, 51/55 exits: regulatory pass-through not modelled); worst -0.72 bps. => "exactly" is ~0, not exact.
- US 5m all-in -3.2 [-5.0, -0.8] reproduced; by side: entry -9.7 [-20.5, -3.7] (n=51), exit -1.0 [-2.8, 0.5] (n=45).
- Futures (IB legs, per contract-side): ZC 3.02 on 11 legs/7 trades (+1 zero-comm leg), MCL 0.77 on 6/3, MET 0.32 on 16/9, M2K 0.62
  (11, one 0.00), MES 0.62 (8). Registry: ZC 1.50, MCL 0.62, MET 0.25 (HEAD); paper fee per ct-side constant over window. CONFIRMED.
- UK SDRT: IB charged GBP 3 + 0.49-0.50% on ALL 3 UK-incorporated BUY legs (DGE.L 0.497%, REL.L 0.492% [0.500% exact on IB fill
  value], RIO.L 0.499%), none on exits, EQQQ.L (ETF) or GLEN.L. calculate_commission has no SDRT term. CONFIRMED.
- AU: 11 legs, 3 symbols (FMG/BHP/WDS), 6 trades, IB AUD 6.00 = 3.90 bot-USD on every leg vs paper USD 1.00 -> 0.256. Code: .AX not in
  _EUROPEAN_SUFFIXES -> `stocks` (US) tier. CONFIRMED.

### 2c. Units (di_units.py) — no problem
All 48 non-fx1 IB rows store ib_entry_paper_price / ib_fill_price / exit prices in bot-USD, same as entry_price (fx_observed EUR 1.08,
AUD 0.65, GBp 0.0127, JPY 0.0067; 0 rows of any other convention). F2's notional, IB comm (x100 pence fix) and fill/paper ratios are
unit-consistent. (My first di_a4 "ref_ratio" multiplied by fx wrongly -> false alarm, retracted.)

### 2d. A4 slippage join (di_a4.py, di_a4b.py, di_a4c.py)
- F2 nearest join in [-15,+5] min: only 4/560 matches are AFTER entry. At-or-before join: identical 90.89% within 1bp; drift mean
  7.4 [-2.1, 16.7] (F2 7.5 [-2.0, 16.8]). No look-ahead effect; signals has 0 duplicate (symbol, ts) rows.
- "Zero by construction" (entry = logged live tick): 2026-04-30+ ex-AU 451/452 = 99.8% -> CONFIRMED for current code
  (entry_pipeline._resolve_entry_price prefers signal["price"], falls back to bar close). BUT 04-28/29: 4/33 = 12% match
  (c_signal_price NaN then; another price path); AU: 54/75 = 72% (21 entries at AU open 00:30-00:57 UTC deviate -172..+349 bps,
  matching neither the tick nor any bar close within 6h). Overall signal->paper adverse dev mean +1.0 bps [-7.0, 9.8], median 0.
  The 324 trades before 04-28 (36%) are unobservable.
- IB fill vs paper price: reproduced (entry 4.8, exit 4.0); CARVER only (177 IB trades), simulated fills.

## Verdict: WEAKENED (reran = true)
Reproduced exactly: US/EM median 0.0 (n=118), AU 0.256 (n=11/3 sym), UK no-SDRT (now verified on IB data), futures ZC/MET/MCL,
US all-in -3.2 [-5.0,-0.8], drift +7.5 CI spans 0, IB fills 4.8/4.0. Weakened by data-integrity/scope:
1. EU line = HEAD estimator applied counterfactually. 36/55 EU EUR legs were priced as-run by the pre-8b49cc7 estimator (EU on US
   tier, min USD 1): as-run comm bias -14.4 [-18.4, 4.4] median / -12.5 [-16.7, -7.0] mean (UNDER), all-in -7.4 [-19.0, 17.7]
   median, mean -40.3 [-85.1, 2.6]; EU ex-UK as-run all-in mean -90.4 [-165.2, -32.1] (excl IFX.DE -83.1). The +5.2 / +34 hold only
   for legs from 2026-04-30 (HEAD-priced: +4.8 comm, +30.5 all-in).
2. "+34 median vs 73/127 means" mixes populations (EU EUR n=55 vs EU ex-UK n=95; means unpaired). Paired HEAD mean EU EUR -2.3
   [-43.6, 37.4].
3. "Exactly" for US/EM: median 0 but mean -0.14 bps; 56/118 legs IB USD 1.01-1.08 (unmodelled regulatory fees). Negligible.
4. "Zero by construction": true for 04-30+ ex-AU (99.8%), not for 04-28/29 (12%) or AU opens (72%); pre-04-28 unobservable.
Scope: all IB legs are CARVER; IB fills simulated vs (possibly delayed) Yahoo ticks.
Repo: git status --porcelain EMPTY (checked at end).
