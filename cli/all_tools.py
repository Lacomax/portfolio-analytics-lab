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
        ("cli/scan.py", "Scan for trading signals", "python cli/scan.py simple"),
        (
            "cli/scan.py market",
            "Strategy-based market scan",
            "python cli/scan.py market --strategy alpha",
        ),
        (
            "cli/trader.py daemon",
            "24/7 signal scanner ($0 cost)",
            "python cli/trader.py daemon --profile crypto",
        ),
    ],
    "Trade Execution": [
        (
            "cli/trade.py",
            "Unified trade operations",
            "python cli/trade.py check AAPL long",
        ),
        (
            "cli/trade.py enter",
            "Enter trades with validation",
            "python cli/trade.py enter AAPL long 100",
        ),
        ("cli/trade.py exit", "Exit positions", "python cli/trade.py exit AAPL"),
        (
            "paper_trader_v4.py",
            "V4 Paper trading (5 portfolios)",
            "python paper_trader_v4.py --status",
        ),
        (
            "paper_trader_ib_live.py",
            "IBKR Independent Live Trader",
            "python paper_trader_ib_live.py --status",
        ),
    ],
    "Portfolio & Status": [
        ("cli/status.py", "System status overview", "python cli/status.py --full"),
        (
            "cli/status.py --health",
            "Health check with auto-fix",
            "python cli/status.py --health --fix",
        ),
        (
            "cli/portfolio.py",
            "Portfolio management",
            "python cli/portfolio.py --positions",
        ),
        ("cli/portfolio.py equity", "Equity curve", "python cli/portfolio.py equity"),
    ],
    "Analysis & Reports": [
        ("cli/report.py", "Performance reports", "python cli/report.py --daily"),
        ("cli/symbols.py", "Symbol statistics", "python cli/symbols.py AAPL --stats"),
        (
            "cli/sector_heatmap.py",
            "Sector performance heatmap",
            "python cli/sector_heatmap.py",
        ),
        (
            "analysis/equity_curve.py",
            "Equity curve visualization",
            "python analysis/equity_curve.py",
        ),
    ],
    "Risk Management": [
        (
            "cli/trade.py check",
            "Pre-trade risk check",
            "python cli/trade.py check AAPL long",
        ),
        (
            "cli/portfolio.py risk",
            "Portfolio risk analysis",
            "python cli/portfolio.py risk",
        ),
        (
            "cli/alert_monitor.py",
            "Risk alert monitoring",
            "python cli/alert_monitor.py --check",
        ),
    ],
    "Backtesting & Validation": [
        (
            "backtests/backtest.py",
            "Strategy backtesting",
            "python backtests/backtest.py --symbol SPY",
        ),
        (
            "validation/walk_forward_validate.py",
            "Walk-forward validation",
            "python validation/walk_forward_validate.py AAPL",
        ),
        ("cli/whatif.py", "What-if scenarios", "python cli/whatif.py --compare"),
    ],
    "Daemon & Automation": [
        ("daemon_watchdog.py", "Auto-restart daemons", "python daemon_watchdog.py"),
        (
            "daemon_watchdog.py --status",
            "Check daemon status",
            "python daemon_watchdog.py --status",
        ),
        ("paper_trader_v4.py", "V4 paper trader daemon", "python paper_trader_v4.py"),
        ("telegram_daemon.py", "Telegram bot daemon", "python telegram_daemon.py"),
        (
            "cli/morning_routine.py",
            "Daily startup routine",
            "python cli/morning_routine.py",
        ),
    ],
    "Utilities": [
        (
            "cli/symbols.py",
            "Symbol management",
            "python cli/symbols.py --list validated",
        ),
        (
            "cli/symbols.py discover",
            "Discover new symbols",
            "python cli/symbols.py discover --sector tech",
        ),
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
        for name, desc, _example in tools:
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
    for cat in TOOLS:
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
