#!/usr/bin/env python3
"""
Generate a professional HTML trading dashboard report.

Reads paper_trading_v4.json and v4_signals.json, produces a self-contained
HTML file suitable for viewing in any browser.

Usage:
    python scripts/generate_html_dashboard.py
    python scripts/generate_html_dashboard.py --output reports/my_report.html
"""

import argparse
import html as html_mod
import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
REPORTS_DIR = PROJECT_ROOT / "reports"

STATE_FILE = DATA_DIR / "paper_trading_v4.json"
SIGNALS_FILE = DATA_DIR / "v4_signals.json"
IB_STATE_FILE = DATA_DIR / "ib_live_v4.json"

PORTFOLIO_COLORS = {
    "conservative": "#3b82f6",
    "hybrid": "#8b5cf6",
    "smart": "#06b6d4",
    "carver": "#f59e0b",
    "max": "#ef4444",
}
PORTFOLIO_SHORT = {
    "conservative": "CON",
    "hybrid": "HYB",
    "smart": "SMT",
    "carver": "CVR",
    "max": "MAX",
}

QUALITY_COLORS = {
    "EXCELLENT": "#00c853",
    "GOOD": "#ffd600",
    "FAIR": "#9e9e9e",
    "POOR": "#ff1744",
}

EXIT_REASON_COLORS = {
    "STOP_LOSS": "#ff1744",
    "TRAILING_STOP": "#ff9100",
    "TARGET": "#00c853",
    "TIME_EXIT": "#9e9e9e",
    "PARTIAL_PROFIT": "#00bcd4",
    "EOD_CLOSE": "#7c4dff",
    "SIGNAL_EXIT": "#ffd600",
    "MANUAL": "#e0e0e0",
    "PROTECTIVE_CLOSE": "#ff5252",
}


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def classify_symbol(sym: str) -> str:
    s = sym.upper()
    if s.endswith("-USD") or s in ("BTC", "ETH", "SOL"):
        return "CRYPTO"
    if s.endswith("-FUT"):
        if any(s.startswith(c) for c in ("MET", "BTC", "ETH")):
            return "CRYPTO"
        return "FUTURES"
    if s.endswith("-FX"):
        return "FOREX"
    if s.endswith("-CFD"):
        return "CFD"
    for suffix in (
        ".L",
        ".MC",
        ".PA",
        ".MI",
        ".DE",
        ".AS",
        ".SW",
        ".ST",
        ".HE",
        ".OL",
        ".CO",
    ):
        if s.endswith(suffix):
            return "EU"
    for suffix in (".T", ".HK", ".SI", ".KS", ".NS", ".AX"):
        if s.endswith(suffix):
            return "ASIA"
    if s.endswith((".BA", ".JO", ".SA")):
        return "EMERGING"
    return "US"


def fmt_money(val: float, show_sign: bool = False) -> str:
    prefix = "+" if show_sign and val > 0 else ""
    return f"{prefix}${val:,.2f}"


def fmt_pct(val: float, show_sign: bool = False) -> str:
    prefix = "+" if show_sign and val > 0 else ""
    return f"{prefix}{val:.2f}%"


def fmt_price(val: float) -> str:
    if abs(val) < 1:
        return f"${val:.4f}"
    if abs(val) < 100:
        return f"${val:.2f}"
    return f"${val:,.2f}"


def fmt_shares(val: float) -> str:
    if val == int(val):
        return str(int(val))
    return f"{val:.4f}"


def fmt_time(ts_str: str) -> str:
    if not ts_str:
        return "-"
    try:
        dt = datetime.fromisoformat(ts_str)
        return dt.strftime("%b %d %H:%M")
    except (ValueError, TypeError):
        return ts_str[:16]


def fmt_duration(entry_str: str, exit_str: str = "") -> str:
    if not entry_str:
        return "-"
    try:
        entry_dt = datetime.fromisoformat(entry_str)
        exit_dt = datetime.fromisoformat(exit_str) if exit_str else datetime.now()
        delta = exit_dt - entry_dt
        hours = delta.total_seconds() / 3600
        if hours < 1:
            return f"{int(delta.total_seconds() / 60)}m"
        if hours < 24:
            return f"{hours:.1f}h"
        days = hours / 24
        return f"{days:.1f}d"
    except (ValueError, TypeError):
        return "-"


def pnl_class(val: float) -> str:
    if val > 0:
        return "positive"
    if val < 0:
        return "negative"
    return "neutral"


def calc_heat(positions: list, equity: float) -> float:
    if equity <= 0:
        return 0.0
    total_risk = 0.0
    for pos in positions:
        entry = pos.get("entry_price", 0)
        stop = pos.get("stop_loss", 0)
        shares = pos.get("shares", 0)
        mult = pos.get("multiplier", 1.0)
        if entry and stop:
            risk = abs(entry - stop) * abs(shares) * mult
            total_risk += risk
    return (total_risk / equity) * 100


def position_progress(pos: dict) -> float:
    """Where is current price between stop and target? 0% = at stop, 100% = at target."""
    entry = pos.get("entry_price", 0)
    stop = pos.get("stop_loss", 0)
    target = pos.get("target", 0)
    current = pos.get("current_price", entry)
    direction = pos.get("direction", "long")

    if direction == "long":
        total_range = target - stop
        if total_range <= 0:
            return 50.0
        return max(0, min(100, ((current - stop) / total_range) * 100))
    else:
        total_range = stop - target
        if total_range <= 0:
            return 50.0
        return max(0, min(100, ((stop - current) / total_range) * 100))


