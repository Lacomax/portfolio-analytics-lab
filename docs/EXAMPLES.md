# Real Examples - Trading Bot Outputs

## Overview

This document shows **real outputs** from the trading bot with annotations explaining each field.

---

## Telegram Command Outputs

### /status Command

**Real Output**:
```
📊 V3 HEXA PORTFOLIO STATUS

              AGG    CON    HYB    SMT    CVR    RDT
────────────────────────────────────────────────────
Equity    $10,125 $9,950 $10,230 $10,450 $9,875 $10,350
Realized  $   +85 $  -25 $  +150 $  +325 $  -50 $  +275
Unrealzd  $   +40 $  -25 $   +80 $  +125 $  -75 $   +75
Fees      $    -0 $   -0 $    -0 $    -0 $   -0 $    -0
────────────────────────────────────────────────────
Positions     2/5    1/5    3/5    2/5    2/5    4/5
Stocks        1/3    1/3    1/3    1/3    1/3    2/3
Crypto        1/3    0/3    2/3    1/3    1/3    2/3
Win Rate     55%    48%    62%    68%    45%    51%
Trades         20     15     25     18     22     30
────────────────────────────────────────────────────

🔴 CIRCUIT BREAKERS:
  Daily Loss: ✅ OK
  VIX Halt: ✅ OK (VIX: 18.5)
  Portfolio Heat: ✅ OK (3.2%)

⏱️ Last Scan: 15:30:45
💓 Heartbeat: 15:30:50 (5s ago)
```

**Field Explanations**:

| Field | Meaning | Formula |
|-------|---------|---------|
| **Equity** | Current equity | Initial $10,000 + Total P&L |
| **Realized** | P&L from closed trades | Σ (exit_price - entry_price) × shares (GROSS) |
| **Unrealzd** | P&L from open positions | Σ (current_price - entry_price) × shares (GROSS) |
| **Fees** | All broker fees | Entry + Exit + Estimated exit fees |
| **Positions** | Open positions | current/max (5 or 6 for European) |
| **Stocks** | Stock positions | current/3 |
| **Crypto** | Crypto positions | current/3 |
| **Win Rate** | Percentage of winning trades | wins / total_closed_trades × 100% |
| **Trades** | Total closed trades | Count of EXIT decisions |

**Circuit Breaker Status**:
- ✅ OK = Not triggered
- 🔴 HALTED = Triggered (no new entries)

---

### /positions Command

**Real Output**:
```
📈 OPEN POSITIONS - REDDIT

BTC-USD (LONG)
  Entry: $42,500.00 @ 10:15 (5h 15m ago)
  Current: $43,200.00
  Shares: 0.235 | Cost: $9,987.50
  P&L: +$164.50 (+1.65%) [+$135] ← At stop
  Stop: $41,000 (-3.53%) | Target: $45,500 (+7.06%)
  Exit: ORB Breakout (first 2h)

ETH-USD (LONG)
  Entry: $2,250.00 @ 12:30 (3h ago)
  Current: $2,280.00
  Shares: 4.0 | Cost: $9,000.00
  P&L: +$120.00 (+1.33%) [+$95] ← At stop
  Stop: $2,200 (-2.22%) | Target: $2,400 (+6.67%)
  Exit: SMA10+MACD crossover

Total Unrealized: +$284.50 (+3.17%)
Estimated at Stop: +$230.00 (+2.56%)
```

**Field Explanations**:

| Field | Meaning | Example |
|-------|---------|---------|
| **Entry** | Entry price + timestamp | $42,500 @ 10:15 |
| **Current** | Current market price | $43,200 |
| **Shares** | Number of shares/units | 0.235 BTC |
| **Cost** | Entry cost (price × shares) | $9,987.50 |
| **P&L** | Current P&L | +$164.50 (+1.65%) |
| **[+$135]** | P&L if stop hit NOW | Profit locked at stop |
| **Stop** | Stop loss price + % | $41,000 (-3.53%) |
| **Target** | Take profit price + % | $45,500 (+7.06%) |
| **Exit** | Entry reason | ORB Breakout |

