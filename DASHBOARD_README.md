# Trading Dashboard - Real-Time Web UI

Web-based dashboard for monitoring the 5-portfolio trading bot (CON/HYB/SMA/CAR/MAX) in real-time.

**Current Version**: v3.33.0 (Phase 3 Complete + UI Optimizations)

## 🚀 Quick Start

### Install Dependencies

```bash
pip install -r requirements-dashboard.txt
```

### Launch Dashboard

**Option 1: Command Line**
```bash
streamlit run dashboard_app.py
```

**Option 2: Windows Batch Script**
```bash
start_dashboard.bat
```

**Access**: The dashboard will open automatically at http://localhost:8501

## 📊 Features (Phase 3 + UI Optimizations)

**6 Tabs**: Overview | Positions | Trades | Signals | Risk | Analytics

### Tab 1: 📊 Overview
**Portfolio Comparison**
- Side-by-side comparison of 5 portfolios (CON, HYB, SMA, CAR, MAX)
- Key metrics: Equity, Total P&L, Win Rate, Sharpe Ratio, Max Drawdown
- Color-coded performance (green = profit, red = loss)
- 🏆 Leader badge for best-performing portfolio

**Open Positions Table**
- All positions across portfolios
- Real-time P&L updates
- Stop loss levels, breakeven status
- Signal quality and score
- Sortable by any column

**Equity Curves**
- Interactive time-series chart (Plotly)
- All 5 portfolio curves overlaid
- Zoom, pan, toggle portfolios
- Hover tooltips with exact values
- $10K initial capital reference line

### Tab 2: 📜 Trades
**Trade History with Advanced Filtering**
- **Filters**: Portfolio, Region (US/EU/ASIA/CRYPTO), Direction (LONG/SHORT), Trade limit
- **Stats Summary**: Total trades, Win rate, Total P&L, Avg P&L, Wins/Losses
- **Region Auto-Classification**: Symbols automatically categorized by market
- **CSV Export**: Download filtered trades with timestamp
- **Columns**: Portfolio, Symbol, Region, Direction, Entry, Exit, P&L, P&L %, Duration, Exit Reason

### Tab 2: 📋 Positions (NEW!)
**Open Positions with Entry Time**
- **Entry Time Column**: Shows when each position was opened (YYYY-MM-DD HH:MM)
- **Sorted by Entry Time**: Most recent positions first
- **Net P&L Summary**: Total P&L across all open positions
- All position details: Entry, Current, P&L, Stop Loss, At Breakeven, Quality, Score
- Height: 400px for better visibility

### Tab 3: 🎯 Signals
**Real-Time Signal Monitoring**
- Top 20 signals from `v3_signals.json`
- **Last Scan Timestamp**: Updates correctly every 60s (fixed!)
- **CHSK Flags**: Shows which portfolios can enter each signal
  - `C` = Conservative, `H` = Hybrid, `S` = Smart, `K` = Carver
  - UPPERCASE = portfolio can enter, dash = blocked
- **Metrics**: Symbol, Score, Direction, Quality, R:R, Flags, Regime OK
- Color-coded quality (EXCELLENT=green, GOOD=gold, FAIR=gray)
- Market regime display (BULL/BEAR)

### Tab 4: ⚠️ Risk
**Risk Metrics & Portfolio Heat**
- **Per-Portfolio Metrics**: Sharpe Ratio, Max Drawdown, Win Rate, Open Positions
- **Color-Coded Status**:
  - 🟢 Green = Good (Sharpe > 1.0, DD < 10%, WR > 50%)
  - 🟡 Yellow = Moderate (Sharpe > 0, DD < 20%, WR > 40%)
  - 🔴 Red = Poor (below thresholds)
- **Portfolio Heat**: Total risk if all stops hit (% of equity)
  - Green < 4%, Yellow < 6%, Red >= 6%

### Tab 5: 📈 Analytics (NEW!)
**Advanced Visualizations**
- **Win Rate Heatmap**: Portfolio × Region matrix (4×4)
  - Color-coded: Red (low WR) → Yellow → Green (high WR)
  - Trade count matrix for context
- **P&L by Region**: Bar chart + stats table
  - Total P&L, Trades, Win Rate by region
- **Top/Worst Symbols**: Side-by-side bar charts
  - Top 10 winners vs Top 10 losers
  - P&L, Trades, Avg P&L per symbol
- **Performance Matrix**: Transposed comparison table
  - All 4 portfolios on 7 metrics
  - Best value highlighted in green

## 🔄 Auto-Refresh