def build_html(state: dict, signals: dict) -> str:
    now = datetime.now()
    portfolios = state.get("portfolios", state)
    metadata = state.get("metadata", {})

    # Aggregate data
    total_equity = 0.0
    total_pnl = 0.0
    total_commissions = 0.0
    total_open = 0
    total_trades_count = 0
    total_wins = 0
    total_losses = 0
    all_positions = []
    all_trades = []

    for pname, pdata in portfolios.items():
        if not isinstance(pdata, dict):
            continue
        eq = pdata.get("equity", 10000.0)
        total_equity += eq
        total_pnl += pdata.get("total_pnl", 0.0)
        total_commissions += pdata.get("total_commissions", 0.0)
        total_trades_count += pdata.get("total_trades", 0)
        total_wins += pdata.get("wins", 0)
        total_losses += pdata.get("losses", 0)
        total_open += pdata.get("open_positions", 0)

        for pos in pdata.get("position_details", []):
            pos["_portfolio"] = pname
            pos["_portfolio_short"] = PORTFOLIO_SHORT.get(pname, pname[:3].upper())
            pos["_portfolio_color"] = PORTFOLIO_COLORS.get(pname, "#888")
            pos["_region"] = classify_symbol(pos.get("symbol", ""))
            all_positions.append(pos)

        for trade in pdata.get("trades_history", []):
            trade_copy = trade.copy()
            trade_copy["_portfolio"] = pname
            trade_copy["_portfolio_short"] = PORTFOLIO_SHORT.get(
                pname, pname[:3].upper()
            )
            trade_copy["_portfolio_color"] = PORTFOLIO_COLORS.get(pname, "#888")
            trade_copy["_region"] = classify_symbol(trade.get("symbol", ""))
            all_trades.append(trade_copy)

    # Sort positions by entry time (newest first)
    all_positions.sort(key=lambda p: p.get("entry_time", ""), reverse=True)
    # Sort trades by exit time (newest first)
    all_trades.sort(key=lambda t: t.get("exit_time", ""), reverse=True)

    total_wr = (
        (total_wins / (total_wins + total_losses) * 100)
        if (total_wins + total_losses) > 0
        else 0
    )

    # Signals
    sig_list = signals.get("signals", [])
    regime = metadata.get("current_regime", signals.get("regime", "UNKNOWN"))
    crypto_regime = metadata.get("crypto_regime", signals.get("crypto_regime", "-"))
    vix = metadata.get("current_vix", signals.get("vix", 0))

    # Best portfolio
    best_pf = max(
        portfolios.items(),
        key=lambda x: x[1].get("total_pnl", 0) if isinstance(x[1], dict) else 0,
    )
    best_name = best_pf[0]

    # Build HTML sections
    html_parts = []
    html_parts.append(_html_head(now))
    html_parts.append(_html_header(now, regime, crypto_regime, vix, state))
    html_parts.append(
        _html_kpi_strip(
            total_equity,
            total_pnl,
            total_open,
            total_wr,
            total_trades_count,
            total_commissions,
            best_name,
        )
    )
    html_parts.append(_html_portfolio_cards(portfolios))
    html_parts.append(_html_positions_table(all_positions))
    html_parts.append(_html_trades_table(all_trades))
    html_parts.append(_html_signals_table(sig_list, signals))
    html_parts.append(_html_risk_section(portfolios))
    html_parts.append(_html_analytics(portfolios, all_trades))
    html_parts.append(_html_footer(now))
    html_parts.append(_html_scripts(portfolios, all_trades))
    html_parts.append("</body></html>")
    return "\n".join(html_parts)


def _html_head(now: datetime) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Trading Dashboard - {now.strftime("%Y-%m-%d %H:%M")}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js"></script>
<style>
:root {{
    --bg-primary: #0d1117;
    --bg-secondary: #161b22;
    --bg-tertiary: #21262d;
    --bg-card: #161b22;
    --border: #30363d;
    --border-light: #484f58;
    --text-primary: #e6edf3;
    --text-secondary: #8b949e;
    --text-muted: #6e7681;
    --accent-blue: #58a6ff;
    --accent-cyan: #39d2c0;
    --accent-green: #3fb950;
    --accent-red: #f85149;
    --accent-orange: #d29922;
    --accent-purple: #bc8cff;
    --accent-yellow: #e3b341;
    --positive: #3fb950;
    --negative: #f85149;
    --neutral: #8b949e;
    --shadow: 0 1px 3px rgba(0,0,0,0.3), 0 4px 6px rgba(0,0,0,0.2);
    --shadow-lg: 0 4px 12px rgba(0,0,0,0.4), 0 8px 24px rgba(0,0,0,0.3);
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif;
    background: var(--bg-primary);
    color: var(--text-primary);
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
}}
.container {{ max-width: 1600px; margin: 0 auto; padding: 16px 24px; }}

/* ─── HEADER ──────────────────── */
.dashboard-header {{
    display: flex; justify-content: space-between; align-items: center;
    padding: 16px 24px; border-bottom: 1px solid var(--border);
    background: var(--bg-secondary);
}}
.header-left h1 {{
    font-size: 1.5rem; font-weight: 700; color: var(--text-primary);
    display: flex; align-items: center; gap: 10px;
}}
.header-left h1 span.logo {{
    background: linear-gradient(135deg, var(--accent-cyan), var(--accent-blue));
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    font-weight: 800;
}}
.header-left .subtitle {{ color: var(--text-secondary); font-size: 0.85rem; margin-top: 2px; }}
.header-right {{ display: flex; gap: 16px; align-items: center; }}
.badge {{
    display: inline-flex; align-items: center; gap: 6px;
    padding: 4px 12px; border-radius: 20px; font-size: 0.8rem; font-weight: 600;
}}
.badge-regime {{
    background: rgba(88,166,255,0.15); color: var(--accent-blue); border: 1px solid rgba(88,166,255,0.3);
}}
.badge-vix {{
    border: 1px solid rgba(227,179,65,0.3);
}}
.badge-vix.low {{ background: rgba(63,185,80,0.15); color: var(--accent-green); border-color: rgba(63,185,80,0.3); }}
.badge-vix.normal {{ background: rgba(227,179,65,0.15); color: var(--accent-yellow); border-color: rgba(227,179,65,0.3); }}
.badge-vix.high {{ background: rgba(248,81,73,0.15); color: var(--accent-red); border-color: rgba(248,81,73,0.3); }}
.badge-active {{
    background: rgba(63,185,80,0.15); color: var(--accent-green); border: 1px solid rgba(63,185,80,0.3);
}}
.pulse {{ animation: pulse 2s ease-in-out infinite; }}
@keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.5; }} }}

/* ─── NAV ──────────────────── */
.nav {{
    display: flex; gap: 0; border-bottom: 1px solid var(--border);
    background: var(--bg-secondary); padding: 0 24px; overflow-x: auto;
}}
.nav a {{
    color: var(--text-secondary); text-decoration: none; padding: 10px 16px;
    font-size: 0.85rem; font-weight: 500; border-bottom: 2px solid transparent;
    white-space: nowrap; transition: all 0.15s;
}}
.nav a:hover {{ color: var(--text-primary); border-bottom-color: var(--border-light); }}
.nav a.active {{ color: var(--accent-cyan); border-bottom-color: var(--accent-cyan); }}

/* ─── KPI STRIP ──────────────── */
.kpi-strip {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 1px; background: var(--border); margin: 0;
}}
.kpi-card {{
    background: var(--bg-secondary); padding: 16px 20px; text-align: center;
}}
.kpi-card .kpi-label {{ color: var(--text-muted); font-size: 0.7rem; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 600; }}
.kpi-card .kpi-value {{ font-size: 1.6rem; font-weight: 700; margin: 4px 0; font-variant-numeric: tabular-nums; }}
.kpi-card .kpi-sub {{ font-size: 0.75rem; color: var(--text-secondary); }}

/* ─── SECTIONS ──────────────── */
.section {{
    margin: 24px 0;
}}
.section-header {{
    display: flex; justify-content: space-between; align-items: center;
    margin-bottom: 16px; padding-bottom: 8px;
    border-bottom: 1px solid var(--border);
}}
.section-header h2 {{
    font-size: 1.1rem; font-weight: 600; color: var(--text-primary);
    display: flex; align-items: center; gap: 8px;
}}
.section-header .count {{
    background: var(--bg-tertiary); color: var(--text-secondary);
    padding: 2px 8px; border-radius: 10px; font-size: 0.75rem; font-weight: 500;
}}

