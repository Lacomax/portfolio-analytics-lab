# verify F2_costs — TURNOVER / FEE-DRAG claim, data-integrity lens (adversarial)

(Separate file: notes/verify_F2_costs_di.md belongs to another verifier testing the F2 gross-edge/IBIE claim.)

Claim: "As run, turnover and fee drag were extreme. Each portfolio made 4.25 round trips per day (~1,550/yr; 3.35 CON .. 5.57 HYB
per calendar day). Ledger fees were 6.14% of capital per month (5.42-7.76% by portfolio), against gross results of -12.95% to
+1.72% per month. The ledger is a lower bound: the fee accumulator is 5,389.10 against a ledger of 4,228.88, ~7.8% per month.
Median RT fee 23.7 bps [22.5, 25.5]; mean 50.1 bps. EU ex-UK stocks: 54.1 bps median, 89.9 bps mean, 57% of all fees."

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F2_costs/turnover_di
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir. DB opened ?mode=ro only.

## Step 1 — exact re-run (DONE)
- Copied f2_a_as_were.py + f2_common.py (+ F2's output) to turnover_di/orig/ (pristine), and working copies to turnover_di/.
  Only change: WORK in my f2_common.py -> verify/F2_costs/turnover_di (so parquet outputs do not overwrite F2's).
- `cd turnover_di && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f2_a_as_were.py > f2_a_as_were_output.txt`
  -> exit 0, stderr empty, output BYTE-IDENTICAL to work/F2_costs/f2_a_as_were_output.txt (diff clean).
- Arithmetic of headline numbers: 892/41.94/5 = 4.25; x365 = 1,551; 4,228.88/50,000/(41.94/30.4375) = 6.14%/mo;
  5,389.10 on the same basis = 7.82%/mo. EU ex-UK share of fees: 1,495.14 + 907.52 + 55.28 (CH) = 2,457.94 = 58.1% of 4,228.88.
  The claim's "57%" = EUR + FX-bug only (56.9%), i.e. it EXCLUDES CH while its 54.1/89.9 bps EU ex-UK figures INCLUDE CH (minor).

## Step 2 — primary-source facts on the fee ACCUMULATOR (snapshots.fees_total = portfolio.total_commissions)
- Code (read-only): exit_pipeline.py:485 (full exit) and :644 (partial exit) add the PAPER estimate `calculate_commission(...)`
  (commission + modelled spread + slippage) to portfolio.total_commissions; the trade record instead uses
  `_resolve_recorded_commissions` (exit_pipeline.py:55-89) = REAL IB commission when ib_execution carries it (PR #55, 197db1b,
  2026-04-30). PR #55 message: "portfolio.total_commissions ... continue to accumulate paper-estimate values ... The
  trade-record-vs-accumulator divergence is intentional". => accumulator and ledger measure DIFFERENT things on IB-executed legs.
- Commit 2fb763c (PR #51, 2026-04-29 21:50 +0200): "56 of 112 IB-executed CARVER exits had their real IB exit commission added
  to the accumulator ... and the paper estimated commission added a few lines later ... $250+ over-counted" ... "Historical data:
  data/paper_trading_v4.json still carries ~$264 of pre-fix inflation in CARVER's total_commissions. Manual one-time correction
  (optional) ... Without correction, the inflation persists in the accumulator until the JSON is reset."
  => CARVER's accumulator residual (460.85) may contain a ~$264 PHANTOM double count. To check in the snapshot series.
- Partial exits: entry commission pro-rated off the position (exit_pipeline.py:583-588, 646-648); partial legs (pro-rated entry +
  partial exit commission) are not in DB trades -> legitimately missing from the ledger.
- Portfolio resets (CHANGELOG 1835-1841): HYBRID + MAX manually reset 2026-04-22 ~07:49 local ("not in git"); CON reset 2026-04-15
  07:51 +0200 (commit d5a4f20). SMART/CARVER: "preserved" on 04-22; no reset found at 04-15 -> their bootstrap accumulator could
  carry pre-window fees. To check.

## Step 3 — accumulator decomposition (turnover_di/v1_accumulator.py -> v1_accumulator.log) (DONE)
Cmd: cd turnover_di && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v1_accumulator.py > v1_accumulator.log
- DB direct SQL: 892 trades, fees 4,228.89 (export 4,228.88); 0 dup ids, 0 dup (portfolio,symbol,entry_ts|exit_ts), 0 same
  portfolio+symbol entries < 120 s apart, only the 5 canonical labels. Joins/dupes/labels clean.
- snapshots.fees_total: NO negative step in any portfolio (=> PR #51's optional manual correction was never applied); fees_total ==
  total_commissions on every row; largest single steps +31..+47 (05-15 13:33, 05-22 13:30 batches), no reset inside the series.
- Residual 1,160.22 decomposes (paper estimator, schedule by date: OLD before 8b49cc7 2026-04-29 21:58Z, HEAD after):
  | portfolio | residual | open entries | partial legs obs. | pre-04-28 partials est. | PR#51 double count | paper-IB basis | unexplained |
  | CARVER    |  460.85  |    0.00      |   130.18          |  46.97                  |  250.57 (56 IB exits) |  62.14       | -29.02 |
  | CON       |   49.93  |   49.93      |     0             |   0                     |    0                  |   0          |   0.00 |
  | HYBRID    |  279.61  |   46.60      |   196.93          |  19.87                  |    0                  |   0          |  16.20 |
  | MAX       |   68.24  |    0         |    61.37          |   1.81                  |    0                  |   0          |   5.06 |
  | SMART     |  301.60  |   46.10      |   175.92          |  56.01                  |    0                  |   0          |  23.56 |
  | TOTAL     | 1160.22  |  142.63      |   564.40          | 124.66                  |  250.57               |  62.14       |  15.81 |
  PR #51 double count: sum of IB exit commissions on CARVER exits before the fix commit (2026-04-29 19:50Z) = 250.57 on 56 exits
  (= the commit message's "56 of 112 IB-executed CARVER exits ... $250+"); 254.47/57 with a deploy-lag cut at 04-30 06:00Z.
  Only CARVER ever had IB executions (177 ib_present rows).
- Bootstrap check (first snapshot 04-28 16:19): acc_boot - ledger(exits before) - paper entry fee of trades open at boot =
  CARVER 285.55 (= 238.40 IB exit comm before boot + 46.97 unobservable partials -> diff 0.18), SMART 61.23 (vs 56.01),
  HYBRID 19.08 (vs 19.87), MAX 1.81 (vs 1.81), CON 0.00. => NO pre-window fee carry in SMART/CARVER; the accumulator is fully
  explained by window fees + the PR #51 phantom + IB basis.
- => ~72% of the residual (831.69) is real fees missing from the ledger (open entries + partial legs); ~27% (312.71) is NOT a fee:
  PR #51 double count (250.57) + paper-vs-IB-real basis on CARVER's IB-recorded rows (62.14).
- Corrected drag (bot-USD, F2 pooled basis sum/50k/41.94d): ledger 6.14% (claim) -> ledger + open entries + observed partials 7.16%
  -> + est. pre-04-28 partials 7.35%; accumulator 7.82% (claim) -> minus PR #51 phantom 7.46%. On per-portfolio windows (own first
  entry -> last exit; HYB/MAX start 04-22): ledger 6.66%, best estimate 7.97%, accumulator 8.49%.
  So: "ledger is a lower bound" HOLDS (and is larger than implied: +1.2 pp), but "accumulator ... about 7.8%/month" is NOT a clean
  fee total: ~0.47 pp of it is a known bookkeeping bug + basis, not fees. Best estimate ~7.35%/mo (F2 basis), ~7.0% in true USD
  (scaling by F2 Part E's 4,043/4,228.88).

## Step 4 — turnover windows, fee-bps robustness, EU regimes, gross incl. partials (turnover_di/v2_turnover_bps.py -> v2_turnover_bps.log) (DONE)
Cmd: cd turnover_di && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v2_turnover_bps.py > v2_turnover_bps.log
- Turnover (full-close RT / portfolio / calendar day): F2 pooled 892/41.94/5 = 4.25 is the LOWEST spec. Mean of per-portfolio
  rates 4.63; pooled own windows 4.62 (HYB/MAX only exist from the 04-22 reset); documented reset -> shutdown (05-27 12:04Z) 4.52;
  + 19 positions open at shutdown 4.62. x365: 1,553 (F2) vs 1,685 (own windows). CON with its 04-15 reset as start: 3.15-3.29
  (claim 3.35 uses first entry 04-17). Per weekday 4.59-7.48 (x252: 1,156-1,886).
  Bot uptime: paper snapshots in only 76.9% of weekday 5-min bins (04-28..05-27) -> per running hour turnover is higher still.
  Entry gaps > 40 h are weekends (05-08->05-11 69.8 h, 04-24->04-27, 05-01->05-04, 04-17->04-20, 05-16->05-17).
- Fee bps (cluster bootstrap, 609 clusters): ALL median 23.7 [22.5,25.5] REPRODUCED; seeds 1-3 CI [22.5,25.0..25.5]. Robust:
  ex FX-bug 22.8 [21.8,23.7]; ex futures 25.0; ex both 23.4; ex partial-affected rows 21.6; cluster-level median 24.7; notional-
  weighted ex futures 44.0 bps. MEAN 50.1 is fragile: 43.5 ex the 91 FX-bug rows, 44.7 ex partial-affected final rows.
- Basis of "fees": recorded fees equal real IB commissions on only 81 rows (CARVER: 77 IB both legs + 4 IB entry/paper exit);
  811/892 rows (91%) are the paper estimator = commission + modelled spread + slippage (+ quadratic impact). Recomputing the paper
  estimate reproduces CON exactly (0.00); 75% of paper rows within $0.05; misses are mostly partial-affected rows (pro-rated entry).
- EU ex-UK 54.1 bps median is a MIXTURE of two fee regimes split at 8b49cc7 (2026-04-29 21:58Z): entries before (EU priced as US
  stocks) median 23.3 [21.1,26.1] (n=155, mean 31.4); entries after (european_stocks tier: USD 4 min + 20 bp spread + 10 bp slip
  per side) median 124.3 [121.5,134.4] (n=133, mean 158.2). Bimodality explains the wide CI [34.9,104.6]. Ex FX-bug: 44.3.
- EU share of ledger fees: 58.1% incl CH (CH is inside the 54.1/89.9 bps definition) vs 56.8% excl CH (claim's 57%);
  58.6% incl. est. partial-leg fees; 56.2% after F2 Part E FX factors.
- Gross %/month, ledger (claim) CARVER +1.72 / CON -4.92 / HYB -12.95 / MAX -7.61 / SMT -8.32; incl. the (unvalidated) partial legs
  +5.51 / -4.92 / -8.53 / -6.61 / -4.01 -> range -8.5..+5.5 (CARVER's gross then ~= its fee drag 6.4-6.7%/mo).

## Verdict (data-integrity lens): WEAKENED (core confirmed and conservative; one sub-inference overstated)
- Re-run byte-identical; joins/dupes/labels/timezones clean; DB SQL totals tie to the export.
- Turnover and LEDGER fee drag: confirmed, and F2's pooled denominators make them LOW (4.25 -> 4.5-4.6/day; 6.14% -> 6.66%/mo on
  per-portfolio windows).
- "Ledger is a lower bound" confirmed (open entries 142.63 + partial legs ~689 missing), but "accumulator 5,389.10 ... about 7.8%/mo"
  is not a fee total: it carries the uncorrected PR #51 double count (250.57, 56 CARVER IB exits before 2026-04-29 19:50Z) and a
  paper-vs-IB basis gap (62.14). Best estimate of fees incurred: ~5,061 bot-USD = 7.35%/mo on F2's basis (7.97% on per-portfolio
  windows; ~7.0% in true USD), not 7.8%.
- Caveats to carry: 91% of "fees" are modelled (commission + spread + slippage); EU ex-UK 54.1 bps median blends 23 bps (pre-04-29)
  and 124 bps (post) regimes; "57%" excludes CH (58.1% incl.); gross range is ledger-only (-8.5..+5.5%/mo with partial legs).
- Housekeeping: my superseded first re-run wrote f2_a_*.parquet at the ROOT of verify/F2_costs/ (22:27-22:28); that root and
  notes/verify_F2_costs_di.md belong to another verifier. My work is only in verify/F2_costs/turnover_di/ and this notes file.
