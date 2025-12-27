#!/usr/bin/env python3
"""
Trading Toolkit
===============
Your complete guide to all trading tools in this system.

Usage:
    python trading_toolkit.py              # Show all tools
    python trading_toolkit.py --category   # Group by category
    python trading_toolkit.py --quick      # Quick start guide
"""

import argparse

TOOLS = {
    # Signal Generation
    'trader_daemon.py': {
        'category': 'Signal Generation',
        'description': '24/7 market scanner that generates signals without AI costs',
        'quick_start': './scripts/start_daemon.sh background',
        'commands': [
            'python trader_daemon.py',
            'python trader_daemon.py --profile crypto',
            'python trader_daemon.py --profile stocks',
        ]
    },
    'scan_market.py': {
        'category': 'Signal Generation',
        'description': 'Quick market scan for trading opportunities',
        'quick_start': 'python scan_market.py',
        'commands': [
            'python scan_market.py SPY AAPL TSLA',
            'python scan_market.py --min-score 40',
        ]
    },
    'review_signals.py': {
        'category': 'Signal Generation',
        'description': 'Review and manage signals from the daemon',
        'quick_start': 'python review_signals.py --actionable',
        'commands': [
            'python review_signals.py',
            'python review_signals.py --for-claude',
            'python review_signals.py --stats',
        ]
    },

    # Execution
    'paper_trader.py': {
        'category': 'Execution',
        'description': 'Paper trading simulator that executes signals automatically',
        'quick_start': 'python paper_trader.py --auto',
        'commands': [
            'python paper_trader.py',
            'python paper_trader.py --auto',
            'python paper_trader.py --monitor',
            'python paper_trader.py --status',
            'python paper_trader.py --summary',
        ]
    },

    # Analysis
    'dashboard.py': {
        'category': 'Analysis',
        'description': 'Quick overview of entire trading system',
        'quick_start': 'python dashboard.py',
        'commands': [
            'python dashboard.py',
            'python dashboard.py --watch',
            'python dashboard.py --compact',
        ]
    },
    'analyze_performance.py': {
        'category': 'Analysis',
        'description': 'Comprehensive trading performance analysis',
        'quick_start': 'python analyze_performance.py',
        'commands': [
            'python analyze_performance.py',
            'python analyze_performance.py --symbols',
            'python analyze_performance.py --recommendations',
        ]
    },
    'equity_curve.py': {
        'category': 'Analysis',
        'description': 'ASCII visualization of equity curve and P&L',
        'quick_start': 'python equity_curve.py',
        'commands': [
            'python equity_curve.py',
            'python equity_curve.py --pnl',
            'python equity_curve.py --drawdown',
        ]
    },

    # Optimization
    'optimize_params.py': {
        'category': 'Optimization',
        'description': 'Find optimal trading parameters',
        'quick_start': 'python optimize_params.py',
        'commands': [
            'python optimize_params.py',
            'python optimize_params.py --quick',
            'python optimize_params.py --symbol SPY',
        ]
    },
    'optimize_watchlist.py': {
        'category': 'Optimization',
        'description': 'Identify best symbols to trade',
        'quick_start': 'python optimize_watchlist.py',
        'commands': [
            'python optimize_watchlist.py',
            'python optimize_watchlist.py --generate',
            'python optimize_watchlist.py --top 10',
        ]
    },
    'whatif.py': {
        'category': 'Optimization',
        'description': 'Test hypothetical trading scenarios',
        'quick_start': 'python whatif.py --compare',
        'commands': [
            'python whatif.py',
            'python whatif.py --compare',
            'python whatif.py --scenario high-score',
        ]
    },

    # Risk Management
    'portfolio_alerts.py': {
        'category': 'Risk Management',
        'description': 'Monitor portfolio risks with Telegram alerts',
        'quick_start': 'python portfolio_alerts.py --check',
        'commands': [
            'python portfolio_alerts.py',
            'python portfolio_alerts.py --check',
            'python portfolio_alerts.py --weekly',
        ]
    },
    'market_check.py': {
        'category': 'Risk Management',
        'description': 'Check if market conditions favor trading',
        'quick_start': 'python market_check.py',
        'commands': [
            'python market_check.py',
            'python market_check.py --detailed',
        ]
    },
    'check_correlation.py': {
        'category': 'Risk Management',
        'description': 'Check position correlation to avoid concentrated bets',
        'quick_start': 'python check_correlation.py --portfolio',
        'commands': [
            'python check_correlation.py AAPL',
            'python check_correlation.py --portfolio',
        ]
    },

    # Backtesting
    'backtest_signals.py': {
        'category': 'Backtesting',
        'description': 'Backtest trading signals on historical data',
        'quick_start': 'python backtest_signals.py --symbol SPY --days 90',
        'commands': [
            'python backtest_signals.py --symbol SPY --days 90',
            'python backtest_signals.py --portfolio SPY QQQ NVDA',
            'python backtest_signals.py --symbol TSLA --adaptive-sizing',
        ]
    },

    # Quick Tools
    'quick_trade.py': {
        'category': 'Quick Tools',
        'description': 'Fast trade planning with position sizing',
        'quick_start': 'python quick_trade.py AAPL',
        'commands': [
            'python quick_trade.py AAPL',
            'python quick_trade.py TSLA --execute',
            'python quick_trade.py SPY --risk 1.5',
        ]
    },
    'session_summary.py': {
        'category': 'Quick Tools',
        'description': 'End-of-day trading session review',
        'quick_start': 'python session_summary.py',
        'commands': [
            'python session_summary.py',
            'python session_summary.py --week',
            'python session_summary.py --telegram',
        ]
    },
    'top_movers.py': {
        'category': 'Quick Tools',
        'description': 'Scan for top gainers and losers',
        'quick_start': 'python top_movers.py',
        'commands': [
            'python top_movers.py',
            'python top_movers.py --crypto',
            'python top_movers.py --signals',
        ]
    },
    'volatility_finder.py': {
        'category': 'Quick Tools',
        'description': 'Find high volatility trading opportunities',
        'quick_start': 'python volatility_finder.py',
        'commands': [
            'python volatility_finder.py',
            'python volatility_finder.py --crypto',
            'python volatility_finder.py --min-vol 3',
        ]
    },
    'best_hours.py': {
        'category': 'Quick Tools',
        'description': 'Find your most profitable trading hours',
        'quick_start': 'python best_hours.py',
        'commands': [
            'python best_hours.py',
            'python best_hours.py --signals',
            'python best_hours.py --days 30',
        ]
    },
    'sector_heatmap.py': {
        'category': 'Quick Tools',
        'description': 'Visual sector performance overview',
        'quick_start': 'python sector_heatmap.py',
        'commands': [
            'python sector_heatmap.py',
            'python sector_heatmap.py --weekly',
            'python sector_heatmap.py --detailed',
        ]
    },
    'streak_tracker.py': {
        'category': 'Quick Tools',
        'description': 'Track win/loss streaks and patterns',
        'quick_start': 'python streak_tracker.py',
        'commands': [
            'python streak_tracker.py',
            'python streak_tracker.py --history',
            'python streak_tracker.py --pattern',
        ]
    },
    'gap_scanner.py': {
        'category': 'Quick Tools',
        'description': 'Scan for overnight price gaps',
        'quick_start': 'python gap_scanner.py',
        'commands': [
            'python gap_scanner.py',
            'python gap_scanner.py --extended',
            'python gap_scanner.py --min-gap 1',
        ]
    },
    'trade_journal.py': {
        'category': 'Quick Tools',
        'description': 'Keep notes on trades for learning',
        'quick_start': 'python trade_journal.py',
        'commands': [
            'python trade_journal.py',
            'python trade_journal.py --add 123 "note"',
            'python trade_journal.py --lessons',
        ]
    },

    # Management
    'scripts/launch_trading.sh': {
        'category': 'Management',
        'description': 'Unified launcher for all trading components',
        'quick_start': './scripts/launch_trading.sh background',
        'commands': [
            './scripts/launch_trading.sh background',
            './scripts/launch_trading.sh status',
            './scripts/launch_trading.sh stop',
        ]
    },
}

