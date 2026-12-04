# verify_B1_fidelity_stats — adversarial check of B1 cost-model claim (statistics lens)

Claim: Feb validation (and paper estimator until 2026-04-29) priced EU/UK equities with US IBKR tier
($0.005/sh, $1 min, 1bp spread, 1bp slippage). Real IB EU $18.04/RT vs $2.24 paper (8.04x). EU stocks largest
live loss bucket: 337 trades, gross -2,214, fees 2,902, net -5,116. Total live fees $4,229 = 108% of gross loss;
staged objective ignored fees entirely.

Work dir (my copies + new scripts): C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/stats/
(originals copied unchanged from work/B1_fidelity/ before any change; sibling verifier verify_B1_fidelity_costs used work/verify/B1_fidelity/)

## Log
- old tier confirmed: `git show 8b49cc7^:config.yaml` commissions.stocks per_share 0.005, min_usd 1.00, max_pct 0.01,
  spread_pct 0.0001, slippage_pct 0.0001 (no EU block). Commit 8b49cc7 msg: CARVER 23 EU trades, IB $18.04/RT vs paper $2.24 (8.04x), mean notional $929.
- Re-ran (my copies, tradebot python -I): q_live_trades.py -> 892 trades, gross -3,903.9, fees 4,228.9, net -8,132.8
  (fees/|gross| = 108.3%); q_by_timeframe.py -> EUROPEAN_STOCK 4h n=337 gross -2,214.1 fees 2,901.9 net -5,115.9;
  next US_STOCK 5m -1,276.6, ASIAN 1h -1,109.3. REPRODUCED as booked. Outputs: q_live_trades_output.txt, q_by_timeframe_output.txt
- Code path (Feb validation) verified at a0cc613 (2026-02-23): src/core/commission.py calculate_commission routes every
  non-futures/forex/CFD/crypto/lev-ETF symbol (incl. EU/UK) to schedule.stocks = from_production(): per_share 0.005,
  min 1.00, max 1%, spread 0.0001, slippage 0.0001 + quadratic impact (value/2000)^2*0.0001 (=+1bp at $2K, +0.2bp at $929).
  No regional tier. cpcv_parameter_optimizer l.158 uses CommissionSchedule.from_production(); unified_engine l.525/606/809
  calculate_commission(... symbol) w/o schedule -> same. CONFIRMED.
- Staged objective at a0cc613 (cpcv_multi_portfolio l.1044-1086 _staged_fold_worker): Sharpe from t.pnl_pct =
  Position.get_pnl_pct(exit_price) (types.py l.213-222, price-only gross); selection l.1225-1249 by avg Sharpe
  (trade-count filter only). net_pnl computed but unused for selection. Fees enter only via cash check (engine l.808-815)
  and equity. "Objective ignored fees" CONFIRMED (fees only indirectly via cash/equity breakers).
- Data caveat that matters for the EU bucket: all 91 native_ccy_booked_as_usd rows are european_stock (NOK 27, SEK 3,
  EUR-at-1.0 61). EURUSD (6E=F 1d) in window: mean 1.1714 (1.1618-1.1819) vs static registry 1.08.

## 1. The 8.04x (repro_804x.py -> repro_804x_output.txt, rows in repro_804x_rows.csv)
- Sample rebuilt EXACTLY: CARVER & 8b49cc7 EU suffix list & ib_commission+ib_exit_commission present & exit < 2026-04-29 18:00Z
  -> n=23 (14 symbols), IB RT mean $18.04, recorded paper fee mean $2.24, ratio 8.04, mean notional $929 (= commit table).
- Driver: 3 AUTO.OL rows booked IB RT "98.00" = NOK 2x49 at fx 1.0 (~$9.3). REL.L booked 0.147 = GBP 11.6 x 0.0127 pence rate
  (true ~$15.4 incl. ~GBP 5.6 SDRT) -> 100x too small (offsetting). EUR rows: EUR 3.00/side flat (Fixed min), x1.08 or x1.0.
- Booked ratio of means 8.04, symbol-cluster bootstrap 95% CI [2.43, 17.02] (B=10000), leave-one-symbol-out [2.77, 8.65]
  (drop AUTO.OL -> 2.77); median per-trade ratio 3.10. => the mean is an outlier statistic.
- FX-corrected IB RT (commission ccy x true FX; EUR 1.1714 = 6E=F window mean; NOK .085/.095/.105; SEK .09/.10/.11; GBP 1.27-1.36):
  mean $7.08 / $7.69 / $7.88 (low/mid/high), median $6.48-7.08.
  ratio vs recorded paper fee: 3.16 / 3.43 [CI 3.10, 3.79] / 3.51; median per-trade 3.0-3.7.
  excl .OL/.ST (n=20): booked 2.77 [2.27, 3.12]; FX-corr 3.42 [3.04, 3.84].
  vs old US tier recomputed (a0cc613 formula) on the IB ticket in true USD: 2.77 / 2.95 [2.55, 3.45] / 3.01; median 2.5-2.7.
