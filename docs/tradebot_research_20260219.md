# Trading Bot Reddit & Web Research Report

**Date**: 2026-02-19
**Version**: v3.61.0
**Sources**: Reddit (r/algotrading, r/algorithmictrading, r/quant, r/Daytrading, r/FuturesTrading, r/Trading, r/interactivebrokers, r/options), Hacker News, Medium, Substack, QuantStart, IBKR Campus, academic papers, GitHub repos
**Methodology**: 3 parallel research agents using Exa web search + Chrome CDP (rate-limited after first batch)

---

## EXECUTIVE SUMMARY — Top 10 Insights

1. **IBS mean reversion (Sharpe 2.11, 25 years)**: `IBS = (Close - Low) / (High - Low)`. When IBS < 0.3, next day is more likely up. Combined with Bollinger Bands: 13% annualized, 69% WR, 414 trades. Minimal parameters = robust.

2. **Regime-based overnight strategy (Sharpe 3.51 live)**: Buy leveraged ETFs at close, sell at open, conditional on Bayesian regime probabilities. 24% returns in 3 months live, 64.7% WR, low S&P correlation (0.172).

3. **VIX > 25 as soft filter**: 9,000+ trades across 10 instruments since 2010 show entries during VIX > 25 are significantly less profitable. Your current VIX > 35 hard halt may be too lenient — consider a score penalty at VIX > 25.

4. **IB simulated stops are unreliable**: A 138-upvote thread reported IBKR canceling a stop-loss resulting in $143K loss. PreSubmitted stops rest on IB servers, not exchange. Your 3-layer stop protection is well-justified.

5. **Limit orders reduce slippage 4x**: From 0.4 to 0.1 points per trade on futures after switching from market to marketable limit orders. Your v3.62 IB-1 (limit orders with 60s timeout) is the #1 recommended execution improvement.

6. **SQLite with WAL is the right v4.0.0 choice**: Community consensus for single-process bots. PostgreSQL + TimescaleDB for multi-process/scale. Your V4-DB plan aligns perfectly.

7. **Half-Kelly consensus validated**: Community agrees Half-Kelly for swing trading, Full Kelly only for HFT/market-making. Your CARVER portfolio approach is confirmed best practice.

8. **50+ uncorrelated strategies > 1 perfect strategy**: Top post (146 upvotes) from trader running 50+ strategies on NQ/ES. Your 5-portfolio diversification is a lighter version of this principle.

9. **ML reality check**: 8-month study found ML "largely unsuccessful" on financial data due to low signal-to-noise. XGBoost > LSTM. "Model matters less than infrastructure." Your simple signal scoring + robust risk management is the validated approach.

10. **Your architecture is validated**: CPCV, ATR sizing, trailing stop tiers, partial exits, fees in all P&L, correlation filters, regime detection, Telegram monitoring — all match community best practices. No major gaps found.

---

## 1. STRATEGIES

### 1.1 Mean Reversion — IBS "Buy the Dip" (Score: 449, r/algotrading)

**Author**: u/Russ_CW | **URL**: https://www.reddit.com/r/algotrading/comments/1f0689m/

**Rules**:
1. Calculate day's range: `Range = High - Low`
2. Close distance: `Dist = Close - Low`
3. Close distance percentage: `IBS = (Dist / Range) * 100`
4. Go long when IBS is low (close near bottom of range)

**Results**: 20 years of S&P 500 data. Statistically verified that low IBS predicts next-day upward moves.

**Relevance**: Could be added as a supplementary entry signal for index ETFs and leveraged ETFs in your UnifiedSignalScorer.

---

### 1.2 Bollinger Bands + IBS (Sharpe 2.11, 25 years)

**Author**: u/ucals | **URL**: https://www.reddit.com/r/algotrading/comments/1cwsco8/

**Results**: 2.11 Sharpe, 13.0% annualized over 25 years, max DD 20.3%, 69% WR, profit factor 1.98, 414 trades

**Rules**:
1. Compute rolling mean of (High - Low) over last 25 days
2. Compute IBS: `(Close - Low) / (High - Low)`
3. Compute lower band: `rolling_high(10) - 2.5 * rolling_mean(H-L, 25)`
4. **Long** when SPY closes under lower band AND IBS < 0.3
5. **Exit** when SPY close > yesterday's high

