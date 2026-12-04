# verify F3_signals — "10d IC is a 3-date artifact" + "price panel passes F1 sanity check" (lens: data-integrity)

Verifier: adversarial, data-integrity lens. 2026-10-22 22:52–23:08 local. Status: COMPLETE.

**VERDICT: WEAKENED (reran = yes). Both downstream conclusions survive stronger tests, but the claim as worded is overstated.**
- Part 1 ("10d +0.17 p=0.0005 is a 3-date artifact") is CONFIRMED, more strongly than stated.
  - p = 0.0005 is the 1/B bootstrap floor. It appears in 5 of 10 phases, with both signs.
  - One of the 3 "dates" is a futures-only Sunday, and another is the partial first day.
  - With Sunday sessions folded into Monday (business-day phasing), phase 0 gives −0.009.
  - The mean xs_ic over all 10 phases is −0.077, and the overlapping L=10 run gives −0.078 [−0.17, +0.02].
  - "The only significant positive IC" is literally false: 10d phase-1 is +0.079 at p = 0.0005, and US 3d is +0.088 at p = 0.012. Both
    are of the same fragile kind.
- Part 2 holds by a stronger test, but its evidence is weak. The panel is not producing spurious gains: window-matched per-trade
  correlation is 0.95 for ≥1d holds and 0.97 for futures, and in-window entry prices sit inside their bar 95–100% of the time.
  But §E's mean-vs-mean comparison is not like-for-like, and it could not have detected a bias the size of costs.
