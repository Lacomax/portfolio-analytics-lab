# Verify F1_trades "Where the money went" — statistics lens (adversarial)

Claim: as booked (FX-corrected totals in brackets) gross -3,904 [-3,426], fees 4,229 [4,097]. Gross by venue EU -1,857 (48%),
US -927 (24%), APAC -815 (21%), UK -357 (9%), CME +64, MET -13; stocks ~-3,956; ~10 futures trades swing USD total ~+-1.3K.
By exit: STOP -7,416, EOD -2,932, TARGET +3,277, TRAIL +2,356. By portfolio: HYB -1,483, SMT -1,145, MAX -871, CON -642, CVR +237.
Fees: EU 2,458 (58%) + UK 444 (10%) = 69% of fees on 38% of trades; median fee UK 118 / EU 54 / US 22 bps; EU/UK entries >=04-29
paper-estimate median 127 bps vs 21 before; near-scratch |gross|<0.25% = 18% of trades, $581 fees (14%), -$24 gross.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/money_stats/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir.
Scripts: v_money.py (-> v_money.log), v_tier_deploy.py (-> v_tier_deploy.log), v_feeshare.py (-> v_feeshare.log); peek_m.py / peek_m2.py = orientation only.

## Step 1 — exact re-run (DONE)
- Copied f1_common.py, slices.py, decomp.py from work/F1_trades (md5 identical for slices.py/decomp.py); ONLY change: `W` in
  f1_common.py -> verify/F1_trades/money_stats (outputs written there, originals untouched; original logs copied to ./orig/).
- Ran: `python -B slices.py > slices.log` (15 s) then `python -B decomp.py > decomp.log` (7 s); stderr empty.
- `cmp`: decomp.log and slices.log BYTE-IDENTICAL to the F1 originals. Every number in the claim appears in decomp.log as cited.

## Step 2 — independent recompute (v_money.py section A -> v_money.log) (DONE)
Command (from money_stats/): `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v_money.py > v_money.log` (21 s, B=10,000, seed 4242).
Own code (not decomp.table()), own exit-label normalisation (strip ExitReason. prefix + parenthetical; equals exit_grp on 892/892).
Every number in the claim reproduces: gross -3,903.95 / fees 4,228.88; FXc -3,425.52 / 4,096.91; venue EU -1,856.65 (47.6%), US -926.79 (23.7%),
APAC -814.64 (20.9%), UK -357.41 (9.2%), CME +64.16, MET -12.62; stocks -3,955.49; top-5 |gross| = +1,220 (all CME), ranks 6-10 = -1,338 (all CME);
exits STOP -7,416.47, EOD -2,932.31, TARGET +3,277.32, TRAIL +2,356.36; portfolios HYB -1,482.64, SMT -1,144.93, MAX -871.19, CON -641.86, CVR +236.67;
fees EU 58.1% + UK 10.5% = 68.6% on 37.8% of trades; median bps UK 117.9 / EU 54.1 / US 22.5; EU/UK paper-estimate 21.0 (n=129) -> 126.8 (n=148);
near-scratch 161 (18.0%), gross -24.1, fees 581.0 (13.7%). ARITHMETIC CONFIRMED.

