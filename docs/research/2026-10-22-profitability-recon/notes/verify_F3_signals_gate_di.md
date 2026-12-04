# verify_F3_signals_gate_di — adversarial data-integrity check of the F3 "no edge above costs" claim

Verifier: data-integrity lens. 2026-10-22 ~22:42 local onward. Work dir:
`recon/work/verify/F3_signals/di_gate/` (own subdir; `di_ic/` and `ic_stats/` belong to other verifiers).
Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>` from the work dir, `PYTHONIOENCODING=utf-8`.

## Claim under test
F3 TL;DR #2 / §3.6: gate-passing signals (|score|>=45, EXCELLENT/GOOD), direction-signed raw forward return, ALL:
1h -0.007 [-0.029,+0.017], 4h -0.056 [-0.126,+0.035], 1d -0.19 [-0.45,+0.08], 3d -0.35 [-0.91,+0.20]; upper CI below
~0.20% at 1h/4h/1d; "no market has a positive point estimate above its own cost"; best cell US 4h +0.134 [+0.003,+0.273].

## Step 1 — re-execution (DONE)
- Copied `f3_common.py`, `f3_panel.py`, `f3_ic.py` into `di_gate/`; my `f3_common.py` copy reads the panel from `di_gate/`.
- `f3_panel.py > f3_panel.log` (26 s): `panel_hourly.parquet` md5 2f474d875783253d0b8c3b5111088d22 == original (byte-identical).
- `f3_ic.py > f3_ic.log` (23 s): `diff f3_ic.log f3_ic.orig.log` -> identical; `gate_signed_returns.csv` identical.
- => Section H numbers reproduce exactly from the shared exports + OHLCV cache.

## Step 2 — integrity probes (in progress)
### 2a. Integrity probes — `p1_integrity.py > p1_integrity.log`
- Labels: entry_quality only EXCELLENT/GOOD/FAIR/POOR (no enum-prefix variants); |score|>=45 -> direction always
  STRONG_LONG/STRONG_SHORT matching sign(score) (129,502 / 102,112, zero mismatches); |score|>=45 quality = EXCELLENT
  222,845 / GOOD 8,768 / FAIR 1 -> the quality filter is ~redundant with |score|>=45. No duplicate (symbol, ts_utc).
- ts_utc is datetime64[us, UTC]. Clock alignment: share of signals.price inside the [low,high] (+-5bp) of the 1h bar
  containing ts_utc+shift peaks at shift 0 in every market (EU 0.993, UK 0.996, US 1.000, FUT 0.950, JP 0.968, AU 0.930,
  CFD 0.994) vs 0.41-0.82 at +-1..3h. => no timezone/clock misalignment between signals and bars.
- Look-ahead: 0 rows with entry_start <= ts_utc; 1h spans exactly 1h; 4h median 4h (p99 91h, max 141h = Japanese
  Golden Week gaps, by definition "4 trading bars"); 1d median 24h, max 72h (weekends), 1% <= 2h (holiday edge cases).
- Bars: no duplicate/non-monotonic 1h timestamps, no non-positive/NaN OHLC in 2026-04-20..06-05 for 334 symbols checked.
- Extreme gate-row returns: CTEV (+-40-98%), FSLY -41% (05-06), DDOG +31% (05-06): earnings-type real moves; F3 uses
  1/99 winsorized means; unwinsorized changes nothing material (below).
- Survivorship: 4 symbols lost (BEZ.L, LC, ROG.SW, SDR.L) = 235 gate signal-hours (~1.2% of 20,054). Immaterial.
- Dedupe: 20,054 gate panel rows -> 16,367 after (symbol, entry bar) + Yahoo-ticker dedupe; 8 micro/full futures pairs.
- US first-1h-bar OPEN vs official 1d open (raw): median 0 bp, 78% within 5 bp; stale (== prior close) 0.8%
  (`p4_open_check.py`). Entry prices are real opening prints.

### 2b. Alternative specifications — `p2_altspecs.py > p2_altspecs.log` (CSV `p2_altspecs.csv`)
ALL markets, gate-passing, both directions, signed raw % [day-block CI]:
| spec | 1h | 4h | 1d | 3d |
|---|---|---|---|---|
| S0 replica | -0.007 [-0.029,+0.017] | -0.056 [-0.126,+0.035] | -0.191 [-0.452,+0.078] | -0.345 [-0.913,+0.202] |
| S1 unwinsorized | -0.009 [..,+0.021] | -0.060 [..,+0.046] | -0.233 [..,+0.080] | -0.422 |
| S2 drop futures roll spans | -0.007 | -0.059 [..,+0.026] | -0.184 [..,+0.093] | -0.354 |
| S3 market open at signal (delay<=1h) | -0.007 | -0.068 [..,+0.021] | -0.230 [..,+0.047] | -0.353 |
| S4 entry at signals.price (live tick) | -0.025 [..,+0.004] | -0.091 [..,+0.002] | -0.243 [..,+0.049] | -0.375 |
| S5 all hourly samples, L=k+1 | — | — | -0.231 [-0.388,-0.032] | -0.459 [..,+0.005] |
| S7a |score|>=40 (MAX gate) | -0.009 | -0.061 | -0.131 [..,+0.126] | -0.249 |
| S7b |score|>=60 | -0.010 | -0.089 | -0.256 | -0.513 |
| S8 equal weight per day | +0.008 [..,+0.042] | +0.018 [..,+0.107] | -0.122 [..,+0.148] | -0.158 [..,+0.364] |
Symbol-cluster bootstrap CIs are narrower than the day-block ones. => The ALL "upper CI < ~0.20% at 1h/4h/1d" holds
under every spec (max upper bound 0.148). Live-tick entry (what the paper bot filled at) is slightly WORSE than F3's
next-1h-open entry, so F3's measure is, if anything, optimistic.

### 2c. Literal check of "No market has a positive point estimate above its own cost" (original CSV)
Holds at 1h/4h/1d (near miss AU 1d +0.192 vs recorded 0.20). FAILS at longer horizons: EM 3d +1.193 (n=21, 3 sym),
EM 5d +1.553, US 10d +0.737 vs 0.20-0.23 cost. All are tiny-n / wide-CI cells, but the sentence needs "at 1h-1d".

### 2d. Side split (not in F3's gate table) — `p3_long_us.py > p3_long_us.log`, `p4_open_check.py`
- US gate-passing LONGS at 4h: raw **+0.466% [+0.239, +0.666]** (n 1,767, 113 sym, 20 days): CI entirely above the US
  round trip (0.20-0.23). Robust: unwinsorized +0.507; market-open only +0.396 [+0.142,+0.624]; entry at live tick
  +0.451 [+0.194,+0.686]; non-overlap phases +0.627/+0.495/+0.462/+0.239; F3's own non-overlap 4h set +0.433
  [+0.117,+0.820]; drop any ISO week +0.39..+0.58; drop top-5 symbols +0.303 [+0.120,+0.467]; drop top-10 +0.207
  [+0.045,+0.351]; drop top-3 days +0.317 [+0.134,+0.513].
- But mostly beta: all US samples long (any score) 4h +0.277% [+0.064,+0.480] (also above cost). Selection vs that
  baseline +0.189 [+0.044,+0.347] p=0.007; group-excess (entry bar x group demeaned) +0.131 [+0.004,+0.277] p=0.047.
  US shorts: raw -0.278 [-0.533,-0.058], excess +0.024 [-0.137,+0.189]; both sides excess +0.083 [-0.021,+0.195].
- Other long cells: none clears cost with CI (JP 4h +0.341 [-0.154,+0.932] n=220; ALL long 4h +0.106 [-0.035,+0.263]).
  38 long-only market x horizon cells examined (76 with shorts) -> the US 4h long cell is exploratory.

### 2e. Multiplicity and cost sensitivity — `p5_bh_cost.py > p5_bh_cost.log`
- BH over 74 side x market x horizon group-excess cells (38 long, 36 short): US 4h long +0.131 p=0.047 -> q = 0.45
  (long family) / 0.34 (all 74). The only cell with q < 0.10 is EM 4h long, NEGATIVE (-0.60%, n=44, 3 symbols).
- US long 4h raw +0.466 [+0.239,+0.666] vs cost: clears the F3 schedule cost 0.20/0.23 (lower bound +0.04/+0.01);
  vs F2's measured IB-paper all-in US RT 0.41% (F2 line 86: "US 41 [21,50]" bps) the point clears by +0.06 and the
  lower bound does NOT (-0.17). With live-tick entry (+0.451 [+0.194,+0.686]) the lower bound is under even 0.20.
- Futures: the claim's "cheapest stock RT ~0.20%" ignores futures (~0.10-0.11% realistic, F2). FUT point estimates
  are negative at every horizon (1h -0.013, 4h -0.045, 1d -0.089, 3d -0.366), so the conclusion is unaffected.

## Verdict: WEAKENED (reran = true)
- Confirmed: section H reproduces byte-for-byte; no clock/timezone misalignment, no look-ahead, clean labels, no
  duplicates, survivorship ~1.2% of signal-hours, futures rolls immaterial. The ALL gate-passing both-direction signed
  raw return has its upper 95% CI below ~0.20% at 1h/4h/1d in all 10 alternative specs (max upper 0.148). Entering at
  the logged live tick (the actual paper fill) makes it slightly worse.
- Overstated: (1) "No market has a positive point estimate above its own cost" is false at 3d/5d/10d (EM 3d +1.19,
  EM 5d +1.55, US 10d +0.74; tiny n, CIs span 0): needs "at 1h-1d". (2) Pooling both sides hides that US gate-passing
  LONGS at 4h earned +0.47% [+0.24,+0.67] raw, above the 0.20-0.23% schedule cost. That cell is mostly bull-window
  beta (all US longs +0.28%); its selection excess (+0.13%, p=0.047, BH q=0.45) is below cost and not significant
  after multiplicity, and it does not clear F2's measured 0.41% IB all-in RT at the lower bound. So it is not an
  edge in the owner's sense (beat SPY risk-adjusted), but "no tested horizon has a tradeable return above cost" is
  not true for every reasonable sub-specification.
- Repo hygiene: `git -C ".../Personal/Tradebot" status --porcelain` -> empty, exit 0 (2026-10-22 22:54 local).
