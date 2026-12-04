# F3_signals — did the LIVE score predict forward returns, and did the entry filters add value?

Agent: F3_signals. 2026-10-22 ~22:05–23:10 local. Status: COMPLETE (TL;DR first, details below). Rerun with longer bootstrap blocks at ~23:20.
Work dir: `recon/work/F3_signals/`. Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>` run from that folder,
with `PYTHONIOENCODING=utf-8`. Inputs: exports, the shared OHLCV cache and the read-only DB (`?mode=ro`: one SQL GROUP BY over the SKIP rows,
plus the 19-row `positions` table). No network, no repo imports, no Yahoo.

Reproduce, in order (about 2.5 min total):
1. `f3_skip_hourly.py > f3_skip_hourly.log`. One SQL GROUP BY over all 3,647,641 SKIP rows → `skip_hourly.parquet` (502,238 rows; the sum of n matches the DB SKIP total).
2. `f3_panel.py > f3_panel.log` → `panel_hourly.parquet` and `roll_flags.csv`.
3. `f3_ic.py > f3_ic.log` → `ic_summary.csv`, `ic_by_group.csv`, `gate_signed_returns.csv`.
4. `f3_filters.py > f3_filters.log` → `filters_by_group.csv`, `filters_by_category.csv`, `filters_score_bands.csv`, `filters_by_group_side.csv` and `filters_portfolio_hours.parquet`.

Helpers are in `f3_common.py`. Bootstraps use seed 12345, B = 2000 for means and B = 1000 for pooled correlations (500 for the feature tests).

## TL;DR

1. **The live score did not predict forward returns at horizons of 1h and longer, with entry at the next 1h open.** Sub-hour horizons were NOT measured. That matters: about 48% of live holds lasted under 1h (F2), and the US 5m-live symbols are evaluated here on 1h bars with up to 1h of entry delay.
   - This was the single pre-specified primary test: pooled Spearman IC between the score and the 1-day total return, demeaned by (date × market group), on non-overlapping mid-session daily samples.
   - Result: IC = **−0.037, 95% CI [−0.084, +0.013], p = 0.16**. N = 6,415 observations over 25 entry dates.
   - The within-group cross-sectional IC tells the same story: 1h −0.003, 4h −0.010, 1d −0.017 and 3d −0.017, every CI spanning 0.
   - The 1d top-minus-bottom quintile spread is −0.25% [−0.69, +0.22].
   - The excess-return sign hit rate is 47.6% [45.0, 50.6].
   - Point estimates are negative or zero at every horizon up to 3d.
2. **There is no edge above costs at any tested horizon.** For signals passing the bot's gate (|score| ≥ 45, quality GOOD or better), the direction-signed raw forward return (ALL markets) is:
   - 1h −0.007% [−0.029, +0.017], 4h −0.056% [−0.126, +0.035], 1d −0.19% [−0.45, +0.08] and 3d −0.35% [−0.91, +0.20].
   - 5d −0.71% and 10d −0.55%: descriptive only, insufficient N.
   - From F2, the round-trip cost is 0.20–0.47% per stock trade as run, and 0.20–0.45% on IBIE Tiered plus measured slippage.
   - The upper CI bound is below the cheapest stock round trip (about 0.20%) at 1h, 4h and 1d. At 3d the point estimate is negative and the CI too wide to say more.
   - **By market:**
     - No market has a positive point estimate above its own cost.
     - The best cell is US 4h at +0.134% [+0.003, +0.273], which is below the US round trip (0.20–0.23%) at its point estimate.
     - EU and UK are significantly negative at 4h before costs: −0.150% [−0.302, −0.014] and −0.139% [−0.274, −0.009].
3. **If anything, the score worked contrarian in this regime.** The direction-signed return falls as |score| rises (one sample per symbol × entry bar; day-block bootstrap with L = k+1 days):
   - |score| < 15: +0.045% at 1d;
   - |score| ≥ 65: −0.31% [−0.53, −0.06] raw and −0.22% [−0.36, −0.06] group-excess at 1d; −0.63% [−1.22, +0.03] raw at 3d.
   - Within negative scores, the 1d IC is −0.084 [−0.131, −0.038]: the most "short" names out-performed their group the next day (mean reversion).
   - This is exploratory (more than 40 tests) and covers one 4-week bull regime. Read it as "no positive edge", not as a tradeable reversal signal.
4. **The filters did not create an edge. Most of them acted as capacity rationing, which cannot be told apart from the entries.**
   - 79% of skipped gate-passing portfolio-hours (71,364 of 90,409 classified SKIPs) were "portfolio state" skips: heat, daily-loss limit, cash, correlation.
   - Used as a placebo, these were **not distinguishable** from the ENTERED signals once split by side. For longs at 1d excess: −0.13% [−0.30, +0.03] skipped vs −0.16% [−0.64, +0.28] entered. The ENTERED CI is wide (n = 280).
   - "Sector: SHORT blocked" avoided raw losses on the blocked shorts (−0.57% at 1d, −1.47% at 3d). This was market drift, though, not selection. In group-excess terms the blocked shorts did no worse than the shorts skipped for capacity at 1d: −0.10% [−0.21, +0.05] vs −0.23% [−0.37, −0.09].
   - The signal-quality skips (mostly COMMISSION_HIGH on futures, plus "choppy") did slightly worse than the placebo at 1d excess: −0.26% long and −0.38% short, against −0.13% and −0.23%, with overlapping CIs. The evidence that they removed bad trades is weak.
   - The min-score threshold shows no discontinuity: signals at 35–45 returned −0.18% at 1d and signals at 45–55 returned −0.12%.
5. **The limits are severe.**
   - The window is one 4-week regime (2026-04-28 to 05-27, a rising market).
   - Effective time N is 25 days at 1d, 8–9 periods at 3d, 5 at 5d and 2–3 at 10d. Treat 5d and 10d as **insufficient evidence**, whatever the p-value.
   - A 10d phase-0 cross-sectional IC came out at +0.17 with p = 0.0005. That comes from a bootstrap over 3 dates; the other 9 phases range from −0.18 to +0.03. It is an artifact.
   - S1, which extends the test to 2 years, is the real test of the score.

## 0. Inputs read
- `notes/00_db_schema.txt`, `01_ohlcv_manifest.md`, `02_exports_manifest.md`.
- `F2_costs.md`. It exists, so its cost figures are used and the 1% fallback is not.
- `F1_trades.md` (head), for the sanity anchor: pooled gross −0.115% per trade, CI −0.38 to +0.14.
- `verify_T1_tech_score_staleness_stats.md`.
- `signals.parquet`: 761,564 rows, 344 symbols, 2026-04-28T17:22 to 05-27T04:47. Rows by group: futures 345K / 43 symbols, european 226K / 147, cfd 81K / 10, us_stock 74K / 114 (5m), asian 33K / 27 (1h), emerging 2K / 3 (1h).
- **Components**: `SELECT components FROM signals` holds only scanner features: efficiency_ratio, atr, volume_mult, momentum_bars_count/ok, regime_ok, sector_regime_ok, the per-portfolio *_ok flags, portfolio_flags and signal_price. **The score's trend / momentum / volatility / volume / mean-reversion sub-scores are not logged, so a true sub-score decomposition was not possible.** The features were analysed instead (§3.5).
- `c_portfolio_flags`: 5 characters in CON, HYB, SMT, CVR, MAX order (`scanner.py:841-1124`, UI-level).
- Entry-pipeline check order (`entry_pipeline.py:342-484`, then 490-518, then core `entry_filters`, then `enter_position`):
  1. circuit breakers (heat), cooling, daily-loss limit, emergency halt;
  2. market closed / no live price, EOD, cooldown, correlation, VIX, cash;
  3. sector, calendar (equities only);
  4. score / quality / choppy / R:R / commission;
  5. sizing (ENTER_FAILED).

  A SKIP records only the **first** failing check. Portfolio-state checks therefore mask quality failures, so every comparison is conditioned on score and quality.

## 1. Design (pre-specified before results)

**Panel** (`f3_panel.py`)
- One row per (symbol, UTC clock hour), holding the LAST logged signal in that hour: 66,872 rows.
- Entry is the **open of the first 1h bar starting strictly after the signal timestamp** (no look-ahead).
- Exits:
  - 1h = close of the entry bar;
  - 4h = close of entry bar + 3, in trading time;
  - kd = close of the last bar that ends at or before entry + k business days, at the same clock time.
- Bars are Yahoo 1h for every symbol. **US 5m-live symbols are evaluated on 1h bars**, because there is no 5m data in the window.
- Total return = price return × (close/close_raw factor at the exit date ÷ factor at the entry date). This adds dividends during the EU ex-div season. The effect is small on average: +1.5 bp at 1d and +18 bp at 10d versus price-only.
- Never mixed with `signals.price`.
- Excluded for lack of 1h data in the window: ROG.SW, LC, BEZ.L, SDR.L. 1COV.DE has no signals.
- Panel with returns: 66,315 rows, 340 symbols.

**De-duplication** (`f3_common.load_panel`)
- One sample per (symbol, entry bar). Weekends and overnights map many hourly samples onto the same entry bar: 66,315 → 54,191.
- One sample per (Yahoo ticker, entry bar). MES/ES and the other pairs have identical bars and scores: → 50,964 rows, 332 symbols.

**Non-overlapping sets**
- 1h: all samples.
- 4h: every 4th sample per symbol (phase 0; phases 1–3 as robustness).
- 1d: one "mid-session" sample per symbol × UTC date (6,415).
- 3d / 5d / 10d: every k-th date of the daily set (all phases checked).

**Statistics**
- Excess return = return − mean(bucket × xs_group). The bucket is the entry bar for 1h/4h and the UTC date for the daily sets.
- xs_group: european (incl. UK/CH/Nordics), us_stock + 3 emerging, futures, asian, cfd. CFD (10 near-collinear indices) gets only a per-symbol time-series IC, labelled weak.
- CIs are day bootstraps: circular moving blocks with L = 1 on the non-overlap sets, and L = k days on the overlapping daily set.
- Exploratory grid: BH at q = 0.10.

**Futures rolls**
- A day-boundary gap detector (|z| > 4 versus the series' own gap distribution) flagged 221 gaps in 04-20..06-20. These are mostly ordinary **weekend and holiday gaps**, not rolls. The flags therefore cannot isolate rolls and were **not** used as a filter.
- Mitigation: rank statistics (IC) are primary; means are winsorized at 1/99% per group.
- Possible roll jumps remain in futures means. Examples: ZC/ZS/ZW +1.8–2.9% on 2026-05-18 00:00 UTC, consistent with the May→July roll; CL −5.2% on 05-26.

## 2. Effective N per horizon (non-overlap sets, `f3_ic.log` §A)

| h | n_obs | N_time (dates) | xs buckets | read as |
|---|---|---|---|---|
| 1h | 50,964 | 25 | 803 | ~25 independent days |
| 4h | 12,862 | 25 | 329 | ~25 days |
| 1d | 6,415 | 25 | 84 | 25 days (primary) |
| 3d | 2,478 | 9 | 33 | ~8 periods |
| 5d | 1,081 | 5 | 15 | **insufficient** |
| 10d | 485 | 3 | 7 | **insufficient** |

The overlapping daily set with L = k blocks gives about 25, 8.3, 5.0 and 2.5 independent periods for 1d, 3d, 5d and 10d.

## 3. Results

### 3.1 Overall (`f3_ic.log` §A; `ic_summary.csv`)

| h | xs IC [95% CI] | pooled raw IC | **pooled excess IC** [CI] | Q5−Q1 excess % [CI] | hit_ex [CI] | hit_raw vs expected |
|---|---|---|---|---|---|---|
| 1h | −0.003 [−0.022, +0.015] | −0.012 | −0.007 [−0.021, +0.008] | −0.003 [−0.03, +0.02] | 0.495 [0.486, 0.502] | 0.485 vs 0.501 |
| 4h | −0.010 [−0.048, +0.026] | −0.025 | −0.016 [−0.047, +0.012] | −0.04 [−0.17, +0.10] | 0.483 [0.465, 0.501] | 0.487 vs 0.501 |
| **1d** | −0.017 [−0.085, +0.056] | −0.040 | **−0.037 [−0.084, +0.013], p = 0.16** | −0.25 [−0.69, +0.22] | 0.476 [0.450, 0.506] | 0.485 vs 0.505 |
| 3d | −0.017 [−0.12, +0.09] | −0.031 | −0.019 [−0.077, +0.049] | −0.06 [−0.99, +0.83] | 0.488 | 0.500 vs 0.513 |
| 5d | +0.040 [−0.18, +0.21] | +0.011 | +0.035 [−0.056, +0.123] | +0.49 [−1.67, +2.54] | 0.494 | 0.535 vs 0.511 |
| 10d | +0.170 [0.071, 0.218] (3 dates!) | +0.071 | +0.095 [0.062, 0.147] (3 dates!) | +3.2 | 0.560 | 0.585 vs 0.533 |

- **Phase robustness** (pooled excess IC per start phase, §C):
  - 4h: −0.016, −0.027, −0.020, −0.017 (consistently ≤ 0);
  - 3d: −0.019, −0.084, −0.036;
  - 5d: +0.035, −0.125, −0.095, −0.054, −0.134;
  - **10d: +0.095, +0.029, −0.084, −0.057, −0.158, +0.027, −0.148, −0.177, −0.143, −0.077.** The phase-0 +0.095/+0.17 is an outlier, so the 10d "significance" is an artifact of 3 dates.
- **Overlapping daily set** with L = k (§D), pooled excess IC:
  - 1d −0.037 [−0.084, +0.013];
  - 3d −0.040 [−0.103, +0.025];
  - 5d −0.075 [−0.145, +0.002];
  - 10d −0.065 [−0.127, +0.005].

### 3.2 By market group (`ic_by_group.csv`; 17 cross-sectional IC tests, BH)

| group | 1h xs IC | 4h xs IC | 1d xs IC [CI] | 3d xs IC [CI] |
|---|---|---|---|---|
| european (144 sym) | −0.008 | −0.039 | −0.039 [−0.12, +0.04] | −0.097 [−0.20, −0.01], p = 0.033, q_BH = 0.28 |
| us_stock + EM (116) | +0.003 | +0.015 | −0.044 [−0.12, +0.04] | +0.088 [+0.02, +0.16], p = 0.012, q_BH = 0.20 |
| futures (35 tickers) | +0.005 | −0.012 | −0.047 [−0.17, +0.09] | −0.073 [−0.30, +0.16] |
| asian (27) | −0.034 | +0.138 [−0.02, +0.27] | +0.072 [−0.11, +0.25] | +0.023 |
| cfd (10, time-series IC, weak) | +0.018 | −0.035 | +0.126 | +0.148 |

- No group survives BH (minimum q = 0.20).
- EU and US have opposite signs at 3d. That pattern is what noise looks like.

### 3.3 By direction (§F)
- Pooled excess IC within score > 0: 1h −0.005, 4h +0.003, 1d +0.027 [−0.032, +0.092], 3d −0.015.
- Within score < 0: 1h −0.024 [−0.045, −0.001], 4h −0.033 [−0.069, +0.002], **1d −0.084 [−0.131, −0.038]**, 3d −0.048 [−0.12, +0.04].
  - The most negative scores were followed by relative out-performance (mean reversion), i.e. short signals were contrarian-wrong.
- Mean direction-signed 1d return by label, raw / group-excess:
  - STRONG_LONG +0.21% / −0.00%;
  - LONG +0.37% / +0.05%;
  - SHORT −0.38% / −0.05%;
  - STRONG_SHORT −0.54% / **−0.24%**.
  - The raw long/short asymmetry is beta: SPY rose about 8% over the window.

### 3.4 Score bins (§E) and |score| bands (`filters_score_bands.csv`)
- On the 1d non-overlap set, group-excess by score bin:
  - ≤ −60: +0.33% (i.e. shorts lost);
  - −15..15: −0.16%;
  - 45–60: −0.09%;
  - ≥ 60: +0.01%.
  - The bins are non-monotonic: no ordering.
- By |score| band, direction-signed 1d raw [CI]:
  - [0,15) +0.045 [−0.01, +0.10];
  - [15,25) −0.02; [25,35) −0.04; [35,45) −0.18 [−0.37, +0.01];
  - [45,55) −0.12 [−0.27, +0.06]; [55,65) −0.16;
  - [65,100] −0.31 [−0.53, −0.06] (excess −0.22 [−0.36, −0.06]). CIs are day-block bootstraps with L = k+1 days (rerun).
- At 3d: [65,100] −0.63% [−1.22, +0.03]. At 5d: −1.16% (descriptive only, insufficient N).
- Stronger signals did **worse**.
- The non-overlap feature test |score| vs signed excess gives 1d −0.030 [−0.079, +0.013] and 3d −0.046 [−0.126, +0.018]: same sign, not significant.

### 3.5 Scanner features (score components are not logged) (§G, |score| ≥ 15, Spearman vs direction-signed excess)

| Feature | 4h | 1d | 3d |
|---|---|---|---|
| efficiency_ratio | −0.001 | −0.004 | +0.058 [+0.018, +0.095] (1 of 15 numeric tests; isolated) |
| volume_mult | −0.015 | −0.007 | −0.033 |
| momentum_bars_count | +0.003 | −0.014 | −0.035 |
| ATR/price | −0.016 | +0.005 | −0.071 [−0.137, +0.002] |

- Flag differences, True−False in signed excess %, at 1d (no CIs computed; descriptive only):
  - regime_ok −0.06;
  - sector_regime_ok +0.17;
  - momentum_ok −0.10.
- At 3d: −0.32, −0.10 and −0.61.
- None of the features carries a consistent signal.

### 3.6 Cost hurdle (`gate_signed_returns.csv`; costs from `F2_costs.md`)

Costs (round trip, % of notional), as recorded in the paper ledger and for IBIE Tiered plus about 0.10% measured IB-paper slippage:

| Market | Recorded | IBIE Tiered + slippage |
|---|---|---|
| EU | 0.47 | 0.24 |
| UK | 1.18 | 0.30 (+0.5% SDRT on UK-incorporated buys) |
| CH | 0.47 | 0.35 |
| Nordics | 0.74 | 0.35 |
| US | 0.23 | 0.20 |
| JP/AU | 0.20 | 0.45 |
| Futures | 0.02 | 0.11 |

F2's measured IB-paper all-in round trips are higher still: EU 1.25%, US 0.41%, UK 0.96%, futures 0.10%.

Gate-passing (|score| ≥ 45 and GOOD or better), direction-signed **raw** return (%) [95% CI].

Block lengths: L = 1 day at 1h, L = 2 days at 4h (rerun), L = k days at kd on the daily set. The 5d column is descriptive (insufficient N).

| market | n (sym, days) | 1h | 4h | 1d | 3d | 5d |
|---|---|---|---|---|---|---|
| ALL | 16,367 hourly / 1,895 daily (316 sym, 25 d) | −0.007 [−0.029, +0.017] | −0.056 [−0.126, +0.035] | −0.191 [−0.452, +0.078] | −0.345 [−0.913, +0.202] | −0.714 [−1.423, +0.033] |
| EU | 5,949 / 773 (95 sym) | −0.031 | −0.150 [−0.302, −0.014] | −0.276 [−0.79, +0.13] | −0.448 | −0.971 [−1.57, −0.35] |
| UK | 1,616 / 201 | −0.026 | −0.139 [−0.274, −0.009] | −0.247 | −0.726 [−1.50, −0.21] | −1.668 [−2.73, −0.64] |
| US | 3,192 / 356 | +0.060 [−0.025, +0.139] | +0.134 [+0.003, +0.273] | −0.174 | −0.128 | −0.085 |
| FUT | 3,816 / 282 | −0.013 | −0.045 | −0.089 | −0.366 | −0.684 |
| JP / AU / CH / NORD / EM | small n (21–469) | ~0 | mixed, wide | wide | wide | wide |

- Group-excess versions are in the CSV. ALL at 1d is −0.151% [−0.329, +0.045]; at 5d it is −0.584% [−1.116, −0.028].
- **Verdict: at no horizon is the tradeable signed return above cost.**
  - The best cell is US 4h at +0.134% [+0.003, +0.273]. It is below the US round trip (0.20–0.23%) at its point estimate, although the upper bound is not.
  - EU and UK are significantly negative at 4h before costs. Their 5d values are descriptive.

## 4. Filter value (`f3_filters.log`)

**Method**
- Portfolio × symbol × hour.
- Outcome:
  - ENTERED: a DB trade in the window, or one of the 19 positions open at shutdown, with entry in that hour. That gives 584 portfolio-hours; 584 of 587 entries matched a panel hour. The entry direction equals the sign of the hour's score in 97.4% of cases.
  - Otherwise holding (lowercase flag), or the dominant SKIP category that hour, grouped as:
    - (a) signal-quality: Score / Quality / Choppy / R:R / COMMISSION_HIGH / blacklist / excluded;
    - (b) market gate: Sector / Calendar / EOD;
    - (c) portfolio state: heat, daily loss, cash, correlation, max positions, cooling, halt, futures sizing;
    - (d) operational: market closed, no live price, ENTER_FAILED.
- Only gate-passing signals (|score| ≥ 45, EXCELLENT or GOOD) are compared, collapsed to one row per (symbol, entry bar, outcome).
- Each is measured on the same fixed-horizon direction-signed forward return.

Rerun with L = k+1-day blocks. The 5d column is descriptive only (insufficient N).

| Gate-passing outcome | n | long share | 1d raw [CI] | 1d excess [CI] | 5d excess (descr.) |
|---|---|---|---|---|---|
| ENTERED | 317 (118 sym, 21 d) | 0.88 | +0.10 [−0.32, +0.47] | −0.25 [−0.64, +0.11] | −1.18 |
| (c) portfolio state (placebo) | 16,481 | 0.52 | −0.22 [−0.39, −0.01] | −0.18 [−0.29, −0.04] | −0.74 |
| (b) market gate | 4,441 | 0.26 | −0.33 [−0.52, −0.11] | −0.06 [−0.15, +0.06] | −0.28 |
| (a) signal quality | 1,317 | 0.60 | −0.17 [−0.42, +0.08] | −0.31 [−0.53, −0.12] | −1.05 |
| (d) operational | 1,743 | 0.72 | +0.05 | −0.09 | −0.57 |

**Split by side** (`filters_by_group_side.csv`, 1d excess)

| Group | Long | Short |
|---|---|---|
| ENTERED | −0.16 [−0.64, +0.28] | −0.90 [−1.81, −0.21] (n = 37) |
| (c) placebo | −0.13 [−0.30, +0.03] | −0.23 [−0.37, −0.09] |
| (b) gate | +0.06 | −0.10 [−0.21, +0.05] |
| (a) quality | −0.26 [−0.59, +0.09] | −0.38 [−0.62, −0.21] |

**Reading**
1. **The placebo cannot be told apart from the entries.** Capacity-skipped signals are not distinguishable from ENTERED once the side is matched, although the ENTERED CIs are wide (±0.45 at 1d). There is no sign of comparison bias. The ~79% of classified skips due to portfolio state (heat 12.2K, daily loss 6.1K, correlation 6.5K and cash 5.8K unique gate-passing rows) behaved like random rationing.
2. **Sector: SHORT blocked** (3,252 rows; 98% shorts):
   - Raw signed return −0.57% at 1d and −1.47% at 3d, so in raw P&L the block avoided losses.
   - In group-excess terms it was −0.10% at 1d, no worse than unblocked shorts (−0.23%).
   - So the gate "worked" only because shorting lost in a rising market, not by picking worse shorts.
3. **COMMISSION_HIGH** (612 + 394 rows):
   - Almost all on futures (678 of 711 unique; 20 symbols).
   - The skipped futures signals returned −0.28% at 1d and −0.66% at 5d raw (signed) → removed losers in this window. EU had only 33.
4. **Choppy** (99 rows): −0.40% excess at 4h. Small n.
5. **Calendar: Opening volatility** (264 rows): +0.71% at 1d and +3.3% at 5d raw; 88% longs. This mostly reflects beta.
6. **FOMC** (310 rows, 2 days) and **Friday**: descriptive only.
7. **Score threshold**: no discontinuity at 45 (1d raw: 35–45 −0.18 vs 45–55 −0.12; excess −0.15 vs −0.11).
   - The score gate selects signals that are no better than those just below it.
   - The quality gate (FAIR < GOOD) is essentially the same score cut.
8. **Sanity check vs F1**:
   - ENTERED signals (all scores, one per cluster/hour, n = 400) give signed raw forward returns of 4h +0.14% [−0.11, +0.34] and 1d +0.11% [−0.31, +0.45].
   - The realized ret_gross_pct of the same trades is −0.03%; F1's pooled gross is −0.115% [−0.38, +0.14].
   - These are consistent (both ≈ 0), so the price panel is not producing spurious gains.
   - The 5d +0.98% (descriptive) is beta: 88% long in a rising market. Group-excess at 5d is −1.18%.

**Bottom line on filters**: they did not remove good trades and did not create an edge.
- Most skips were capacity rationing, with value close to zero.
- The market gates' raw "value" is the bull-market drift: they blocked shorts.
- The signal-quality filters (COMMISSION_HIGH / choppy) removed somewhat worse signals, but the n is small and it is concentrated in futures.
- With or without filters, the signals the bot could trade had ≤ 0 expected signed return before costs.

## 5. Limits (read before using any number)
- **One regime.** 2026-04-28 to 05-27 is about 21 trading days in a rising market (SPY about +8%). Only 25 entry dates in total. 5d/10d have 5/3 independent periods: **insufficient evidence**. S1 (2-year replay) is the real test.
- **Score timing.** The panel uses the last logged score in each hour. 4h scores are frozen up to about 4h, and the score includes the forming bar (T1/B1). Entry is at the next 1h open after the log time, so there is no look-ahead, but entry is up to 1h later than live. Median entry delay is 0.18h (p90 17.6h, overnight).
- **Bars.** US 5m-live symbols are evaluated on 1h bars. CFDs use cash-index proxies. Futures use Yahoo continuous front-month series: possible roll jumps were mitigated by ranks and winsorization, not removed (§1). 4 symbols were dropped for no data.
- **Exploratory multiplicity.** About 17 group cross-sectional IC tests, 10 direction tests, 15 numeric and 9 flag feature tests, about 60 gate-by-market cells and 20+ filter categories. Only the primary 1d test is confirmatory, and it is null.
- **Non-independence.** The 5 portfolios share one scanner. Filter outcome rows were collapsed to one per (symbol, entry bar, outcome) but still overlap in time. CIs are day-block bootstraps; cross-sectional correlation within a day is kept inside blocks.
- **"no_decision"** (4,236 gate-passing rows on only 11 days): hours with neither a SKIP, an entry nor a holding. Cause not investigated, and excluded from the conclusions.
- **Sub-hour horizons were not tested.** Entry is at the next 1h open, and 5m-live US symbols are on 1h bars. About 48% of live holds were under 1h (F2), so any sub-hour edge (or the lack of one) is outside this test.
- **Bootstrap block lengths.** Non-overlap sets use L = 1 over sampled dates. Hourly-panel filter and band tables were rerun with L = k+1 days (4h: L = 2). The gate table uses L = 2 days at 4h. The rerun changed CIs by at most a few bp, and no conclusion changed.

## 6. Repo hygiene
`git -C "C:/Users/user/OneDrive/Dokumente/13_Claude.ai/Personal/Tradebot" status --porcelain` → empty output (exit 0) at 2026-10-22 ~23:10 local. The scripts never imported repo code and opened the DB only read-only.