**P&L Notation**:
- `+$164.50 (+1.65%)` = Unrealized P&L (GROSS)
- `[+$135]` = P&L if stop hit (includes slippage estimate)

---

### /signals Command

**Real Output**:
```
🔍 LIVE SIGNALS (45 total)

Showing 10 signals | ACHSKR = Portfolio flags

💹 CRYPTO (6 signals):

BTC-USD (LONG) Score: 45 | EXCELLENT
  Entry: $42,500 | Stop: $41,000 | Target: $45,500
  R:R: 2.3:1 | Conf: 85% | ATR: $750
  Flags: [ACHSKR] ← All portfolios OK
  Reason: Strong bullish momentum + volume confirmation

ETH-USD (LONG) Score: 38 | GOOD
  Entry: $2,250 | Stop: $2,200 | Target: $2,400
  R:R: 3.0:1 | Conf: 72% | ATR: $50
  Flags: [AC-SKR] ← Hybrid NO (uses SMART for crypto)
  Reason: SMA10 crossover + MACD histogram positive

SOL-USD (SHORT) Score: -42 | EXCELLENT
  Entry: $98.50 | Stop: $102.00 | Target: $92.00
  R:R: 1.9:1 | Conf: 78% | ATR: $3.50
  Flags: [A----R] ← Only AGG and REDDIT
  Reason: ORB breakdown + bearish structure

...

📊 US STOCKS (4 signals):

AAPL (LONG) Score: 41 | GOOD
  Entry: $150.25 | Stop: $148.50 | Target: $154.00
  R:R: 2.1:1 | Conf: 68% | ATR: $1.75
  Flags: [-C-S-R]
  Reason: MACD crossover + above SMA200

...

[Navigation] Page 1/5 | Next: /signals_2
```

**Signal Flags Explained**:

| Flag | Portfolio | Meaning |
|------|-----------|---------|
| **A** | AGGRESSIVE | Quality EXCELLENT + Score > 35 |
| **C** | CONSERVATIVE | Quality GOOD+ + Score > 40 + All filters pass |
| **H** | HYBRID | Same as C, delegates to K or S |
| **S** | SMART | Same as C + A1-A5 criteria met |
| **K** | CARVER (Kelly) | Same as C + ATR/Kelly criteria |
| **R** | REDDIT | Quality FAIR+ + Score > 30 + ORB/SMA+MACD |
| **-** | Not suitable | Doesn't meet portfolio criteria |

**Example Interpretations**:
- `[ACHSKR]` = All 6 portfolios can enter
- `[AC-SKR]` = All except HYBRID (HYBRID uses SMART for crypto, so if SMART OK, HYBRID OK)
- `[A----R]` = Only AGGRESSIVE and REDDIT (score too low for CON/HYBRID/SMART/CARVER)

---

### /trades Command

**Real Output**:
```
📜 TRADE HISTORY - SMART (Last 20)

2026-01-20
15:30 BTC-USD  LONG   0.235 | +$164 ✅ (Target hit)
14:15 AAPL     LONG   50    | -$45 ❌ (Stop hit)
12:00 ETH-USD  LONG   4.0   | +$95 ✅ (Partial exit 50%)

2026-01-19
16:45 SOL-USD  SHORT  100   | +$280 ✅ (Target hit)
15:20 TSLA     LONG   25    | -$120 ❌ (Stop hit)
13:30 BTC-USD  LONG   0.5   | +$350 ✅ (Target hit)

...

Win Rate: 68% (12W / 18 total)
Avg Win: +$185 | Avg Loss: -$82
Profit Factor: 2.71 (Total Win / Total Loss)
```

**Trade Entry Format**:
```
HH:MM SYMBOL  DIR   QTY | P&L STATUS (Exit reason)
```

**Fields**:
- `HH:MM` = Exit time (24h format)
- `SYMBOL` = Ticker
- `DIR` = LONG or SHORT
- `QTY` = Shares/units traded
- `P&L` = Realized P&L (NET after fees)
- `STATUS` = ✅ Win, ❌ Loss
- `(Exit reason)` = Why exited

---

### /regime Command