**Key insight**: Improved version adds dynamic stop losses. Extremely robust over 25 years. Minimal parameters = low overfitting risk.

**Relevance**: CONSERVATIVE portfolio could benefit from this clean mean-reversion entry.

---

### 1.3 Regime-Based Overnight Mean Reversion (Sharpe 3.51 live)

**Author**: u/ChristianZahl | **URL**: https://www.reddit.com/r/algotrading/comments/1ob5xao/

**Results**: 24% returns in 3 months live, 64.7% WR over 85 trades, Sharpe 3.51, low S&P correlation (0.172)

**Approach**:
1. Categorize S&P 500 into 5 market regimes
2. Trade leveraged ETFs based on Bayesian overnight reversal probabilities
3. Buy before close, sell at next day's open
4. 10 years of backtested data for probability calibration

**Relevance**: Aligns with your regime detection module. 5-regime classification mirrors your architecture. Overnight holding = new strategy dimension for MAX portfolio.

---

### 1.4 Simple Reversal Strategy (Score: 276, r/algotrading)

**Author**: u/Russ_CW | **URL**: https://www.reddit.com/r/algotrading/comments/1f8v70e/

**Rules**:
1. If today's candle has lower low AND lower high than yesterday = weakness signal
2. Place BUY order at today's high (waiting for reversal)
3. If triggered, hold until close and exit at/near day's close

**Relevance**: Minimal rules = robust. Could be tested as additional entry condition.

---

### 1.5 Trend-Following + Mean-Reversion Portfolio Combination

**Source**: Algomatic Trading (Substack)
**URL**: https://algomatictrading.substack.com/p/why-two-strategies-are-better-than

**Key insight**: Combining trend-following with mean-reversion smooths equity curves because they are naturally anti-correlated — trend-following thrives in directional markets, mean-reversion in range-bound.

**Relevance**: Your 5-portfolio architecture already implements this implicitly. CARVER (ATR/momentum) is trend-following; adding IBS/Bollinger mean-reversion could improve HYBRID or SMART.

---

### 1.6 Dual-Simulation Regime Switching (Score: 30, r/algotrading)

**Author**: u/RoozGol | **URL**: https://www.reddit.com/r/algotrading/comments/1enz682/

**Innovative approach**:
1. Run TWO simultaneous simulations: one with tight gain (1% = choppiness), one with wide gain (3% = trending)
2. Record portfolio values of both every minute, build OHLC in 5M timeframe
3. Build MACD on the two portfolio equity curves
4. Switch between "choppy" and "trending" parameters based on which simulation is outperforming

**Relevance**: Creative indirect regime detector — instead of detecting regime from price, detect it from strategy performance. Could be adapted as a meta-indicator for your regime module.

---

### 1.7 Market-Neutral XGBoost Cross-Asset

**Author**: u/Various-Upstairs9019 | **URL**: https://www.reddit.com/r/algotrading/comments/1m2jcr9/

**Approach**: XGBoost to predict daily returns across forex + commodities. Features: momentum (5-252 day), volatility, RSI, Z-score, calendar effects. Long top 20%, short bottom 20%, equal risk sizing.

**Community reaction**: Suspicious of look-ahead bias, too-good results. **Red flag for overfitting.**

**Relevance**: Feature set (momentum + volatility + RSI + Z-score) is similar to your UnifiedSignalScorer. Cross-asset approach and inverse-volatility sizing worth noting, but exercise caution.

---

## 2. POSITION SIZING & RISK MANAGEMENT

### 2.1 Half-Kelly Consensus

**Sources**: Multiple r/algotrading threads (Scores: 12-19)

**Key quotes**:
- u/lordnacho666 (Score 19): *"It's more 'be aware of Kelly' than straight up plugging in your expected Sharpe. If you go over the Kelly point it's bad for you, so give yourself some margin by doing half-Kelly or similar."*
- u/value1024: *"Full Kelly or even X*Kelly are expected when the edge is large and Sharpe-style metrics are large, as in market making."*

**Community consensus**: Half-Kelly for swing trading, Full Kelly only for HFT/market-making. **Validates your CARVER portfolio approach.**

---