- So "Real IB EU $18.04/RT, 8.04x" is an FX-mislabelling artifact; the robust figure is ~$7-8/RT, ~3x (2.5-3.8x across specs).
  Also: "real IB" = IBKR PAPER account (port 7497) simulated commissions (sibling verify_R1_reddit_fees), commission only (no spread/slippage).

## 2+3. Bucket + fee/gross bootstrap (bucket_bootstrap.py 5000 -> bucket_bootstrap_output.txt, bucket_bootstrap_results.csv)
Schemes (clusters K): trade 892 | P2 cluster_id 609 | scan_batch 461 | symbol 164 | entry UTC day 30 | ISO week 6 (too few; indicative only).
Specs: S0 booked; S1 drop 91 native-ccy rows; S2 FX-corrected (EUR 1.17, NOK/SEK low/mid/high; fees x fx or as booked; +static EUR rows);
S3 + 155 reconstructed partial legs (+1,735.66 gross, unvalidated; fee est = parent fees/2 -> 293); S4 = S2 mid + FX'd legs.
- Total gross (S0) -3,904: 95% CI cluster [-8,174, +523], symbol [-9,320, +1,412], day [-9,411, +1,269]; P(gross>=0) 4.1% / 7.5% / 7.5%.
  => fees/|gross| = 1.08 has CI [0.52, inf) (cluster); P(fees > |gross|) = 0.55-0.56 in every scheme. Point estimate across specs:
  1.08 booked, 1.19-1.29 FX-corr, 1.32 drop91, 1.95-2.09 +legs, 2.86 FX+legs; P(fees>|gross|) up to 0.84-0.91.
- EU net (S0) -5,116: CI cluster [-7,317, -3,041], day [-9,692, -1,380]; P(EU largest loss bucket) 0.993 cluster / 0.966 symbol / 0.933 day.
  FX-mid: -4,178 (cluster [-6,240, -2,265]); P(largest) 0.87-0.985. Drop91: -2,824 (n=246), P 0.76-0.905. +legs: -4,248/-4,450.
  FX+legs: -3,458, P 0.80-0.95. => ranking robust; magnitude spec-dependent (-2.8K to -5.1K).
- EU GROSS is not distinguishable from 0 except as booked under trade/cluster/batch resampling: S0 cluster [-4,254, -283] but
  symbol [-4,979, +302], day [-6,165, +912]; FX-mid cluster [-3,467, +211]; drop91 [-2,287, +539]; FX+legs [-2,665, +1,273].
  FX-free mean ret_gross_pct EU -0.225% (cluster [-0.72, +0.29]); ret_net_pct -1.126% ([-1.62, -0.60]); mean fee 90 bps of notional.
  P(EU gross %/trade < rest) only 0.63-0.81 -> EU is the largest loss bucket because of fees x trade count, not worse gross edge.

## 4. Robustness (robustness.py -> robustness_output.txt; uk_split.py -> uk_split_output.txt)
- Time split at 8b49cc7 (04-29 21:58Z): before: EU n=173 gross -246.5 fees 565.0 net -811.5 (US -689.0; EU fee med 21.9 bps);
  after: EU n=164 gross -1,967.5 fees 2,336.9 net -4,304.4 (EU fee med 124.2 bps). => 80.5% of EU fees and 84% of EU net loss were
  booked AFTER the paper EU tier was added; the $2,902 is mostly the new paper model, not the old under-pricing.
- Leave-one-portfolio-out: EU largest loss bucket in 5/5 (EU net -3,339..-4,909).
- Concentration: 67 EU symbols; worst 5 = 49.8% of EU net, worst 10 = 72.5%; worst symbol AUTO.OL -875.9 booked (NOK as USD; ~-83 true).
  Dropping the 1/3/5/10 worst EU symbols: EU still largest (-4,240 / -3,122 / -2,567 / -1,407 vs US -1,277).
- Split out UK and the 91 FX-mislabelled rows: clean continental EU n=197 net -2,023 (gross -473, fees 1,550) still largest clean
  bucket; FX-mislabelled 91: net -2,291 booked; UK 49: -801.
- EU fees re-priced with ONE model on true-USD notional (gross FX-mid -1,588): old US tier $946 -> net -2,534; new paper EU tier
  $4,957 -> -6,545; IB Fixed min/0.05% + UK SDRT $2,893 -> -4,481; +10 bps RT spread/slip $3,263 -> -4,851. EU largest in all.
- Design effect on EU net (bootstrap SD ratio^2): cluster_id 1.81 (N_eff 186 of 337), scan batch 2.27 (148), symbol 3.35 (101),
  day 7.78 (43), week 8.4 (40). EU trade-level lag-1 autocorr of ret_net_pct in entry order 0.337 (2SE 0.109): trades are NOT iid.
  Daily net P&L: Ljung-Box Q(5) p=0.78 (all, 32 days), 0.32 (EU, 27 days): no detectable day-to-day serial correlation (low power).