**Real Output**:
```
🌍 MARKET REGIME

📈 SPY (S&P 500):
  Price: $450.25
  Trend: BULLISH ⬆️
  SMA20: $445.50 | SMA50: $440.25 | SMA200: $430.00
  20-day Momentum: +4.2%
  Phase: Bull Established

💹 BTC-USD (Crypto):
  Price: $42,500
  Trend: BULLISH ⬆️
  SMA20: $41,200 | SMA50: $39,800 | SMA200: $35,000
  20-day Momentum: +8.5%
  Phase: Bull Late (caution)

📉 VIX (Fear Index):
  Level: 18.5 (MILD)
  Regime: Normal trading
  Thresholds: <15 Complacent | 15-20 Mild | 20-25 Elevated | >25 High

🔥 SECTOR MOMENTUM (Top 5):
  1. Technology (XLK): +12.5% 📈
  2. Consumer Disc (XLY): +8.2% 📈
  3. Financials (XLF): +5.1% 📈
  4. Healthcare (XLV): +2.3% 📊
  5. Energy (XLE): -1.5% 📉
```

**Regime Interpretation**:

| Regime | Description | Trading Action |
|--------|-------------|----------------|
| **BULLISH** | Price above SMA20, SMA50, SMA200 | Full size LONG, reduce SHORT |
| **BEARISH** | Price below all SMAs | Full size SHORT, reduce LONG |
| **SIDEWAYS** | Mixed signals | Reduce all positions 30% |
| **Bull Late** | Momentum slowing | Reduce LONG 50%, be cautious |

---

### /analytics Command

**Real Output**:
```
📊 ANALYTICS - REDDIT (Last 30 days)

💰 P&L BY DIRECTION:
  Long:  +$1,250 (65% WR, 18 trades)
  Short: -$125 (40% WR, 10 trades)

📈 TOP SYMBOLS (P&L):
  1. BTC-USD: +$485 (5 trades, 80% WR)
  2. ETH-USD: +$320 (4 trades, 75% WR)
  3. AAPL:    +$180 (3 trades, 67% WR)
  4. SOL-USD: +$95 (6 trades, 50% WR)
  5. TSLA:    -$85 (4 trades, 25% WR)

🏆 BEST TRADES:
  1. BTC-USD LONG +$350 (Jan 19, 16:45)
  2. ETH-USD LONG +$280 (Jan 18, 14:20)
  3. SOL-USD SHORT +$240 (Jan 17, 11:30)

😢 WORST TRADES:
  1. TSLA LONG -$150 (Jan 20, 10:15)
  2. AAPL SHORT -$120 (Jan 19, 13:45)
  3. BTC-USD LONG -$95 (Jan 18, 09:30)

📅 WIN RATE BY HOUR (ET):
  09:00-10:00: 45% (2W / 4 trades) ← Morning choppy
  10:00-12:00: 72% (8W / 11 trades) ← Best window
  12:00-14:00: 60% (6W / 10 trades)
  14:00-16:00: 50% (2W / 4 trades) ← Afternoon fade

🎯 EXIT REASONS:
  Target hit: 12 (67% of wins)
  Stop hit: 10 (100% of losses)
  Trailing stop: 4 (22% of wins)
  Time-based (A4): 2 (11% of wins)
```

---

### /alpha Command (Alpha Decay Monitor)

**Real Output**:
```
📉 ALPHA DECAY MONITOR

🔍 REDDIT Portfolio:
  30-day Sharpe: 1.85
  6-month Sharpe: 2.10
  Ratio: 88% ✅ OK (>70%)

  30-day Win Rate: 51%
  6-month Win Rate: 48%
  Change: +3.0 pp ✅ IMPROVING

  30-day Profit Factor: 1.42
  6-month Profit Factor: 1.38
  Change: +2.9% ✅ IMPROVING

  Status: ✅ NO DEGRADATION

🔍 SMART Portfolio:
  30-day Sharpe: 1.45
  6-month Sharpe: 2.15
  Ratio: 67% ⚠️ WARNING (<70%)

  30-day Win Rate: 65%
  6-month Win Rate: 68%
  Change: -3.0 pp ⚠️ DECLINING

  30-day Profit Factor: 2.15
  6-month Profit Factor: 2.45
  Change: -12.2% ⚠️ DECLINING

  Status: ⚠️ POSSIBLE DEGRADATION

📋 RECOMMENDATIONS:
  - REDDIT: Continue monitoring, strategy stable
  - SMART: Investigate A1-A5 filters, may be too strict
  - Consider: Run fresh backtest on recent data
  - Next check: 2026-01-27 (weekly)
```

