#!/usr/bin/env python3
"""
Dashboard Generation Script
===========================
Generate HTML dashboard with equity curves, portfolio comparison, and signals.

Usage:
    python scripts/generate_dashboard.py              # Generate dashboard
    python scripts/generate_dashboard.py --output dir # Custom output directory
    python scripts/generate_dashboard.py --no-charts  # Skip matplotlib charts
"""

import argparse
import base64
import io
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Configuration
DATA_DIR = Path(__file__).resolve().parent.parent / 'data'
REPORTS_DIR = Path(__file__).resolve().parent.parent / 'reports'

# Try to import matplotlib (optional for charts)
try:
    import matplotlib
    matplotlib.use('Agg')  # Non-interactive backend
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False
    print("Warning: matplotlib not available. Charts will be skipped.")


def load_portfolio_state() -> Optional[Dict]:
    """Load V3 portfolio state."""
    state_file = DATA_DIR / 'paper_trading_v3.json'
    if not state_file.exists():
        print(f"State file not found: {state_file}")
        return None

    with open(state_file, 'r') as f:
        return json.load(f)


def load_signals() -> List[Dict]:
    """Load current signals."""
    signals_file = DATA_DIR / 'v3_signals.json'
    if not signals_file.exists():
        return []

    with open(signals_file, 'r') as f:
        data = json.load(f)
        return data.get('signals', [])


def load_decisions(limit: int = 100) -> List[Dict]:
    """Load recent decisions from JSONL file."""
    decisions_file = DATA_DIR / 'v3_decisions.jsonl'
    if not decisions_file.exists():
        return []

    decisions = []
    with open(decisions_file, 'r') as f:
        for line in f:
            if line.strip():
                try:
                    decisions.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    return decisions[-limit:]


def generate_equity_curve_chart(portfolios: Dict) -> Optional[str]:
    """Generate equity curve chart as base64 PNG."""
    if not HAS_MATPLOTLIB:
        return None

    fig, ax = plt.subplots(figsize=(10, 5))

    colors = {
        'aggressive': '#e74c3c',
        'conservative': '#2ecc71',
        'hybrid': '#3498db',
        'smart': '#9b59b6',
        'carver': '#f39c12'
    }

    for name, pf in portfolios.items():
        if name in ['kill_switch_active', 'last_updated']:
            continue

        trade_history = pf.get('trade_history', [])
        if not trade_history:
            continue

        # Build equity curve from trade history
        equity_points = [(datetime.fromisoformat(pf.get('created', '2026-01-01T00:00:00')), pf.get('initial_capital', 10000))]
        running_equity = pf.get('initial_capital', 10000)

        for trade in trade_history:
            if 'exit_time' in trade and trade['exit_time']:
                try:
                    exit_time = datetime.fromisoformat(trade['exit_time'])
                    pnl = trade.get('pnl', 0)
                    running_equity += pnl
                    equity_points.append((exit_time, running_equity))
                except (ValueError, TypeError):
                    continue

        # Add current equity
        equity_points.append((datetime.now(), pf.get('equity', running_equity)))

        if len(equity_points) > 1:
            times, values = zip(*equity_points)
            ax.plot(times, values, label=name.upper(), color=colors.get(name, '#333'), linewidth=2)

    ax.axhline(y=10000, color='gray', linestyle='--', alpha=0.5, label='Initial Capital')
    ax.set_xlabel('Date')
    ax.set_ylabel('Equity ($)')
    ax.set_title('Portfolio Equity Curves')
    ax.legend(loc='best')
    ax.grid(True, alpha=0.3)

    # Format x-axis
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
    fig.autofmt_xdate()

    # Convert to base64
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=100, bbox_inches='tight')
    buf.seek(0)
    img_base64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close(fig)

    return img_base64


