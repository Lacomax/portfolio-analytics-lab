# verify_B1_fidelity_costs — adversarial check of B1 cost-model claim (data-integrity lens)

Claim: Feb validation (and paper estimator until 2026-04-29) priced EU/UK equities with US IBKR tier
($0.005/sh, $1 min, 1bp spread, 1bp slippage). Real IB EU $18.04/RT vs $2.24 paper (8.04x). EU largest
live loss bucket: 337 trades, gross -2,214, fees 2,902, net -5,116. Total fees $4,229 = 108% of gross loss;
staged objective ignored fees entirely.

Scripts copied to: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/

## Step 1: re-run (as cited)
- `python -I q_live_trades.py` -> 892 trades, entry 2026-04-15T05:37 .. exit 2026-05-27T04:10; gross -3,903.9,
  fees 4,228.9, net -8,132.8. fees/|gross| = 108.3%. REPRODUCED.
- `python -I q_by_timeframe.py` -> EUROPEAN_STOCK 4h: n=337 gross -2,214.1 fees 2,901.9 net -5,115.9 (largest
  loss bucket; next US_STOCK 5m -1,276.6, ASIAN 1h -1,109.3). REPRODUCED.

## Step 2: code path (Feb validation + paper estimator)
- Feb blob of src/core/commission.py (a0cc613 == 1275910 == d2545169; extracted with `git cat-file -p d2545169...` to
  work/verify/B1_fidelity/git_blobs/commission_feb_a0cc613.py): CommissionSchedule has only crypto/stocks/leveraged_etfs;
  calculate_commission routes every non-futures/forex/CFD/crypto/leveraged symbol to `schedule.stocks`
  ($0.005/sh, $1 min, 1% cap, 1bp spread, 1bp slippage + quadratic size term). CONFIRMED.
- Feb backtests use it: cpcv_parameter_optimizer `_COMMISSION_SCHEDULE = CommissionSchedule.from_production()` (l.158);
  unified_engine `calculate_commission(shares, entry_price, symbol)` (default schedule; l.809, 525, 606) on USD-converted
  prices (fx_rate, l.688). STAGED_MARKETS includes "european"; CPCV universe includes validated_europe_4h. CONFIRMED.
- Old config (git show 8b49cc7^:config.yaml l.528-549): stocks tier as stated. CONFIRMED. (`git show 8b49cc7^:src/core/commission.py`
  fails: loose object ff11f09 unreadable on OneDrive, "mmap failed"/Errno 22; used the Feb blob instead.)
- Data: EU paper-estimate rows are reproduced to <$0.05 by the commission model with the tier in force:
  122 rows with both legs before 2026-04-29T21:58Z match the US tier, 112 rows after match the EU tier, 6 straddle
  [v_fx_correct.py]. EU fee/trade by entry day: ~$2.5-3.7 through 04-28, $5.39 on 04-29, $13.5-17.4 from 04-30
  [v_eu_split.py]. Paper estimator switch CONFIRMED in data.
- Staged objective (a0cc613 unified_engine._compute_metrics l.292-305; cpcv_multi_portfolio run_staged_cpcv l.1225-1249):
  Sharpe = mean/std of Trade.pnl_pct = Position.get_pnl_pct = price-only return; selection by avg Sharpe (min trades).
  net_pnl computed but unused for selection. CONFIRMED with nuance: fees still change the simulated trade set via
  cooldown (net_pnl < -cooldown_loss_min_usd, l.665), daily-loss/DD breakers on net P&L (l.848-862) and cash debits.

## Step 3: data-integrity findings
### 3a. The "$18.04 vs $2.24 (8.04x)" is reproduced EXACTLY from DB but is a currency-unit artifact
- [v_ib_vs_paper.py] CARVER EU trades closed before 2026-04-29T21:58Z with both IB commissions in trades.ib_execution:
  n=23, paper mean $2.24, IB mean $18.04, ratio 8.04x, mean notional $929 = the commit-message numbers exactly.
- But IB median is $6.48 (= EUR 3/side x registry 1.08). 3 AUTO.OL trades carry 49+49 = "98" per RT = 70.9% of the
  23-trade IB total. ib_executor.py l.325-331/751-757 multiplies IB's contract-currency commission by
  symbol_registry.get_fx_rate(symbol); registry fallback_fx_rate is 1.0 for NOK (.OL), SEK (.ST) and EUR on .HE/.AT/.LS,
  and 0.0127 (pence rate) for .L. Internal consistency: .DE 3.24 = EUR3x1.08; .HE/.AT 3.00 = EUR3x1.0; .SW 5.60 = CHF5x1.12;
  .L 0.04 = GBP3x0.0127; .OL/.ST 49 = NOK/SEK 49 x 1.0. So "49" is NOK, not USD.
