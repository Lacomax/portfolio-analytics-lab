#!/usr/bin/env python3
"""
All Tools
=========
Quick reference for all trading tools.

Usage:
    python all_tools.py              # Show all tools
    python all_tools.py --category   # Show by category
"""

import argparse

TOOLS = {
    "Signal Generation": [
        ("scan_market.py", "Scan for trading signals", "python scan_market.py SPY AAPL"),
        ("signal_alert.py", "Alert on strong signals", "python signal_alert.py --watch"),
        ("review_signals.py", "Review signal history", "python review_signals.py --actionable"),
    ],
    "Trade Execution": [
        ("pretrade_check.py", "Pre-trade checklist", "python pretrade_check.py AAPL long"),
        ("trade_entry.py", "Enter trades with validation", "python trade_entry.py AAPL long 100"),
        ("trade_exit.py", "Exit positions", "python trade_exit.py AAPL"),
        ("paper_trader.py", "Paper trading system", "python paper_trader.py --auto"),
        ("quick_trade.py", "Quick trade planning", "python quick_trade.py AAPL"),
    ],
    "Analysis": [
        ("trade_analyzer.py", "Analyze trade patterns", "python trade_analyzer.py --winners"),
        ("symbol_stats.py", "Per-symbol statistics", "python symbol_stats.py AAPL"),
        ("analyze_performance.py", "Performance analysis", "python analyze_performance.py"),
        ("best_hours.py", "Best trading hours", "python best_hours.py"),
    ],
    "Portfolio & P&L": [
        ("portfolio_snapshot.py", "Save portfolio state", "python portfolio_snapshot.py --save"),
        ("profit_tracker.py", "Track profits/goals", "python profit_tracker.py --goal 500"),
        ("equity_curve.py", "Visualize equity", "python equity_curve.py"),
        ("position_sizer_cli.py", "Calculate position size", "python position_sizer_cli.py AAPL 150 145 160"),
    ],
    "Risk Management": [
        ("risk_calculator.py", "Pre-trade risk analysis", "python risk_calculator.py AAPL 150 145 160"),
        ("check_correlation.py", "Position correlation", "python check_correlation.py AAPL"),
        ("portfolio_alerts.py", "Portfolio monitoring", "python portfolio_alerts.py --check"),
        ("monte_carlo.py", "Probability analysis", "python monte_carlo.py"),
    ],
    "Reports": [
        ("daily_report.py", "Daily trading report", "python daily_report.py --telegram"),
        ("session_summary.py", "End-of-session summary", "python session_summary.py"),
        ("dashboard.py", "Trading dashboard", "python dashboard.py"),
    ],
    "System": [
        ("quick_status.py", "Quick system status", "python quick_status.py"),
        ("system_health.py", "Health check", "python system_health.py"),
        ("trader_daemon.py", "24/7 signal scanner", "python trader_daemon.py"),
        ("market_check.py", "Market conditions", "python market_check.py"),
    ],
    "Optimization": [
        ("signal_optimizer.py", "Optimize parameters", "python signal_optimizer.py --quick"),
        ("optimize_watchlist.py", "Optimize symbol list", "python optimize_watchlist.py"),
        ("adaptive_filter.py", "Learn from history", "python adaptive_filter.py"),
    ],
    "Backtesting": [
        ("backtest_signals.py", "Backtest strategy", "python backtest_signals.py --symbol SPY"),
        ("whatif.py", "What-if scenarios", "python whatif.py --compare"),
    ]
}


def print_all_tools():
    """Print all tools."""
    print("\n" + "=" * 70)
    print("TRADEBOT TOOLS REFERENCE")
    print("=" * 70)

    for category, tools in TOOLS.items():
        print(f"\n{category}:")
        print("-" * 60)
        for name, desc, example in tools:
            print(f"  {name:<25} {desc}")

    print("\n" + "=" * 70)
    print(f"Total: {sum(len(t) for t in TOOLS.values())} tools")
    print("Use --category <name> for details and examples")
    print("=" * 70 + "\n")


def print_category(category_name: str):
    """Print tools in a category."""
    for category, tools in TOOLS.items():
        if category_name.lower() in category.lower():
            print(f"\n{category}")
            print("=" * 60)

            for name, desc, example in tools:
                print(f"\n{name}")
                print(f"  Description: {desc}")
                print(f"  Example: {example}")

            return

    print(f"Category '{category_name}' not found.")
    print("Available categories:")
    for cat in TOOLS.keys():
        print(f"  - {cat}")


def main():
    parser = argparse.ArgumentParser(description="Trading tools reference")
    parser.add_argument("--category", help="Show tools in category")
    parser.add_argument("--search", help="Search for tool")

    args = parser.parse_args()

    if args.category:
        print_category(args.category)
    elif args.search:
        query = args.search.lower()
        print(f"\nSearching for '{args.search}'...")
        found = False
        for category, tools in TOOLS.items():
            for name, desc, example in tools:
                if query in name.lower() or query in desc.lower():
                    print(f"\n{name} ({category})")
                    print(f"  {desc}")
                    print(f"  Example: {example}")
                    found = True
        if not found:
            print("No matching tools found.")
    else:
        print_all_tools()


if __name__ == "__main__":
    main()
