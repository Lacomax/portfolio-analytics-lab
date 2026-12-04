# Verify R1_reddit cost-stack / Carver speed-limit claim (adversarial, statistics lens)

Agent: verifier for R1_reddit claim "IBKR schedule caps viable turnover at Tradebot ticket size". Started 2026-10-22.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R1_reddit/

## 1. Re-run (exact reproduction)
- Copied work/R1_reddit/eu_cost_stack.py + fees_by_market.py into work/verify/R1_reddit/ (unchanged copies).
- Ran: "C:/Users/user/anaconda3/python.exe" -I eu_cost_stack.py > rerun_2000.txt ; same with arg 1234 > rerun_1234.txt
- diff vs work/R1_reddit/eu_cost_stack_output.txt: IDENTICAL. 0.22/0.66/1.10% at $2,000; 0.31/1.07/1.48% at $1,234;
  best EU + 0.10% spread = 0.0163 SR units per round trip; 8.0 RT/yr at 0.13, 6.1 at 0.10. Arithmetic is correct.

## 2. Unit of Carver's 0.01 cap (decisive for the "above the cap" clause)
- qoppac 2023-01 ("scream if you want to go faster"): "measure trading costs per instruments as the cost per trade in SR
  units"; "my current global maximum for instrument costs, which is 0.01 SR units"; alt "log cost of -5, or 0.007 SR cost
  units"; "my 'cheap enough to trade' bar of 0.01 SR units may be set a little aggressively".
- qoppac 2023-02: "Annual cost, SR units = (forecast turnover + rolls per year) * cost per trade"; speed limit "0.13 or
  0.10 SR annual units".
- Carver's own code (pysystemtrade, raw GitHub, fetched 2026-10-22):
  systems/accounts/account_costs.py get_SR_holding_cost_only: `hold_turnovers = self.get_rolls_per_year(...) * 2.0`
  with comment "## Assumes no benefit from spread trades i.e. do two separate trades" -> a roll (close+open) = 2 trades,
  so a "trade" is ONE transaction (one side). sysobjects/instruments.py calculate_sr_cost = (slippage + commission for
  1 block) / annual stdev; docs/backtesting.md: slippage = "Half the bid-ask spread ...".
- => Carver's 0.01 SR cap is per ONE-SIDED trade (half spread + one commission). R1 compares a ROUND-TRIP cost
  (0.0163, full 0.10% spread + 2 commissions + 2 FX) to it: factor-2 unit mismatch. Per side: 0.0082 < 0.01 (but > 0.007).
- Speed-limit RT/yr numbers are unit-consistent: 0.13 / (2 x 0.0082) = 8.0 RT/yr. That part stands.

## 3. Alternative specifications (in progress)
- Production confirmation: pysystemtrade sysproduction/reporting/data/constants.py `MAX_SR_COST = 0.01`;
  duplicate_remove_markets.py reports it as "SR cost per trade > %.3f" (same per-trade SR cost function). So the
  0.01 "too expensive" bar is per one-sided trade in Carver's own code.

Script: work/verify/R1_reddit/cost_sensitivity.py  ->  cost_sensitivity_output.txt (+ cost_sensitivity_trades.parquet)
Run: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I cost_sensitivity.py
Inputs: recon/data/exports/trades.parquet, exports/partial_legs.parquet, ohlcv/1d/<sym>.parquet (read-only).
ASSUMED cross rates for 38 non-EUR rows (NOK 11.6, SEK 11.0, CHF 0.94 per EUR): no FX series in shared data.

### 3a. Ticket size (effective N = 202 signal clusters for 288 EU ex-UK trades; cluster bootstrap 4,000 reps)
- R1's $1,234 = median notional_usd_true over only 197/288 rows (91 rows NaN: .AT/.HE/.LS/.OL/.ST with wrong registry
  FX) and uses FINAL-row shares (46 trades had partial exits) and static FX 1.08, then converted back at 1.1548
  -> EUR 1,069 in the script.
- Corrected ENTRY ticket (final shares + partial legs, local price, all 288): median EUR 1,190, 95% CI 1,119-1,243
  (USD ~1,374 at 1.1548); EUR venues only EUR 1,231 [1,188-1,303]. R1's EUR 1,069 is below the CI (~10% low).
  Effect: best-EU RT 0.31% -> ~0.28% (Tiered+auto-FX) at EUR 1,190. Small.
- Tail: NOK/SEK rows have median tickets EUR 124 / 84 (registry-FX bug sized them in local units as if USD) ->
  mean per-trade RT cost ~2x the median (0.74% vs 0.38% best+0.10 spread). Strengthens "costs bite", not weakens.

### 3b. Volatility (claim assumes 25%)
- 1y realized vol (252 daily bars ending 2026-04-14) of the 56 EU names traded, trade-weighted: median 32.2%
  [cluster-boot CI 30.4-34.7%], P25 25.6%, P75 42.5%; 60d pre-entry vol median 39.9%. 25% is ~P25 -> R1 overstates
  SR cost per trade by ~1.3x for the typical trade. Non-positive prices exist only pre-2001 (BMPS/UCG/SPM .MI),
  outside every window. Autocorrelation only enters via vol; 1y SE ~4.5% relative -> immaterial.