def generate_win_rate_chart(portfolios: Dict) -> Optional[str]:
    """Generate win rate comparison chart."""
    if not HAS_MATPLOTLIB:
        return None

    fig, ax = plt.subplots(figsize=(8, 4))

    names = []
    win_rates = []
    colors = []

    color_map = {
        'aggressive': '#e74c3c',
        'conservative': '#2ecc71',
        'hybrid': '#3498db',
        'smart': '#9b59b6',
        'carver': '#f39c12'
    }

    for name, pf in portfolios.items():
        if name in ['kill_switch_active', 'last_updated']:
            continue
        if pf.get('total_trades', 0) > 0:
            names.append(name.upper())
            win_rates.append(pf.get('win_rate', 0))
            colors.append(color_map.get(name, '#333'))

    if not names:
        plt.close(fig)
        return None

    bars = ax.bar(names, win_rates, color=colors)
    ax.axhline(y=50, color='red', linestyle='--', alpha=0.5, label='50% Baseline')

    # Add value labels
    for bar, wr in zip(bars, win_rates):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1,
                f'{wr:.1f}%', ha='center', va='bottom', fontsize=10)

    ax.set_ylabel('Win Rate (%)')
    ax.set_title('Portfolio Win Rates')
    ax.set_ylim(0, 100)
    ax.legend()

    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=100, bbox_inches='tight')
    buf.seek(0)
    img_base64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close(fig)

    return img_base64


