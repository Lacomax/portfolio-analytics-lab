#!/usr/bin/env python3
"""
Trade Journal
=============
Keep notes on your trades for learning and improvement.
The best traders journal their trades to identify patterns.

Features:
- Add notes to trades
- Tag trades (setup type, mistake, lesson)
- Search notes
- Export journal

Usage:
    python trade_journal.py                    # View recent trades
    python trade_journal.py --add 123 "Great setup, held to target"
    python trade_journal.py --tag 123 "trend-following"
    python trade_journal.py --lessons          # Show learned lessons
    python trade_journal.py --export           # Export to markdown
"""

import argparse
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional


class TradeJournal:
    """Trade journaling system."""

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.journal_db = self.project_dir / "data" / "trade_journal.db"

        self._init_journal_db()

    def _init_journal_db(self):
        """Initialize journal database."""
        self.journal_db.parent.mkdir(parents=True, exist_ok=True)

        with sqlite3.connect(self.journal_db) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_id INTEGER NOT NULL,
                    note TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tags (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_id INTEGER NOT NULL,
                    tag TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lesson TEXT NOT NULL,
                    source_trade_id INTEGER,
                    created_at TEXT NOT NULL
                )
            """)
            conn.commit()

    def get_trades(self, limit: int = 20) -> List[Dict]:
        """Get recent trades from paper trading."""
        if not self.paper_db.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                    ORDER BY exit_time DESC
                    LIMIT ?
                """, (limit,)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_trade(self, trade_id: int) -> Optional[Dict]:
        """Get a specific trade."""
        if not self.paper_db.exists():
            return None

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT * FROM positions WHERE id = ?",
                    (trade_id,)
                ).fetchone()
                return dict(row) if row else None
        except Exception:
            return None

    def add_note(self, trade_id: int, note: str) -> bool:
        """Add a note to a trade."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                conn.execute("""
                    INSERT INTO notes (trade_id, note, created_at)
                    VALUES (?, ?, ?)
                """, (trade_id, note, datetime.now().isoformat()))
                conn.commit()
            return True
        except Exception:
            return False

    def add_tag(self, trade_id: int, tag: str) -> bool:
        """Add a tag to a trade."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                conn.execute("""
                    INSERT INTO tags (trade_id, tag, created_at)
                    VALUES (?, ?, ?)
                """, (trade_id, tag.lower(), datetime.now().isoformat()))
                conn.commit()
            return True
        except Exception:
            return False

    def add_lesson(self, lesson: str, trade_id: Optional[int] = None) -> bool:
        """Add a lesson learned."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                conn.execute("""
                    INSERT INTO lessons (lesson, source_trade_id, created_at)
                    VALUES (?, ?, ?)
                """, (lesson, trade_id, datetime.now().isoformat()))
                conn.commit()
            return True
        except Exception:
            return False

    def get_notes(self, trade_id: int) -> List[Dict]:
        """Get notes for a trade."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM notes WHERE trade_id = ?
                    ORDER BY created_at DESC
                """, (trade_id,)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_tags(self, trade_id: int) -> List[str]:
        """Get tags for a trade."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                rows = conn.execute("""
                    SELECT DISTINCT tag FROM tags WHERE trade_id = ?
                """, (trade_id,)).fetchall()
                return [row[0] for row in rows]
        except Exception:
            return []

    def get_lessons(self) -> List[Dict]:
        """Get all lessons learned."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM lessons ORDER BY created_at DESC
                """).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def search_notes(self, query: str) -> List[Dict]:
        """Search notes by keyword."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM notes WHERE note LIKE ?
                    ORDER BY created_at DESC
                """, (f"%{query}%",)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_trades_by_tag(self, tag: str) -> List[int]:
        """Get trade IDs with a specific tag."""
        try:
            with sqlite3.connect(self.journal_db) as conn:
                rows = conn.execute("""
                    SELECT DISTINCT trade_id FROM tags WHERE tag = ?
                """, (tag.lower(),)).fetchall()
                return [row[0] for row in rows]
        except Exception:
            return []

    def print_trades(self, trades: List[Dict]):
        """Print trades with journal info."""
        print("\n" + "=" * 80)
        print("  TRADE JOURNAL - Recent Trades")
        print("=" * 80)

        if not trades:
            print("\n  No trades found. Start trading first!")
            print("  Use: python paper_trader.py --auto")
            return

        for trade in trades:
            trade_id = trade.get('id', 0)
            symbol = trade.get('symbol', 'UNK')
            direction = "LONG" if trade.get('direction') == 'long' else "SHORT"
            pnl = trade.get('pnl', 0) or 0
            entry = trade.get('entry_time', '')[:10]
            exit = trade.get('exit_time', '')[:10]
            exit_reason = trade.get('exit_reason', 'unknown')

            # Get journal info
            notes = self.get_notes(trade_id)
            tags = self.get_tags(trade_id)

            # Print trade
            pnl_emoji = "✅" if pnl > 0 else "❌" if pnl < 0 else "➖"
            print(f"\n  [{trade_id}] {pnl_emoji} {direction} {symbol} | ${pnl:+.2f}")
            print(f"      Entry: {entry} | Exit: {exit} | Reason: {exit_reason}")

            if tags:
                print(f"      Tags: {', '.join(tags)}")

            if notes:
                for note in notes[:2]:  # Show first 2 notes
                    print(f"      📝 {note['note'][:60]}...")

        print("\n" + "=" * 80)
        print("\n  Commands:")
        print("  python trade_journal.py --add <id> \"your note\"")
        print("  python trade_journal.py --tag <id> \"tag-name\"")
        print("  python trade_journal.py --lesson \"what you learned\"")
        print("=" * 80)

    def print_lessons(self):
        """Print lessons learned."""
        lessons = self.get_lessons()

        print("\n" + "=" * 60)
        print("  LESSONS LEARNED")
        print("=" * 60)

        if not lessons:
            print("\n  No lessons recorded yet.")
            print("  Add a lesson: python trade_journal.py --lesson \"your insight\"")
            return

        for i, lesson in enumerate(lessons, 1):
            source = f" (from trade #{lesson['source_trade_id']})" if lesson.get('source_trade_id') else ""
            date = lesson['created_at'][:10]
            print(f"\n  {i}. {lesson['lesson']}")
            print(f"     [{date}]{source}")

        print("\n" + "=" * 60)

    def export_to_markdown(self) -> str:
        """Export journal to markdown."""
        lines = [
            "# Trade Journal",
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "## Recent Trades",
            ""
        ]

        trades = self.get_trades(50)

        for trade in trades:
            trade_id = trade.get('id', 0)
            symbol = trade.get('symbol', 'UNK')
            direction = "LONG" if trade.get('direction') == 'long' else "SHORT"
            pnl = trade.get('pnl', 0) or 0
            entry = trade.get('entry_time', '')[:10]
            exit = trade.get('exit_time', '')[:10]
            exit_reason = trade.get('exit_reason', 'unknown')

            notes = self.get_notes(trade_id)
            tags = self.get_tags(trade_id)

            result = "WIN" if pnl > 0 else "LOSS" if pnl < 0 else "BREAKEVEN"

            lines.append(f"### Trade #{trade_id}: {direction} {symbol}")
            lines.append(f"- **Result**: {result} (${pnl:+.2f})")
            lines.append(f"- **Entry**: {entry}")
            lines.append(f"- **Exit**: {exit} ({exit_reason})")

            if tags:
                lines.append(f"- **Tags**: {', '.join(tags)}")

            if notes:
                lines.append("- **Notes**:")
                for note in notes:
                    lines.append(f"  - {note['note']}")

            lines.append("")

        # Lessons section
        lessons = self.get_lessons()
        if lessons:
            lines.append("## Lessons Learned")
            lines.append("")
            for lesson in lessons:
                date = lesson['created_at'][:10]
                lines.append(f"- [{date}] {lesson['lesson']}")

        return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description='Trade journaling system'
    )
    parser.add_argument('--add', '-a', nargs=2, metavar=('ID', 'NOTE'),
                        help='Add a note to a trade')
    parser.add_argument('--tag', '-t', nargs=2, metavar=('ID', 'TAG'),
                        help='Add a tag to a trade')
    parser.add_argument('--lesson', '-l', type=str,
                        help='Add a lesson learned')
    parser.add_argument('--lessons', action='store_true',
                        help='Show lessons learned')
    parser.add_argument('--search', '-s', type=str,
                        help='Search notes by keyword')
    parser.add_argument('--export', '-e', action='store_true',
                        help='Export journal to markdown')
    parser.add_argument('--limit', type=int, default=20,
                        help='Number of trades to show (default: 20)')

    args = parser.parse_args()

    journal = TradeJournal()

    # Handle commands
    if args.add:
        trade_id = int(args.add[0])
        note = args.add[1]
        if journal.add_note(trade_id, note):
            print(f"✓ Added note to trade #{trade_id}")
        else:
            print(f"✗ Failed to add note")

    elif args.tag:
        trade_id = int(args.tag[0])
        tag = args.tag[1]
        if journal.add_tag(trade_id, tag):
            print(f"✓ Added tag '{tag}' to trade #{trade_id}")
        else:
            print(f"✗ Failed to add tag")

    elif args.lesson:
        if journal.add_lesson(args.lesson):
            print(f"✓ Added lesson: {args.lesson}")
        else:
            print(f"✗ Failed to add lesson")

    elif args.lessons:
        journal.print_lessons()

    elif args.search:
        results = journal.search_notes(args.search)
        print(f"\n  Found {len(results)} notes matching '{args.search}':")
        for r in results:
            print(f"  [Trade #{r['trade_id']}] {r['note']}")

    elif args.export:
        md = journal.export_to_markdown()
        export_path = journal.project_dir / "data" / "trade_journal.md"
        export_path.write_text(md)
        print(f"✓ Exported to {export_path}")

    else:
        trades = journal.get_trades(args.limit)
        journal.print_trades(trades)


if __name__ == '__main__':
    main()