/* ─── PORTFOLIO CARDS ────────── */
.portfolio-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 16px;
}}
.pf-card {{
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 8px;
    padding: 20px; position: relative; overflow: hidden;
    transition: border-color 0.15s;
}}
.pf-card:hover {{ border-color: var(--border-light); }}
.pf-card .pf-accent {{
    position: absolute; top: 0; left: 0; right: 0; height: 3px;
}}
.pf-card .pf-name {{
    font-size: 0.75rem; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.1em; margin-bottom: 12px;
}}
.pf-card .pf-equity {{
    font-size: 1.8rem; font-weight: 700; font-variant-numeric: tabular-nums;
    margin-bottom: 4px;
}}
.pf-card .pf-pnl {{ font-size: 0.9rem; font-weight: 600; margin-bottom: 16px; }}
.pf-card .pf-metrics {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 8px;
}}
.pf-card .pf-metric {{
    display: flex; flex-direction: column;
}}
.pf-card .pf-metric-label {{ font-size: 0.65rem; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; }}
.pf-card .pf-metric-value {{ font-size: 0.9rem; font-weight: 600; font-variant-numeric: tabular-nums; }}
.pf-card .pf-best {{
    position: absolute; top: 12px; right: 12px;
    font-size: 0.7rem; background: rgba(63,185,80,0.15); color: var(--accent-green);
    padding: 2px 8px; border-radius: 4px; font-weight: 600;
}}

/* ─── TABLES ──────────────────── */
.table-wrapper {{
    overflow-x: auto; border: 1px solid var(--border); border-radius: 8px;
    background: var(--bg-card);
}}
table {{
    width: 100%; border-collapse: collapse; font-size: 0.82rem;
    font-variant-numeric: tabular-nums;
}}
thead th {{
    background: var(--bg-tertiary); color: var(--text-secondary);
    padding: 10px 12px; text-align: left; font-weight: 600;
    font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.04em;
    border-bottom: 1px solid var(--border); white-space: nowrap;
    cursor: pointer; user-select: none; position: sticky; top: 0; z-index: 1;
}}
thead th:hover {{ color: var(--text-primary); }}
thead th .sort-arrow {{ font-size: 0.6rem; margin-left: 4px; opacity: 0.4; }}
thead th.sorted .sort-arrow {{ opacity: 1; color: var(--accent-cyan); }}
tbody td {{
    padding: 8px 12px; border-bottom: 1px solid var(--border);
    white-space: nowrap;
}}
tbody tr {{ transition: background 0.1s; }}
tbody tr:hover {{ background: rgba(88,166,255,0.04); }}
tbody tr:last-child td {{ border-bottom: none; }}

.positive {{ color: var(--positive); }}
.negative {{ color: var(--negative); }}
.neutral {{ color: var(--neutral); }}
.text-muted {{ color: var(--text-muted); }}

/* ─── POSITION PROGRESS BAR ──── */
.pos-progress {{
    width: 120px; height: 6px; background: var(--bg-tertiary);
    border-radius: 3px; overflow: hidden; position: relative;
}}
.pos-progress-fill {{
    height: 100%; border-radius: 3px; transition: width 0.3s;
}}
.pos-progress-entry {{
    position: absolute; top: -2px; height: 10px; width: 2px;
    background: var(--text-secondary); z-index: 1;
}}

/* ─── BADGES ──────────────────── */
.quality-badge {{
    display: inline-block; padding: 1px 6px; border-radius: 3px;
    font-size: 0.7rem; font-weight: 600; letter-spacing: 0.03em;
}}
.direction-badge {{
    display: inline-flex; align-items: center; gap: 3px;
    font-weight: 600; font-size: 0.8rem;
}}
.direction-badge.long {{ color: var(--accent-green); }}
.direction-badge.short {{ color: var(--accent-red); }}
.portfolio-tag {{
    display: inline-block; padding: 1px 6px; border-radius: 3px;
    font-size: 0.7rem; font-weight: 700; letter-spacing: 0.05em;
}}
.breakeven-badge {{
    display: inline-block; padding: 1px 5px; border-radius: 3px;
    font-size: 0.65rem; font-weight: 600; background: rgba(63,185,80,0.15);
    color: var(--accent-green);
}}
.partial-badge {{
    display: inline-block; padding: 1px 5px; border-radius: 3px;
    font-size: 0.65rem; font-weight: 600; background: rgba(57,210,192,0.15);
    color: var(--accent-cyan);
}}
.exit-badge {{
    display: inline-block; padding: 2px 8px; border-radius: 3px;
    font-size: 0.7rem; font-weight: 600;
}}
.region-badge {{
    display: inline-block; padding: 1px 5px; border-radius: 3px;
    font-size: 0.65rem; font-weight: 600; background: var(--bg-tertiary);
    color: var(--text-secondary);
}}

/* ─── SIGNAL FLAGS ────────────── */
.flag {{ display: inline-block; width: 18px; text-align: center; font-weight: 700; font-size: 0.75rem; }}
.flag.holding {{ color: var(--accent-cyan); }}
.flag.pass {{ color: var(--accent-green); }}
.flag.blocked {{ color: var(--text-muted); }}

/* ─── RISK CARDS ──────────────── */
.risk-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 16px;
}}
.risk-card {{
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 8px;
    padding: 16px;
}}
.risk-card h3 {{
    font-size: 0.8rem; color: var(--text-secondary); margin-bottom: 12px;
    text-transform: uppercase; letter-spacing: 0.05em;
}}
.heat-bar {{
    height: 8px; background: var(--bg-tertiary); border-radius: 4px;
    overflow: hidden; margin: 8px 0;
}}
.heat-bar-fill {{
    height: 100%; border-radius: 4px; transition: width 0.3s;
}}
.risk-metric {{
    display: flex; justify-content: space-between; align-items: center;
    padding: 6px 0; border-bottom: 1px solid var(--border);
}}
.risk-metric:last-child {{ border-bottom: none; }}
.risk-metric .label {{ color: var(--text-secondary); font-size: 0.8rem; }}
.risk-metric .value {{ font-weight: 600; font-size: 0.85rem; font-variant-numeric: tabular-nums; }}

/* ─── ANALYTICS ──────────────── */
.analytics-grid {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 16px;
}}
.chart-card {{
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 8px;
    padding: 16px;
}}
.chart-card h3 {{
    font-size: 0.8rem; color: var(--text-secondary); margin-bottom: 12px;
    text-transform: uppercase; letter-spacing: 0.05em;
}}
.chart-container {{ position: relative; height: 280px; }}

