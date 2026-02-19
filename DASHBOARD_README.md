# Trading Dashboard - Real-Time Web UI

Web-based HTML dashboard for monitoring the 5-portfolio trading bot (CON/HYB/SMA/CAR/MAX) in real-time.

**Current Version**: v3.62.0

## 🚀 Quick Start

### Launch Dashboard

```bash
python scripts/serve_dashboard.py
```

**Access**: http://localhost:8050

The dashboard serves static HTML with JavaScript that polls the data JSON files every 5 seconds for real-time updates.

## 📊 Features

**Single Page Dashboard** with portfolio filtering and interactive charts.

### Portfolio Overview
- Side-by-side comparison of 6 portfolios (CON, HYBRID, SMART, CARVER, MAX, IB Live)
- Key metrics: Equity, Total P&L, Win Rate, Sharpe Ratio, Max Drawdown
- Color-coded performance (green = profit, red = loss)
- Portfolio filter buttons to show/hide specific portfolios

### Open Positions Table
- All positions across portfolios
- Real-time P&L updates
- Entry time, entry price, current price
- Stop loss levels, target price, R:R ratio
- Signal quality and score
- Unrealized P&L and % gain
- Sortable by any column

### Interactive Candlestick Charts
- Individual chart per position
- 4-hour OHLCV data
- Entry price horizontal line
- Stop loss and target price markers
- Trailing stop indicator
- Hover tooltips with exact values
- Zoom and pan controls

### Equity Curves
- Interactive time-series chart (Plotly)
- All 6 portfolio curves overlaid
- Zoom, pan, toggle portfolios
- Hover tooltips with exact values
- $10K initial capital reference line

### Trade History
- Complete trade log with filters
- Columns: Portfolio, Symbol, Entry, Exit, P&L, P&L %, Duration, Exit Reason
- Stats Summary: Total trades, Win rate, Total P&L, Avg P&L
- Sortable by any column
- Multi-value column filters with localStorage persistence (click filter icon on header)
- Column sum totals in table footer for numeric columns (P&L, fees, etc.)

## 🔄 Auto-Refresh

The dashboard automatically polls for updates every **5 seconds** to show the latest:
- Portfolio equity
- Open positions
- Current prices
- Trade history
- Equity curves

**Refresh Method**: JavaScript `fetch()` polls the data files without full page reload.

## 📁 Data Sources

The dashboard reads from:
- `data/paper_trading_v4.json` - V4 portfolio state (equity, positions, trades)
- `data/ib_live_v4.json` - IB Live portfolio state
- `data/v4_ohlcv_cache.json` - 4-hour OHLCV data for candlestick charts

**Note**: The trading bot (`paper_trader_v4.py` or `ib_live_v4.py`) must be running to generate data.

## 🎨 Color Scheme

| Portfolio | Color | Description |
|-----------|-------|-------------|
| CONSERVATIVE | Blue | Defensive, all filters |
| HYBRID | Purple | CARVER stocks + SMART crypto |
| SMART | Orange | CON filters + A1-A5 enhancements |
| CARVER | Red | ATR sizing + Half-Kelly + Regime |
| MAX | Green | CPCV-optimized, crypto-focused |
| IB Live | Dark Gray | Interactive Brokers live trading |

## 🛠️ Troubleshooting

### Dashboard won't start
```bash
# Check Python version (3.11+ recommended)
python --version

# Run directly
python scripts/serve_dashboard.py
```

### No data showing
- **Error**: "No portfolio data found"
- **Fix**: Make sure `paper_trader_v4.py` or `ib_live_v4.py` is running
- **Check**: `cat data/paper_trading_v4.json`

### Stale data (not refreshing)
- Hard refresh browser: `Ctrl+Shift+R` (Windows) or `Cmd+Shift+R` (Mac)
- Check browser console (F12) for JavaScript errors
- Verify data files are updating: `ls -lh data/*.json`

### Port already in use
```bash
# Dashboard default port is 8050
# Kill existing process:
python daemon_watchdog.py --stop-all

# Or manually find and kill:
# Windows: netstat -ano | findstr :8050
# Linux/Mac: lsof -i :8050
```

## 📈 Future Enhancements (Optional)

- [ ] Alert banners (kill switch, circuit breakers)
- [ ] Configuration display (read-only config.yaml)
- [ ] Date range selector for equity curves
- [ ] Mobile responsive layout optimization
- [ ] WebSocket for push updates (instead of polling)

## 🧑‍💻 Technical Details

### File Structure
```
tradebot/
├── scripts/
│   └── serve_dashboard.py              # HTTP server (port 8050)
├── templates/
│   └── dashboard.html                  # Static HTML + embedded JavaScript
└── data/
    ├── paper_trading_v4.json           # V4 portfolio state
    ├── ib_live_v4.json                 # IB Live portfolio state
    └── v4_ohlcv_cache.json             # 4H candlestick data
```

### Technology Stack
- **Python HTTP Server** - Serves static HTML
- **Plotly.js** - Interactive charts (CDN)
- **Vanilla JavaScript** - No framework dependencies
- **Fetch API** - Polls JSON files every 5 seconds

### Performance
- **Page load**: < 1 second
- **Update interval**: 5 seconds
- **Data sources**: JSON files (no database needed)
- **Network overhead**: Minimal (only JSON diffs)

## 📝 Notes

- Dashboard is **read-only** - does not modify trading bot state
- Runs independently of trading bot (can restart dashboard without affecting trades)
- Safe to run during active trading
- No authentication required (localhost only)
- Uses manual refresh (F5) to reload HTML, automatic polling for data updates

## 🆘 Support

For issues or feature requests:
1. Check `logs/paper_trader_v4.log` for trading bot errors
2. Check browser console (F12) for JavaScript errors
3. Restart dashboard: `Ctrl+C` then `python scripts/serve_dashboard.py`

---

**Version**: v3.59.0
**Last Updated**: 2026-02-16