CATEGORIES = [
    'Signal Generation',
    'Execution',
    'Analysis',
    'Optimization',
    'Risk Management',
    'Backtesting',
    'Quick Tools',
    'Management',
]


def print_all_tools():
    """Print all tools organized by category."""
    print("\n" + "=" * 70)
    print("TRADING TOOLKIT - Complete Tool Reference")
    print("=" * 70)

    for category in CATEGORIES:
        tools_in_cat = {k: v for k, v in TOOLS.items() if v['category'] == category}
        if not tools_in_cat:
            continue

        print(f"\n{category.upper()}")
        print("-" * 70)

        for tool, info in tools_in_cat.items():
            print(f"\n  {tool}")
            print(f"    {info['description']}")
            print(f"    Quick start: {info['quick_start']}")

    print("\n" + "=" * 70)
    print("\nFor detailed help on any tool, run:")
    print("  python <tool.py> --help")
    print("=" * 70)


def print_quick_start():
    """Print quick start guide."""
    print("\n" + "=" * 70)
    print("TRADING TOOLKIT - Quick Start Guide")
    print("=" * 70)

    print("""
STEP 1: Start the Signal Daemon (runs 24/7, $0 cost)
   ./scripts/launch_trading.sh background

   This starts:
   - trader_daemon.py (signal generation)
   - paper_trader.py (auto-execution)
   - portfolio_alerts.py (risk monitoring)

STEP 2: Check Market Conditions
   python market_check.py

   Make sure conditions are FAVORABLE before trading.

STEP 3: Monitor Your Portfolio
   python dashboard.py --watch

   Auto-refreshes every 30 seconds.

STEP 4: Analyze Performance (periodically)
   python analyze_performance.py
   python equity_curve.py
   python optimize_params.py

STEP 5: Optimize Your Strategy
   python optimize_watchlist.py --generate
   python whatif.py --compare

DAILY WORKFLOW:
   1. python market_check.py          # Check conditions
   2. python dashboard.py             # Quick status
   3. python paper_trader.py --status # Portfolio details

WEEKLY WORKFLOW:
   1. python portfolio_alerts.py --weekly   # Performance report
   2. python analyze_performance.py         # Deep analysis
   3. python optimize_params.py             # Tune parameters
   4. python optimize_watchlist.py          # Review symbols

TELEGRAM SETUP (for mobile alerts):
   export TELEGRAM_BOT_TOKEN=your_token
   export TELEGRAM_CHAT_ID=your_chat_id

STOP EVERYTHING:
   ./scripts/launch_trading.sh stop
""")
    print("=" * 70)


def print_category_view():
    """Print tools grouped by category with descriptions."""
    print("\n" + "=" * 70)
    print("TRADING TOOLKIT - By Category")
    print("=" * 70)

    for category in CATEGORIES:
        tools_in_cat = {k: v for k, v in TOOLS.items() if v['category'] == category}
        if not tools_in_cat:
            continue

        print(f"\n## {category}")

        for tool, info in tools_in_cat.items():
            print(f"\n  {tool}")
            print(f"    {info['description']}")
            for cmd in info['commands'][:2]:
                print(f"      $ {cmd}")

    print("\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description='Trading Toolkit - Guide to all available tools'
    )
    parser.add_argument('--category', '-c', action='store_true',
                        help='Show tools grouped by category')
    parser.add_argument('--quick', '-q', action='store_true',
                        help='Show quick start guide')

    args = parser.parse_args()

    if args.quick:
        print_quick_start()
    elif args.category:
        print_category_view()
    else:
        print_all_tools()


if __name__ == '__main__':
    main()
