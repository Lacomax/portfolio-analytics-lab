# verify F1_trades — equity/drawdown claim, data-integrity lens (adversarial)

Claim: "Every portfolio breached the 10% max-drawdown criterion within six weeks while the market rose." (trades-only DD CON -17.8 / HYB -23.7 /
SMT -21.3 / CVR -12.2 / MAX -17.2; snapshot step-adj CON -17.2 / HYB -15.6 / SMT -12.1 / CVR -14.5 / MAX -13.8; book -16.3% / DD -17.9%;
18-25% up days, skew<0, naive Sharpe -3.8..-8.7; SPY +8.06% (DD -1.9), DAX +4.7, STOXX50E +1.4, N225 +12.3).

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/equity_di
(subfolder: other verifiers write in verify/F1_trades/ and verify/F1_trades/equity_stats). Originals copied to equity_di/orig/.
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from equity_di/.

## Step 0 — benchmark bar timestamps (v0_bench_tz.py)
- Benchmark 1d bars (SPY, ^STOXX50E, ^GDAXI, ^FTSE, ^N225) are labelled at 00:00 UTC with the LOCAL trading date (e.g. SPY 2026-04-14 close 690.96 adj / 694.46 raw).
  `tz_convert("UTC").normalize()` therefore keeps the right date: no session shift / look-ahead in the benchmark windows. SPY uses dividend-adjusted close (raw gives the same +8.06%).

## Step 1 — exact re-run (DONE)
- Copied equity.py + f1_common.py (unchanged) to equity_di/; `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B equity.py > equity.log`.
- equity.log and equity_summary.csv are BYTE-IDENTICAL to F1's originals (diff clean). No artifact bins were dropped by the $250 rolling-median filter (raw == filtered DD).

## Step 2 — trades-only curve rebuilt independently + alternative specs (v2_trades_curve.py -> v2_trades_curve.log / .csv)
- Integrity: 892 rows, id unique, 0 duplicate (portfolio,symbol,entry_ts,exit_ts), 0 near-duplicate exits (<60 s, same portfolio+symbol),
  only the 5 canonical portfolio labels, pnl_net == pnl_gross - fees exactly, exits 04-15 05:53 -> 05-27 04:10 UTC. Rebuilt daily curve == exported
  equity_trades_daily (max diff 0.0). So joins/dupes/labels are clean.
- Max DD % (peak-to-trough) under alternative specs (CON / HYB / SMT / CVR / MAX / book):
  - A claim (daily, full closes): -17.77 / -23.71 / -21.30 / -12.21 / -17.19 / -17.87
  - B trade-granular:            -18.22 / -23.74 / -22.08 / -12.53 / -17.19 / -18.33
  - C FX-corrected (F1 fx_k):    -18.65 / -23.58 / -20.89 / -11.23 / -16.36 / -17.21
  - D + partial legs, 0 comm:    -18.22 / -19.02 / -16.70 /  -9.89 / -16.05 / -15.09
  - E + partials, 26 bps comm:   -18.22 / -19.69 / -17.48 /  -9.89 / -16.18 / -15.51
  - F + partials, parent RT bps: -18.22 / -20.91 / -18.44 / -10.14 / -16.66 / -16.16
  - G FX + partials 26 bps:      -18.65 / -19.29 / -15.96 /  -9.04 / -15.26 / -14.19
  - H FX + partials 0c, daily:   -18.20 / -18.78 / -14.61 /  -7.98 / -15.21 / -13.34
- => The trades-only curve OMITS 155 partial-exit legs (+1,736 gross est., real cash in the snapshot). Adding them takes CARVER below 10% on the
  trades-only curve (-9.9% / -9.0% with FX). CARVER's "-12.2% trades-only" is an artifact of the full-close-only ledger. CON/HYB/SMT/MAX stay >= 14.6%.
  Partials before 04-28 are unobservable (bootstrap gap 26 CVR / 31 SMT legs) -> pre-04-28 part of the trades-only curve is biased low for those two.
- Bot-breaker definition (realized vs initial capital): CARVER only -5.1% (claim spec) / -1.4..-2.7% (with partials) -> CARVER never breached on that definition.
- Up-day share (trades-only): claim uses 43 calendar days incl. 14-20 days without any close; on days with >=1 close: CON 44%, HYB 17%, SMT 28%, CVR 32%, MAX 17%.

## Step 3 — snapshot (mark-to-market) curve 04-28 16:19 -> 05-27 12:04 (v3_snapshot.py -> v3_snapshot.log, v3_snapshot_dd.csv)
- equity_5min: 0 duplicate (portfolio, bin), bins monotonic. The `unrealized_pnl` snapshot field is NOT usable for a ledger tie-out: it jumps by
  hundreds/thousands with zero equity change (e.g. CARVER +2,040 at 05-06 17:40 = cutover time; MAX shows unrealized -698 with 0 open positions on 05-27).
  => ledger-MTM specs (S5-S7 in the log) are discarded; only `equity` is used.
