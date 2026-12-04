# verify F1_trades — calendar-exit claim, statistics lens (adversarial, WIP)

Claim (F1_trades): Forced calendar exits are 255 of 892 trades (28.6%, not about 23%): FRIDAY_CLOSE 173 and EOD_CLOSE 82.
Together net -4,439 = 55% of total net loss (gross -2,730, fees 1,710). EOD_CLOSE is outcome-selected, a loser dump:
7% win rate overall, 0 of 45 EU EOD exits won, mean -3.13%, EU gross -2,518. FRIDAY_CLOSE gross +202 but net -946 after
1,148 fees. Ex-post slices descriptive, kept out of the BH family.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/calendar_stats/
(own subfolder; sibling verifiers use verify/F1_trades/, money_stats, pooled_di, pooled_stats, stats_lens)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from the work dir.

## Step 1 — exact re-run (DONE)
- Copied f1_common.py, slices.py, decomp.py from work/F1_trades (md5 identical); original logs copied to ./orig/.
- ONLY change: `W` in my f1_common.py -> calendar_stats (outputs land there, F1 originals untouched).
- Ran: `slices.py > slices.log` (14 s) then `decomp.py > decomp.log` (7 s); stderr empty.
- cmp: slices.log, decomp.log, slices_all.csv BYTE-IDENTICAL to the originals.
- Cited numbers found as stated: FRIDAY+EOD n=255 G_ucl=133 sum_net -4,439.48 (gross -2,729.83, fees 1,709.65);
  EOD_CLOSE|EU n=45 win 0% mean -3.133%; EOD n=82 win 7.3%; FRIDAY n=173 gross +202.48 fees 1,148.39 net -945.91;
  decomp 'by exit group' EOD gross -2,932.31; venue x exit pivot EU EOD -2,518.
- Already visible in slices.log: EOD_CLOSE|EU (calendar_region) gross -1,771.8 and EOD_CLOSE|NO (13 trades) -746.4;
  -1,771.8 + -746.4 = -2,518.3 -> the "EU gross -2,518" is venue-EU (incl. Norway), not the 45 calendar-region-EU trades.
- decomp.log FX-corrected: sh_net_fxc EOD 38.41% + FRIDAY 10.88% = 49.3% (vs 54.6% as booked).

## Background already established by other verifiers (not redone)
- verify_B1_fidelity_calendar_di.md / _stats.md: 14 label variants, LIKE '%FRIDAY%' OR '%EOD%' == normalised base label;
  brief's ~23% = top-5 labels only (208/892 = 23.3%). Live rule (exit_pipeline.py l.757-800, config l.1116-1146):
  EOD close Mon-Thu only if unrealised pnl < -2% (protective_close_loss_pct) or VIX > 30 / VIX getter failure;
  FRIDAY_CLOSE unconditional. I re-read exit_pipeline.py l.682-800 + config.yaml l.1116-1147 at HEAD: same.

## Step 2 — cal_verify.py (running)
Command: cd calendar_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B cal_verify.py > cal_verify.log  (13 s; B=10,000, seed 777)
         then cal_verify2.py > cal_verify2.log (definitional + fee-period split). Inputs: my trades_f1_fx.parquet,
         exports/partial_legs.parquet, work/F1_trades/stale_entry.csv (read-only). Exit-day key = UTC date of exit_ts.

A. All cited numbers recomputed independently: 255/892 = 28.59%; gross -2,729.8 / fees 1,709.7 / net -4,439.5 = 54.6%;
   EOD win 7.3% (6/82); EOD calendar_region EU n=45, 0 winners, mean -3.133%; FRIDAY +202.5 / 1,148.4 / -945.9. EXACT.

