#!/usr/bin/env python3
"""
What-If Simulator
=================
Test hypothetical scenarios on historical signals to understand
the impact of different trading decisions.

Scenarios:
- Different score thresholds
- Single vs multiple asset classes
- Different position sizing
- Time-based filtering

Usage:
    python whatif.py                          # Interactive mode
    python whatif.py --scenario high-score    # Pre-defined scenario
    python whatif.py --compare all            # Compare all scenarios
"""

import argparse
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class ScenarioResult:
    """Result of running a what-if scenario."""

    name: str
    description: str
    signals_used: int
    estimated_trades: int
    estimated_wins: int
    estimated_losses: int
    win_rate: float
    estimated_pnl: float
    vs_actual: float  # Percentage difference from actual
    recommendation: str


class WhatIfSimulator:
    """Simulates what-if scenarios on historical data."""

    # Pre-defined scenarios
    SCENARIOS = {
        "high-score": {
            "name": "High Score Only",
            "description": "Only trade signals with score >= 60",
            "min_score": 60,
            "quality": ["EXCELLENT", "GOOD"],
            "asset_classes": None,
        },
        "crypto-only": {
            "name": "Crypto Focus",
            "description": "Only trade cryptocurrency signals",
            "min_score": 45,
            "quality": ["EXCELLENT", "GOOD"],
            "asset_classes": ["BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD", "XRP-USD"],
        },
        "leveraged-etf": {
            "name": "Leveraged ETFs",
            "description": "Only trade leveraged ETFs",
            "min_score": 50,
            "quality": ["EXCELLENT", "GOOD"],
            "asset_classes": ["TQQQ", "SQQQ", "SOXL", "SOXS", "UPRO", "SPXS"],
        },
        "excellent-only": {
            "name": "Excellent Quality",
            "description": "Only trade EXCELLENT quality signals",
            "min_score": 40,
            "quality": ["EXCELLENT"],
            "asset_classes": None,
        },
        "conservative": {
            "name": "Conservative",
            "description": "High score + Excellent quality",
            "min_score": 65,
            "quality": ["EXCELLENT"],
            "asset_classes": None,
        },
        "hybrid": {
            "name": "Hybrid",
            "description": "Balanced threshold (CARVER stocks + SMART crypto)",
            "min_score": 40,
            "quality": ["EXCELLENT", "GOOD"],
            "asset_classes": None,
        },
        "tech-stocks": {
            "name": "Tech Stocks",
            "description": "Only trade tech stocks",
            "min_score": 45,
            "quality": ["EXCELLENT", "GOOD"],
            "asset_classes": ["AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "TSLA"],
        },
        "morning-only": {
            "name": "Morning Trading",
            "description": "Only trade 9:30-11:00 AM",
            "min_score": 45,
            "quality": ["EXCELLENT", "GOOD"],
            "asset_classes": None,
            "hours": (9, 11),
        },
    }

    def __init__(self, signals_db_path: str = None, paper_db_path: str = None):
        # FIX: Use parent.parent to reach project root (cli/ -> tradebot/)
        project_root = Path(__file__).parent.parent
        if signals_db_path is None:
            signals_db_path = project_root / "data" / "signals.db"
        if paper_db_path is None:
            paper_db_path = project_root / "data" / "paper_trading.db"

        self.signals_db_path = Path(signals_db_path)
        self.paper_db_path = Path(paper_db_path)

    def get_all_signals(self, days: int = 60) -> list[dict]:
        """Get all signals from the database."""
        if not self.signals_db_path.exists():
            return []

        try:
            with sqlite3.connect(self.signals_db_path) as conn:
                conn.row_factory = sqlite3.Row
                cutoff = (datetime.now() - timedelta(days=days)).isoformat()

                rows = conn.execute(
                    """
                    SELECT * FROM signals
                    WHERE timestamp > ?
                    ORDER BY timestamp DESC
                """,
                    (cutoff,),
                ).fetchall()

                return [dict(row) for row in rows]
        except Exception as e:
            logger.debug(f"Failed to get signals: {e}")
            return []

    def get_actual_trades(self) -> list[dict]:
        """Get actual paper trades."""
        if not self.paper_db_path.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                """).fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            logger.debug(f"Failed to get actual trades: {e}")
            return []

    def estimate_win_probability(self, signal: dict) -> float:
        """Estimate win probability based on signal quality."""
        score = abs(signal.get("score", 0))
        quality = signal.get("entry_quality", "FAIR")

        # Base probability from score
        base_prob = 0.45 + (score - 40) / 200

        # Quality adjustment
        quality_adj = {
            "EXCELLENT": 0.10,
            "GOOD": 0.05,
            "FAIR": 0.00,
            "POOR": -0.10,
        }.get(quality, 0)

        prob = base_prob + quality_adj
        return max(0.35, min(0.80, prob))

    def run_scenario(
        self, signals: list[dict], scenario: dict, actual_pnl: float = 0
    ) -> ScenarioResult:
        """Run a what-if scenario."""
        min_score = scenario.get("min_score", 45)
        quality_filter = scenario.get("quality", ["EXCELLENT", "GOOD"])
        asset_filter = scenario.get("asset_classes")
        hours_filter = scenario.get("hours")

        filtered = []
        for signal in signals:
            # Score filter
            if abs(signal.get("score", 0)) < min_score:
                continue

            # Quality filter
            if signal.get("entry_quality") not in quality_filter:
                continue

            # Asset class filter
            if asset_filter and signal.get("symbol") not in asset_filter:
                continue

            # Time filter
            if hours_filter:
                timestamp = signal.get("timestamp", "")
                try:
                    hour = datetime.fromisoformat(timestamp.replace("Z", "")).hour
                    if not (hours_filter[0] <= hour < hours_filter[1]):
                        continue
                except (ValueError, TypeError):
                    continue

            filtered.append(signal)

        # Estimate outcomes
        wins = 0
        losses = 0
        estimated_pnl = 0

        for signal in filtered:
            win_prob = self.estimate_win_probability(signal)
            rr = signal.get("risk_reward", 1.5)

            if win_prob > 0.5:
                wins += 1
                estimated_pnl += rr * 100  # Assume $100 risk per trade
            else:
                losses += 1
                estimated_pnl -= 100

        total = len(filtered)
        win_rate = (wins / total * 100) if total > 0 else 0

        # Compare to actual
        vs_actual = (
            ((estimated_pnl - actual_pnl) / abs(actual_pnl) * 100) if actual_pnl else 0
        )

        # Generate recommendation
        if win_rate >= 65 and estimated_pnl > actual_pnl:
            recommendation = "STRONGLY CONSIDER"
        elif win_rate >= 55 and estimated_pnl > 0:
            recommendation = "WORTH TRYING"
        elif estimated_pnl > actual_pnl:
            recommendation = "MIGHT IMPROVE"
        else:
            recommendation = "STICK WITH CURRENT"

        return ScenarioResult(
            name=scenario.get("name", "Custom"),
            description=scenario.get("description", ""),
            signals_used=total,
            estimated_trades=total,
            estimated_wins=wins,
            estimated_losses=losses,
            win_rate=win_rate,
            estimated_pnl=estimated_pnl,
            vs_actual=vs_actual,
            recommendation=recommendation,
        )

    def run_all_scenarios(self, days: int = 60) -> list[ScenarioResult]:
        """Run all pre-defined scenarios."""
        signals = self.get_all_signals(days)
        trades = self.get_actual_trades()

        actual_pnl = sum(t.get("pnl", 0) or 0 for t in trades)

        results = []
        for _scenario_id, scenario in self.SCENARIOS.items():
            result = self.run_scenario(signals, scenario, actual_pnl)
            results.append(result)

        # Sort by estimated P&L
        results.sort(key=lambda x: x.estimated_pnl, reverse=True)
        return results

    def print_comparison(self, results: list[ScenarioResult], actual_pnl: float):
        """Print scenario comparison."""
        print("\n" + "=" * 80)
        print("WHAT-IF SCENARIO COMPARISON")
        print("=" * 80)

        print(f"\nActual P&L: ${actual_pnl:+,.2f}\n")

        print(
            f"{'Scenario':<20} {'Trades':>7} {'WR%':>6} {'Est P&L':>12} {'vs Actual':>10} {'Rec':<18}"
        )
        print("-" * 80)

        for r in results:
            vs_str = f"{r.vs_actual:+.0f}%" if actual_pnl else "N/A"
            print(
                f"{r.name:<20} {r.estimated_trades:>7} {r.win_rate:>5.1f}% "
                f"${r.estimated_pnl:>+10,.0f} {vs_str:>10} {r.recommendation:<18}"
            )

        # Best scenario
        if results:
            best = results[0]
            print("\n" + "-" * 80)
            print(f"BEST SCENARIO: {best.name}")
            print(f"  {best.description}")
            print(f"  Expected improvement: ${best.estimated_pnl - actual_pnl:+,.0f}")

        print("\n" + "=" * 80)

    def interactive_mode(self):
        """Run interactive scenario builder."""
        print("\n" + "=" * 60)
        print("WHAT-IF SIMULATOR - Interactive Mode")
        print("=" * 60)

        signals = self.get_all_signals(60)
        trades = self.get_actual_trades()
        actual_pnl = sum(t.get("pnl", 0) or 0 for t in trades)

        if not signals:
            print("\nNo signals found. Run the daemon first.")
            return

        print(f"\nLoaded {len(signals)} signals from the last 60 days")
        print(f"Actual P&L: ${actual_pnl:+,.2f}")

        while True:
            print("\n" + "-" * 60)
            print("Available scenarios:")
            for i, (_key, scenario) in enumerate(self.SCENARIOS.items(), 1):
                print(f"  {i}. {scenario['name']:<20} - {scenario['description']}")
            print(f"  {len(self.SCENARIOS) + 1}. Compare all")
            print(f"  {len(self.SCENARIOS) + 2}. Custom scenario")
            print("  0. Exit")

            try:
                choice = int(input("\nSelect scenario: "))
            except ValueError:
                continue

            if choice == 0:
                break
            elif choice == len(self.SCENARIOS) + 1:
                results = self.run_all_scenarios()
                self.print_comparison(results, actual_pnl)
            elif choice == len(self.SCENARIOS) + 2:
                # Custom scenario
                try:
                    min_score = int(
                        input("Minimum score for LONGs (-100 to +100): ") or "45"
                    )
                    quality = (
                        input("Quality filter (EXCELLENT,GOOD,FAIR): ")
                        or "EXCELLENT,GOOD"
                    )
                    quality_list = [q.strip() for q in quality.split(",")]

                    custom = {
                        "name": "Custom",
                        "description": f"Score >= {min_score}, Quality = {quality}",
                        "min_score": min_score,
                        "quality": quality_list,
                        "asset_classes": None,
                    }

                    result = self.run_scenario(signals, custom, actual_pnl)

                    print("\n  Result:")
                    print(f"    Trades: {result.estimated_trades}")
                    print(f"    Win Rate: {result.win_rate:.1f}%")
                    print(f"    Est P&L: ${result.estimated_pnl:+,.0f}")
                    print(f"    Recommendation: {result.recommendation}")

                except ValueError:
                    print("Invalid input")
            elif 1 <= choice <= len(self.SCENARIOS):
                scenario_key = list(self.SCENARIOS.keys())[choice - 1]
                scenario = self.SCENARIOS[scenario_key]
                result = self.run_scenario(signals, scenario, actual_pnl)

                print(f"\n  {result.name}: {result.description}")
                print(f"    Trades: {result.estimated_trades}")
                print(f"    Win Rate: {result.win_rate:.1f}%")
                print(f"    Est P&L: ${result.estimated_pnl:+,.0f}")
                print(f"    vs Actual: {result.vs_actual:+.0f}%")
                print(f"    Recommendation: {result.recommendation}")


def main():
    parser = argparse.ArgumentParser(
        description="Test what-if scenarios on historical data"
    )
    parser.add_argument(
        "--scenario",
        "-s",
        type=str,
        choices=list(WhatIfSimulator.SCENARIOS.keys()),
        help="Run specific scenario",
    )
    parser.add_argument(
        "--compare", "-c", action="store_true", help="Compare all scenarios"
    )
    parser.add_argument(
        "--days", "-d", type=int, default=60, help="Days of history to analyze"
    )

    args = parser.parse_args()

    simulator = WhatIfSimulator()

    if args.compare:
        results = simulator.run_all_scenarios(args.days)
        trades = simulator.get_actual_trades()
        actual_pnl = sum(t.get("pnl", 0) or 0 for t in trades)
        simulator.print_comparison(results, actual_pnl)
    elif args.scenario:
        signals = simulator.get_all_signals(args.days)
        trades = simulator.get_actual_trades()
        actual_pnl = sum(t.get("pnl", 0) or 0 for t in trades)
        scenario = WhatIfSimulator.SCENARIOS[args.scenario]
        result = simulator.run_scenario(signals, scenario, actual_pnl)

        print(f"\n{result.name}: {result.description}")
        print(f"  Trades: {result.estimated_trades}")
        print(f"  Win Rate: {result.win_rate:.1f}%")
        print(f"  Est P&L: ${result.estimated_pnl:+,.0f}")
        print(f"  Recommendation: {result.recommendation}")
    else:
        simulator.interactive_mode()


if __name__ == "__main__":
    main()