The dashboard automatically refreshes data every **60 seconds** to show the latest:
- Portfolio equity
- Open positions
- Trade history
- Equity curves

No manual refresh needed!

## 📁 Data Sources

The dashboard reads from:
- `data/paper_trading_v4.json` - Portfolio state (equity, positions, trades)
- `data/v4_signals.json` - Real-time signals
- `data/v4_decisions.jsonl` - Decision log

**Note**: The trading bot (`paper_trader_v4.py`) must be running to generate data.

## 🎨 Color Scheme

| Portfolio | Color | Description |
|-----------|-------|-------------|
| CONSERVATIVE | Blue | Defensive, all filters |
| HYBRID | Purple | CARVER stocks + SMART crypto |
| SMART | Orange | CON filters + A1-A5 enhancements |
| CARVER | Red | ATR sizing + Half-Kelly + Regime |
| MAX | Green | CPCV-optimized, crypto-focused |

## 🛠️ Troubleshooting

### Dashboard won't start
```bash
# Check if dependencies installed
pip list | grep streamlit

# Reinstall if needed
pip install -r requirements-dashboard.txt
```

### No data showing
- **Error**: "No portfolio data found"
- **Fix**: Make sure `paper_trader_v4.py` is running
- **Check**: `cat data/paper_trading_v4.json`

### Stale data (not refreshing)
- Hard refresh browser: `Ctrl+Shift+R` (Windows) or `Cmd+Shift+R` (Mac)
- Check auto-refresh is enabled (bottom of page shows "Auto-refreshes every 60 seconds")

### Port already in use
```bash
# Dashboard default port is 8501
# Use a different port:
streamlit run dashboard_app.py --server.port 8502
```

## ✅ Completed Phases

### Phase 1: MVP ✅
- [x] Portfolio comparison
- [x] Open positions table
- [x] Equity curves
- [x] Auto-refresh (60s)

### Phase 2: Core Features ✅
- [x] Trade history table with filters
- [x] Signal monitoring (CHSK flags)
- [x] Risk metrics cards
- [x] CSV export for all tables

### Phase 3: Advanced Analytics ✅
- [x] Win rate heatmap (portfolio × region)
- [x] Region/symbol breakdown charts
- [x] Performance comparison matrix
- [x] Top winners/losers analysis

### UI Optimizations ✅
- [x] Sidebar removed (maximized viewport)
- [x] Top padding minimized (~64px saved)
- [x] Custom CSS injection
- [x] Dedicated Positions tab
- [x] Entry time tracking
- [x] Signals timestamp fix

## 📈 Future Enhancements (Phase 4 - Optional)

- [ ] Alert banners (kill switch, circuit breakers)
- [ ] Configuration display (read-only config.yaml)
- [ ] Excel export (in addition to CSV)
- [ ] Date range selector for equity curves
- [ ] Mobile responsive layout optimization

## 🧑‍💻 Technical Details

### File Structure
```
tradebot/
├── dashboard_app.py                    # Main Streamlit app
├── src/
│   └── dashboard/
│       ├── __init__.py
│       └── data_loader.py              # Data loading + caching
├── requirements-dashboard.txt          # Dependencies
└── start_dashboard.bat                 # Windows launcher
```

### Technology Stack
- **Streamlit** 1.30+ - Web framework
- **Plotly** 5.18+ - Interactive charts
- **Pandas** 1.5+ - Data processing
- **streamlit-autorefresh** 0.0.1+ - Auto-refresh component

### Performance
- **Page load**: < 2 seconds (Phase 1)
- **Cache TTL**: 60 seconds (portfolio state), 300 seconds (decisions)
- **Data sources**: JSON files (no database needed)

### Caching Strategy
Data loading functions use `@st.cache_data` decorator:
- `load_portfolio_state()` - Cached for 60s
- `load_signals()` - Cached for 60s
- `load_decisions()` - Cached for 300s (5 minutes)

Cache invalidates automatically when files change (mtime check).

## 📝 Notes

- Dashboard is **read-only** - does not modify trading bot state
- Runs independently of trading bot (can restart dashboard without affecting trades)
- Safe to run during active trading
- No authentication required (localhost only)

## 🆘 Support

For issues or feature requests:
1. Check `logs/paper_trader_v3.log` for trading bot errors
2. Check browser console (F12) for JavaScript errors
3. Restart dashboard: `Ctrl+C` then `streamlit run dashboard_app.py`

---

**Version**: 1.0.0 (Phase 1 MVP)
**Last Updated**: 2026-01-27