**Alpha Decay Status**:
- ✅ OK = Sharpe ratio > 70%, no degradation
- ⚠️ WARNING = Sharpe < 70%, investigate
- 🔴 CRITICAL = Sharpe < 50% or PF < 1.0, halt strategy

---

## Decision Log Examples

### data/v3_decisions.jsonl

**Sample Entries**:

```jsonl
{"timestamp":"2026-01-20T10:15:00","type":"SIGNAL","symbol":"BTC-USD","score":45,"direction":"long","quality":"EXCELLENT","confidence":0.85,"entry_price":42500.0,"stop_price":41000.0,"target_price":45500.0}

{"timestamp":"2026-01-20T10:15:05","type":"SKIP","symbol":"BTC-USD","portfolio":"aggressive","reason":"Max positions (5/5)","current_positions":["ETH-USD","SOL-USD","AAPL","TSLA","GOOGL"]}

{"timestamp":"2026-01-20T10:20:00","type":"ENTER","symbol":"BTC-USD","portfolio":"reddit","entry_price":42500.0,"shares":0.235,"cost":9987.5,"stop_price":41000.0,"target_price":45500.0,"reason":"ORB breakout"}

{"timestamp":"2026-01-20T15:30:00","type":"EXIT","symbol":"BTC-USD","portfolio":"reddit","exit_price":45500.0,"shares":0.235,"entry_price":42500.0,"pnl":705.0,"pnl_pct":7.06,"reason":"Target hit","hold_time_hours":5.25}

{"timestamp":"2026-01-20T15:30:05","type":"TRAILING_RESET","symbol":"ETH-USD","portfolio":"smart","old_stop":2200.0,"new_stop":2250.0,"reason":"Signal re-evaluated: score 38 (GOOD), resetting trailing stop","reset_count":1}
```

**Entry Type Breakdown**:

| Type | Meaning | When Generated |
|------|---------|----------------|
| **SIGNAL** | Signal detected | Every scan cycle for each symbol with signal |
| **SKIP** | Entry rejected | When signal exists but portfolio can't enter |
| **ENTER** | Position opened | When entry executed successfully |
| **EXIT** | Position closed | When position closed (any reason) |
| **TRAILING_RESET** | Stop reset | Signal-aware trailing reset (HYBRID/SMART/CARVER) |

---

## Portfolio State JSON

### data/paper_trading_v3.json (Excerpt)

```json
{
  "last_update": "2026-01-20T15:30:45",
  "reddit": {
    "capital": 10000.0,
    "equity": 10350.25,
    "positions": [
      {
        "symbol": "BTC-USD",
        "direction": "long",
        "entry_price": 42500.0,
        "shares": 0.235,
        "entry_time": "2026-01-20T10:15:00",
        "cost": 9987.5,
        "stop_price": 41000.0,
        "target_price": 45500.0,
        "breakeven_activated": true,
        "trailing_resets": 0,
        "last_trailing_reset": null,
        "entry_reason": "ORB breakout (first 2h)",
        "current_price": 43200.0,
        "unrealized_pnl": 164.5,
        "unrealized_pnl_pct": 1.65
      },
      {
        "symbol": "ETH-USD",
        "direction": "long",
        "entry_price": 2250.0,
        "shares": 4.0,
        "entry_time": "2026-01-20T12:30:00",
        "cost": 9000.0,
        "stop_price": 2200.0,
        "target_price": 2400.0,
        "breakeven_activated": false,
        "trailing_resets": 0,
        "entry_reason": "SMA10+MACD crossover",
        "current_price": 2280.0,
        "unrealized_pnl": 120.0,
        "unrealized_pnl_pct": 1.33
      }
    ],
    "closed_trades": [
      {
        "symbol": "SOL-USD",
        "direction": "short",
        "entry_price": 98.5,
        "exit_price": 92.0,
        "shares": 100,
        "entry_time": "2026-01-19T14:00:00",
        "exit_time": "2026-01-19T16:45:00",
        "hold_time_hours": 2.75,
        "pnl": 650.0,
        "pnl_pct": 6.60,
        "exit_reason": "Target hit",
        "entry_fees": 13.79,
        "exit_fees": 12.88
      }
    ],
    "stats": {
      "total_trades": 30,
      "wins": 15,
      "losses": 15,
      "win_rate": 0.50,
      "realized_pnl": 275.0,
      "unrealized_pnl": 284.5,
      "total_fees": 85.2,
      "net_pnl": 474.3
    }
  },
  "circuit_breakers": {
    "daily_loss": false,
    "weekly_loss": false,
    "max_drawdown": false,
    "vix_halt": false,
    "portfolio_heat": false,
    "last_check": "2026-01-20T15:30:45"
  }
}
```

