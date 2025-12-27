#!/usr/bin/env python3
"""
Equity Curve Visualizer
=======================
Visualizes portfolio performance over time using ASCII charts.

Shows:
- Equity curve with high/low markers
- Daily P&L bars
- Drawdown visualization
- Key statistics

Usage:
    python equity_curve.py                 # Show equity curve
    python equity_curve.py --pnl           # Show daily P&L
    python equity_curve.py --drawdown      # Show drawdown chart
    python equity_curve.py --all           # Show all charts
"""

import argparse
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from collections import defaultdict


class EquityCurveVisualizer:
    """Visualizes equity curves in ASCII."""

    def __init__(self, paper_db_path: str = None):
        if paper_db_path is None:
            paper_db_path = Path(__file__).parent / "data" / "paper_trading.db"
        self.paper_db_path = Path(paper_db_path)

    def get_equity_history(self) -> List[Dict]:
        """Get equity history from database."""
        if not self.paper_db_path.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM equity_history
                    ORDER BY timestamp ASC
                """).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_daily_pnl(self) -> Dict[str, float]:
        """Calculate daily P&L from trades."""
        if not self.paper_db_path.exists():
            return {}

        try:
            with sqlite3.connect(self.paper_db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT date(exit_time) as date, SUM(pnl) as pnl
                    FROM positions
                    WHERE status != 'open' AND exit_time IS NOT NULL
                    GROUP BY date(exit_time)
                    ORDER BY date ASC
                """).fetchall()

                return {row['date']: row['pnl'] or 0 for row in rows}
        except Exception:
            return {}

    def get_portfolio_state(self) -> Optional[Dict]:
        """Get current portfolio state."""
        if not self.paper_db_path.exists():
            return None

        try:
            with sqlite3.connect(self.paper_db_path) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT * FROM portfolio_state WHERE id = 1"
                ).fetchone()
                return dict(row) if row else None
        except Exception:
            return None

    def draw_ascii_chart(
        self,
        values: List[float],
        labels: List[str],
        title: str,
        height: int = 15,
        width: int = 60
    ) -> str:
        """Draw an ASCII line chart."""
        if not values:
            return "No data to display"

        min_val = min(values)
        max_val = max(values)
        range_val = max_val - min_val

        if range_val == 0:
            range_val = 1

        # Scale values to fit height
        scaled = [(v - min_val) / range_val * (height - 1) for v in values]

        # Create chart grid
        chart = [[' ' for _ in range(width)] for _ in range(height)]

        # Draw y-axis
        for y in range(height):
            chart[y][0] = '|'

        # Draw x-axis
        for x in range(width):
            chart[height - 1][x] = '-'
        chart[height - 1][0] = '+'

        # Calculate x-step for fitting all values
        if len(values) > width - 2:
            step = (len(values) - 1) / (width - 3)
            sampled_indices = [int(i * step) for i in range(width - 2)]
            sampled_values = [scaled[i] for i in sampled_indices]
        else:
            step = (width - 2) / max(len(values) - 1, 1)
            sampled_values = scaled
            sampled_indices = range(len(values))

        # Draw line
        prev_y = None
        for i, val in enumerate(sampled_values):
            x = i + 1
            y = height - 2 - int(val)
            y = max(0, min(height - 2, y))

            if prev_y is not None:
                # Draw connection
                if prev_y < y:
                    for cy in range(prev_y + 1, y + 1):
                        chart[cy][x] = '|'
                elif prev_y > y:
                    for cy in range(y, prev_y):
                        chart[cy][x] = '|'

            chart[y][x] = '*'
            prev_y = y

        # Add labels
        lines = [title]
        lines.append('=' * len(title))
        lines.append(f"High: ${max_val:,.2f}")
        lines.append(f"Low:  ${min_val:,.2f}")
        lines.append('')

        for row in chart:
            lines.append(''.join(row))

        # Add time labels
        if labels:
            label_line = [' '] * width
            label_line[0] = labels[0][:10] if labels else ''
            if len(labels) > 1:
                end_label = labels[-1][:10]
                for i, c in enumerate(end_label):
                    if width - len(end_label) + i < width:
                        label_line[width - len(end_label) + i] = c
            lines.append(''.join(label_line))

        return '\n'.join(lines)

    def draw_bar_chart(
        self,
        values: Dict[str, float],
        title: str,
        width: int = 60
    ) -> str:
        """Draw an ASCII bar chart for daily P&L."""
        if not values:
            return "No data to display"

        dates = list(values.keys())[-30:]  # Last 30 days
        pnls = [values[d] for d in dates]

        max_abs = max(abs(v) for v in pnls) if pnls else 1
        bar_width = (width - 12) // 2

        lines = [title]
        lines.append('=' * len(title))
        lines.append('')

        for date, pnl in zip(dates, pnls):
            date_str = date[5:10]  # MM-DD
            bar_len = int(abs(pnl) / max_abs * bar_width) if max_abs > 0 else 0

            if pnl >= 0:
                bar = ' ' * bar_width + '|' + '+' * bar_len
                pnl_str = f"+${pnl:,.0f}"
            else:
                bar = ' ' * (bar_width - bar_len) + '-' * bar_len + '|'
                pnl_str = f"-${abs(pnl):,.0f}"

            lines.append(f"{date_str} {bar} {pnl_str}")

        # Summary
        total = sum(pnls)
        wins = len([p for p in pnls if p > 0])
        losses = len([p for p in pnls if p < 0])

        lines.append('')
        lines.append(f"Total: ${total:+,.0f} | Win Days: {wins} | Loss Days: {losses}")

        return '\n'.join(lines)

    def draw_drawdown_chart(
        self,
        equity_history: List[Dict],
        title: str = "DRAWDOWN CHART",
        height: int = 10,
        width: int = 60
    ) -> str:
        """Draw drawdown visualization."""
        if not equity_history:
            return "No equity history available"

        # Calculate running drawdown
        peak = 0
        drawdowns = []
        dates = []

        for record in equity_history:
            equity = record.get('equity', 0)
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak * 100 if peak > 0 else 0
            drawdowns.append(dd)
            dates.append(record.get('timestamp', '')[:10])

        if not drawdowns:
            return "No drawdown data"

        max_dd = max(drawdowns)

        lines = [title]
        lines.append('=' * len(title))
        lines.append(f"Max Drawdown: {max_dd:.2f}%")
        lines.append('')

        # Draw chart (inverted - drawdown goes down)
        for level in range(0, height):
            threshold = (level / height) * max_dd
            line = ['|']

            step = max(1, len(drawdowns) // (width - 2))
            for i in range(0, len(drawdowns), step):
                if drawdowns[i] >= threshold:
                    line.append('#')
                else:
                    line.append(' ')

            lines.append(''.join(line[:width]))

        lines.append('-' * width)

        # Labels
        if dates:
            lines.append(f"{dates[0]:<30}{dates[-1]:>30}")

        return '\n'.join(lines)

    def show_summary(self):
        """Show equity curve summary with all visualizations."""
        state = self.get_portfolio_state()
        if not state:
            print("\nNo portfolio data found. Run paper_trader.py first.")
            return

        equity_history = self.get_equity_history()
        daily_pnl = self.get_daily_pnl()

        print("\n" + "=" * 70)
        print("EQUITY CURVE ANALYSIS")
        print("=" * 70)

        # Key metrics
        initial = state.get('initial_capital', 10000)
        equity = state.get('equity', initial)
        peak = state.get('peak_equity', initial)
        max_dd = state.get('max_drawdown', 0)

        total_pnl = equity - initial
        total_pnl_pct = (total_pnl / initial) * 100

        print(f"\nPortfolio Summary:")
        print(f"  Initial Capital: ${initial:,.2f}")
        print(f"  Current Equity:  ${equity:,.2f}")
        print(f"  Total P&L:       ${total_pnl:+,.2f} ({total_pnl_pct:+.1f}%)")
        print(f"  Peak Equity:     ${peak:,.2f}")
        print(f"  Max Drawdown:    {max_dd:.1f}%")
        print(f"  Total Trades:    {state.get('trade_count', 0)}")
        print(f"  Win Count:       {state.get('win_count', 0)}")

        # Equity curve
        if equity_history:
            equities = [h.get('equity', initial) for h in equity_history]
            timestamps = [h.get('timestamp', '')[:10] for h in equity_history]

            print("\n")
            print(self.draw_ascii_chart(
                equities, timestamps,
                "EQUITY CURVE",
                height=12, width=65
            ))

        # Daily P&L
        if daily_pnl:
            print("\n")
            print(self.draw_bar_chart(daily_pnl, "DAILY P&L (Last 30 Days)", width=65))

        # Drawdown
        if equity_history:
            print("\n")
            print(self.draw_drawdown_chart(equity_history, height=8, width=65))

        print("\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description='Visualize equity curve and performance'
    )
    parser.add_argument('--pnl', action='store_true',
                        help='Show only daily P&L chart')
    parser.add_argument('--drawdown', action='store_true',
                        help='Show only drawdown chart')
    parser.add_argument('--all', action='store_true',
                        help='Show all charts (default)')

    args = parser.parse_args()

    visualizer = EquityCurveVisualizer()

    if args.pnl:
        daily_pnl = visualizer.get_daily_pnl()
        if daily_pnl:
            print(visualizer.draw_bar_chart(daily_pnl, "DAILY P&L"))
        else:
            print("No P&L data available")
    elif args.drawdown:
        history = visualizer.get_equity_history()
        if history:
            print(visualizer.draw_drawdown_chart(history))
        else:
            print("No equity history available")
    else:
        visualizer.show_summary()


if __name__ == '__main__':
    main()