- Max DD % on the snapshot curve (CON / HYB / SMT / CVR / MAX):
  - S0 raw 5-min:                     -17.22 / -21.38 / -12.14 / -20.37 / -13.81
  - S1 step-adjusted 5-min (claim):   -17.22 / -15.56 / -12.14 / -14.49 / -13.81   (reproduced)
  - S2 step-adjusted daily close:     -16.48 / -14.75 / -11.45 / -11.51 / -12.45
  - S3 step-adj + FX approx 5-min:    -17.68 / -16.14 / -11.09 / -13.12 / -13.43
  - S4 step-adj + FX approx daily:    -16.96 / -15.31 / -10.40 / -10.12 / -12.10
  FX approx = equity minus cumulative (booked - FX-corrected) realized net of full closes + partial legs (unrealized FX error of open positions
  not corrected; at the SMART/CARVER peaks the open EUR@1.0 positions had small positive unrealized, so the residual error is ~+-15 USD and,
  if anything, makes the DD larger).
- => Every portfolio still breaches 10% on every snapshot spec, but SMART (-10.40) and CARVER (-10.12) do so by <0.5 pp once the curve is
  step-adjusted, FX-corrected and read at daily close.
- First breach of -10% (snapshot): 05-06 .. 05-21 across specs -> "within six weeks" holds.
- Daily distribution (step-adjusted curve; claim used the NON-step-adjusted series for HYB/CVR and 28 calendar days incl. 7 flat weekend days):
  up days calendar 18-25% -> weekdays 19-29% -> |chg|>$1 days 25-37%. CARVER skew: claim -1.18 (artifact day -806 included) -> step-adj -0.10
  calendar / +0.10 weekdays. Naive Sharpe step-adj: calendar -2.7..-7.6, weekdays -3.3..-9.3.

## Step 4 — probes (v4_peak_probe.py, v5_carver_peak_mtm.py)
- CARVER futures big winners/losers: paper vs IB fills agree (ZC +785 paper vs +750 IB; MES +760 vs +756) -> no continuous-contract roll artifact.
- 7267.T / 9432.T steps (raw DB snapshots): CARVER 05-21 00:31:11 -96 (9432.T, cash -1,550 for $1,454 notional) and 00:31:14 -613 (7267.T, cash -1,527 for
  $457 notional); HYBRID 05-14 03:32 -428 and 05-21 00:31 -129. No reversal and no second step at the exits (d_equity -1..-6 at exit). F1's add-backs
  (699 / 428+125) match the raw steps -> step adjustment is correct and not over-generous.
- CARVER 5-min peak 04-30 04:40 (11,896): equity rose +392 vs 04:00 while EU/US were closed (only MCL, ZC, WDS.AX tradable); the 1h cache can not
  resolve it, and 1h-bar marks give only ~+108 over 04:00->05:00. Unverified spike -> prefer the daily-close DD for CARVER (-11.5% / -10.1% FX).
- UPDATE (v6_bounds_book.py -> v6_bounds_book.log): the CARVER 04-30 04:40 spike is PLAUSIBLE real MTM, not a glitch: snapshot equity was frozen
  03:30-04:05 (stale marks) and MCL 1h high 110.93 (entry 107.96 -> +297) + ZC high 480.00 (entry 475.5 -> +225) can carry it. Capping the spike at the
  04:05 level anyway gives CARVER 5-min DD -13.32% (step-adj) / -11.94% (+FX).
- Combined 5x$10K book on the SNAPSHOT curve 04-28 -> 05-27: raw -14.5% (DD -15.9% 5-min); step-adj -12.0% (DD -13.5% 5-min / -12.4% daily);
  step-adj + FX -11.6% (DD -13.1% / -12.0%). Claim's trades-only book: -16.3% / DD -17.9%; with FX + partials: -11.6..-12.0% / DD -13.3..-14.2%.

## Step 5 — benchmarks
- Values reproduced exactly (equity.log). Bars are date-labelled (no tz shift). Over 04-14 -> 05-27: SPY +8.06% (DD -1.93%), ^GSPC +7.94%, ^GDAXI +4.71%,
  ^STOXX50E +1.44% (DD -4.85%), ^N225 +12.31%, but ^FTSE -0.98% (omitted by the claim). "Market rose" holds for US/JP/DE, weakly for euro area,
  not for UK. Not a refutation; a selective-reporting nit.

## VERDICT: WEAKENED (headline holds on the snapshot curve for all 5; magnitudes overstated; CARVER and SMART are borderline)
- Exact re-run byte-identical; no duplicate/label/join/timezone defects found in the inputs used.
- CON, HYB, MAX breach under every spec (snapshot >= 12.1%, trades-only >= 14.6%).
- SMART: snapshot step-adj+FX daily close -10.40% (5-min -11.09%); trades-only -21.3% shrinks to -16.0% with FX + partial legs.
- CARVER: snapshot step-adj daily close -11.51% / +FX -10.12% (5-min -13.1..-14.5%); trades-only -12.2% becomes -9.0..-10.1% once the 155 missing
  partial-exit legs are added (claim's trades-only breach for CARVER does not survive). Bot-breaker definition (realized vs initial): CARVER never below -5.3%.
- Secondary stats overstated: "18-25% up days" counts 7 flat weekend days (weekdays 19-29%, active days 25-37%); CARVER "negative skew" is the uncorrected
  7267.T artifact day (step-adj skew -0.10 / +0.10); book -16.3%/-17.9% overstated by ~4-6 pp vs corrected curves.
- git status --porcelain on the repo: empty (checked at the end of the run).