### 2.2 Fixed Fractional + ATR-Based Sizing

**Source**: Medium (Ildi Veliu, MicroAlphas.com)

**Frameworks**:
1. **Fixed percentage**: Risk 1-2% per trade
2. **Volatility-based (ATR)**: Adjust position size by ATR to equalize risk
3. **Kelly-Lite**: Half-Kelly with floor/ceiling bounds
4. **Dynamic regime adjustment**: Reduce size in high-vol regimes, increase in low-vol

**Relevance**: Your system uses ATR-based sizing and 1.5-2.5x ATR stops. Regime-adaptive sizing (smaller positions when VIX > 25) could be more granular than circuit breakers.

---

### 2.3 Futures Position Sizing (Live Algo Trader)

**Author**: u/BenRedicFyFazan | **URL**: https://www.reddit.com/r/algotrading/comments/10z14c3/

**Three methods**:
1. **Max consecutive losers × avg loss × safety factor** → needed account size for target max DD
2. **Kelly criterion** → edge-based optimal sizing
3. **Fixed fractional** → risk X% of account per trade

**Practical note**: 10-15 trades/week on futures, 4 strategies running 1 micro contract each during validation.

**Relevance**: "Max consecutive losers" metric could be tracked per portfolio as an additional circuit breaker.

---

### 2.4 50+ Uncorrelated Strategies (NQ/ES)

**Author**: u/Mitbadak (Score: 146) | **URL**: https://www.reddit.com/r/algotrading/comments/1kdp3mp/

*"Don't try to perfect one strategy too much. After some point, it will only lead to overfitting. Instead, go for trading a lot of uncorrelated strategies at once to reduce drawdown. I trade 50+ strategies simultaneously for NQ/ES."*

**Relevance**: Your 5-portfolio architecture is a lighter version of this. Diversification across strategies > perfecting one.

---

## 3. API & INFRASTRUCTURE

### 3.1 IBKR API Gotchas (Reddit Consensus)

**The overwhelming community view: IB's APIs are powerful but painful.**

| Gotcha | Description | Impact |
|--------|-------------|--------|
| **Callback-based architecture** | Track `requestId` not `contractId` to match responses | Complexity at scale |
| **Session limitation** | One active session per account. Create second user or use IB Gateway exclusively | Can't run TWS + API simultaneously |
| **Memory leaks** | Heavy subscribe/unsubscribe causes TWS CPU spike to 200%. Increase Java memory to 4096 MB | Hourly crashes |
| **Multiple APIs confusion** | TWS API, Client Portal Web API, new REST API — different capabilities and rate limits | Web API far more restrictive |
| **Gateway drops** | iserver gateway historically drops sessions. Auth lasts only 24 hours | Requires daily re-authentication |
| **Bracket orders limited** | Desktop doesn't support dollar-risk-based brackets. Crypto bracket orders = Error 10292 | Must calculate exact price levels |
| **Simulated stop cancellation** | 138-upvote thread: IB canceled stop, $143K loss. PreSubmitted stops on IB servers, not exchange | **Use native exchange stops where possible** |

**Best practices**:
- Use IB Gateway (not TWS) for 24/7 operation
- Consider QuantConnect's Docker container for Gateway management
- Use `ib_async` (successor to `ib_insync`, 1,360 stars) for Python
- Use `IBind` library for Web API (REST + WebSocket): https://github.com/Voyz/ibind

---

### 3.2 Error Handling / Reconnection Patterns

- **ib_async has built-in reconnection logic**. Recommended pattern:
  ```python
  ib = IB()
  ib.disconnectedEvent += lambda: asyncio.create_task(reconnect())
  ```
