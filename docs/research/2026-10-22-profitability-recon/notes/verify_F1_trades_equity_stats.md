# verify F1_trades — equity / max-DD claim, statistics lens (adversarial, WIP)

Claim: Every portfolio breached the 10% max-DD criterion within six weeks while the market rose.
Trades-only DD (04-15..05-27): CON -17.8, HYB -23.7, SMT -21.3, CVR -12.2, MAX -17.2.
Snapshot 5-min step-adj DD: CON -17.2, HYB -15.6, SMT -12.1, CVR -14.5, MAX -13.8.
Combined book -16.3% end, maxDD -17.9%. 18-25% up days, negative skew, naive Sharpe -3.8..-8.7 (28 days).
SPY +8.06% (DD -1.9), DAX +4.7, STOXX50E +1.4, N225 +12.3.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/equity_stats/
(subfolder: other verifiers write in verify/F1_trades/ and its other subfolders)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir.

## Step 1 — exact re-run (DONE)
- Copied equity.py + f1_common.py (md5 identical: d6e2e882..., 7a00bb6a...) + peek6/7.py; originals' log/csv in ./orig/.
- Ran: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B equity.py > equity.log` (7 s, stderr empty).
- `cmp`: equity.log and equity_summary.csv BYTE-IDENTICAL to F1 originals. Every number in the claim appears as cited.

## Step 2 — alternative specifications (in progress)
### 2a. Max-DD under alternative specs (v1_dd_specs.py -> v1_dd_specs.log, v1_trades_dd.csv, v1_snapshot_dd.csv; 3 s)
Command: cd equity_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v1_dd_specs.py > v1_dd_specs.log
T0 asserts equality with F1's equity_trades_daily (passes). Specs: T0 booked net daily (F1); T0i event-level; T1 +155 partial legs
(+1,735.66 est. gross); T1c T1 - est. partial exit commission (275.46); T1v only 14 validated legs; T2 FX-corrected (F1 trades_f1_fx);
T3 FX + partials - comm (most corrected realized); TG gross. Snapshot: S0 F1 cleaned (=raw), S1 step-adj, S2 S1 + realized FX deltas,
d = daily UTC close, h = hourly, wd = weekdays only.

maxDD % (CON / HYB / SMT / CVR / MAX):
- T0  -17.77 / -23.71 / -21.30 / -12.21 / -17.19   (reproduces claim)
- T1  -17.77 / -18.94 / -15.81 /  -9.11 / -16.05   CARVER never < -10%
- T1c -17.77 / -19.89 / -16.70 /  -9.52 / -16.36   CARVER never
- T2  -18.20 / -23.55 / -20.10 / -10.91 / -16.36
- T3  -18.20 / -19.53 / -15.20 /  -8.28 / -15.45   CARVER never (end P&L +264)
- TG  -12.92 / -15.22 / -12.77 /  -8.86 /  -9.45   (gross: CARVER, MAX never breach)
- S0  -17.22 / -21.38 / -12.14 / -20.37 / -13.81
- S1  -17.22 / -15.56 / -12.14 / -14.49 / -13.81   (claim)
- S2  -17.68 / -16.14 / -11.09 / -13.12 / -13.43
- S1d -16.48 / -14.75 / -11.45 / -11.51 / -12.45
- S2d -16.96 / -15.31 / -10.40 / -10.12 / -12.10   SMART and CARVER within 0.4 pp of the line on daily closes
First breach dates (all specs that breach): 05-04 .. 05-21 -> "within six weeks" holds where a breach exists.
Combined book: T0 end -16.27% DD -17.87% (claim); T3 end -11.93% DD -13.69%; snapshot S1 -12.03% / -13.47%; S2 -11.58% / -13.06%;
gross TG DD -9.87% (no breach before fees).
=> Mark-to-market (5-min or daily) breach holds for all 5 in every spec tried; CARVER's realized-curve breach is an artifact of
   excluding partial legs; trades-only figures overstate DD by 4-6 pp for HYB/SMT and the combined book by ~4 pp.

### 2b. Unrealized FX of open positions (v1b_unrealized_fx.py -> v1b_unrealized_fx.log / .csv; 4 s)
S3 = S2 + (fx_k-1) x unrealized of open non-USD trades at each bin (446 non-USD trades, 1h closes, level-free ratio). Correction is
small (|.| <= 68 USD at any bin; +/-2..11 USD at the peaks/troughs). maxDD S3 5-min: -17.70 / -16.13 / -11.22 / -13.18 / -13.43;
S3 daily close: -16.95 / -15.30 / -10.53 / -10.21 / -12.11. The thin SMART/CARVER daily-close breaches survive.
Open positions at the CARVER daily-close trough (05-22 20:30): none; at the SMART trough: 8 EUR/GBp static-FX positions (corr -2 USD).

### 2c. Breach duration (v4_breach_duration.py -> v4_breach_duration.log)
Daily closes at/below -10% (S3, 29 days): CON 20, HYB 20, MAX 10, CARVER 7 (all at -10.0..-10.2%), SMART 2. 5-min bins below -10%:
CON 63%, HYB 64%, MAX 28%, CARVER 13%, SMART 12%. => sustained for CON/HYB/MAX; marginal and late (from 05-19..05-21) for SMART/CARVER.

### 2d. Full six-week splice (v5_splice.py -> v5_splice.log)
Pre-04-28 T3 realized path + S3 snapshot curve (level-aligned both ways): SMART 5-min -16.3..-17.0%, daily -15.3..-16.0% (peak 04-17)
-> SMART's breach is robust on the whole window. HYB -20.0..-20.2%, MAX -15.1%, CON -17.4..-17.7%, CARVER unchanged
(-13.2..-13.5% 5-min; -10.2..-10.5% daily; its peak is 04-30 inside the snapshot window).
Artifact screen: largest 5-min equity jumps are only the known 7267.T steps (HYB -430, CVR -703, HYB -127); the rest <= ~220 USD.
MAX's 04-30 -8% intraday slide (9,694 -> 8,887) is a real mark on ZC-FUT long, notional 23.9K = 2.4x equity (trade closed +37.5).

### 3. Daily distribution (v2_daily_stats.py -> v2_daily_stats.log / .csv; 4 s; B=10,000, seed 20261022)
- F1's 28 "days" are calendar UTC days: 7 are Sat/Sun with ~0 change (counted as not-up). Up share (S0): CAL 17.9-25.0% (claim);
  weekdays 19.0-28.6%; up/(up+down) 23.8-35.0%. Trades-only "9-28%" uses 43 calendar days incl. no-trade days; among days with >=1
  close: CON 44, HYB 17, SMT 28, CVR 32, MAX 17%.
- Skew (CAL S0): -1.47/-1.18/-1.72/-1.18/-0.51, SE 0.44. iid bootstrap CI excludes 0 only for CON [-2.41,-0.60] and HYB [-2.26,-0.33].
  CARVER's negative skew is the 7267.T step: step-adjusted -0.10 (CAL), +0.07 (weekdays). MAX -0.51 (weekdays -0.20) ~ 0.
- Naive Sharpe (sqrt 252) reproduced -7.63/-8.74/-5.42/-3.82/-4.62. Weekdays only: -9.20/-10.66/-6.35/-4.45/-5.39. Step-adj
  HYB -6.75, CARVER -2.72. 95% CI stationary bootstrap (mean block 5, CAL S0): CON [-12.7,-3.7], HYB [-12.4,-5.6], SMT [-9.6,-0.6],
  CVR [-8.0,+1.1] (S1 [-7.1,+1.4]), MAX [-9.2,-1.3] (iid [-11.3,+1.2]). CARVER P(SR>=0) 0.05-0.13 in every spec.
  NW(3) t of daily mean: -2.57 / -3.08 / -1.87 / -1.27 / -2.35. Lag-1 AC ~0 except MAX -0.37..-0.44 (CARVER S1 -0.23).
- Effective N across portfolios (weekday S1 daily P&L, n=21): CON-HYB 0.78, CON-SMT 0.71, HYB-SMT 0.81; CARVER and MAX nearly
  uncorrelated with the rest (-0.27..0.29). mean rho 0.26 -> n_eff 2.45 (eigen 2.78; Spearman 2.71). "Every portfolio" ~ 2.5 paths.

### 4. Benchmarks (v3_bench.py -> v3_bench.log)
Reproduced exactly; adjusted = raw close in window (no ex-div). 04-14->05-27: SPY +8.06% (DD -1.93% daily; S&P 1h proxies
IBUS500-CFD/ES-FUT DD -2.2/-2.4%), ^GSPC +7.94, ^GDAXI +4.71, ^STOXX50E +1.44 (DD -4.85), ^N225 +12.31, ^FTSE -0.98 (DD -4.43; omitted by
the claim). 04-28->05-27: all up (FTSE +1.67). Equal-weight 5-index composite +5.11% (DD -1.72%). Bot trades: 337 european_stock,
313 us_stock, 109 asian, 52 "emerging" (US-listed), 81 futures.

## VERDICT: WEAKENED (headline survives on the authoritative curve; several cited figures overstated or fragile)
- Breach of 10% on the mark-to-market (snapshot) curve: holds for all 5 in every spec tried (S0/S1/S2/S3, 5-min/hourly/daily,
  weekdays, six-week splice). Minimum across specs: CON -16.5, HYB -14.8, SMT -10.4, CVR -10.1, MAX -12.1. First breach 05-04..05-21.
  Unmodeled biases (IB fills worse than paper; EU real commissions >= booked) push DD deeper, not shallower.
- Fragile: SMART and CARVER daily-close margins 0.2-0.5 pp after FX correction (SMART robust once pre-04-28 is spliced in);
  CARVER's trades-only breach disappears with partial legs (T1 -9.1, T3 -8.3) - but CARVER legs are 0/36 validated, so this shows
  the trades-only figure is fragile, not that CARVER passed.
- Overstated: trades-only DDs (full-close ledger, NOK/SEK x10): HYB -23.7 -> -19.5, SMT -21.3 -> -15.2; combined book -16.3/-17.9 ->
  -11.9/-13.7 (T3), snapshot -12.0/-13.5. Gross combined DD -9.9% (fees push it over).
- Daily stats: up-day share deflated by flat weekends; skew significance only CON/HYB (CARVER = artifact); Sharpe CIs +/-4-5 ann.,
  CARVER includes 0; 5 portfolios ~2.5 independent paths; FTSE -0.98% omitted.