/* ─── RESPONSIVE ──────────────── */
@media (max-width: 1024px) {{
    .analytics-grid {{ grid-template-columns: 1fr; }}
}}
@media (max-width: 768px) {{
    .container {{ padding: 8px 12px; }}
    .dashboard-header {{ flex-direction: column; gap: 12px; padding: 12px 16px; }}
    .kpi-strip {{ grid-template-columns: repeat(3, 1fr); }}
    .portfolio-grid {{ grid-template-columns: 1fr; }}
    .risk-grid {{ grid-template-columns: 1fr; }}
    .nav {{ padding: 0 12px; }}
}}
@media print {{
    body {{ background: #fff; color: #000; }}
    .nav {{ display: none; }}
    table {{ font-size: 0.7rem; }}
}}
</style>
</head>
<body>"""


def _html_header(
    now: datetime, regime: str, crypto_regime: str, vix: float, state: dict
) -> str:
    ts = state.get("timestamp", now.isoformat())
    try:
        ts_dt = datetime.fromisoformat(ts)
        ts_str = ts_dt.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        ts_str = str(ts)

    vix_class = "low" if vix < 15 else ("high" if vix > 25 else "normal")
    vix_val = f"{vix:.1f}" if vix else "-"

    regime_display = regime.replace("_", " ").title()

    return f"""
<div class="dashboard-header">
    <div class="header-left">
        <h1><span class="logo">TRADEBOT</span> Dashboard</h1>
        <div class="subtitle">Last update: {ts_str} &middot; v3.51.0</div>
    </div>
    <div class="header-right">
        <span class="badge badge-regime">Market: {regime_display}</span>
        <span class="badge badge-regime">Crypto: {crypto_regime}</span>
        <span class="badge badge-vix {vix_class}">VIX {vix_val}</span>
        <span class="badge badge-active"><span class="pulse">&#9679;</span> Active</span>
    </div>
</div>
<nav class="nav">
    <a href="#overview" class="active">Overview</a>
    <a href="#positions">Positions</a>
    <a href="#trades">Trades</a>
    <a href="#signals">Signals</a>
    <a href="#risk">Risk</a>
    <a href="#analytics">Analytics</a>
</nav>"""


def _html_kpi_strip(
    total_equity: float,
    total_pnl: float,
    total_open: int,
    total_wr: float,
    total_trades: int,
    total_commissions: float,
    best_name: str,
) -> str:
    pnl_cls = pnl_class(total_pnl)
    pnl_pct = (total_pnl / 50000.0) * 100  # 5 portfolios x $10K
    best_short = PORTFOLIO_SHORT.get(best_name, best_name[:3].upper())

    return f"""
<div class="kpi-strip">
    <div class="kpi-card">
        <div class="kpi-label">Total AUM (5 Portfolios)</div>
        <div class="kpi-value">{fmt_money(total_equity)}</div>
        <div class="kpi-sub">Initial: $50,000</div>
    </div>
    <div class="kpi-card">
        <div class="kpi-label">Total Net P&amp;L</div>
        <div class="kpi-value {pnl_cls}">{fmt_money(total_pnl, show_sign=True)}</div>
        <div class="kpi-sub">{fmt_pct(pnl_pct, show_sign=True)}</div>
    </div>
    <div class="kpi-card">
        <div class="kpi-label">Open Positions</div>
        <div class="kpi-value">{total_open}</div>
        <div class="kpi-sub">Across 5 portfolios</div>
    </div>
    <div class="kpi-card">
        <div class="kpi-label">Win Rate</div>
        <div class="kpi-value">{total_wr:.1f}%</div>
        <div class="kpi-sub">{total_trades} total trades</div>
    </div>
    <div class="kpi-card">
        <div class="kpi-label">Commissions Paid</div>
        <div class="kpi-value negative">{fmt_money(total_commissions)}</div>
        <div class="kpi-sub">All portfolios</div>
    </div>
    <div class="kpi-card">
        <div class="kpi-label">Best Performer</div>
        <div class="kpi-value" style="color: {PORTFOLIO_COLORS.get(best_name, "#888")}">{best_short}</div>
        <div class="kpi-sub">Highest P&amp;L</div>
    </div>
</div>"""


def _html_portfolio_cards(portfolios: dict) -> str:
    cards = []
    best_pnl = max(
        (p.get("total_pnl", 0) for p in portfolios.values() if isinstance(p, dict)),
        default=0,
    )

    for pname in ["conservative", "hybrid", "smart", "carver", "max"]:
        pdata = portfolios.get(pname, {})
        if not isinstance(pdata, dict):
            continue
        color = PORTFOLIO_COLORS.get(pname, "#888")
        short = PORTFOLIO_SHORT.get(pname, pname[:3].upper())
        equity = pdata.get("equity", 10000.0)
        pnl = pdata.get("total_pnl", 0.0)
        pnl_pct = pdata.get("pnl_pct", 0.0)
        wr = pdata.get("win_rate", 0)
        dd = pdata.get("max_drawdown", 0)
        _trades = pdata.get("total_trades", 0)
        wins = pdata.get("wins", 0)
        losses = pdata.get("losses", 0)
        nopen = pdata.get("open_positions", 0)
        comm = pdata.get("total_commissions", 0)
        heat = calc_heat(pdata.get("position_details", []), equity)

        is_best = pnl == best_pnl and pnl > 0
        best_html = '<span class="pf-best">LEADER</span>' if is_best else ""

        cards.append(f"""
    <div class="pf-card">
        <div class="pf-accent" style="background: {color}"></div>
        {best_html}
        <div class="pf-name" style="color: {color}">{short} &mdash; {pname.title()}</div>
        <div class="pf-equity">{fmt_money(equity)}</div>
        <div class="pf-pnl {pnl_class(pnl)}">{fmt_money(pnl, show_sign=True)} ({fmt_pct(pnl_pct, show_sign=True)})</div>
        <div class="pf-metrics">
            <div class="pf-metric">
                <span class="pf-metric-label">Win / Loss</span>
                <span class="pf-metric-value">{wins}W / {losses}L</span>
            </div>
            <div class="pf-metric">
                <span class="pf-metric-label">Win Rate</span>
                <span class="pf-metric-value">{wr:.1f}%</span>
            </div>
            <div class="pf-metric">
                <span class="pf-metric-label">Open</span>
                <span class="pf-metric-value">{nopen}</span>
            </div>
            <div class="pf-metric">
                <span class="pf-metric-label">Max DD</span>
                <span class="pf-metric-value negative">{dd:.2f}%</span>
            </div>
            <div class="pf-metric">
                <span class="pf-metric-label">Heat</span>
                <span class="pf-metric-value {"negative" if heat > 4 else "positive"}">{heat:.1f}%</span>
            </div>
            <div class="pf-metric">
                <span class="pf-metric-label">Commissions</span>
                <span class="pf-metric-value text-muted">{fmt_money(comm)}</span>
            </div>
        </div>
    </div>""")

    return f"""
<div class="container">
<div class="section" id="overview">
    <div class="section-header">
        <h2>Portfolio Performance</h2>
    </div>
    <div class="portfolio-grid">
        {"".join(cards)}
    </div>
</div>"""


def _html_positions_table(positions: list) -> str:
    if not positions:
        return """
<div class="section" id="positions">
    <div class="section-header"><h2>Open Positions <span class="count">0</span></h2></div>
    <div class="table-wrapper"><p style="padding:24px;text-align:center;color:var(--text-muted)">No open positions</p></div>
</div>"""

    rows = []
    for pos in positions:
        sym = html_mod.escape(pos.get("symbol", ""))
        pf_short = pos.get("_portfolio_short", "")
        pf_color = pos.get("_portfolio_color", "#888")
        region = pos.get("_region", "US")
        direction = pos.get("direction", "long")
        entry = pos.get("entry_price", 0)
        current = pos.get("current_price", entry)
        shares = pos.get("shares", 0)
        pnl = pos.get("pnl", 0)
        pnl_pct = pos.get("pnl_pct", 0)
        stop = pos.get("stop_loss", 0)
        trailing = pos.get("trailing_stop", 0)
        target = pos.get("target", 0)
        at_be = pos.get("at_breakeven", False)
        quality = pos.get("signal_quality", "")
        score = pos.get("signal_score", 0)
        atr = pos.get("atr", 0)
        mae = pos.get("mae", 0)
        mfe = pos.get("mfe", 0)
        entry_time = pos.get("entry_time", "")
        partial = pos.get("partial_exit_done", False)
        orig_shares = pos.get("original_shares", shares)
        mult = pos.get("multiplier", 1.0)
        _margin = pos.get("margin_cost", 0.0)
        resets = pos.get("trailing_resets", 0)
        holds = pos.get("trailing_holds", 0)
        _vol_ratio = pos.get("entry_volume_ratio", 1.0)

        progress = position_progress(pos)
        progress_color = "var(--accent-green)" if pnl >= 0 else "var(--accent-red)"

        # Entry marker position relative to stop-target range
        if direction == "long":
            total_range = target - stop
            entry_pct = ((entry - stop) / total_range * 100) if total_range > 0 else 50
        else:
            total_range = stop - target
            entry_pct = ((stop - entry) / total_range * 100) if total_range > 0 else 50
        entry_pct = max(0, min(100, entry_pct))

        dir_arrow = "&#9650;" if direction == "long" else "&#9660;"
        dir_cls = "long" if direction == "long" else "short"
        q_color = QUALITY_COLORS.get(quality, "#888")
        be_html = '<span class="breakeven-badge">BE</span>' if at_be else ""
        partial_html = (
            f'<span class="partial-badge">{fmt_shares(shares)}/{fmt_shares(orig_shares)}</span>'
            if partial
            else ""
        )

        duration = fmt_duration(entry_time)
        notional = abs(shares * current * mult)

        rows.append(f"""
        <tr>
            <td><span class="portfolio-tag" style="background:rgba({_hex_to_rgb(pf_color)},0.15);color:{pf_color}">{pf_short}</span></td>
            <td><strong>{sym}</strong> <span class="region-badge">{region}</span></td>
            <td><span class="direction-badge {dir_cls}">{dir_arrow} {direction.upper()}</span></td>
            <td>{fmt_price(entry)}</td>
            <td><strong>{fmt_price(current)}</strong></td>
            <td class="{pnl_class(pnl)}"><strong>{fmt_money(pnl, show_sign=True)}</strong></td>
            <td class="{pnl_class(pnl_pct)}">{fmt_pct(pnl_pct, show_sign=True)}</td>
            <td>{fmt_shares(shares)} {partial_html}</td>
            <td>{fmt_money(notional)}</td>
            <td>
                <div class="pos-progress">
                    <div class="pos-progress-fill" style="width:{progress:.0f}%;background:{progress_color}"></div>
                    <div class="pos-progress-entry" style="left:{entry_pct:.0f}%"></div>
                </div>
            </td>
            <td>{fmt_price(stop)}</td>
            <td>{fmt_price(trailing)}</td>
            <td>{fmt_price(target)}</td>
            <td>{be_html}</td>
            <td><span class="quality-badge" style="background:rgba({_hex_to_rgb(q_color)},0.15);color:{q_color}">{quality}</span></td>
            <td>{abs(score):.0f}</td>
            <td>{atr:.3f}</td>
            <td class="{"negative" if mae < 0 else "neutral"}">{mae:.2f}%</td>
            <td class="positive">{mfe:.2f}%</td>
            <td>{duration}</td>
            <td class="text-muted">{resets}R/{holds}H</td>
        </tr>""")

    return f"""
<div class="section" id="positions">
    <div class="section-header">
        <h2>Open Positions <span class="count">{len(positions)}</span></h2>
    </div>
    <div class="table-wrapper" style="max-height:500px;overflow-y:auto;">
    <table id="positions-table">
        <thead>
            <tr>
                <th onclick="sortTable('positions-table',0)">Portfolio <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',1)">Symbol <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',2)">Dir <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',3)">Entry <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',4)">Current <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',5)">P&amp;L <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',6)">P&amp;L% <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',7)">Shares <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',8)">Notional <span class="sort-arrow">&#9650;</span></th>
                <th>Progress</th>
                <th onclick="sortTable('positions-table',10)">Stop <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',11)">Trail <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',12)">Target <span class="sort-arrow">&#9650;</span></th>
                <th>BE</th>
                <th onclick="sortTable('positions-table',14)">Quality <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',15)">Score <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',16)">ATR <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',17)">MAE% <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',18)">MFE% <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('positions-table',19)">Duration <span class="sort-arrow">&#9650;</span></th>
                <th>Resets</th>
            </tr>
        </thead>
        <tbody>
            {"".join(rows)}
        </tbody>
    </table>
    </div>