## Step 3 — alternative specifications, point values (v_money.py section B)
| spec | total gross | stocks | EU | US | APAC | UK | EU share of total | portfolio order (worst first) |
|---|---|---|---|---|---|---|---|---|
| S0 as booked (claim) | -3,904 | -3,955 | -1,857 | -927 | -815 | -357 | 47.6% | HYB>SMT>MAX>CON>CVR |
| S1 FXc entry-date (F1) | -3,426 | -3,477 | -1,278 | -927 | -893 | -380 | 37.3% | same |
| S1b FXc exit-date | -3,424 | -3,475 | -1,284 | -927 | -891 | -375 | 37.5% | same |
| S1c/d NOK,SEK cross +-10% | -3,418 / -3,435 | | -1,271 / -1,287 | | | | 37.2 / 37.5% | same |
| S2 booked + partial legs (+1,664) | -2,240 | -2,365 | -1,122 | -336 | -612 | -295 | 50.1% | HYB>MAX>CON>SMT>CVR |
| S3 FXc + partial legs | -1,649 | -1,774 | -449 | -336 | -676 | -313 | 27.2% (APAC 41.0% = largest) | HYB>MAX>CON>SMT>CVR |
- FX alone: EU share 48% -> 37%; EU's shift is mostly AUTO.OL (NOK booked as USD: -702 -> -71). Exit-date FX and NOK/SEK +-10% are immaterial.
- Partial legs (unvalidated estimate, 141/157 legs unvalidated): SMART moves from 2nd-worst to 4th; with FXc+partials APAC becomes the largest venue loser.
- NET by portfolio incl. partials with partial commission = parent RT bps x leg notional x f: f=0 HYB>MAX>SMT>CON>CVR; f=0.5 and f=1.0 restore HYB>SMT>MAX>CON>CVR.
- Exit table: FXc STOP -7,648, EOD -2,457, TARGET +3,200, TRAIL +2,515. Partial legs are their own exit events (partial profit-takes):
  if real they are a separate +1,664 bucket, not part of any final-exit group (allocating them to the parent's exit reason is arbitrary).
- Partial legs are UNVALIDATED (02 manifest: 141/157 legs unvalidated, "do not add to the ledger") -> S2/S3 are conditional sensitivities, not a best estimate.
- Equal-notional spec ($1k/trade; futures carry ~25x stock notional): EU -539, US +24, APAC -390, UK -218, CME -7, MET +100.
  US's $ loss sits in larger-notional trades; equal-weighted US is flat (+0.007%/trade vs notional-weighted -0.231%). Not tested causally.
- NOK/SEK rows (30): fees booked 434.79 -> FXc 44.33 (k~0.1 also scales min-commissions) => FXc fees 4,097 is a lower bound (understatement <= 390).

## Step 4 — bootstrap of $ totals (v_money.py section C; B=10,000; ucl = 410 union clusters, day = 30 entry days, block5 = circular moving-block days L=5)
As booked:
- Total gross: ucl [-8,508, +702], P(<0)=0.951; day [-9,411, +1,441] 0.921; block5 [-9,914, +1,919] 0.898. => $ total gross NOT robustly < 0.
- Stocks only: ucl [-6,940, -1,353]; day [-7,947, -499]; block5 [-8,006, -288] (robustly < 0 as booked).
- Venues (ucl): EU [-4,244, +156]; US [-1,965, +181]; APAC [-1,727, -63]; UK [-1,069, +200]; CME [-3,512, +3,842]; MET [-160, +115].
  P(EU most negative venue) 0.62 (day 0.56, block 0.60); P(EU<US) 0.76; P(EU<APAC) 0.80; P(CME>0) 0.50.
- Portfolios (ucl): HYB [-2,331, -718]; SMT [-2,002, -338]; MAX [-2,128, +411]; CON [-2,443, +939]; CVR [-2,976, +3,609].
  Pairwise: P(HYB<SMT) 0.75, P(SMT<MAX) 0.65, P(MAX<CON) 0.60 (day 0.78/0.64/0.59; block 0.87/0.74/0.62); P(HYB worst) 0.47 (day 0.49, block 0.66);
  P(CARVER>0) 0.54. Strict benchmark: P(exact 5-way claimed order) 0.105 (day 0.124, block 0.231) vs chance 1/120.
- Multiple testing: rank probabilities and CIs here are descriptive stability measures, not hypothesis tests, so no BH/BY correction is applied.
- Exits (ucl): STOP [-10,158, -5,067]; EOD [-5,075, -1,424]; TARGET [+849, +6,357]; TRAIL [+1,119, +3,765] (signs robust; outcome-conditioned by construction).
- Fees total: ucl [3,530, 5,017].
FXc: P(EU most negative) 0.44 / 0.42 / 0.47; stocks block5 [-7,908, +251]. FXc+partials: total ucl [-6,185, +2,886] P(<0)=0.77; stocks ucl [-4,511, +845];
P(EU most negative) 0.27 (APAC 0.27, CME 0.28); P(exact claimed pf order) 0.05; P(CARVER>0) 0.69.

## Step 5 — concentration / effective N of the $ ledger (section D)
- Kish N_eff (|x| weights) of the $ gross ledger: 128.9 of 892 trades; 73.7 of 410 union clusters.
- CME futures = 81.1% of sum(x^2) (the $ variance) with 3.5% of trades; CME sum+ +3,467 / sum- -3,403 on 31 trades (28 clusters); 9 trades |gross|>300.
- Leave-one-union-cluster-out total gross range [-4,689, -3,041]; CME LOO-cluster range of CME total [-721, +614].
- As realized, "about 10 futures trades swing the USD total by roughly +-1.3K" is accurate (top-5 +1,220, ranks 6-10 -1,338).
  The stronger fact for inference: all 31 CME trades realized +3,467 / -3,403, CME carries 81% of the $ variance, and the bootstrap 95% range
  of CME's contribution is about +-3.5K, so the USD total gross CI is [-8.5K, +0.7K] (as booked, union clusters).

## Step 6 — fee-bps medians (section E; cluster bootstrap B=4,000)
- EU fee bps are bimodal: 112 trades in 10-30 bps vs 114 in 100-200 bps; only 12 in 40-60. The EU median 54.1 sits between the modes: CI [29.4, 108.4].
- UK median 117.9, CI [27.5, 124.0] (bimodal as well). US 22.5 [21.1, 23.8], APAC 20.3 [19.5, 21.2] are stable.
- Within period, UK ~= EU: pre-04-29 EU 21.6 [20.5, 25.5] vs UK 20.8 [18.5, 33.5]; post EU 123.1 [118.5, 128.5] vs UK 124.1 [121.0, 154.9].
  => the "UK 118 vs EU 54" contrast is a pre/post mix artifact (63% of UK trades are post-04-29 vs 51% of EU), not a venue cost difference.

## Step 7 — EU-tier jump robustness (section F + v_tier_deploy.py -> v_tier_deploy.log)
- Breakpoint 04-27..05-04: 20-21 -> 121-127 bps in every variant (EU+UK paper, all fee bases, EU ex-native, UK only). 05-06: 27 -> 133.
- Within notional bins (pre -> post): 500-1k 25.7 -> 153.7; 1-1.5k 20.2 -> 122.7; 1.5-2k 16.8 -> 107.5. Median fee $/trade 2.71 -> 15.16; median notional 1,410 -> 1,186.
- OLS log(bps) ~ post + log(notional) + UK + native, CR1 by ucl: post coef +1.597 (se 0.037) => x4.9 (all fee bases x4.1). Not composition.
- Commit 8b49cc7 "add european_stocks tier" = 2026-04-29 21:58:15 UTC (read-only git log). Trades entirely before it: 21.0 bps (n=125);
  straddling (entry before, exit after): 84.4 bps (n=8, about half new model); entered after: 126.9 bps (n=144). Attribution to the tier confirmed.

## Step 8 — near-scratch threshold sensitivity (section G; descriptive, outcome-selected)
|gross|<0.10%: 68 trades (7.6%), fees 204 (4.8%); <0.25%: 161 (18.0%), 581 (13.7%); <0.50%: 256 (28.7%), 952 (22.5%) for gross +55; <1.00%: 400 (44.8%), 1,613 (38.1%).
Near-scratch trades carry a smaller share of fees (13.7%) than of trades (18.0%): not disproportionately costly; the 14% just scales with the chosen threshold.

## Step 9 — autocorrelation of daily $ gross (section H)
By entry date: acf1 +0.27, Ljung-Box Q5 p=0.047, Bartlett(L=3) variance ratio of the sum 1.35 (iid-day CIs ~16% too narrow); by exit date: p=0.73, ratio 0.68.
30-32 days -> low power. The block5 bootstrap already absorbs it (total CI widens from [-9.4K, +1.4K] to [-9.9K, +1.9K]).

## Step 10 — fee share CI and fee vs gross split of the net loss (v_feeshare.py -> v_feeshare.log)
- EU+UK fee share 68.6% CI [60.7, 75.0] (FXc 67.1% [59.5, 73.4]) vs trade share 37.8% [30.7, 45.1]; P(gap > 20 pp) = 1.000. ROBUST.
- Fee share of net loss: S0 52.0%; S1 54.5%; conditional on the (unvalidated) partial legs being real: S2 (f=0.5) 66.8%; S3 FXc+partials 72.7-74.0%.
- (An equity-reconciliation side argument for the partial legs was considered and dropped: it rested on other agents' numbers that disagree with each other.)

## VERDICT: WEAKENED (arithmetic exact; attribution fragile)
- Exact and robust: every as-booked number; EU+UK = 69% of fees (CI 61-75%) on 38% of trades; the EU/UK paper-fee jump ~21 -> ~124-127 bps
  at commit 8b49cc7 (robust to breakpoint, notional bin, regression); exit-group signs; APAC gross < 0; HYBRID and SMART gross < 0; stocks gross < 0 as booked.
- Fragile / overstated: EU's 48% share is 37% FX-corrected; P(EU largest venue loser) 0.62 booked -> 0.44 FXc; EU gross CI includes 0 even as booked;
  portfolio order only partly supported (P(HYB<SMT) 0.75, P(SMT<MAX) 0.65, P(MAX<CON) 0.60; CARVER>0 0.54); USD total gross CI [-8.5K, +0.7K]
  because CME = 81% of $ variance (bootstrap swing ~+-3.5K); "UK 118 vs EU 54 bps" is a two-regime mix (within regime UK ~= EU);
  US's $ loss sits in larger-notional trades (equal-weighted US flat). Conditional sensitivity: IF the unvalidated partial legs (+1,664) are real,
  gross is -2,240 booked / -1,649 FXc, SMART moves to 4th-worst, APAC becomes the largest venue loser (FXc) and fees are 67-74% of the net loss.
- Repo: `git status --porcelain` empty at the end (checked 2026-10-22).