- Unit-corrected (EUR/GBP/CHF from 6E/6B/6S=F on trade date; NOK 1/9.5365, SEK 1/9.309 = bot's last cached FX 2026-03-20):
  IB commission mean $7.83/RT (median 7.04; iid bootstrap 95% CI 7.17-8.72) -> 3.3x paper on true notional
  ($2.39), 3.5x vs recorded paper $2.24. Excluding .OL rows: recorded mean $6.04 (n=20) = 2.7x.
- All-in (commission + IB fill slippage vs paper price, FX-free bps) for the same 23 trades: mean $14.79/RT
  (median 11.49; iid bootstrap CI 9.18-20.85) [v_audit_allin.py]; entry slippage mean 89.7 bps (median 35.8), partly
  stale paper prices (e.g. IFX.DE paper 56.30 on two days, fill 59.66). So the real EU cost gap IS several-x, but the
  8.04x commission ratio is not a valid measurement and the gap is mostly fills, not commissions. n=23, one portfolio, 2 weeks.
### 3b. EU bucket 337 / -2,214 / 2,902 / -5,116: reproduced, but in mixed units and mixed fee bases
- [v_price_units.py] DB entry_price / native Yahoo close: .OL 1.006, .ST 0.991 (NOK/SEK booked as USD), .HE 0.994,
  .AT 1.009, .LS 1.007 (EUR at 1.0), .DE/.PA/.MI/.MC/.AS ~1.08 (stale EUR rate; true window mean 1.171), .L 0.0127
  (true 0.0135), .SW 1.129 (true 1.28). 91/337 EU rows carry wrong USD magnitudes (all 91 FX-mislabelled trades are EU).
- Fee column mixes: US-tier paper (pre-cut), EU-tier paper (post-cut), and real IB commissions (CARVER, after the
  _resolve_recorded_commissions change) that inherit the unit errors (VAR.OL/ABB.ST "98", UK "0.08").
- Corrected [v_fx_correct.py 1.0]: EU gross -1,661 (single FX per trade) / -1,949 (date FX incl. FX P&L), fees 2,826,
  net -4,487 / -4,775. Still the largest loss bucket (US -1,276, ASIAN -1,181). Consistent-tier counterfactual on
  true notional: all-US-tier fees 963 -> net -2,912 (still largest); all-EU-tier fees 5,110 -> net -7,059.
- Partial legs missing from trades (P2): EU 52 legs, est. gross +868 (45 unvalidated). With them EU gross ~-1,346
  (recorded units). EU stays the largest loss bucket in every variant.
### 3c. "Fees $4,229 = 108% of gross loss"
- Arithmetic reproduced on the full-close ledger (4,228.9 / 3,903.9). Unit-corrected: 112% (date FX) / 122% (single FX).
  With the unvalidated partial-leg estimate (+1,736 gross, commissions excluded) the ratio would be ~195%+.
  Qualitative statement (fees exceeded the gross loss) is robust; the 108% figure is variant-specific.
- "Live" fees are mostly paper estimates (my reconstruction: 622 rows exact paper model, 81 real-IB, 189 unexplained).

### 3d. Like-for-like and robustness (v_audit_allin.py after v_fx_correct.py 1.0; outputs *.out in the work dir)
- Paper $2.24 already includes 1bp spread + 1bp slippage + quadratic term, so commission-only 3.3x is NOT like-for-like.
  IB all-in (unit-corrected commission + fill slippage vs paper price) vs paper all-in on true notional ($2.39):
  mean 6.18x, median-based 4.80x, iid bootstrap CI 3.84-8.71x. Dropping 6 rows with |entry slippage| > 200 bps
  (stale paper prices, e.g. IFX.DE): n=17, all-in mean $7.50 / median $9.20 -> 3.1x.
- 11/23 audit rows: IB fill_shares ~2x paper shares = final-close row holds remaining shares after CARVER partials
  (commission is min-bound, so irrelevant to commissions; slippage $ computed on paper notional).
- NOK/SEK FX +-10%: commission ratio 3.22-3.33x; EU net (single FX) -4,475..-4,498; negligible.
- Fee-basis reconstruction: 622 rows exact paper model, 77 real both legs, 4 real entry + paper exit, 189 unexplained
  (fallback = recorded fee x FX factor; EU share $409.5 recorded).
- Commit message's US 1.14x did not reproduce from this DB (pre-cut US n=21: paper 2.36 vs IB 2.08 = 0.88x); different sample.

## Verdict: WEAKENED
Holds: US tier in Feb validation + paper estimator until the 04-29 commit (code + exact data reproduction); EU largest
loss bucket in every variant; fees > gross loss in every variant; staged objective = gross Sharpe (fees only indirect).
Fails as stated: "$18.04 vs $2.24 (8.04x)" is a unit artifact (NOK 49 booked as $49 = 71% of the IB total); corrected
commission 3.3x, all-in 4.8-6.2x (CI 3.8-8.7x) driven by fills/stale prices. Bucket and total magnitudes are in mixed
units and mixed fee bases (EU net -4,487..-4,775 corrected vs -5,116; fees/gross 112-122% vs 108%).
Root cause (code): ib_executor converts IB commissions with symbol_registry.get_fx_rate -> registry 1.0 for NOK/SEK and
EUR on .HE/.AT/.LS, 0.0127 (pence) for GBP commissions -> every recorded "real IB" fee on those exchanges is wrong
(UK ~100x too small, NOK/SEK ~10x too large), incl. CARVER post-04-30 recorded fees.
git status --porcelain (repo): empty.