</div>"""


def _html_trades_table(trades: list) -> str:
    if not trades:
        return """
<div class="section" id="trades">
    <div class="section-header"><h2>Trade History <span class="count">0</span></h2></div>
    <div class="table-wrapper"><p style="padding:24px;text-align:center;color:var(--text-muted)">No closed trades yet</p></div>
</div>"""

    rows = []
    for trade in trades:
        sym = html_mod.escape(trade.get("symbol", ""))
        pf_short = trade.get("_portfolio_short", "")
        pf_color = trade.get("_portfolio_color", "#888")
        region = trade.get("_region", "US")
        direction = trade.get("direction", "long")
        entry = trade.get("entry_price", 0)
        exit_p = trade.get("exit_price", 0)
        shares = trade.get("shares", 0)
        pnl = trade.get("pnl", 0)
        pnl_pct = trade.get("pnl_pct", 0)
        reason = trade.get("exit_reason", "")
        entry_time = trade.get("entry_time", "")
        exit_time = trade.get("exit_time", "")
        quality = trade.get("signal_quality", "")
        score = trade.get("signal_score", 0)
        mae = trade.get("mae", 0)
        mfe = trade.get("mfe", 0)
        is_partial = trade.get("is_partial", False)
        entry_comm = trade.get("entry_commission", 0)
        exit_comm = trade.get("exit_commission", 0)
        total_comm = entry_comm + exit_comm
        mult = trade.get("multiplier", 1.0)
        gross_pnl = pnl + total_comm  # gross = net + commissions

        dir_arrow = "&#9650;" if direction == "long" else "&#9660;"
        dir_cls = "long" if direction == "long" else "short"
        q_color = QUALITY_COLORS.get(quality, "#888")
        reason_color = EXIT_REASON_COLORS.get(reason, "#888")
        reason_display = reason.replace("_", " ").title()
        duration = fmt_duration(entry_time, exit_time)
        partial_html = (
            '<span class="partial-badge">PARTIAL</span>' if is_partial else ""
        )
        notional = abs(shares * entry * mult)

        rows.append(f"""
        <tr>
            <td><span class="portfolio-tag" style="background:rgba({_hex_to_rgb(pf_color)},0.15);color:{pf_color}">{pf_short}</span></td>
            <td><strong>{sym}</strong> <span class="region-badge">{region}</span> {partial_html}</td>
            <td><span class="direction-badge {dir_cls}">{dir_arrow} {direction.upper()}</span></td>
            <td>{fmt_price(entry)}</td>
            <td>{fmt_price(exit_p)}</td>
            <td class="{pnl_class(pnl)}"><strong>{fmt_money(pnl, show_sign=True)}</strong></td>
            <td class="{pnl_class(pnl_pct)}">{fmt_pct(pnl_pct, show_sign=True)}</td>
            <td>{fmt_money(gross_pnl, show_sign=True)}</td>
            <td><span class="exit-badge" style="background:rgba({_hex_to_rgb(reason_color)},0.15);color:{reason_color}">{reason_display}</span></td>
            <td>{fmt_time(entry_time)}</td>
            <td>{fmt_time(exit_time)}</td>
            <td>{duration}</td>
            <td>{fmt_shares(shares)}</td>
            <td>{fmt_money(notional)}</td>
            <td><span class="quality-badge" style="background:rgba({_hex_to_rgb(q_color)},0.15);color:{q_color}">{quality}</span></td>
            <td>{abs(score):.0f}</td>
            <td class="{"negative" if mae < 0 else "neutral"}">{mae:.2f}%</td>
            <td class="positive">{mfe:.2f}%</td>
            <td class="text-muted">{fmt_money(total_comm)}</td>
        </tr>""")

    return f"""
