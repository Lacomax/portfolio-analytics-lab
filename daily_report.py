#!/usr/bin/env python3
"""
Daily Report
============
Generate a comprehensive daily trading report.

Usage:
    python daily_report.py                      # Generate today's report
    python daily_report.py --date 2025-12-26    # Specific date
    python daily_report.py --telegram           # Send to Telegram
    python daily_report.py --save               # Save to file
"""

import argparse
import sys
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, Any, List

sys.path.insert(0, '.')


def get_trades_for_date(date_str: str) -> List[Dict]:
    """Get all trades for a specific date."""
    try:
        conn = sqlite3.connect('data/paper_trading.db')
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get trades that exited on this date
        cursor.execute("""
            SELECT * FROM trades
            WHERE date(exit_time) = ?
            ORDER BY exit_time
        """, (date_str,))

        trades = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return trades
    except (sqlite3.Error, FileNotFoundError):
        return []


def get_signals_for_date(date_str: str) -> List[Dict]:
    """Get signals generated on a specific date."""
    try:
        conn = sqlite3.connect('data/signals.db')
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM signals
            WHERE date(timestamp) = ?
            ORDER BY abs(score) DESC
        """, (date_str,))

        signals = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return signals
    except (sqlite3.Error, FileNotFoundError):
        return []


def generate_report(date_str: str) -> Dict[str, Any]:
    """Generate comprehensive daily report."""
    trades = get_trades_for_date(date_str)
    signals = get_signals_for_date(date_str)

    report = {
        'date': date_str,
        'generated_at': datetime.now().isoformat(),
        'trades': {
            'count': len(trades),
            'winners': 0,
            'losers': 0,
            'total_pnl': 0,
            'gross_profit': 0,
            'gross_loss': 0,
            'best_trade': None,
            'worst_trade': None,
            'details': []
        },
        'signals': {
            'count': len(signals),
            'long_signals': 0,
            'short_signals': 0,
            'avg_score': 0,
            'top_signals': []
        },
        'statistics': {}
    }

    # Analyze trades
    for trade in trades:
        pnl = trade.get('pnl', 0)
        report['trades']['total_pnl'] += pnl

        if pnl > 0:
            report['trades']['winners'] += 1
            report['trades']['gross_profit'] += pnl
        else:
            report['trades']['losers'] += 1
            report['trades']['gross_loss'] += abs(pnl)

        trade_summary = {
            'symbol': trade.get('symbol'),
            'direction': trade.get('direction'),
            'pnl': pnl,
            'entry': trade.get('entry_price'),
            'exit': trade.get('exit_price'),
            'result': 'WIN' if pnl > 0 else 'LOSS'
        }
        report['trades']['details'].append(trade_summary)

        # Track best/worst
        if report['trades']['best_trade'] is None or pnl > report['trades']['best_trade']['pnl']:
            report['trades']['best_trade'] = trade_summary
        if report['trades']['worst_trade'] is None or pnl < report['trades']['worst_trade']['pnl']:
            report['trades']['worst_trade'] = trade_summary

    # Analyze signals
    total_score = 0
    for signal in signals:
        score = signal.get('score', 0)
        total_score += score
        if score > 0:
            report['signals']['long_signals'] += 1
        elif score < 0:
            report['signals']['short_signals'] += 1

    if signals:
        report['signals']['avg_score'] = total_score / len(signals)
        report['signals']['top_signals'] = [
            {'symbol': s.get('symbol'), 'score': s.get('score'), 'quality': s.get('quality')}
            for s in signals[:5]
        ]

    # Calculate statistics
    if trades:
        report['statistics']['win_rate'] = report['trades']['winners'] / len(trades) * 100
        report['statistics']['profit_factor'] = (
            report['trades']['gross_profit'] / report['trades']['gross_loss']
            if report['trades']['gross_loss'] > 0 else float('inf')
        )
        report['statistics']['avg_win'] = (
            report['trades']['gross_profit'] / report['trades']['winners']
            if report['trades']['winners'] > 0 else 0
        )
        report['statistics']['avg_loss'] = (
            report['trades']['gross_loss'] / report['trades']['losers']
            if report['trades']['losers'] > 0 else 0
        )

    return report


def format_report_text(report: Dict[str, Any]) -> str:
    """Format report as text."""
    lines = [
        "=" * 60,
        f"DAILY TRADING REPORT - {report['date']}",
        "=" * 60,
        "",
        "TRADES SUMMARY:",
        f"  Total Trades: {report['trades']['count']}",
        f"  Winners: {report['trades']['winners']}",
        f"  Losers: {report['trades']['losers']}",
        f"  Total P&L: ${report['trades']['total_pnl']:,.2f}",
        f"  Gross Profit: ${report['trades']['gross_profit']:,.2f}",
        f"  Gross Loss: ${report['trades']['gross_loss']:,.2f}",
    ]

    if report['statistics']:
        lines.extend([
            "",
            "STATISTICS:",
            f"  Win Rate: {report['statistics'].get('win_rate', 0):.1f}%",
            f"  Profit Factor: {report['statistics'].get('profit_factor', 0):.2f}",
            f"  Avg Win: ${report['statistics'].get('avg_win', 0):.2f}",
            f"  Avg Loss: ${report['statistics'].get('avg_loss', 0):.2f}",
        ])

    best = report['trades']['best_trade']
    worst = report['trades']['worst_trade']
    if best:
        lines.append(f"\nBest Trade: {best['symbol']} ${best['pnl']:+,.2f}")
    if worst and worst['pnl'] < 0:
        lines.append(f"Worst Trade: {worst['symbol']} ${worst['pnl']:,.2f}")

    lines.extend([
        "",
        "SIGNALS:",
        f"  Total: {report['signals']['count']}",
        f"  Long: {report['signals']['long_signals']}",
        f"  Short: {report['signals']['short_signals']}",
    ])

    if report['signals']['top_signals']:
        lines.append("\nTop Signals:")
        for s in report['signals']['top_signals']:
            lines.append(f"  {s['symbol']}: {s['score']:+d} ({s['quality']})")

    lines.extend(["", "=" * 60])

    return "\n".join(lines)


def format_telegram_report(report: Dict[str, Any]) -> str:
    """Format report for Telegram."""
    pnl = report['trades']['total_pnl']
    pnl_emoji = "green" if pnl >= 0 else "red"

    lines = [
        f"<b>Daily Report: {report['date']}</b>",
        "",
        f"P&L: <b>${pnl:+,.2f}</b>",
        f"Trades: {report['trades']['count']} ({report['trades']['winners']}W/{report['trades']['losers']}L)",
    ]

    if report['statistics']:
        lines.append(f"Win Rate: {report['statistics'].get('win_rate', 0):.0f}%")

    if report['signals']['top_signals']:
        lines.append("\nTop Signals:")
        for s in report['signals']['top_signals'][:3]:
            lines.append(f"  {s['symbol']}: {s['score']:+d}")

    return "\n".join(lines)


def send_telegram(message: str) -> bool:
    """Send to Telegram."""
    try:
        import requests

        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        chat_id = os.environ.get('TELEGRAM_CHAT_ID')

        if not token or not chat_id:
            return False

        url = f"https://api.telegram.org/bot{token}/sendMessage"
        response = requests.post(url, data={
            'chat_id': chat_id,
            'text': message,
            'parse_mode': 'HTML'
        }, timeout=10)

        return response.status_code == 200
    except (requests.RequestException, OSError):
        return False


def main():
    parser = argparse.ArgumentParser(description="Daily trading report")
    parser.add_argument("--date", help="Date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--telegram", action="store_true", help="Send to Telegram")
    parser.add_argument("--save", action="store_true", help="Save to file")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    date_str = args.date or datetime.now().strftime('%Y-%m-%d')

    report = generate_report(date_str)

    if args.json:
        import json
        print(json.dumps(report, indent=2, default=str))
        return

    text_report = format_report_text(report)
    print(text_report)

    if args.save:
        os.makedirs('data/reports', exist_ok=True)
        filename = f"data/reports/report_{date_str}.txt"
        with open(filename, 'w') as f:
            f.write(text_report)
        print(f"\nSaved to: {filename}")

    if args.telegram:
        telegram_report = format_telegram_report(report)
        if send_telegram(telegram_report):
            print("\nSent to Telegram.")
        else:
            print("\nFailed to send to Telegram.")


if __name__ == "__main__":
    main()
