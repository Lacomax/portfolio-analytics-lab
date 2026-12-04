# verify F2_costs — micro-futures lumpiness claim, data-integrity lens (adversarial)

Claim (F2_costs): micro futures too lumpy for EUR 10K. One contract as share of account annual vol (1y realized, 2026-10-21):
MES 44%, M2K 22%, MYM 30%, MCL 48%, ZN 39%, MNQ 105%, MGC 106%, M6E 6.6%, micro 10Y 6.0% (ZN-derived). 6% vol budget
(EUR 37.8/day): zero contracts of any listed micro fit; 4-6 instrument book rounds to 0. At 10%: only 1 M6E or 1 micro 10Y.
Only E-nano / Spot-Quoted (NES, QRTY, QNDX 4.4-5.3%) fit 1 contract at 6%.

Work dir (separate from the other F2 verifier, who uses verify/F2_costs/ root):
C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F2_costs/microfut_di
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir.

## Step 1 — exact re-run (DONE)
- Copied f2_d_micro_futures.py, f2_e_sensitivity.py, f2_common.py (pristine copies + F2 outputs in microfut_di/orig/; md5 equal to F2's).
- `cd microfut_di && python -B f2_d_micro_futures.py > f2_d_micro_futures_output.txt` -> exit 0; stderr only the same
  "invalid value encountered in log" RuntimeWarning as F2's; output BYTE-IDENTICAL to F2's (diff clean).
- `python -B f2_e_sensitivity.py > f2_e_sensitivity_output.txt` -> exit 0, BYTE-IDENTICAL.
- Claim numbers match D1/E3 output exactly (MES 44.01, M2K 22.42, MYM 30.06, MCL 48.45, ZN 39.18, MNQ 105.38, MGC 105.57,
  M6E 6.61, 10Y 6.01; NES 4.4, QRTY 4.5, QNDX 5.3).

## Step 2 — data checks (DONE)
All scripts below live in .../work/verify/F2_costs/microfut_di/ and were run as
`"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>.py > <script>_output.txt` from that dir.

### 2a. Series hygiene (dq_checks.py, dq_files_fx.py) — CLEAN
- All 9 series (ES/NQ/RTY/YM/GC/MGC/CL/6E/ZN=F) end 2026-10-21; UTC index, monotonic, 0 duplicate dates, 0 NaN closes,
  0 weekend bars; 1y window = 2025-10-21 -> 2026-10-21 (252 returns, 365 days; MGC=F 369 days); no gaps > 4 days.
- The 2-3 index rows per ticker point to 1d/ and benchmarks/ copies with different file hashes, but closes are identical
  (max rel diff 0 over last 1,300 rows) -> `.iloc[0]` choice is harmless.
- close == close_raw for all =F series (no adjustment artefacts). The stderr "invalid value in log" = CL=F 2020-04-20
  negative close, outside both the 1y and 5y windows -> harmless.
- One Yahoo glitch bar in window: 2025-11-03 has volume 0 on ES/ZN/6E/GC/ZB (ZN return exactly 0.00) -> stale bar;
  dropping zero returns moves 10Y 6.01 -> 6.08, M6E unchanged. Immaterial except at the knife edge.
- EURUSD 1.1236 (6E=F) cross-checked against spot proxy CSPX.L/SXR8.DE (same fund, both 17:30 CET): 1.1223 on 10-21,
  median ratio/6E over 1y 0.9994. (f2_e_sensitivity.py hard-codes EURUSD 1.1714 for E1/E2/E4 = April-May level; only the
  E4 cost % is affected, 0.25 -> ~0.26 %/yr; not part of this claim's numbers.)

### 2b. Roll gaps / cross-source vol (dq_checks.py, roll_check.py, zn_switch2.py) — NOT material
- Cross-source vol, same 1y window. Roll-free: ES=F 12.68% vs ^GSPC 12.67 / SPY 12.67; NQ=F 19.73 vs ^NDX 19.76; YM=F 12.73 vs ^DJI 12.63;
  GC=F vs IGLN.L 27.39 (physical ETF, LSE timing); 6E=F vs CSPX.L/SXR8.DE ratio. NOT roll-free (independent continuous futures
  with their own roll gaps): MGC=F, BZ=F. Values:
  GC=F 28.58 vs MGC=F 28.94 / IGLN.L 27.39 (LSE timing); CL=F 56.04 vs BZ=F 54.93; 6E=F 5.29 vs ETF-ratio 5.81 (ratio
  carries ETF noise; corr 0.82, opposite-sign consecutive-day diffs = asynchronous closes, not roll gaps).
- Extreme days are real events, not data errors: GC 2026-01-30 -11.41% (MGC=F -12.07%, IGLN.L -5.9%/-6.7% over 01-30/02-02);
  CL 2026-04-08 -17.93% (Brent -14.26% same day); ZN max day 2026-09-23 -0.92% is a gradual intraday decline in 1h bars (ZB -1.52%).
- ZN contract-switch days (volume jumps from a few hundred to >1M): 2025-12-19, 2026-03-20, 06-18, 09-21. Excluding them:
  micro 10Y 6.011% -> 6.000% (exactly the threshold).

### 2c. Alternative vol specifications (alt_specs.py) — knife edges
% of account per contract (baseline std_1y | range over 11 alternatives: 6m, 3m, 2y, 5y std, EWMA35, RiskMetrics .94,
Carver blend, MAD, drop-max-day, 1% winsorized, no-zero-returns):
MES 44.0 | 35.5-59.1; MNQ 105 | 94-124; M2K 22.4 | 17.6-27.8; MYM 30.1 | 24.5-36.0; MGC 106 | 63-106; MCL 48.5 | 35.5-48.5;
ZN 39.2 | 38.2-60.1; 1OZ 10.6 | 6.3-10.6; M6E 6.61 | 5.71-9.71; 10Y 6.01 | 5.86-9.21; NES 4.4 | 3.6-5.9; QRTY 4.5 | 3.5-5.6;
QNDX 5.3 | 4.7-6.2.
- "Zero listed micros fit at 6%": holds under 7/12 specs; 1 contract of M6E fits under std_6m (5.90) and MAD (5.71); 1 micro 10Y
  fits under drop-max-day (5.89) and winsorized (5.86); 10Y also fits at baseline if Dmod >= 6.3 (F2's own range 5.7-6.7 gives
  5.56-6.54) or if the budget is 6.4% (top of F2's cited 5.4-6.4% range).
- "4-6 instrument book rounds to 0 at 6%": robust for N=6 and for rho=0.2 under all 12 specs; N=4 rho=0 rounds one instrument
  (M6E 0.51-0.53 or 10Y 0.51) to 1 under 4/12 specs. Never more than one instrument -> "no diversified book" is robust.
- "At 10%, only 1 M6E or 1 micro 10Y fits": 1OZ (in F2's own D1 table) is 10.56% at baseline only because the window holds the
  2026-01-30 gold crash; it fits at 10% under 10 of 11 alternatives (6.3-9.7%). Over 2016-2026, trailing-1y 1OZ <= 10% on 93% of dates.
- Big micros (MES/MNQ/M2K/MYM/MGC/MCL/ZN): never <= 6% on any date 2016-10..2026-10 (rolling_fit.py; MES min 6.93, MYM min 6.15);
  the lumpiness verdict for them is robust to window, estimator and roll handling.
- Regime context (rolling_fit.py): current values are LOW for M6E (6.61 vs 10y median 8.89; never <= 6% in 10y) and 10Y
  (6.01 vs median 6.89; <= 6% on 34% of dates, mostly 2017-19/2021), HIGH for 1OZ/MGC/MCL (gold/oil shock in window).
- E3 (NES/QRTY/QNDX fit 1 at 6%): reproduced; NES/QRTY fit under all specs, QNDX under all but 5y (6.18). Over 10y, 1 contract
  <= 6% on 100/96/100% of dates. Conditional on the UNVERIFIED multipliers (not checked here; outside the data lens).

Repo check: `git -C "<repo>" status --porcelain` -> empty (clean).

### 2d. "1 M6E OR 1 micro 10Y at 10%" vs E4's both-together book (corr_m6e_10y.py)
- corr(6E=F, ZN=F daily log returns): 1y +0.350, 2y +0.328, 5y +0.317, 10y +0.262 (rolling-63d within 1y: +0.07..+0.58).
- 1+1 fits under 10% only if |rho| <= 0.254. With rho 0.35: aligned-risk book 10.37% (breach), offsetting 7.21%. Note sign: long
  M6E P&L ~ +r_6E, long micro-10Y-yield P&L ~ -r_ZN, so "long EUR + long yield" offsets and "long EUR + short yield" aligns.
- So the claim's "or" is the correct worst-case wording; F2 E4's "book vol (rho=0) ~8.9%" understates/overstates by direction
  (7.2-10.4%). Minor.

### Label nit
- ZN is the full-size 10y T-note future (USD 1,000/pt), not a micro; F2's D1 includes it as reference but the claim lists it among micros.

## Verdict: WEAKENED (headline robust; two crisp sub-statements are knife-edge)
- Robust: data is clean (no dupes/NaN/weekend bars/tz or join issues; roll gaps immaterial; extreme days corroborated by
  independent sources); exact re-run byte-identical; MES/MNQ/M2K/MYM/MGC/MCL (and ZN) never <= 6% of account per contract on any
  date 2016-10..2026-10 nor under any of 12 estimators; no 4-6 instrument micro book at 6% (at most ONE instrument rounds to 1).
- Fragile, inside F2's OWN declared ranges: "zero listed micros fit at 6%" (10Y 6.011% vs 6.000%: flips with Dmod >= 6.3 [F2 range
  5.7-6.7], budget 6.4% [F2 range 5.4-6.4], drop-max-day/winsorized; switch-day exclusion gives exactly 6.000; M6E flips under 6m
  std 5.90 / MAD 5.71). "At 10% only M6E or 10Y": 1OZ (F2's own D1 row) is 10.56% only because of the 2026-01-30 gold crash; fits
  under 10/11 alternatives and on 93% of dates since 2016.
- Not tested under this lens: the premise "DD < 10% => ~6% vol budget" (inherited from verify_R3_maxdd_vol); E3 nano/spot-quoted
  multipliers (claim already flags them as unverified).
- Repo: git status --porcelain empty at end.