<div class="section" id="trades">
    <div class="section-header">
        <h2>Trade History <span class="count">{len(trades)}</span></h2>
    </div>
    <div class="table-wrapper" style="max-height:500px;overflow-y:auto;">
    <table id="trades-table">
        <thead>
            <tr>
                <th onclick="sortTable('trades-table',0)">Portfolio <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',1)">Symbol <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',2)">Dir <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',3)">Entry Price <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',4)">Exit Price <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',5)">Net P&amp;L <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',6)">P&amp;L% <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',7)">Gross P&amp;L <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',8)">Exit Reason <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',9)">Entry <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',10)">Exit <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',11)">Duration <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',12)">Shares <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',13)">Notional <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',14)">Quality <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',15)">Score <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',16)">MAE% <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',17)">MFE% <span class="sort-arrow">&#9650;</span></th>
                <th onclick="sortTable('trades-table',18)">Comms <span class="sort-arrow">&#9650;</span></th>
            </tr>
        </thead>
        <tbody>
            {"".join(rows)}
        </tbody>
    </table>
    </div>
</div>"""


def _html_signals_table(sig_list: list, signals: dict) -> str:
    ts = signals.get("timestamp", "")
    scanned = signals.get("total_scanned", 0)
    top_n = sig_list[:15]

    if not top_n:
        return """
<div class="section" id="signals">
    <div class="section-header"><h2>Signal Scanner <span class="count">0</span></h2></div>
    <div class="table-wrapper"><p style="padding:24px;text-align:center;color:var(--text-muted)">No signals available</p></div>
</div>"""

    rows = []
    for sig in top_n:
        sym = html_mod.escape(sig.get("symbol", ""))
        score = sig.get("score", 0)
        direction = sig.get("direction", "NEUTRAL")
        quality = sig.get("entry_quality", "")
        rr = sig.get("risk_reward", 0)
        entry = sig.get("entry_price", 0)
        stop = sig.get("stop_loss", 0)
        target = sig.get("target", 0)
        er = sig.get("efficiency_ratio", 0)
        flags = sig.get("portfolio_flags", "-----")
        regime_ok = sig.get("regime_ok", False)
        momentum_ok = sig.get("momentum_ok", False)
        vol_mult = sig.get("volume_mult")
        region = classify_symbol(sym)

        q_color = QUALITY_COLORS.get(quality, "#888")
        dir_short = direction.replace("STRONG_", "S.")
        dir_cls = (
            "long"
            if "LONG" in direction
            else ("short" if "SHORT" in direction else "neutral")
        )

        # Build flag display
        flag_html = ""
        flag_labels = ["C", "H", "S", "K", "M"]
        for i, ch in enumerate(flags[:5]):
            if ch in "chskm":
                flag_html += f'<span class="flag holding" title="{flag_labels[i]}: Holding">{ch}</span>'
            elif ch == ".":
                flag_html += f'<span class="flag pass" title="{flag_labels[i]}: Pass">{ch}</span>'
            else:
                flag_html += f'<span class="flag blocked" title="{flag_labels[i]}: Blocked">{ch}</span>'

        vol_str = f"{vol_mult:.1f}x" if vol_mult is not None else "-"

        rows.append(f"""
        <tr>
            <td><strong>{sym}</strong> <span class="region-badge">{region}</span></td>
            <td><span class="direction-badge {dir_cls}">{dir_short}</span></td>
            <td><span class="quality-badge" style="background:rgba({_hex_to_rgb(q_color)},0.15);color:{q_color}">{quality}</span></td>
            <td class="{pnl_class(score)}">{abs(score):.0f}</td>
            <td>{rr:.2f}</td>
            <td>{fmt_price(entry)}</td>
            <td>{fmt_price(stop)}</td>
            <td>{fmt_price(target)}</td>
            <td>{er:.3f}</td>
            <td>{vol_str}</td>
            <td>{'<span class="positive">Yes</span>' if regime_ok else '<span class="negative">No</span>'}</td>
            <td>{'<span class="positive">Yes</span>' if momentum_ok else '<span class="negative">No</span>'}</td>
            <td>{flag_html}</td>
        </tr>""")

    return f"""
<div class="section" id="signals">
    <div class="section-header">
        <h2>Signal Scanner <span class="count">{len(sig_list)} / {scanned} scanned</span></h2>
        <span style="color:var(--text-muted);font-size:0.8rem">{fmt_time(ts)}</span>
    </div>
    <div class="table-wrapper">
    <table id="signals-table">
        <thead>
            <tr>
                <th>Symbol</th>
                <th>Direction</th>
                <th>Quality</th>
                <th>Score</th>
                <th>R:R</th>
                <th>Entry</th>
                <th>Stop</th>
                <th>Target</th>
                <th>ER</th>
                <th>Vol</th>
                <th>Regime</th>
                <th>Mom</th>
                <th>C H S K M</th>
            </tr>
        </thead>
        <tbody>
            {"".join(rows)}
        </tbody>
    </table>
    </div>