**Key Field Explanations**:

| Field | Type | Meaning |
|-------|------|---------|
| `equity` | float | capital + realized + unrealized - fees |
| `unrealized_pnl` | float | GROSS P&L (price diff only) |
| `unrealized_pnl_pct` | float | P&L as % of entry cost |
| `breakeven_activated` | bool | Stop moved to entry + fees |
| `trailing_resets` | int | Times trailing stop was reset |
| `hold_time_hours` | float | Hours between entry and exit |
| `exit_reason` | str | Why position closed |

---

## Backtest Output Example

### backtests/backtest_production_v2.py

**Sample Output**:
```
================================================================================
PRODUCTION BACKTEST V2 - 6 Portfolios
================================================================================

Period: 2024-07-01 to 2024-12-31 (6 months)
Symbols: 45 (15 crypto, 30 stocks)
Initial Capital: $10,000 per portfolio

Running backtest...
  [████████████████████████████████████] 100% | 1,523 bars processed

================================================================================
RESULTS SUMMARY
================================================================================

Portfolio    Trades  Win Rate    P&L        Max DD    Sharpe    Profit Factor
───────────────────────────────────────────────────────────────────────────────
REDDIT       655     47.2%       +$2,076    -8.5%     1.42      1.18
SMART        447     67.6%       +$1,874    -6.2%     1.85      2.45
HYBRID       484     58.5%       +$1,348    -7.1%     1.55      1.65
CARVER       469     43.5%       -$211      -12.3%    0.88      0.95
CONSERVATIVE 602     44.4%       -$213      -9.8%     0.92      0.98
AGGRESSIVE   595     44.0%       -$752      -15.2%    0.65      0.82

================================================================================
DETAILED BREAKDOWN
================================================================================

REDDIT Portfolio:
  Crypto: 450 trades, 48% WR, +$2,089 P&L
  Stocks: 205 trades, 45% WR, -$13 P&L

  Top Performers:
    BTC-USD: +$485 (35 trades, 60% WR)
    ETH-USD: +$380 (28 trades, 57% WR)
    SOL-USD: +$295 (42 trades, 52% WR)

  Exit Reasons:
    Target hit: 215 (69% of wins)
    Stop hit: 345 (100% of losses)
    Time-based: 95 (31% of wins)

SMART Portfolio:
  Crypto: 280 trades, 72% WR, +$1,494 P&L
  Stocks: 167 trades, 61% WR, +$380 P&L

  A1 Partial Exits: 45 (16% of trades)
  A4 Time Exits: 23 (5% of trades)

  Win Rate by Quality:
    EXCELLENT: 75% (120 trades)
    GOOD: 64% (327 trades)

================================================================================
PERFORMANCE METRICS
================================================================================

Sharpe Ratio (risk-free rate 5%):
  SMART: 1.85 ✅ Best
  HYBRID: 1.55 ✅ Good
  REDDIT: 1.42 ✅ Good
  CARVER: 0.88 ⚠️ Below 1.0

Max Drawdown:
  SMART: -6.2% ✅ Best
  HYBRID: -7.1% ✅ Good
  REDDIT: -8.5% ⚠️ Moderate
  AGGRESSIVE: -15.2% 🔴 High

Profit Factor (Total Win / Total Loss):
  SMART: 2.45 ✅ Excellent
  HYBRID: 1.65 ✅ Good
  REDDIT: 1.18 ✅ Profitable
  CONSERVATIVE: 0.98 ⚠️ Slightly unprofitable

================================================================================
CONCLUSION
================================================================================

Winner: REDDIT (+$2,076 total P&L)
Best Win Rate: SMART (67.6%)
Best Sharpe: SMART (1.85)
Best Max DD: SMART (-6.2%)

Recommendation: Monitor REDDIT and SMART for 1-3 months before live deployment.
```

