#!/usr/bin/env python3
"""
All Tools Reference
===================
Quick reference for all trading tools in the system.

Usage:
    python cli/all_tools.py              # Show all tools
    python cli/all_tools.py --category   # Show by category
    python cli/all_tools.py --search X   # Search for tool
"""

import argparse

TOOLS = {
    "Signal Generation": [
        ("cli/scan.py", "Scan for trading signals", "python cli/scan.py SPY AAPL --min-score 40"),
        ("cli/trader.py daemon", "24/7 signal scanner ($0 cost)", "python cli/trader.py daemon --profile crypto"),
        ("review_signals.py", "Review signal history", "python review_signals.py --actionable"),
        ("monitor_market.py", "Live market monitoring", "python monitor_market.py SPY TSLA"),
    ],
    "Trade Execution": [
        ("cli/trade.py", "Unified trade operations", "python cli/trade.py check AAPL long"),
        ("cli/trade.py enter", "Enter trades with validation", "python cli/trade.py enter AAPL long 100"),
        ("cli/trade.py exit", "Exit positions", "python cli/trade.py exit AAPL"),
        ("paper_trader.py", "Paper trading system", "python paper_trader.py --auto"),
        ("paper_trader_ib.py", "Paper trading with IB Gateway", "python paper_trader_ib.py --auto"),
    ],
    "Portfolio & Status": [
        ("cli/status.py", "System status overview", "python cli/status.py"),
        ("cli/portfolio.py", "Portfolio management", "python cli/portfolio.py --positions"),
        ("cli/portfolio.py snapshot", "Save portfolio state", "python cli/portfolio.py snapshot --save"),
        ("cli/portfolio.py equity", "Equity curve", "python cli/portfolio.py equity"),
    ],
    "Analysis & Reports": [
        ("cli/report.py", "Performance reports", "python cli/report.py --daily"),
        ("cli/report.py analyze", "Analyze trade patterns", "python cli/report.py analyze --winners"),
        ("cli/symbols.py", "Symbol statistics", "python cli/symbols.py AAPL --stats"),
        ("cli/sector_heatmap.py", "Sector performance heatmap", "python cli/sector_heatmap.py"),
    ],
    "Risk Management": [
        ("cli/trade.py check", "Pre-trade risk check", "python cli/trade.py check AAPL long --entry 150 --stop 145"),
        ("cli/portfolio.py risk", "Portfolio risk analysis", "python cli/portfolio.py risk"),
        ("cli/alert_monitor.py", "Risk alert monitoring", "python cli/alert_monitor.py --check"),
    ],
    "Optimization & Backtesting": [
        ("optimization/run.py", "Parameter optimization", "python optimization/run.py --quick"),
        ("backtests/backtest.py", "Strategy backtesting", "python backtests/backtest.py --symbol SPY"),
        ("cli/whatif.py", "What-if scenarios", "python cli/whatif.py --compare"),
    ],
    "Daemon & Automation": [
        ("cli/trader.py daemon", "Signal scanner daemon", "python cli/trader.py daemon --profile 24_7"),
        ("cli/trader.py run", "Auto-trader with paper", "python cli/trader.py run --auto"),
        ("telegram_daemon.py", "Telegram bot daemon", "python telegram_daemon.py"),
        ("cli/morning_routine.py", "Daily startup routine", "python cli/morning_routine.py"),
    ],
    "Utilities": [
        ("cli/symbols.py", "Symbol management", "python cli/symbols.py --list validated"),
        ("cli/symbols.py discover", "Discover new symbols", "python cli/symbols.py discover --sector tech"),
        ("cli/trading_toolkit.py", "Detailed tool reference", "python cli/trading_toolkit.py"),
    ],
}


def print_all_tools():
    """Print all tools."""
    print("\n" + "=" * 70)
    print("TRADEBOT CLI TOOLS REFERENCE")
    print("=" * 70)

    for category, tools in TOOLS.items():
        print(f"\n{category}:")
        print("-" * 60)
        for name, desc, example in tools:
            print(f"  {name:<30} {desc}")

    print("\n" + "=" * 70)
    print(f"Total: {sum(len(t) for t in TOOLS.values())} commands")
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