</div>"""


def _html_risk_section(portfolios: dict) -> str:
    cards = []
    for pname in ["conservative", "hybrid", "smart", "carver", "max"]:
        pdata = portfolios.get(pname, {})
        if not isinstance(pdata, dict):
            continue
        color = PORTFOLIO_COLORS.get(pname, "#888")
        short = PORTFOLIO_SHORT.get(pname, pname[:3].upper())
        equity = pdata.get("equity", 10000)
        positions = pdata.get("position_details", [])
        heat = calc_heat(positions, equity)
        dd = pdata.get("max_drawdown", 0)
        daily_pnl = equity - pdata.get("day_start_equity", 10000)
        daily_pnl_pct = (
            (daily_pnl / pdata.get("day_start_equity", 10000)) * 100
            if pdata.get("day_start_equity", 10000)
            else 0
        )
        consec_losses = pdata.get("consecutive_losses", 0)
        cooling = pdata.get("cooling_until")
        peak = pdata.get("peak_equity", equity)
        from_peak = ((equity - peak) / peak * 100) if peak else 0

        heat_color = (
            "var(--accent-green)"
            if heat < 4
            else ("var(--accent-orange)" if heat < 6 else "var(--accent-red)")
        )
        heat_pct = min(100, heat / 10 * 100)

        cooling_str = "Active" if cooling else "Off"
        cooling_cls = "negative" if cooling else "positive"

        cards.append(f"""
    <div class="risk-card">
        <h3 style="color:{color}">{short} &mdash; {pname.title()}</h3>
        <div class="risk-metric">
            <span class="label">Portfolio Heat</span>
            <span class="value" style="color:{heat_color}">{heat:.1f}%</span>
        </div>
        <div class="heat-bar">
            <div class="heat-bar-fill" style="width:{heat_pct:.0f}%;background:{heat_color}"></div>
        </div>
        <div class="risk-metric">
            <span class="label">Max Drawdown</span>
            <span class="value negative">{dd:.2f}%</span>
        </div>
        <div class="risk-metric">
            <span class="label">From Peak</span>
            <span class="value {pnl_class(from_peak)}">{fmt_pct(from_peak, show_sign=True)}</span>
        </div>
        <div class="risk-metric">
            <span class="label">Daily P&amp;L</span>
            <span class="value {pnl_class(daily_pnl)}">{fmt_money(daily_pnl, show_sign=True)} ({fmt_pct(daily_pnl_pct, show_sign=True)})</span>
        </div>
        <div class="risk-metric">
            <span class="label">Consecutive Losses</span>
            <span class="value">{consec_losses}</span>
        </div>
        <div class="risk-metric">
            <span class="label">Cooling Period</span>
            <span class="value {cooling_cls}">{cooling_str}</span>
        </div>
    </div>""")

    return f"""
<div class="section" id="risk">
    <div class="section-header"><h2>Risk Dashboard</h2></div>
    <div class="risk-grid">
        {"".join(cards)}
    </div>
</div>"""


def _html_analytics(portfolios: dict, all_trades: list) -> str:
    # Exit reason breakdown
    exit_counts: dict[str, int] = {}
    for t in all_trades:
        reason = t.get("exit_reason", "UNKNOWN")
        exit_counts[reason] = exit_counts.get(reason, 0) + 1

    # P&L by portfolio
    pf_pnl = {}
    for pname in ["conservative", "hybrid", "smart", "carver", "max"]:
        pdata = portfolios.get(pname, {})
        if isinstance(pdata, dict):
            pf_pnl[PORTFOLIO_SHORT.get(pname, pname[:3].upper())] = pdata.get(
                "total_pnl", 0
            )

    # Region breakdown
    region_pnl: dict[str, float] = {}
    region_count: dict[str, int] = {}
    for t in all_trades:
        region = t.get("_region", "US")
        pnl = t.get("pnl", 0)
        region_pnl[region] = region_pnl.get(region, 0) + pnl
        region_count[region] = region_count.get(region, 0) + 1

    # For positions: unrealized P&L by region
    for _pname, pdata in portfolios.items():
        if not isinstance(pdata, dict):
            continue
        for pos in pdata.get("position_details", []):
            region = classify_symbol(pos.get("symbol", ""))
            if region not in region_pnl:
                region_pnl[region] = 0
                region_count[region] = 0

    _has_trades = len(all_trades) > 0

    return """
<div class="section" id="analytics">
    <div class="section-header"><h2>Analytics</h2></div>
    <div class="analytics-grid">
        <div class="chart-card">
            <h3>Portfolio P&amp;L Comparison</h3>
            <div class="chart-container"><canvas id="chart-pf-pnl"></canvas></div>
        </div>
        <div class="chart-card">
            <h3>Exit Reason Breakdown</h3>
            <div class="chart-container"><canvas id="chart-exit-reasons"></canvas></div>
        </div>
        <div class="chart-card">
            <h3>P&amp;L by Region</h3>
            <div class="chart-container"><canvas id="chart-region-pnl"></canvas></div>
        </div>
        <div class="chart-card">
            <h3>Position Heat Map</h3>
            <div class="chart-container"><canvas id="chart-heat"></canvas></div>
        </div>
    </div>
</div>"""


def _html_footer(now: datetime) -> str:
    return f"""
</div><!-- container -->
<div style="text-align:center;padding:24px;color:var(--text-muted);font-size:0.75rem;border-top:1px solid var(--border);margin-top:24px;">
    Generated {now.strftime("%Y-%m-%d %H:%M:%S")} &middot; Tradebot v3.51.0 &middot; 5 Portfolios &middot; Paper Trading
</div>"""


def _html_scripts(portfolios: dict, all_trades: list) -> str:
    # Prepare chart data
    pf_labels = []
    pf_values = []
    pf_colors = []
    for pname in ["conservative", "hybrid", "smart", "carver", "max"]:
        pdata = portfolios.get(pname, {})
        if isinstance(pdata, dict):
            pf_labels.append(PORTFOLIO_SHORT.get(pname, pname[:3].upper()))
            pf_values.append(round(pdata.get("total_pnl", 0), 2))
            pf_colors.append(PORTFOLIO_COLORS.get(pname, "#888"))

    exit_counts: dict[str, int] = {}
    for t in all_trades:
        reason = t.get("exit_reason", "UNKNOWN")
        exit_counts[reason] = exit_counts.get(reason, 0) + 1
    exit_labels = list(exit_counts.keys())
    exit_values = list(exit_counts.values())
    exit_colors = [EXIT_REASON_COLORS.get(r, "#888") for r in exit_labels]
    exit_labels_display = [r.replace("_", " ").title() for r in exit_labels]

    # Region P&L from trades
    region_data: dict[str, float] = {}
    for t in all_trades:
        region = t.get("_region", "US")
        region_data[region] = region_data.get(region, 0) + t.get("pnl", 0)
    region_labels = list(region_data.keys()) if region_data else ["No Data"]
    region_values = list(region_data.values()) if region_data else [0]

    # Heat data per portfolio
    heat_labels = []
    heat_values = []
    heat_colors_list = []
    for pname in ["conservative", "hybrid", "smart", "carver", "max"]:
        pdata = portfolios.get(pname, {})
        if isinstance(pdata, dict):
            eq = pdata.get("equity", 10000)
            heat = calc_heat(pdata.get("position_details", []), eq)
            heat_labels.append(PORTFOLIO_SHORT.get(pname, pname[:3].upper()))
            heat_values.append(round(heat, 2))
            color = "#3fb950" if heat < 4 else ("#d29922" if heat < 6 else "#f85149")
            heat_colors_list.append(color)

    return f"""