### 3c. Spec grid (per-trade ticket x per-symbol vol; full table in cost_sensitivity_output.txt)
| spec (Tiered unless noted, no FTT) | med RT% | med SR/RT (R1 conv) | med SR/side (Carver) | % trades side>0.01 | max RT/yr @0.13 / @0.10 |
|---|---|---|---|---|---|
| USD base + auto-FX, spread 0.10% (R1 "best") | 0.384 | 0.0138 | 0.0069 | 23% | 9.4 / 7.2 |
| EUR base (no FX), spread 0.10% | 0.324 | 0.0117 | 0.0059 | 20% | 11.1 / 8.5 |
| EUR base, spread 0.03% (loosest) | 0.254 | 0.0092 | 0.0046 | 17% | 14.2 / 10.9 |
| EUR base, spread 0.10%, + FR/IT/ES FTT on buys | 0.409 | 0.0137 | 0.0068 | 34% | 9.5 / 7.3 |
| Fixed SMART, EUR base, spread 0.10% | 0.604 | 0.0218 | 0.0109 | 59% | 6.0 / 4.6 |
- R1 point spec under Carver's convention: 0.408% RT / 25% vol = 0.0163 per RT = 0.0082 per one-sided trade ->
  BELOW 0.01 (above Carver's tentative 0.007). Crossover vol for per-side 0.01: 20%. => "above the 0.01 cap" clause
  is refuted (unit mismatch), "6-8 RT/yr" is unit-consistent but conservative (7-11 for best setups at actual vol;
  ~4-6 on Fixed; up to ~14 with 0.03% spreads).

### 3d. Actual turnover (robustness of the headline)
- EU ex-UK mean holding 26.0 h (median 19.1 h) -> 8760/mean = 336 round trips/yr per unit of average open position;
  cluster-boot 95% CI 283-404 (202 clusters). Loosest allowed in the grid = 14.2 RT/yr -> actual is 23.7x
  (CI 20.0-28.5x). Annual cost at actual turnover even under the loosest spec = 3.1 SR units/yr vs 0.10-0.13 budget.
- => Headline "IBKR schedule caps viable turnover at this ticket size; Tradebot ran ~20-28x over it" survives every
  specification tried.

## 4. Inputs vs official IBKR pages (Exa fetch 2026-10-22; WebFetch got 403)
- interactivebrokers.ie commissions-stocks-europe (Austria/Belgium rows): Tiered 0.05% min EUR 1.25 max EUR 29;
  Fixed SmartRouting 0.05% min EUR 3.00; Fixed Direct Routing 0.1% min EUR 4.00; "directed API orders cannot use the
  Tiered fee structure. SmartRouted API orders can use either". CONFIRMED.
- interactivebrokers.com spot currencies: 0.20 bp, min USD 2.00 (Tier I); auto-conversion "IB will typically add or
  subtract (at its discretion) 0.03% to the exchange rate". CONFIRMED.
- Scope notes: UK 1.48% = Fixed GBP 3 + SDRT + manual FX (worst plan), SDRT only on UK-incorporated main-market
  shares (UCITS ETFs exempt). FR/IT/ES FTT (0.4/0.1/0.2% on buys, applied as upper bound to all .PA/.MI/.MC rows,
  incorporation/market-cap not checked) omitted by R1 -> R1 understates cost for 99/288 EU trades. France rate 0.4%
  is from memory (2025 Finance Law), not re-verified.
- Lens items N/A: no multiple testing (deterministic fee arithmetic); CIs only on ticket, vol and turnover.

## 5. Verdict: WEAKENED (directionally right; the 0.01-cap clause is wrong by a factor of 2)
- Tail check (work/verify/R1_reddit/loosest_tail.py, run via tradebot python -I -c exec with cwd on sys.path; reads
  cost_sensitivity_trades.parquet): per-trade allowed RT/yr at 0.13 under the loosest spec (Tiered, EUR base, 0.03%
  spread, no FTT): 1y vol P50/P90/max = 14.2 / 26.2 / 31.9; 60d vol 17.1 / 33.9 / 43.1. Actual 336 RT/yr (CI 283-404)
  = 7.8-10.5x even the single most favourable trade; 0% of trades allow >= 283 RT/yr.
- Repo check: git -C <repo> status --porcelain -> 0 lines (clean).

Corrected claim: at Tradebot's EU entry ticket (median EUR 1,190, CI 1,119-1,243, 202 clusters) IBKR's verified
schedule gives ~0.28% RT (Tiered SMART + auto-FX), ~0.22% for a EUR-base account (no FX), ~1.07% Fixed-DIRECT +
manual FX; UK 1.48% is the worst plan (Fixed + manual FX + SDRT); FR/IT/ES buys add 0.1-0.4% FTT (omitted by R1).
With +0.10% spread and the traded names' actual vol (median 32%), the best setups cost ~0.006-0.007 SR units per
one-sided trade: BELOW Carver's 0.01 per-trade cap (his own code, MAX_SR_COST), not above it; ~20-23% of EU trades
exceed it (59% on Fixed). Speed limit allows ~7-11 RT/yr per position for best setups (~4-6 Fixed, <=14 at 0.03%
spread; <=32-43 for the single cheapest trade). Tradebot's actual EU turnover ~336 RT/yr per unit of average open
position (mean hold 26 h) => ~24x the median allowance and >=8x the most favourable trade: headline survives.