Work dir: `recon/work/verify/F3_signals/di_ic10d_sanity/` (copies of F3's f3_common.py, f3_panel.py, f3_ic.py, f3_filters.py;
F3 originals untouched; F3 outputs copied to `orig_outputs/`).
Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>` with `PYTHONIOENCODING=utf-8`, run from the work dir.

## Claim under test
"The only 'significant' positive IC (10d, +0.17, p=0.0005) is an artifact of 3 dates. The price panel passes a sanity check
against F1: fixed-horizon returns of the entered signals are about 0, like the realized gross."
Evidence cited: f3_ic.log §C (10d pooled-excess IC by phase), §D (overlapping 10d L=10: -0.065 [-0.127,+0.005]);
f3_filters.log §E (ENTERED n=400: 1d signed raw +0.11% [-0.31,+0.45]; realized ret_gross -0.03%; F1 pooled gross -0.115%).

## Step 1 — exact re-execution (DONE, 22:52-22:55)
- Only change to the copies: `f3_common.load_panel` and `f3_filters.py` read `panel_hourly.parquet` from THIS folder
  (originals hard-code `work/F3_signals/`). `f3_filters.py` still reads F3's `skip_hourly.parquet` (SKIP rows do not
  enter §E, which depends only on trades + positions).
- `f3_panel.py > f3_panel.log` (25 s): rebuilt `panel_hourly.parquet` md5 2f474d875783253d0b8c3b5111088d22 == F3's (byte-identical).
- `f3_ic.py > f3_ic.log` (20 s) and `f3_filters.py > f3_filters.log` (17 s): both logs byte-identical (cmp) to F3's; ic_summary.csv identical.
- So every cited number reproduces exactly: §A 10d xs_ic +0.1704 [0.0711, 0.2183] p=0.0005, n_time=3, n_buckets=7;
  §C 10d phases +0.095, +0.029, -0.084, -0.057, -0.158, +0.027, -0.148, -0.177, -0.143, -0.077; §D 10d -0.0648 [-0.1274, 0.0050];
  §E 1d +0.114 [-0.308, 0.448] n=400 days=21; realized ret_gross -0.027% n=393.

## Step 2 — integrity probes (done)

### 2a. What the "3 dates" of the 10d phase-0 set actually are (`v1_dates_phase0.py > v1_dates_phase0.log`)
- The 25 "entry dates" of the daily set include **3 Sundays (05-03, 05-10, 05-17) holding only futures (20-24 rows each,
  entry = CME Sunday 22:00 UTC reopen)**, plus a partial first day (04-28: 116 US + 30 futures + 3 CFD, no EU/Asia; logging
  starts 17:22 UTC) and 05-25 (Whit/Memorial Monday: 97 EU, 1 futures, 0 US).
- Phase-0 10d = date indices 0/10/20 = **2026-04-28 (partial day), 2026-05-10 (Sunday, futures only, 24 rows), 2026-05-21**.
- The 7 buckets in the +0.1704 xs IC: 04-28 futures -0.019 (n30), 04-28 US +0.162 (n116), 05-10 futures +0.177 (n24),
  05-21 asian +0.220 (n13), 05-21 EU -0.086 (n142), **05-21 futures +0.683 (n35; 26 of 35 windows span a flagged day-boundary gap)**,
  05-21 US +0.056 (n112). Per-date mean bucket IC: 0.071 / 0.177 / 0.218.
- **p = 0.0005 is the bootstrap floor (1/B)**: with 3 dates the L=1 day bootstrap has 27 equally likely draws (10 distinct values,
  min 0.0711, max 0.2183); all are > 0 because each date's mean IC is > 0, so (bs<=0).mean()=0 -> p=max(0,1/2000). The reported
  CI [0.0711, 0.2183] is exactly the min/max of that support. A t-test on the 3 per-date means (df=2) or a sign test (3/3, p=0.25)
  gives nothing like 0.0005.
- Look-ahead: 0 of 50,964 rows have entry_start <= signal ts.
- **Design flaw (new)**: because futures-only Sundays count as "dates", "every 10th date" is only ~8-9 business days; the phase-0
  10d windows overlap (04-28 window ends 05-12; 05-10 window runs 05-10 22:00 -> 05-22 21:00; 05-21 entries start inside it).
  Same issue affects the 3d/5d phase sets. It does not rescue the 10d IC; it makes the "non-overlap" label inaccurate.

### 2b. Same metric (xs_ic) for every 10d phase + integrity variants (`v2_alt10d.py > v2_alt10d.log`, 10 s)
- F3 §C compared phases on `pooled_ex`, but the +0.17 headline is `xs_ic`. Same metric, all 10 phases:
  +0.170, +0.079, -0.098, -0.099, -0.164, -0.012, +0.044, -0.262, -0.281, -0.148 (mean -0.077; 3/10 > 0).
  **p = 0.0005 (the 1/B floor) occurs in 5 of 10 phases: phases 0 and 1 positive, phases 7, 8, 9 negative.** With 2-3 dates the day
  bootstrap returns the floor whenever all per-date means share a sign -> the "significance" is mechanical.
- Phase-0 variants (xs_ic): price-only r_10d +0.166; drop roll_span rows +0.084; drop futures +0.088; drop the 05-21 futures bucket
  +0.085; drop Sunday dates +0.169; drop 04-28 +0.210. Half of the +0.17 is the single 05-21 futures bucket (IC +0.68).
  The 26/35 roll_span flags there are expected and say nothing about rolls: 05-21 + 10 BD spans the Memorial Day weekend, and F3
  notes the flags mostly catch weekend/holiday gaps. Driver = one futures bucket on one date plus date-grid selection, not rolls.
- Overlapping daily set, all 25 dates, xs_ic at 10d with L=10 blocks: **-0.078 [-0.172, +0.023], p=0.14** (no futures -0.059; no
  Sundays -0.080; no roll-span rows -0.031; price-only -0.077). Matches F3 §D pooled_ex -0.065.
- **Business-day phasing** (Sunday CME sessions folded into Monday, 22 trade dates, every 10th): phase-0 xs_ic becomes **-0.009 (p=0.82)**;
  all 10 phases: -0.009, -0.085, -0.150, -0.147, -0.094, -0.086, -0.213, -0.046, +0.048, +0.013 (mean -0.077). The positive phase-0
  value disappears once the date grid is corrected -> it depended on which dates (incl. a futures-only Sunday) fell into phase 0.
- Dividend adjustment: 1,479 hourly rows have tr_10d - r_10d > 300 bp (EU ex-div season; max SAB.MC 1,541 bp). Checked SAB.MC 1d:
  close_raw falls -15.45% on 2026-05-27 while adjusted falls -1.09% -> a real ~EUR 0.50 special dividend, so the factor is correct.
  Price-only returns leave every 10d IC result unchanged (above).
- **Part 1 verdict: CONFIRMED (stronger than stated).** Wording nit: "the only significant positive IC" is not literally true —
  F3's own §B has US 3d xs IC +0.088 [0.017, 0.156] p=0.012 (q_BH 0.20), and 10d phase 1 xs_ic is +0.079 p=0.0005 — but all are
  small-N/bootstrap-floor artifacts of the same kind.
- Other nominal positive: US+EM 3d xs IC by start phase (`v4_level_and_us3d.py` §c): +0.088 p=0.012 (phase 0), -0.003 p=0.91 (phase 1),
  -0.052 p=0.27 (phase 2) -> also phase-fragile; it doesn't contradict "no positive IC".

### 2c. Part 2: is §E a real sanity check? (`v3_trade_window_check.py`, `v4_level_and_us3d.py`, `v5_rule_by_hold.py`; logs alongside)
**§E is not like-for-like and has little power:**
- It compares a fixed 1d return, entered at the next 1h open after the hour's last signal, with realized holds. In-window trades have
  a median hold of 6.06h, and 72.3% are held < 24h. **69 of 565 (12.2%) in-window trades had already exited at or before the panel's
  entry bar opened.**
- The CI half-width is about ±0.38 pp, so a panel bias as large as a full stock round trip (0.20–0.47%) would still "pass".
- `ret_gross_pct` excludes partial-exit legs. Note: `ret_gross_pct` equals sign*(exit/entry-1)*100 to 1e-14.
- F1's −0.115% covers all 892 trades, including the 324 pre-window ones. The in-window mean is −0.050%.
- §E signs returns by sign(score), not by the trade's direction (2.6% mismatch).

**A discriminating test: per-trade, window-matched.** It uses the same 1h source and the same `ol.load_bars(sym,'1h')` call as `f3_panel.py`, priced
at each trade's own entry_ts and exit_ts. 891 of 892 trades matched (LC has no file).
- **Price levels:** the ledger entry price (entry_price/fx_registry) lies inside the 1h bar's [low, high] ±0.2% for **94.7% (4h), 96.1% (1h)
  and 100% (5m) of in-window trades**. Pre-window it holds for only 60% (4h) and 77% (1h). All 95 out-of-range entries fall inside an
  earlier bar's range, often the previous session's close: IFX.DE 04-27 matched about 93h back, i.e. the Friday close. This is
  consistent with stale paper fills in the LEDGER, not with a panel error.
- **Returns over each trade's own window (nearest-bar-edge rule, cluster bootstrap on cluster_id):**
  - ALL: Pearson 0.83 and Spearman 0.81. Mean panel − realized is **+0.19 pp [+0.07, +0.31]**; in-window it is +0.25 [+0.10, +0.39].
  - Holds ≥ 1d: corr 0.95, gap +0.06 [−0.12, +0.22]. Futures: corr 0.97, gap −0.003 [−0.10, +0.09].
  - **For intraday holds the gap depends on the intrabar rule.** Under the bar-close rule it is −0.34 [−0.55, −0.14] at 1–4h; under
    edge it is +0.31 [+0.07, +0.58] at 4–24h; under the bar-open rule it is +0.6 to +1.8. So the 1h panel cannot pin down realized
    intraday P&L to better than about ±0.3–1 pp. That is the size of the cost hurdle.
- Reading:
  - The price SOURCE is sound. It agrees tightly with the ledger wherever intrabar timing is a small part of the return (≥1d holds,
    futures), and the levels match in-window. So "the panel is not producing spurious gains" survives a stronger test.
  - But the stated evidence (fixed-horizon ≈ 0 "like" realized ≈ 0) is weak and not like-for-like.
  - The sign of the intraday gap flips with the intrabar rule (bar-close −0.34 at 1–4h; overall not-same-bar −0.06 n.s.). So no
    direction can be claimed for intraday holds. Nothing here points to a level or sign defect in the panel; the defensible point is
    only that 1h bars cannot reconcile realized intraday P&L at cost-hurdle precision.
  - Side finding, for F1/B1 more than F3: stale ledger fills in the PRE-window period. Only the weekend cases count as evidence; the
    "earlier bar within 24 bars" test is permissive, and k=1 can match by chance. Those cases: IFX.DE and SPM.MI on 04-27, BMPS.MI on
    04-20 and 7267.T on 04-21, each matching the previous session 64–99h back. This affects F1's −0.115% (which includes pre-window
    trades) more than F3, which uses in-window trades only.

## Repo hygiene
`git -C ".../Personal/Tradebot" status --porcelain` -> empty (exit 0) at 2026-10-22 23:02 local.

## Commands run (all from the work dir, tradebot python -B, PYTHONIOENCODING=utf-8)
f3_panel.py > f3_panel.log ; f3_ic.py > f3_ic.log ; f3_filters.py > f3_filters.log (all byte-identical to F3) ;
v0_peek_trades.py (stdout) ; v1_dates_phase0.py > v1_dates_phase0.log ; v2_alt10d.py > v2_alt10d.log ;
v3_trade_window_check.py > v3_trade_window_check.log (writes v3_trade_window.parquet) ; v4_level_and_us3d.py > v4_level_and_us3d.log ;
v5_rule_by_hold.py > v5_rule_by_hold.log