<script>
// ─── TABLE SORTING ──────────────────────────────────────
function sortTable(tableId, colIdx) {{
    const table = document.getElementById(tableId);
    if (!table) return;
    const tbody = table.querySelector('tbody');
    const rows = Array.from(tbody.querySelectorAll('tr'));
    const th = table.querySelectorAll('thead th')[colIdx];

    // Toggle direction
    const asc = th.dataset.sortDir !== 'asc';
    th.dataset.sortDir = asc ? 'asc' : 'desc';

    // Clear other sorted states
    table.querySelectorAll('thead th').forEach(h => h.classList.remove('sorted'));
    th.classList.add('sorted');
    th.querySelector('.sort-arrow').innerHTML = asc ? '&#9650;' : '&#9660;';

    rows.sort((a, b) => {{
        let aVal = a.cells[colIdx].textContent.trim();
        let bVal = b.cells[colIdx].textContent.trim();
        // Try numeric
        let aNum = parseFloat(aVal.replace(/[$,%+]/g, ''));
        let bNum = parseFloat(bVal.replace(/[$,%+]/g, ''));
        if (!isNaN(aNum) && !isNaN(bNum)) {{
            return asc ? aNum - bNum : bNum - aNum;
        }}
        return asc ? aVal.localeCompare(bVal) : bVal.localeCompare(aVal);
    }});
    rows.forEach(row => tbody.appendChild(row));
}}

// ─── CHARTS ──────────────────────────────────────────────
Chart.defaults.color = '#8b949e';
Chart.defaults.borderColor = '#30363d';
Chart.defaults.font.family = "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";

// Portfolio P&L Bar Chart
new Chart(document.getElementById('chart-pf-pnl'), {{
    type: 'bar',
    data: {{
        labels: {json.dumps(pf_labels)},
        datasets: [{{
            label: 'Net P&L ($)',
            data: {json.dumps(pf_values)},
            backgroundColor: {json.dumps(pf_colors)},
            borderColor: {json.dumps(pf_colors)},
            borderWidth: 1,
            borderRadius: 4,
        }}]
    }},
    options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{
            legend: {{ display: false }},
            tooltip: {{
                callbacks: {{
                    label: ctx => '$' + ctx.parsed.y.toFixed(2)
                }}
            }}
        }},
        scales: {{
            y: {{
                grid: {{ color: '#21262d' }},
                ticks: {{ callback: v => '$' + v }}
            }},
            x: {{ grid: {{ display: false }} }}
        }}
    }}
}});

// Exit Reason Doughnut
if ({json.dumps(exit_labels)}.length > 0) {{
    new Chart(document.getElementById('chart-exit-reasons'), {{
        type: 'doughnut',
        data: {{
            labels: {json.dumps(exit_labels_display)},
            datasets: [{{
                data: {json.dumps(exit_values)},
                backgroundColor: {json.dumps(exit_colors)},
                borderWidth: 0,
                hoverOffset: 8,
            }}]
        }},
        options: {{
            responsive: true,
            maintainAspectRatio: false,
            cutout: '60%',
            plugins: {{
                legend: {{
                    position: 'right',
                    labels: {{ boxWidth: 12, padding: 12, font: {{ size: 11 }} }}
                }}
            }}
        }}
    }});
}} else {{
    document.getElementById('chart-exit-reasons').parentElement.innerHTML =
        '<p style="text-align:center;color:#6e7681;padding-top:100px">No trades yet</p>';
}}

// Region P&L Bar Chart
new Chart(document.getElementById('chart-region-pnl'), {{
    type: 'bar',
    data: {{
        labels: {json.dumps(region_labels)},
        datasets: [{{
            label: 'P&L ($)',
            data: {json.dumps(region_values)},
            backgroundColor: {json.dumps(region_values)}.map(v => v >= 0 ? '#3fb950' : '#f85149'),
            borderRadius: 4,
        }}]
    }},
    options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{ legend: {{ display: false }} }},
        scales: {{
            y: {{
                grid: {{ color: '#21262d' }},
                ticks: {{ callback: v => '$' + v }}
            }},
            x: {{ grid: {{ display: false }} }}
        }}
    }}
}});

// Heat Bar Chart
new Chart(document.getElementById('chart-heat'), {{
    type: 'bar',
    data: {{
        labels: {json.dumps(heat_labels)},
        datasets: [{{
            label: 'Heat %',
            data: {json.dumps(heat_values)},
            backgroundColor: {json.dumps(heat_colors_list)},
            borderRadius: 4,
        }}]
    }},
    options: {{
        responsive: true,
        maintainAspectRatio: false,
        indexAxis: 'y',
        plugins: {{
            legend: {{ display: false }},
            tooltip: {{
                callbacks: {{
                    label: ctx => ctx.parsed.x.toFixed(1) + '%'
                }}
            }}
        }},
        scales: {{
            x: {{
                max: 10,
                grid: {{ color: '#21262d' }},
                ticks: {{ callback: v => v + '%' }}
            }},
            y: {{ grid: {{ display: false }} }}
        }}
    }}
}});

// ─── NAV SMOOTH SCROLL ──────────────────────────────────
document.querySelectorAll('.nav a').forEach(a => {{
    a.addEventListener('click', e => {{
        e.preventDefault();
        const id = a.getAttribute('href').slice(1);
        document.getElementById(id)?.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
        document.querySelectorAll('.nav a').forEach(n => n.classList.remove('active'));
        a.classList.add('active');
    }});
}});

// ─── ACTIVE NAV ON SCROLL ──────────────────────────────
const sections = document.querySelectorAll('.section[id]');
const observer = new IntersectionObserver(entries => {{
    entries.forEach(entry => {{
        if (entry.isIntersecting) {{
            document.querySelectorAll('.nav a').forEach(a => {{
                a.classList.toggle('active', a.getAttribute('href') === '#' + entry.target.id);
            }});
        }}
    }});
}}, {{ rootMargin: '-100px 0px -60% 0px' }});
sections.forEach(s => observer.observe(s));
</script>"""


def _hex_to_rgb(hex_color: str) -> str:
    """Convert '#ff5252' to '255,82,82' for rgba()."""
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return f"{int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)}"
    except (ValueError, IndexError):
        return "136,136,136"


def main():
    parser = argparse.ArgumentParser(description="Generate HTML trading dashboard")
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default="",
        help="Output file path (default: reports/dashboard_YYYY-MM-DD.html)",
    )
    args = parser.parse_args()

    if args.output:
        output_path = Path(args.output)
    else:
        REPORTS_DIR.mkdir(exist_ok=True)
        output_path = (
            REPORTS_DIR / f"dashboard_{datetime.now().strftime('%Y-%m-%d')}.html"
        )

    state = load_json(STATE_FILE)
    signals = load_json(SIGNALS_FILE)

    if not state:
        print(f"ERROR: Could not load {STATE_FILE}")
        sys.exit(1)

    html = build_html(state, signals)
    output_path.write_text(html, encoding="utf-8")
    size_kb = output_path.stat().st_size / 1024
    print(f"Dashboard saved to {output_path} ({size_kb:.0f} KB)")
    print(f"Open in browser: file:///{output_path.resolve().as_posix()}")


if __name__ == "__main__":
    main()
