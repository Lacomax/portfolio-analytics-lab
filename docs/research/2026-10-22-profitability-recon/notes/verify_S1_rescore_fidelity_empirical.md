# verify_S1_rescore_fidelity_empirical — adversarial EMPIRICAL verification of S1 "production scoring path replicated exactly"

Verifier lens: empirical (re-execute + alternative specifications). Started 2026-10-22 ~23:20 local, ~25 min.
Work dir: recon/work/verify/S1_rescore/fidelity_empirical/ (other verifiers use verify/S1_rescore/ root, di/, di_r45net/,
code_fidelity/ — not touched). Python: C:/Users/user/anaconda3/envs/tradebot/python.exe -B, run with cwd = repo
(read-only imports of src/core, src/signals only). All outputs in fidelity_empirical/results/.

## Claim under test
124/140 price-matched cached frames reproduce the logged live score exactly (US 5m 106/106, Asian 1h 13/13, EM 1h 3/3,
EU 4h 2/2); 16 misses = US 1h frames live never scored; TradingConfig() default drops us_stock overrides, production
factory is TradingConfig.from_config_yaml(); futures/CFD frames could not be matched.

## Results
R1 REPRODUCED (byte-identical). Copied e2e_check.py / e2e_check_4h.py (md5 identical to S1), only the output path changed.
   `python -B e2e_check.py` -> frames 115, matched 106, exact 106, price equal 106.
   `python -B e2e_check_4h.py` -> asian 13/13, emerging 3/3, european 2/2 exact; us_stock 0/16 (max |diff| 87.5).
   Both CSVs `cmp`-identical to S1's results/e2e_check_5m.csv and e2e_check_4h1h.csv.

R2 Default ctor (alt spec, unfiltered.py): TradingConfig().per_market_indicators == {} ; from_config_yaml() has
   us_stock, forex, cfd overrides (alt_params.py). Scoring the same frames with TradingConfig() dispatch: US 5m exact
   0/106 (vs 106/106 with from_config_yaml); asian/emerging/european unchanged (13/3/2) because their params are the
   globals under both constructors (european == asian == emerging == futures == globals, 18 params each).
   paper_trader_v4.py:516 `self.config = config or TradingConfig.from_config_yaml()` (also a reload at :2207);
   trading_config.py:259 `per_market_indicators ... = field(default_factory=dict)`. Sub-claim confirmed.
   (Default ctor also drops forex and cfd overrides; irrelevant to the scan: cfd -> CfdIndexScorer, forex not scanned.)

R3 Unfiltered denominators (unfiltered.py -> results/unfiltered.csv). All cached 5m/1h/4h frames with mtime within the
   logging window +-4h = 260 (5m 114, 1h 144, 4h 2). Compared with ALL logged scores for the symbol within +-4h, no price
   prefilter:
   - 5m US: 114 frames, 110 with any logged scan within +-4h, 106 price-matched, 106 exact. The 8 non-matches are
     untestable, not counterexamples: ASML/BRK-A/KLAC/MELI have no logged scan within +-4h; BRK-B/KO/MCD/PG have only
     scans BEFORE the 19:54 write (none after).
   - Asian 1h: 27 frames, 13 have logged scans (all exact); the other 14 (.T symbols) have NO logged signal within +-4h
     (last logged ~13.9 days earlier) -> untestable.
   - EM 1h 3/3, EU 4h 2/2 exact (one EU frame is ROG.SW, a stale 54-bar frame).
   - US 1h: 114 frames, 16 price coincidences, 1 "exact" (GE) that is a clip artefact (both scores = 100.0, prices differ).
   => zero counterexamples among frames on the live timeframe that were followed by a logged scan.

R4 Placebo / robustness on 5m (alt_infer_prev.py): pandas default string inference (infer_string=True) -> still 106/106;
   matching each frame to the logged scan BEFORE its write (<= 1h) -> 0/108 exact. The test is discriminating.

R5 "US 1h frames live never scored" (us1h_probe.py, cadence.py):
   - The 114 US 1h frames (all written 2026-05-06 13:36-18:26) are ~6-month frames (680-853 bars, first bar 2025-11-06),
     unlike the scanner's 60d fetch; next logged scan's price equals the 1h last close in only 4/114 (Asian 1h: 13/13).
   - Cadence discriminator (share of consecutive logged scans whose c_signal_price changed; cache TTL 1h=3600 s,
     4h=14400 s): asian median 3.9% (max 5.1%), european 1.9%, futures 1.3%, cfd 0.6% -> frozen-cache signature;
     us_stock 77.5-98.1% on every one of 18 days 04-29..05-22, 95.8% on 05-06 -> fresh 5m frames every scan; scoring from
     1h-TTL frames would give ~16% (593 s gap / 3600 s). The 16 coincidences are low-price/illiquid names (WIT, BBD,
     BRK-A, RIG ... lowest per-symbol change shares on 05-06: 0.55-0.79).
   - Code: src/utils/watchlist.py maps "validated" (114 US) -> "5m" (unchanged since 2026-04-20).
   => supported: the logged US scores did not come from these 1h frames ("never scored" is stronger than shown; who
      wrote them is not established).

R6 Scorer state + window sensitivity (state_and_length.py): shared vs fresh scorer on 240 nested sub-windows -> max
   |diff| 0.0 (no hidden state; indicator cache keyed by symbol/shape/first-last close/last ts). Dropping the first k
   bars of the 124 matched frames: US/Asia/EM median |diff| 0.000, max 1.6-2.2 points; bit-exact share 36% (k=1),
   12% (k=10), 8% (k=50); EU short stale ROG.SW frame changes 64 points. So "exact" needs the identical window; the
   replay's fixed-N windows add small deviations for normal-length frames (results/window_start_sensitivity.csv).

R7 Time coverage. All 124 matches come from 5 scan instants: EU 05-15, 05-19; EM 05-22 19:09; US 05-22 ~19:55;
   Asia 05-27 03:55. Git history: no commit touches src/signals/ between 2026-04-21 and HEAD; config.yaml commits
   in the window (04-29 commissions, 04-30 daily-loss overrides, 05-04 heartbeat, 05-13 orphan YAML) and 07-03 v3.141.0
   contain no indicator-param changes (diffs read with `git -c core.packedGitWindowSize=1m show`). So the verified
   scorer+params plausibly apply to the whole 04-28..05-27 logging window; trades 04-15..04-20 predate the 04-20
   scorer refactor (not covered).

## Verdict
CONFIRMED (reproduced byte-identically; alt specs and placebo behave as the claim implies; zero counterexamples).
Scope: it proves the scorer DISPATCH + PARAMS given the live frame, for us_stock/asian/emerging/european (EU = 2 frames,
1 stale). Futures (45% of logged signals) only by parameter identity with EU/Asia (globals); CFD (11%) unverified
end-to-end (VIX z approximated). It does not show that S1's completed-bar, fixed-N replay reproduces live scores.

## Repo check
see final line.
Result (2026-10-22, end of this verification): `git -C <repo> status --porcelain` printed nothing (0 lines, exit 0) -> repo clean; no new .pyc under src/ (find -mmin -40).