- CR1 analytic CIs (t, G-1 df) match bootstrap: EU mean ret_gross_pct -0.225% CI includes 0 for every clustering (iid [-0.59, 0.14],
  symbol [-0.88, 0.43], day [-1.13, 0.68]); ret_net_pct -1.126% significant for every clustering (day [-2.13, -0.12]).
- Multiple testing: per-bucket mean gross %/trade, cluster-bootstrap p, Holm over 6 buckets: none significant (min: emerging p=0.023
  -> Holm 0.14; EU p=0.38 cluster / 0.63 day).
- Feb CPCV universe did include EU (a0cc613 loader l.180-182 validated_europe_4h = 153 symbols; STAGED_MARKETS has "european").
- IB executor port at 8b49cc7 = 7497 ("TWS Paper"): the "real IB" commissions are IBKR paper-account simulated (Fixed-plan minimums).

## Verdict: WEAKENED (code facts + booked arithmetic confirmed; 8x, EU magnitude and "108%" precision are not robust)
- CONFIRMED: Feb CPCV/staged + paper estimator until 8b49cc7 priced EU/UK stocks at the US tier (code at a0cc613; +quadratic
  impact term not in the claim). Staged selection objective = Sharpe of gross pnl_pct. Booked numbers reproduce to the cent.
  EU = largest loss bucket in every spec/scheme/fee model/LOPO/drop-worst-10 (bootstrap P 0.76-0.995).
- WEAKENED: (1) 8.04x is an FX-booking artifact (AUTO.OL NOK 98 booked as $98); FX-corrected IB(paper-account) commission
  ~$7.1-7.9/RT -> ~3x (3.2-3.5x vs recorded paper, CI 3.1-3.8; 2.8-3.0x vs old tier on the IB ticket; median 2.5-3.7x).
  (2) EU net magnitude -5,116 is spec-dependent: -4,178 FX-corrected (cluster CI -6,240..-2,265), -2,824 without the 91
  mislabelled rows, -3,458 FX+partials, -2,534..-6,545 under a single fee model; EU GROSS not distinguishable from 0 under
  symbol/day clustering (and under all clustered schemes once FX-corrected); N_eff 43-186 of 337. (3) "108%": gross CI includes 0
  under every scheme (cluster -8,174..+523), so fees/|gross| CI is [~0.5, inf), P(fees>|gross|)=0.55; point estimate 1.08-2.86
  across specs (partials omitted from the ledger push it to ~2x). Direction (fees >= gross loss; costs drove the net loss) holds/strengthens.
## Commands (cwd work/verify/B1_fidelity/stats, py = "C:/Users/user/anaconda3/envs/tradebot/python.exe")
py -I q_live_trades.py ; py -I q_by_timeframe.py ; py -I repro_804x.py ; py -I bucket_bootstrap.py 5000 ; py -I robustness.py ;
py -I uk_split.py ; git show 8b49cc7 --stat ; git show 8b49cc7^:config.yaml (l.528-549) ; git show a0cc613:src/core/commission.py ;
git show a0cc613:backtests/{cpcv_multi_portfolio,unified_engine,cpcv_parameter_optimizer}.py ; git show a0cc613:src/core/types.py ;
git show 8b49cc7:config.yaml (ib_executor port 7497). Seeds 20261022. No sampling/truncation (all 892 trades, all 155 usable legs).
git status --porcelain: empty (repo untouched).

## Addendum (advisor review): dependence structure + calibrated wording (lag1_clusters.py -> lag1_clusters_output.txt)
- EU lag-1 r=0.337 in entry order is NOT only same-cluster duplication (25.6% of adjacent pairs share cluster_id): across different
  clusters r=0.205 (n=250); cluster-mean r=0.212 (2SE 0.131); scan-batch-mean r=0.318 (n=160, 2SE 0.158); 93% of adjacent pairs are
  on the same UTC day; day-mean r=0.359 (n=24, 2SE 0.41, n.s.). => contemporaneous within-session common shocks (overlapping holds on
  the same EU market move), not momentum. cluster_id resampling (N_eff ~186) understates uncertainty; day-block (deff 7.8, N_eff ~43)
  is the defensible scheme: EU gross booked [-6,165, +912], EU net booked [-9,692, -1,380], total gross [-9,411, +1,269].
- Wording: "EU largest loss bucket with bootstrap P 0.76-0.995" (0.76 = drop-91 rows, day clustering), not "robust".
- 8x: same-FX-basis specs give ~2.8-3.4x (old tier on IB ticket 2.95 [2.55, 3.45]; static-FX 3.16 [2.85, 3.52]); wider 2.5-3.8x.
  Cutoff ambiguity: 22 trades at 12:00Z, 23 at 18:00Z/commit time (the 23 match the commit table exactly).
- Time split carries the story: pre-8b49cc7 (old US tier) EU net -811.5 vs US -689.0 (gap not tested); post: EU -4,304.4 with 80.5%
  of EU fees from the new paper EU tier (124 bps median). The claim's chain spans two fee regimes; an IB-like single model still
  gives EU fees ~$2.9-3.3K, so the booked total roughly coincides with a realistic cost.