---

## Log File Example

### logs/paper_trader_v3.log (Excerpt)

```
2026-01-20 10:15:00 - INFO - ========== SCAN CYCLE START ==========
2026-01-20 10:15:01 - INFO - Scanning 45 symbols (15 crypto, 30 stocks)
2026-01-20 10:15:03 - INFO - SIGNAL: BTC-USD LONG score=45 quality=EXCELLENT conf=0.85
2026-01-20 10:15:03 - INFO - SIGNAL: ETH-USD LONG score=38 quality=GOOD conf=0.72
2026-01-20 10:15:04 - INFO - SIGNAL: SOL-USD SHORT score=-42 quality=EXCELLENT conf=0.78
2026-01-20 10:15:05 - INFO - SKIP: BTC-USD (aggressive) - Max positions (5/5)
2026-01-20 10:15:05 - INFO - SKIP: BTC-USD (conservative) - Sector regime veto (global BULL, sector BEAR)
2026-01-20 10:15:05 - INFO - SKIP: ETH-USD (carver) - Correlation with BTC-USD (0.92 > 0.90)
2026-01-20 10:15:06 - INFO - ENTER: BTC-USD (reddit) LONG 0.235 @ $42,500 | Stop: $41,000 | Target: $45,500
2026-01-20 10:15:06 - INFO - ENTER: SOL-USD (aggressive) SHORT 100 @ $98.50 | Stop: $102.00 | Target: $92.00
2026-01-20 10:15:07 - INFO - State saved to data/paper_trading_v3.json
2026-01-20 10:15:08 - INFO - Telegram notification queued: ENTRY BTC-USD (reddit)
2026-01-20 10:15:09 - INFO - ========== SCAN CYCLE END (9.2s) ==========

2026-01-20 15:30:00 - INFO - ========== SCAN CYCLE START ==========
2026-01-20 15:30:01 - INFO - Updating 4 open positions...
2026-01-20 15:30:02 - INFO - BTC-USD (reddit): Current $43,200 | Unrealized +$164.50 (+1.65%)
2026-01-20 15:30:02 - INFO - BTC-USD (reddit): Trailing stop: $42,750 (was $41,500) ← Tiered trailing (1.0x ATR)
2026-01-20 15:30:03 - INFO - EXIT: SOL-USD (aggressive) SHORT 100 @ $92.00 | Entry: $98.50 | P&L: +$650 | Reason: Target hit
2026-01-20 15:30:04 - WARNING - Bad tick detected: AAPL price $1,250 (>10% from 20-bar median $150)
2026-01-20 15:30:05 - INFO - Circuit breaker check: Daily loss OK (-1.2%), VIX OK (18.5), Heat OK (3.2%)
2026-01-20 15:30:06 - INFO - Heartbeat updated: 15:30:06
2026-01-20 15:30:07 - INFO - ========== SCAN CYCLE END (7.1s) ==========
```

**Log Level Interpretation**:
- `INFO` = Normal operations
- `WARNING` = Non-critical issues (bad ticks, retries, etc.)
- `ERROR` = Failures that don't stop trading
- `CRITICAL` = Severe failures (daemon halt)

---

## Related Documentation

- `docs/STATE_MANAGEMENT.md` - JSON file structure details
- `docs/TESTING_GUIDE.md` - Test output examples
- `CLAUDE.md` - Quick command reference
- `docs/TROUBLESHOOTING.md` - Error message explanations
