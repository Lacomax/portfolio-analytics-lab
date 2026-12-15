# Portfolio Analytics Lab

Performance attribution, risk analytics and strategy validation for five rule-based model portfolios, run side by side on paper across US, European and Asian equities, CME micro futures, FX and crypto.

The project started as an automated paper-trading system. Its most useful output turned out to be the analytics layer around it: measuring each portfolio honestly, attributing results to signal, costs and execution, and testing whether the validation process itself could be trusted. The answer to the main question was negative, and the README leads with that result because it is the point of the work.

> **Status:** research complete, system stopped. Paper accounts only. Nothing here is investment advice.

---

## Headline result

Five portfolios with USD 10K each, a shared signal scanner and different sizing and exit rules, measured over a live paper window (14 Apr to 27 May 2026) and out-of-sample replays:

| Question | Answer |
|---|---|
| Does the entry score predict forward returns? | No evidence of it. 892 live trades, pooled gross return -0.115% per trade (95% CI -0.38% to +0.14%); 1-day information coefficient -0.037 (CI -0.084 to +0.013). |
| Holds out of sample? | 2 to 3 years of completed-bar replays with the production scorer (verified bit-exact against live logs) and 10 years of daily bars: no family tradeable at this account size shows an edge after costs. |
| Where did the money go? | Turnover times costs on a signal with roughly zero gross edge. Fee drag was about 6 to 7% of capital per month. |
| Beat the benchmark? | No. Combined 5 x 10K book about -12% to -16% over the window; SPY +8.1% with a max drawdown of -1.9%. |
| Could the validation have caught this? | Not as designed. The CPCV "robust" label was granted to zero-edge null strategies in 55 to 100% of runs, and a 12-month paper gate of "Sharpe above SPY, drawdown below 10%" passes 25 to 39% of zero-edge strategies (51 to 72% if the best of five is promoted). |

Per-portfolio end-of-window equity (raw snapshot): CON -14%, SMART -12.5%, MAX -16%, HYBRID -25%, CARVER -5% (about 0% once partial-exit legs are counted).

### What the result taught

- **Infrastructure is not evidence.** Strict typing, about 3,800 tests and CI checked that the code did what it said. None of that tested whether the idea worked.
- **Measure the measuring tool.** Running zero-edge nulls through the validation pipeline was the single most informative test in the project.
- **Sample size before conclusions.** 892 trades collapse to roughly 130 to 370 effective independent observations once clustered by symbol, direction and scan; the five portfolios behave like about 2.5 independent paths.
- **Costs are a first-order variable**, not a footnote: with a zero-mean gross signal, trade count alone sets the loss rate.

---

## What the analytics layer does

| Area | What it measures | Where |
|---|---|---|
| Performance per portfolio | Win rate, profit factor, expectancy, per region and per day; portfolios kept separate, never pooled | `cli/stats.py`, `src/utils/trade_stats.py` |
| Risk-adjusted return and decay | Annualised Sharpe, rolling 30-day vs. longer window, alpha-decay alerts | `src/analytics/alpha_decay.py` |
| Tail risk | Historical VaR, CVaR (expected shortfall), portfolio VaR, dynamic loss thresholds | `src/risk/var_calculator.py` |
| Risk limits | Daily and weekly drawdown circuit breakers, portfolio heat | `src/risk/circuit_breaker.py` |
| Cost and execution attribution | Commission model per market, spread and slippage from signal to fill, commission-aware entry filter, fee drag on capital | `src/core/commission.py`, `src/paper_trading/` |
| Market regime | Trend (SMA 50/200), VIX levels, sentiment inputs as conditioning variables | `src/regime/` |
| Strategy validation | Combinatorial purged cross-validation (CPCV), bootstrap Sharpe confidence intervals, multi-objective parameter search (NSGA-II, optional GPU) | `backtests/` |
| Persistence | SQLite trade ledger with repositories per entity; JSON fallback | `src/persistence/` |
| Reporting | Local web dashboard and scheduled Telegram summaries | `scripts/serve_dashboard.py`, `src/telegram/` |

### The five model portfolios

| Portfolio | Idea |
|---|---|
| CON (Conservative) | Base score threshold plus regime, calendar and sector-limit filters |
| SMART | Partial exits, volume filter, time-based exit |
| CARVER | Volatility targeting with ATR, half-Kelly sizing, forecast scaling |
| HYBRID | SMART entries with CARVER sizing |
| MAX | Parameters selected by CPCV |

Details: [`docs/portfolios.md`](docs/portfolios.md).

---

## Engineering

- Python 3.12+, about 47K lines in `src/`, 14K in `backtests/`, 56K in `tests/`.
- About 3,800 test functions in 141 files (pytest, Hypothesis property tests); coverage gate 75%.
- mypy and pyright in strict mode, ruff, pre-commit hooks, GitHub Actions CI.
- Data: Yahoo Finance for prices; Interactive Brokers API for paper execution and fees.

```bash
pip install -e ".[dev]"
pytest                    # fast loop, skips slow optimiser tests
pytest -m ""              # full suite
python cli/stats.py --summary   # portfolio comparison from the trade ledger
```

Running the scanner or the paper trader needs an Interactive Brokers paper account and your own settings in `.env` (see `.env.example`). The repository ships no market data and no trade history.

---

## Repository map

```
src/          analytics, risk, regime, signals, paper trading, persistence, reporting
backtests/    CPCV engine, parameter grids, NSGA-II optimiser, GPU kernels
cli/          stats, status and scan commands
tests/        unit, integration and property-based tests
docs/         portfolios, analytics, configuration, architecture notes
```

## License

Private research project. No license is granted unless stated otherwise.