def generate_html_dashboard(
    portfolios: Dict,
    signals: List[Dict],
    decisions: List[Dict],
    equity_chart: Optional[str],
    winrate_chart: Optional[str]
) -> str:
    """Generate complete HTML dashboard."""

    now = datetime.now()

    # Build portfolio rows
    portfolio_rows = ""
    for name in ['aggressive', 'conservative', 'hybrid', 'smart', 'carver']:
        pf = portfolios.get(name, {})
        if not pf:
            continue

        pnl = pf.get('total_pnl', 0)
        pnl_class = 'positive' if pnl >= 0 else 'negative'

        portfolio_rows += f"""
        <tr>
            <td><strong>{name.upper()}</strong></td>
            <td>${pf.get('equity', 10000):,.2f}</td>
            <td class="{pnl_class}">${pnl:+,.2f} ({pf.get('pnl_pct', 0):+.2f}%)</td>
            <td>{pf.get('total_trades', 0)}</td>
            <td>{pf.get('win_rate', 0):.1f}%</td>
            <td>{pf.get('max_drawdown', 0)*100:.2f}%</td>
            <td>{pf.get('open_positions', 0)}</td>
        </tr>
        """

    # Build open positions table
    positions_rows = ""
    for name in ['aggressive', 'conservative', 'hybrid', 'smart', 'carver']:
        pf = portfolios.get(name, {})
        for pos in pf.get('position_details', []):
            pnl = pos.get('pnl', 0)
            pnl_class = 'positive' if pnl >= 0 else 'negative'

            positions_rows += f"""
            <tr>
                <td>{name.upper()[:3]}</td>
                <td><strong>{pos.get('symbol', 'N/A')}</strong></td>
                <td>{pos.get('direction', 'N/A').upper()}</td>
                <td>${pos.get('entry_price', 0):.2f}</td>
                <td>${pos.get('current_price', 0):.2f}</td>
                <td class="{pnl_class}">${pnl:+.2f} ({pos.get('pnl_pct', 0):+.2f}%)</td>
                <td>${pos.get('stop_loss', 0):.2f}</td>
                <td>${pos.get('target', 0):.2f}</td>
            </tr>
            """

    if not positions_rows:
        positions_rows = "<tr><td colspan='8' class='no-data'>No open positions</td></tr>"

    # Build signals table
    signals_rows = ""
    for sig in sorted(signals, key=lambda x: abs(x.get('score', 0)), reverse=True)[:15]:
        score = sig.get('score', 0)
        score_class = 'positive' if score > 0 else 'negative' if score < 0 else ''

        flags = ""
        if sig.get('agg_ok'): flags += "A"
        if sig.get('con_ok'): flags += "C"
        if sig.get('hybrid_ok'): flags += "H"
        if sig.get('smart_ok'): flags += "S"
        if sig.get('carver_ok'): flags += "K"
        if not flags: flags = "-"

        signals_rows += f"""
        <tr>
            <td><strong>{sig.get('symbol', 'N/A')}</strong></td>
            <td class="{score_class}">{score:+.1f}</td>
            <td>{sig.get('direction', 'N/A')}</td>
            <td>{sig.get('entry_quality', 'N/A')}</td>
            <td>{flags}</td>
            <td>{sig.get('risk_reward', 0):.2f}</td>
        </tr>
        """

    if not signals_rows:
        signals_rows = "<tr><td colspan='6' class='no-data'>No signals available</td></tr>"

    # Build recent activity
    activity_rows = ""
    recent_decisions = [d for d in decisions if d.get('type') in ['ENTER', 'EXIT']][-10:]
    for dec in reversed(recent_decisions):
        dec_type = dec.get('type', 'N/A')
        type_class = 'enter' if dec_type == 'ENTER' else 'exit'

        timestamp = dec.get('timestamp', '')
        if timestamp:
            try:
                dt = datetime.fromisoformat(timestamp)
                timestamp = dt.strftime('%m-%d %H:%M')
            except ValueError:
                pass

        activity_rows += f"""
        <tr>
            <td>{timestamp}</td>
            <td class="{type_class}">{dec_type}</td>
            <td><strong>{dec.get('symbol', 'N/A')}</strong></td>
            <td>{dec.get('portfolio', 'N/A').upper()[:3]}</td>
            <td>{dec.get('direction', 'N/A')}</td>
            <td>{dec.get('reason', '')[:30]}</td>
        </tr>
        """

    if not activity_rows:
        activity_rows = "<tr><td colspan='6' class='no-data'>No recent activity</td></tr>"

    # Build chart sections
    equity_chart_html = ""
    if equity_chart:
        equity_chart_html = f'<img src="data:image/png;base64,{equity_chart}" alt="Equity Curves" style="max-width: 100%;">'
    else:
        equity_chart_html = '<p class="no-data">Charts not available (matplotlib required)</p>'

    winrate_chart_html = ""
    if winrate_chart:
        winrate_chart_html = f'<img src="data:image/png;base64,{winrate_chart}" alt="Win Rates" style="max-width: 100%;">'

    # Kill switch status
    kill_switch = portfolios.get('kill_switch_active', False)
    kill_switch_html = '<span class="status-ok">ACTIVE</span>' if not kill_switch else '<span class="status-bad">PAUSED</span>'

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Trading Bot Dashboard - {now.strftime('%Y-%m-%d')}</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #1a1a2e;
            color: #eee;
            padding: 20px;
            line-height: 1.5;
        }}
        .container {{ max-width: 1400px; margin: 0 auto; }}
        h1 {{ color: #00d4ff; margin-bottom: 10px; }}
        h2 {{ color: #888; font-size: 1.2rem; margin: 20px 0 10px; border-bottom: 1px solid #333; padding-bottom: 5px; }}
        .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }}
        .timestamp {{ color: #666; font-size: 0.9rem; }}
        .status {{ display: flex; gap: 20px; align-items: center; }}
        .status-ok {{ color: #2ecc71; font-weight: bold; }}
        .status-bad {{ color: #e74c3c; font-weight: bold; }}

        .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; margin-bottom: 20px; }}
        .card {{ background: #16213e; border-radius: 8px; padding: 15px; }}
        .card-full {{ grid-column: 1 / -1; }}

        table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
        th, td {{ padding: 8px 12px; text-align: left; border-bottom: 1px solid #333; }}
        th {{ background: #0f3460; color: #00d4ff; font-weight: 600; }}
        tr:hover {{ background: #1a3a5c; }}

        .positive {{ color: #2ecc71; }}
        .negative {{ color: #e74c3c; }}
        .enter {{ color: #2ecc71; font-weight: bold; }}
        .exit {{ color: #f39c12; font-weight: bold; }}
        .no-data {{ text-align: center; color: #666; font-style: italic; }}

        .charts {{ display: flex; flex-wrap: wrap; gap: 20px; }}
        .chart {{ flex: 1; min-width: 300px; }}

        @media (max-width: 768px) {{
            .grid {{ grid-template-columns: 1fr; }}
            .header {{ flex-direction: column; gap: 10px; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div>
                <h1>Trading Bot Dashboard</h1>
                <p class="timestamp">Generated: {now.strftime('%Y-%m-%d %H:%M:%S')}</p>
            </div>
            <div class="status">
                <span>Trading Status: {kill_switch_html}</span>
            </div>
        </div>

        <div class="grid">
            <div class="card card-full">
                <h2>Portfolio Performance</h2>
                <table>
                    <thead>
                        <tr>
                            <th>Portfolio</th>
                            <th>Equity</th>
                            <th>P&L</th>
                            <th>Trades</th>
                            <th>Win Rate</th>
                            <th>Max DD</th>
                            <th>Open</th>
                        </tr>
                    </thead>
                    <tbody>
                        {portfolio_rows}
                    </tbody>
                </table>
            </div>

            <div class="card card-full">
                <h2>Charts</h2>
                <div class="charts">
                    <div class="chart">{equity_chart_html}</div>
                    <div class="chart">{winrate_chart_html}</div>
                </div>
            </div>

            <div class="card">
                <h2>Open Positions</h2>
                <table>
                    <thead>
                        <tr>
                            <th>PF</th>
                            <th>Symbol</th>
                            <th>Dir</th>
                            <th>Entry</th>
                            <th>Current</th>
                            <th>P&L</th>
                            <th>Stop</th>
                            <th>Target</th>
                        </tr>
                    </thead>
                    <tbody>
                        {positions_rows}
                    </tbody>
                </table>
            </div>

            <div class="card">
                <h2>Recent Activity</h2>
                <table>
                    <thead>
                        <tr>
                            <th>Time</th>
                            <th>Type</th>
                            <th>Symbol</th>
                            <th>PF</th>
                            <th>Dir</th>
                            <th>Reason</th>
                        </tr>
                    </thead>
                    <tbody>
                        {activity_rows}
                    </tbody>
                </table>
            </div>

            <div class="card card-full">
                <h2>Current Signals (Top 15 by Score)</h2>
                <table>
                    <thead>
                        <tr>
                            <th>Symbol</th>
                            <th>Score</th>
                            <th>Direction</th>
                            <th>Quality</th>
                            <th>Flags</th>
                            <th>R:R</th>
                        </tr>
                    </thead>
                    <tbody>
                        {signals_rows}
                    </tbody>
                </table>
            </div>
        </div>

        <footer style="text-align: center; color: #444; margin-top: 20px; font-size: 0.8rem;">
            Trading Bot Dashboard v1.0 | Data as of {now.strftime('%H:%M:%S')}
        </footer>
    </div>
</body>
</html>
"""
    return html


def main():
    parser = argparse.ArgumentParser(description='Dashboard Generation Script')
    parser.add_argument('--output', type=str, help='Output directory (default: reports/)')
    parser.add_argument('--no-charts', action='store_true', help='Skip chart generation')
    args = parser.parse_args()

    print("=" * 60)
    print("DASHBOARD GENERATION")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # Load data
    print("\nLoading data...")
    portfolios = load_portfolio_state()
    if not portfolios:
        print("ERROR: Could not load portfolio state")
        return 1

    signals = load_signals()
    print(f"  Loaded {len(signals)} signals")

    decisions = load_decisions(limit=200)
    print(f"  Loaded {len(decisions)} decisions")

    # Generate charts
    equity_chart = None
    winrate_chart = None

    if not args.no_charts and HAS_MATPLOTLIB:
        print("\nGenerating charts...")
        equity_chart = generate_equity_curve_chart(portfolios)
        if equity_chart:
            print("  Generated equity curve chart")

        winrate_chart = generate_win_rate_chart(portfolios)
        if winrate_chart:
            print("  Generated win rate chart")

    # Generate HTML
    print("\nGenerating HTML dashboard...")
    html = generate_html_dashboard(portfolios, signals, decisions, equity_chart, winrate_chart)

    # Save
    output_dir = Path(args.output) if args.output else REPORTS_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime('%Y-%m-%d')
    output_file = output_dir / f'dashboard_{today}.html'

    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(html)

    print(f"\nDashboard saved to: {output_file}")

    # Summary
    print("\n" + "=" * 60)
    print("DASHBOARD SUMMARY")
    print("=" * 60)

    for name in ['aggressive', 'conservative', 'hybrid', 'smart', 'carver']:
        pf = portfolios.get(name, {})
        if pf:
            print(f"  {name.upper():<12} ${pf.get('equity', 10000):>9,.2f}  {pf.get('total_pnl', 0):>+8.2f}  WR: {pf.get('win_rate', 0):>5.1f}%")

    print(f"\nOpen positions: {sum(pf.get('open_positions', 0) for name, pf in portfolios.items() if isinstance(pf, dict) and 'open_positions' in pf)}")
    print(f"Active signals: {len(signals)}")

    return 0


if __name__ == '__main__':
    sys.exit(main())