- **Two disconnection modes**: (1) TWS/Gateway closed, (2) network loss. Network loss is trickier — ib_async callbacks can stall
- **placeOrder() is async**: Wait for fill before writing state (confirms your bug patterns #10, #18, #27)
- **Error 399 (repriced orders)**: Don't cancel — wait additional timeout (confirms your bug pattern #25)
- **TWS restart automation**: IBC (IB Controller) for headless TWS/Gateway. 2FA is the biggest hurdle.

---

### 3.3 Data Feed Comparisons

| Provider | Best For | Pros | Cons | Price |
|----------|----------|------|------|-------|
| **IBKR** | Stocks (if trading) | Free with account | 50 req/s limit, session-bound | Data sub fees |
| **Polygon.io** | US stocks/options | Fast, developer-friendly | US-centric, expensive at scale | Free tier, ~$29/mo |
| **Rithmic** | Futures | Industry standard | Steep learning curve | Varies |
| **Tiingo** | Historical + news | Good quality, affordable | Less known | ~$10/mo |
| **EODHD** | Global coverage | 150K+ tickers, clean adjusted data | Intraday requires paid | ~$18/mo |
| **Yahoo Finance** | Prototyping | Free, widely supported | Not licensed for redistribution | Free |
| **Databento** | Institutional tick data | Highest quality, normalized | Expensive | Enterprise |

**Top consensus**: "IB for stocks and Rithmic for futures." For scanning (not execution), Polygon.io is most praised.

**Relevance**: Your Yahoo + IB hybrid approach is sound. Community consensus: use separate data feed for scanning, IB for execution only.

---

### 3.4 Execution Quality / Slippage Reports

**Real-world data from Reddit**:
- **0.4 points average slippage with market orders** → 18% YTD profit reduction (160 trades, 8 months, futures)
- After switching to **dynamic limit orders**: slippage dropped to **~0.1 points** (4x improvement)
- ~0.1% "somewhere" per trade commonly reported as unexplained friction
- IBKR paper account fills are unreliable for slippage modeling

**Community recommendations**:
- **Never use market orders** — use marketable limit orders (limit at/through current best price)
- **Use limit orders as a filter**: Missing fills = filtering against adverse selection
- **Model 2× tick move for slippage in backtests**
- **IBKR adaptive-urgent**: Limit orders 50¢ above/below desired, convert to market after 1.5s

**Relevance**: Strongly validates your v3.62 IB-1 plan (limit orders with 60s timeout + MKT fallback).

---

### 3.5 Hosting and Infrastructure

**From r/algotrading (166+ upvotes)**:
- **Run in NY for US markets**: "Google Cloud has only 1 hop (1ms) to reach Alpaca's servers" (98 upvotes)
- **Latency irrelevant for swing trading**: "If you're running strategies on 5-min candles, latency is irrelevant"
- **VPS recommendations**: Netcup (Germany, EU traders), AWS EC2 us-east-1 (US), Oracle Cloud free tier
- **For IBKR**: Need TWS/Gateway running = Windows/Linux VPS with GUI or IBC for headless
- **Uptime > Latency**: Power loss, internet outage, Windows updates all kill bots. VPS solves this.
- **Local dev, cloud prod** consensus. tmux + SSH + Tailscale for remote management

---

## 4. ARCHITECTURE PATTERNS

### 4.1 Event-Driven Architecture

The dominant pattern for production trading systems is **event-driven**:
- **Event producers**: Market data feeds, timer events, order fills
- **Event channels**: Message queues (Kafka, RabbitMQ, or in-process queues)
- **Event consumers**: Strategy logic, risk management, order execution

**NautilusTrader** (9.1K stars) exemplifies this: Python API + Rust core, Redis-backed state, nanosecond resolution.

**Relevance**: Over-engineering for your swing trading with 5-min scan cycles (confirmed by community). Your pipeline architecture is appropriate for the frequency.

---

### 4.2 State Management & Crash Recovery

- **Redis-backed state**: Institutional standard for fast recovery
- **File-based state with FileLock**: Practical for single-process retail bots (your approach)
- **Key principle**: "placeOrder() is async — ALWAYS confirm fill before writing state" (matches your bug #10)
- **IPC between daemons must use files**: Confirmed as common failure mode when decomposing monolith bots

---

### 4.3 Recommended Pipeline Flow

```
Data Ingestion → Signal Generation → Entry Filtering → Position Sizing
     → Order Execution (with fill confirmation) → Exit Management
     → Risk Monitoring (circuit breakers)
```

**Your architecture matches this exactly.**

---

### 4.4 Database Recommendations

**For retail/single-process ($10K bot)**:
- **SQLite with WAL mode** is the consensus recommendation
  - `PRAGMA journal_mode=WAL` + `PRAGMA synchronous=NORMAL`
  - Batch inserts in transactions, VACUUM periodically
  - Composite indexes for multi-column filters

**For growth/multi-process**:
- **PostgreSQL + TimescaleDB** for time-series (OHLCV, tick data)
  - 250K inserts/sec for trade records
  - Continuous aggregations for moving averages
  - Retention policies for lifecycle management
- **DuckDB** emerging for analytical queries

**Schema pattern** (QuantStart securities master):
- Separate tables: exchanges, symbols, daily_prices, trades, snapshots, decisions
- Trade table: timestamp, symbol, side, qty, entry/exit prices, fees, slippage, strategy, portfolio, signal_score, P&L

**Relevance**: Confirms your V4-DB plan (SQLite with WAL, following `signal_store.py` pattern).

---

## 5. ML/AI APPLICATIONS

### 5.1 What Works (With Caveats)

| Model | Use Case | Results | Caveats |
|-------|----------|---------|---------|
| **XGBoost/GBM** | Return prediction | Consistently outperforms LSTM/DL | R² much lower in practice than papers claim |
| **Random Forest** | Mean-reversion scoring | ~15% per trade in research | Feature engineering matters more than model |
| **LSTM + XGBoost hybrid** | Temporal + nonlinear features | Better than either alone | High complexity, overfitting risk |
| **HMM** | Regime detection | 2-5 states (bull/bear/neutral/vol) | Slow to detect transitions; combine with faster indicators |

### 5.2 Honest ML Assessments (Reddit/HN)

- **8-month study**: Found ML "largely unsuccessful" on financial data due to very low signal-to-noise ratio
- **"The model often matters less than infrastructure/latency/system/data issues"** — recurring HN theme
- **"Algo trading is mostly psychological"** — #1 lesson from $100K loss post on HN
- **"Even when a strategy succeeds 99.5% of the time, the 0.5% erases all gains"**
- **Sharpe > 3 is a strong overfitting signal**

### 5.3 Feature Engineering That Works

**Proven features**:
- Bollinger Bands, EMAs, Market Cap — most significant for price prediction
- RSI divergence + volume spike — one combo that shows up consistently
- Volatility: ATR, realized vol, vol-of-vol
- Cross-asset: Credit spreads (HYG/LQD), yield curve, VIX term structure
- On-chain metrics (crypto): Active addresses, exchange flows, funding rates

**What does NOT work**:
- RSI alone: Weak predictive power
- Volume alone: Mostly noise
- Too many features: Prune from 150+ to <30 using tree-based feature importance
- Half of "profitable" strategies on Medium wouldn't survive walk-forward test

### 5.4 Meta-Labeling (Lopez de Prado)

Use primary signal as the "side" prediction (long/short), then train secondary model on whether the signal is likely profitable (the "size" prediction).

**Relevance**: Could improve your quality scoring. Primary = UnifiedSignalScorer direction, secondary = binary classifier for "will this trade profit?"

---

### 5.5 Regime Detection (HMM)

**Standard features for HMM regime detection**:
- VIX, VIX3M, VIX6M term structure
- Credit spreads (HYG vs LQD)
- Equity returns
- MA50-MA200 slope

**GitHub repos**:
- [issaz/signature-regime-detection](https://github.com/issaz/signature-regime-detection) (36 stars) — non-parametric online regime detection
- [kratu/wess_hmm](https://github.com/kratu/wess_hmm) (6 stars) — Hybrid Wasserstein + HMM
- [poulami-nandi/regimedetectionhmm](https://github.com/poulami-nandi/regimedetectionhmm) (5 stars)

**Relevance**: Your current VIX-based regime + AUDUSD macro scorer aligns with best practices. HMM could be a next-gen upgrade, especially hybrid Wasserstein+HMM for stability.

---

## 6. LESSONS LEARNED

### 6.1 Anti-Patterns (Community Consensus)

**Ranked by upvotes:**

1. **"Pick desired risk, not desired return"** (Score 51): *"People will often pick a desired return and reject strategies that promise less. It is better to pick a desired risk, and reject strategies that exceed that risk."* — u/Kaawumba

2. **Overfitting by incremental variable tuning** (Score 14): *"Keep changing that variable to get higher returns. Your strategy worked in sample but will never generalize."*

3. **Ignoring high drawdown for high returns** (Score 14): *"Ignoring high drawdown and high risks in favor of high returns. Bonus points for ignoring slippage and commissions."*

4. **HFT as retail** (Score 15): *"People with lots more bots and lots more funds and way more powerful infrastructure are already on it."*

5. **ML as magic** (Score 14): *"Machine Learning. People think it's some new 'cutting edge' strategy apparently."*

6. **Backtesting without forward testing** (Score 19): *"My most egregious mistake was counting too much on back testing and not using forward testing."*

7. **Ignoring execution lag**: Not accounting for time between price data, processing, and order placement

8. **Not accounting for spreads**: Testing without bid/ask data

---

### 6.2 From "10 Years of Algo Trading" (Score: 158, r/Trading)

**Author**: u/Bytemine_day_trader

1. **Keep it simple**: Simpler strategies work better long-term
2. **Backtest but don't rely too much on it**: Paper trade first, market behaves differently
3. **Risk management matters**: Even a well-built algo fails without proper risk management

---

### 6.3 Fees Kill Strategies (Score: 812, r/algotrading)

*"This is What Happens When You DO NOT Include Fees"*

A strategy that looks profitable in backtest becomes unprofitable when realistic fees, slippage, and spread are included. **#1 reason backtested strategies fail live.**

**Relevance**: Your system accounts for fees in all P&L calculations. Keep doing this.

---

### 6.4 Exit Management (Community Wisdom)

- u/BingpotStudio: *"Trading isn't about fixed entry and exit points. A huge amount of edge comes from solving WHEN TO EXIT not when to enter."*
- u/Patelioo: Use dynamic exits — close parts of position early to lower breakeven, then let the rest run with tighter stops

**Relevance**: Your tiered trailing stops (tighten at +1.5%/+3%) and partial exits are exactly what the community recommends. **Validates current approach.**

---

### 6.5 The Three Deadly Biases

1. **Look-Ahead Bias**: Using future information. Subtle: adjusted close prices with future splits, full-dataset normalization
2. **Survivorship Bias**: Testing only on currently-listed securities. Dramatically inflates returns
3. **Data Snooping**: Searching until you find a pattern. **Your CPCV with overfit ratio tracking is the gold standard.**

---

### 6.6 Scaling Lessons (Paper → Live, $10K → $100K+)

**Paper to Live**:
- Slippage is the #1 surprise (paper = zero, live = 0.1%+ per operation)
- "Making big bets every night was emotionally exhausting" — trader who lost $100K
- Infrastructure matters more than model
- Start with minimum size, validate on smallest positions

**Scaling Capital**:
- Strategies that work at $10K may not work at $100K (market impact)
- Common mistakes: Overleveraging, strategy drift, emotional trading with "house money"
- **$50+ net profit per trade minimum** — otherwise costs consume edge
- Prop firms as alternative: Prove consistency first, then use firm capital (FTMO: ~2% monthly)

---

### 6.7 Rob Carver's 2025 Results (11 Years Real)

**URL**: https://qoppac.blogspot.com/2025/04/annual-performance-update-returneth.html

Year 11 of systematic futures trading. Worst year: -16.3% in futures vs ~-18% benchmarks. +3% long-only vs -0.1% benchmark.

**Key insight**: Even professionals have bad years. Tariffs/macro events crushed systematic futures in 2025. Carver's system preserved capital even in adverse conditions.

**Relevance**: Carver's approach (ATR sizing, Half-Kelly, regime awareness) is the basis for your CARVER portfolio. Worst year underperforms by only ~2%.

---

## 7. RESOURCE LIBRARY

### 7.1 GitHub Repositories — Strategy & Research

| Repo | Stars | Description |
|------|-------|-------------|
| [issaz/signature-regime-detection](https://github.com/issaz/signature-regime-detection) | 36 | Non-parametric online regime detection + clustering |
| [kratu/wess_hmm](https://github.com/kratu/wess_hmm) | 6 | Hybrid Wasserstein + HMM Regime Detection |
| [poulami-nandi/regimedetectionhmm](https://github.com/poulami-nandi/regimedetectionhmm) | 5 | HMM regime detection on stock indices |
| [CazSyd/IBS-Strategy](https://github.com/CazSyd/IBS-Strategy) | 2 | IBS mean-reversion on leveraged ETFs |
| [trustdan/trend-following-backtesting](https://github.com/trustdan/trend-following-backtesting-strategies) | 3 | Pine scripts for trend-following backtests |
| [stefan-jansen/ML-for-trading](https://github.com/stefan-jansen/machine-learning-for-trading) | 12K | ML for Algorithmic Trading, 2nd Ed (book + code) |
| [jo-cho/Technical_Analysis_and_Feature_Engineering](https://github.com/jo-cho/Technical_Analysis_and_Feature_Engineering) | — | Feature engineering for trading |

### 7.2 GitHub Repositories — IBKR & Infrastructure

| Repo | Stars | Description |
|------|-------|-------------|
| [ib-api-reloaded/ib_async](https://github.com/ib-api-reloaded/ib_async) | 1,360 | Python sync/async IBKR framework (successor to ib_insync) |
| [Voyz/ibind](https://github.com/Voyz/ibind) | — | Python client for IBKR REST + WebSocket APIs |
| [thanassisKalv/fix-ib-api-reconnect](https://github.com/thanassisKalv/fix-ib-api-reconnect) | 2 | Auto-reconnection pattern for ib_insync |
| [IbcAlpha/IBC](https://github.com/IbcAlpha/IBC) | — | Headless TWS/Gateway controller with auto-login |

### 7.3 GitHub Repositories — Frameworks

| Repo | Stars | Description |
|------|-------|-------------|
| [QuantConnect/Lean](https://github.com/QuantConnect/Lean) | 16K | Production algo trading engine (Python/C#) |
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | 39.9K | Crypto trading bot with FreqAI ML module |
| [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader) | 9.1K | Event-driven platform (Python + Rust) |
| [AI4Finance-Foundation/FinRL](https://github.com/AI4Finance-Foundation/FinRL) | 12K | Deep RL for trading |
| [merovinh/best-of-algorithmic-trading](https://github.com/merovinh/best-of-algorithmic-trading) | — | **Updated weekly** ranked list of all algo trading OSS |
| [wangzhe3224/awesome-systematic-trading](https://github.com/wangzhe3224/awesome-systematic-trading) | — | Curated systematic trading resources |

### 7.4 Academic Papers

| Paper | Source | Relevance |
|-------|--------|-----------|
| R2-RD Framework (Robust Rolling Regime Detection) | [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729435) | Non-parametric regime detection |
| RegimeFolio (ML sectoral portfolio optimization) | [arXiv](https://arxiv.org/abs/2510.14986) | ML system for regime-aware allocation |
| Dynamic Asset Allocation with Regime Forecasts | [arXiv](https://arxiv.org/abs/2406.09578) | Per-asset regime classification |
| Meta-Labeling | López de Prado | Secondary ML layer for sizing/false positive suppression |

### 7.5 IBKR-Specific Resources

- **IBKR Campus**: [Build a Pairs Trading Strategy in Python](https://www.interactivebrokers.com/campus/ibkr-quant-news/build-a-pairs-trading-strategy-in-python-a-step-by-step-guide/)
- **IBKR Campus**: [Build a Custom Backtester with Python](https://www.interactivebrokers.com/campus/ibkr-quant-news/build-a-custom-backtester-with-python/)
- **algotrading101.com**: [IBKR Python API Native Guide](https://algotrading101.com/learn/interactive-brokers-python-api-native-guide/) (community's #1 recommended tutorial)
- **PartTimeLarry YouTube**: Widely recommended IBKR Python tutorials

### 7.6 Key Articles

- [Josh Malizzi: Lessons from 7 Years of Algo Trading R&D](https://medium.com/@josh.malizzi/lessons-from-7-years-of-algorithmic-trading-research-and-development-c63f1d319831)
- [Ayrat Murtazin: Lessons from 10 Years of Algo Trading](https://medium.datadriveninvestor.com/a-few-lessons-learned-from-10-years-of-algo-trading-hoping-it-helps-someone-9a79d6f8099e)
- [Orthogonal Filtering of Technical Analysis Signals](https://medium.com/@josh.malizzi/orthogonal-filtering-of-technical-analysis-signals-cca404974a37) (Jan 2026)
- [QuantStart: Market Regime Detection Using HMMs](https://www.quantstart.com/articles/market-regime-detection-using-hidden-markov-models-in-qstrader/)
- [QuantStart: Successful Backtesting (Part I)](https://www.quantstart.com/articles/Successful-Backtesting-of-Algorithmic-Trading-Strategies-Part-I/)

---

## ACTIONABLE ITEMS FOR YOUR BOT (Priority Ordered)

### High Priority (Next Sprint Candidates)

1. **Add IBS indicator to signal scorer** — `IBS = (Close - Low) / (High - Low)`. When IBS < 0.3, boost long signal score. Minimal parameters, proven 25 years. ~50 LOC in `src/signals/unified_scorer.py`.

2. **VIX > 25 score penalty** — Current VIX > 35 is a hard halt. Add -10 to -15 score modifier when VIX 25-35. Data from 9,000+ trades supports this. ~10 LOC in `src/core/entry_filters.py`.

3. **Limit orders (already planned as IB-1)** — Reddit data confirms 4× slippage reduction. Highest-ROI execution improvement.

### Medium Priority (v4.0.0 Timeframe)

4. **Credit spread features** — Add HYG/LQD spread to macro scorer as regime indicator. Proven cross-asset feature. ~30 LOC in `src/signals/macro_scorer.py`.

5. **Max consecutive losers circuit breaker** — Track per-portfolio max consecutive losses as additional circuit breaker input. ~20 LOC in `src/risk/circuit_breaker.py`.

6. **Meta-labeling evaluation** — Train binary classifier on historical trades to predict signal quality. Research task before implementation.

### Low Priority (Post-v4.0.0)

7. **Overnight mean-reversion** — New strategy dimension for MAX portfolio. Requires separate entry/exit logic (buy at close, sell at open). Significant new code.

8. **HMM regime detection** — Replace or supplement current VIX-based regime with HMM. Research the hybrid Wasserstein+HMM approach.

9. **Dual-simulation regime switching** — The meta-indicator approach (detect regime from strategy performance, not price). Creative but complex to implement.

---

## VALIDATION: Your Bot vs. Community Best Practices

| Practice | Your Bot | Community Recommendation | Status |
|----------|----------|-------------------------|--------|
| CPCV validation | 5-fold with overfit ratio | Gold standard | **Match** |
| ATR-based sizing | Yes (all portfolios) | Universally recommended | **Match** |
| Half-Kelly | CARVER portfolio | Consensus for swing trading | **Match** |
| Trailing stop tiers | Tighten at +1.5%/+3% | Dynamic exits endorsed | **Match** |
| Partial exits | Yes, per portfolio | Recommended to lower breakeven | **Match** |
| Fees in P&L | All calculations | #1 backtest failure without | **Match** |
| Correlation filters | 0.70 stocks, 0.90 crypto | Prevent concentrated exposure | **Match** |
| Regime detection | VIX + AUDUSD macro | VIX + cross-asset features | **Match** |
| Circuit breakers | Daily/weekly/max DD | Risk management = most important | **Match** |
| 3-layer stops | L1/L2/L3 for IB Live | IB simulated stops unreliable | **Match** |
| Telegram monitoring | 16 commands, file IPC | Monitoring is critical | **Match** |
| Multiple strategies | 5 portfolios | Diversification > perfection | **Match** |
| Fill confirmation | wait_for_fill() always | #1 IB gotcha | **Match** |
| Hybrid data feed | Yahoo scan, IB execute | Separate scan from execution | **Match** |
| Limit orders | Planned (v3.62 IB-1) | Never use market orders | **Planned** |
| SQLite trade DB | Planned (v4.0.0 V4-DB) | SQLite WAL for retail bots | **Planned** |
| VIX > 25 filter | VIX > 35 (too lenient?) | Evidence supports VIX > 25 | **Gap** |
| Mean reversion entry | Not implemented | IBS + Bollinger proven 25yr | **Gap** |
| Credit spread features | Not implemented | HYG/LQD as regime indicator | **Gap** |

**Overall assessment**: Your bot aligns with 14/17 community best practices. The 2 planned items are in the roadmap. Only 3 minor gaps identified (VIX threshold, mean reversion entry, credit spreads).