B. "EU" POPULATION MISMATCH (concrete error in the claim's pairing):
   - "0 of 45, mean -3.13%" = calendar_region EU (45 trades): gross -1,771.8 booked, -1,955.3 FX-corrected.
   - "EU gross -2,518" = venue EU (decomp pivot) = 58 trades = those 45 + 13 Norway (EOD_CLOSE (NO closes 16:20)).
     The 13 NO rows are NOK booked as USD at fx 1.0: -746.4 booked vs -75.4 FX-corrected (k = 0.101).
   - venue-EU EOD gross FX-corrected = -2,030.7 (booked overstates by 24%). The 58 also have 0 winners (mean -3.40%).

C. FX-corrected (decomp k): calendar gross -2,132.4, fees 1,575.2, net -3,707.6 = 49.3% of -7,522.4 (not 55%).
   FRIDAY gross +324.2 / net -818.5; EOD gross -2,456.6 / net -2,889.2.
   Fees: calendar = 40.4% of fees on 28.6% of trades, but WITHIN venue fee/trade is the same for calendar vs non-calendar
   (EU 8.68 vs 8.41, UK 9.22 vs 8.70, US 2.68 vs 2.45, APAC 2.70 vs 2.70) -> venue-mix effect (calendar rules hit stocks
   only; 66% of calendar trades are EU/UK), not a cost created by the exit rule. Fees would be paid on any exit.

D. Share of total net loss, cluster bootstrap of sum(net|cal)/sum(net) over all 892 trades (B=10,000), 95% percentile:
   as booked 54.6%: iid [35.5,108.7], ucl [30.8,116.3], entry-day [24.7,148.1], exit-day (G=32) [27.0,148.7], symbol [29.8,136.9]
   FX-corr 49.3%:   exit-day [21.1,156.5], ucl [27.4,111.2]
   GROSS share 69.9% (FX 62.3%): CI about [-356%, +471%] -> unidentified. Reference: STOP_LOSS alone = 98.3% of net.
   -> "55%" is an exact ledger fact but not a stable attribution.

E. Cluster unit for exit-conditioned slices: F1 used `ucl` (entry-based). Exit-day clusters (shared shock at exit):
   | slice | metric | mean | ucl G / CI | exit-day G / CI / CR1 p2 |
   | FRIDAY | ret_gross % | +0.255 | 95 [-0.149,+0.654] | 6 [-0.335,+0.921] p 0.49, N_eff ~31 |
   | FRIDAY | ret_net % | -0.381 | [-0.827,+0.048] | 6 [-1.156,+0.557] p 0.46 |
   | FRIDAY | net $ sum | -945.9 | [-1,880,+31] | 6 [-2,755,+919] p 0.40 |
   | FRIDAY+EOD | ret_gross % | -0.707 | 133 [-1.284,-0.179] | 24 [-1.988,-0.007], CR1 p2 0.137 |
   | FRIDAY+EOD | gross $ fxc sum | -2,132 | [-3,733,-697] | 24 [-3,895,-25] |
   | FRIDAY+EOD | net $ sum | -4,439 | [-6,920,-2,516] | 24 [-6,805,-2,078] p 0.011 |
   | EOD, EOD|EU | all metrics | strongly < 0 under both (by construction, see G) |
   | FRIDAY|EU(cal_region) | ret_gross % | +1.055 | 43, p2 0.0012 | 5, p2 0.14 |
   -> FRIDAY: effective N ~ 6 Fridays; neither "gross +202" nor "net -946" is distinguishable from 0.

F. FRIDAY by exit day: 04-17 +584 (mean +1.67%), 04-24 +123, 05-01 -153, 05-08 +17, 05-15 -376, 05-22 +7.
   Drop 04-17 alone -> FRIDAY gross -381 (mean -0.005%). Equal-weight t over 6 Friday means: +0.30%, t 0.87, p 0.42.
   Entry period split (cal_verify2): entries < 04-29: 67 trades gross +761, fees 208 (3.11/trade, med 19 bps), net +552;
   entries >= 04-29: 106 trades gross -558, fees 940 (8.87/trade, med 110 bps; EU 13.89/trade, UK 12.06), net -1,498.
   (Post-hoc split, ~2 Fridays before vs 4 after: NOT evidence of two regimes. Use only as a caveat that the 1,148 fee
   figure is fee-model-dependent: 82% of it is the post-04-29 EU paper-fee tier, ~127 bps paper vs ~40 bps real IB per F1.)

G. EOD selection is mechanical (code: exit_pipeline.py l.757-789 + config protective_close_loss_pct -2.0):
   64/64 Mon-Thu exchange-close EOD exits had ret_gross < -2% (max -2.068%), 0 winners. All 6 EOD winners are off the
   P&L path: 4 "Market closed (US)" after-close Thursday exits (04-16, 04-23, 20:02 NY, pre-fix) + 2 JP 7267.T Friday
   closes (04-17). All 45 calendar-region-EU EOD exits < -2% (incl. 3 "Market closed (EU)"). EOD|EU exits spread over 16
   exit days (max 8 on 04-29) -> not one bad day. "0 of 45" and "mean -3.13%" (bounded above by -2% by rule) carry
   no inferential weight; the "7% overall" is a mixture artefact.
   Definitional sensitivity (cal_verify2): P&L-selected EOD = 68 trades (7.6%), net -3,481.7 = 42.8% of total net
   (78% of the calendar net). Unconditional calendar exits (173 FRIDAY + 14 other EOD) = 187 = 21.0% of trades,
   gross +228.7 (fxc +351), fees 1,186.4, net -957.8 = 11.8% of net. In EU the -2%-at-close rule is the binding loss
   rule (EU STOP_LOSS n=16 mean -7.11% vs P&L-selected EOD n=58 mean -3.40%).

H. Stale paper entries (F1 stale_entry.csv, entry outside the 1h bar range): 54 of 254 covered calendar trades.
   FRIDAY: stale 25 trades gross +443.4 (mean +1.57%); valid-entry 148 trades gross -241.0 (fxc -176.6, mean +0.033%),
   net -1,307. -> FRIDAY gross sign FLIPS without stale entries. FRIDAY|EU +754.9 -> valid-entry +297.5 (19 stale = +457).
   EOD|EU unchanged (valid 28: 0 winners, mean -3.127%).

I. Partial legs: 10 legs (+138.9 est. gross, commissions unknown) on 10 FRIDAY trades -> FRIDAY gross incl legs +341;
   EOD has none. Immaterial.

J. Denominators for the share: trades 28.6%; incl 153 partial legs as exit events 24.4%; incl 19 open positions 28.0%;
   stock trades only 31.4%; union clusters 32.4%; per portfolio 25.8-35.3%; P&L-unconditional calendar only 21.0%.
   The brief's ~23% = top-5 labels (208/892) -> "28.6%, not ~23%" holds as a label count.

BH exclusion: slices.py l.138 `fam = (S["family"] == "exante") & S["testable"]`; ex-post rows are family "expost"
(l.125-131) -> excluded. CONFIRMED.

## VERDICT: WEAKENED (reran = true; arithmetic exact, framing/pairing overstated, FRIDAY figures fragile)
Confirmed:
- 255/892 = 28.6% (173 FRIDAY + 82 EOD); the brief's ~23% = top-5 labels (208). Gross -2,729.8 / fees 1,709.7 /
  net -4,439.5 = 54.6% as booked. EOD 7.3% winners; calendar-region EU EOD 45 trades, 0 winners, mean -3.133%.
  FRIDAY +202.5 / 1,148.4 / -945.9. Ex-post rows excluded from BH (slices.py l.138).
- EOD outcome-selection: by rule AND in data (64/64 Mon-Thu exchange-close EOD exits < -2%; all 6 winners off the P&L path).
Weakened / corrected:
1. "EU gross -2,518" is venue-EU = 58 trades (45 EU + 13 Norway). The 13 NO rows are NOK booked as USD (x~10): -746 booked,
   -75 FX-corrected. Gross of the 45 trades actually described ("0 of 45, -3.13%") = -1,772 booked / -1,955 FX-corrected;
   venue-EU 58 FX-corrected = -2,031.
2. "55% of the total net loss": 49.3% FX-corrected; as a share it is not stable (exit-day cluster bootstrap 95% [27%, 149%];
   FX [21%, 157%]); the 1,710 fees are a venue-mix effect (fee/trade within venue = non-calendar), not caused by the exit
   rule; 78% of the calendar net (-3,482) is the 68 P&L-selected EOD exits (= a -2% stop checked at the close). The 187
   P&L-unconditional calendar exits (21.0% of trades) have gross +229 (FX +351), net -958 (11.8% of net).
3. FRIDAY: effective N = 6 Fridays. Mean gross +0.255% exit-day CI [-0.34, +0.92] (CR1 p 0.49); net $ sum CI [-2,755, +919]
   (p 0.40). The GROSS sign is not identified: one Friday (04-17: +584) carries it (drop it -> -381) and dropping 25 stale
   paper entries -> -241 (mean +0.03%). The NET is negative under every spec run (-946 booked, -818 FX-corr, -1,307
   stale-dropped); its exit-day CI spans 0 only because the gross is noisy (fees are ~deterministic) -> net ~ minus the
   fee bill, direction of the claim holds; only "gross +202" overstates precision. Fee caveat: 82% of FRIDAY fees (940)
   fall on entries >= 04-29 (EU paper-fee tier; EU 13.89 $/trade vs 2.77 before) -> the 1,148 is fee-model-dependent.
   Method note: CR1 with G=6 over-rejects and the percentile bootstrap under-covers, so "not significant" is conservative.
4. CI unit: F1's ex-post CIs use entry-based union clusters (G 95-133); for exit-conditioned slices the exit day is the
   shared shock (G 6/22/24). Calendar ret_gross CI widens from [-1.27,-0.20] to [-1.99,-0.01] (CR1 p 0.14). Descriptive
   use only, as F1 says, but the F1 CIs printed for these rows are too narrow.
git status --porcelain (repo): EMPTY at end (20:26 UTC).
