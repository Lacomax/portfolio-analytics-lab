#!/usr/bin/env python3
"""
Live Trading Readiness Checker
==============================
Comprehensive checklist before transitioning from paper to live trading.
Validates your strategy, system, and preparedness for real money.

Usage:
    python live_ready.py                  # Full readiness check
    python live_ready.py --checklist      # Interactive checklist
    python live_ready.py --metrics        # Show required metrics
    python live_ready.py --risks          # Risk assessment
    python live_ready.py --approve        # Generate approval report
"""

import argparse
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from enum import Enum


class ReadinessLevel(Enum):
    NOT_READY = "NOT_READY"
    NEEDS_WORK = "NEEDS_WORK"
    ALMOST_READY = "ALMOST_READY"
    READY = "READY"


@dataclass
class CheckResult:
    """Result of a readiness check."""
    name: str
    passed: bool
    required: bool
    value: Any
    target: Any
    message: str
    recommendation: Optional[str] = None


@dataclass
class ReadinessReport:
    """Complete readiness report."""
    overall_level: ReadinessLevel
    score: float  # 0-100
    checks: List[CheckResult]
    warnings: List[str]
    blockers: List[str]
    recommendations: List[str]
    timestamp: datetime = field(default_factory=datetime.now)


class LiveReadinessChecker:
    """Validates readiness for live trading."""

    # Minimum requirements for live trading
    REQUIREMENTS = {
        'min_trades': 50,           # Minimum paper trades
        'min_days': 14,             # Minimum days of paper trading
        'min_win_rate': 55.0,       # Minimum win rate %
        'min_profit_factor': 1.3,   # Minimum profit factor
        'max_drawdown': 15.0,       # Maximum drawdown %
        'min_sharpe': 1.0,          # Minimum Sharpe ratio (annualized)
        'min_consecutive_profitable_days': 5,  # Streak requirement
        'max_consecutive_losses': 5,  # Max allowed loss streak
        'min_symbols_traded': 3,    # Diversification requirement
        'min_long_trades': 10,      # Must have tested longs
        'min_short_trades': 5,      # Must have tested shorts (can be 0 if not shorting)
    }

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.signals_db = self.project_dir / "data" / "signals.db"

    def get_paper_trading_stats(self) -> Dict:
        """Get paper trading statistics."""
        if not self.paper_db.exists():
            return {}

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row

                # Get all closed positions
                trades = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                    ORDER BY exit_time
                """).fetchall()

                if not trades:
                    return {'total_trades': 0}

                trades = [dict(t) for t in trades]

                # Calculate stats
                total = len(trades)
                wins = [t for t in trades if (t.get('pnl', 0) or 0) > 0]
                losses = [t for t in trades if (t.get('pnl', 0) or 0) <= 0]

                pnls = [t.get('pnl', 0) or 0 for t in trades]
                win_pnls = [t.get('pnl', 0) or 0 for t in wins]
                loss_pnls = [abs(t.get('pnl', 0) or 0) for t in losses]

                win_rate = len(wins) / total * 100 if total > 0 else 0
                total_pnl = sum(pnls)

                # Profit factor
                gross_profit = sum(win_pnls) if win_pnls else 0
                gross_loss = sum(loss_pnls) if loss_pnls else 1
                profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

                # Unique symbols
                symbols = set(t.get('symbol') for t in trades if t.get('symbol'))

                # Direction breakdown
                longs = [t for t in trades if t.get('direction') == 'long']
                shorts = [t for t in trades if t.get('direction') == 'short']

                # Trading days
                dates = set()
                for t in trades:
                    if t.get('entry_time'):
                        try:
                            dt = datetime.fromisoformat(t['entry_time'].replace('Z', '+00:00'))
                            dates.add(dt.date())
                        except (ValueError, TypeError):
                            pass

                trading_days = len(dates)

                # Streaks
                streak_results = [1 if (t.get('pnl', 0) or 0) > 0 else 0 for t in trades]
                max_win_streak = 0
                max_loss_streak = 0
                current_streak = 0
                current_type = None

                for result in streak_results:
                    if current_type is None:
                        current_type = result
                        current_streak = 1
                    elif result == current_type:
                        current_streak += 1
                    else:
                        if current_type == 1:
                            max_win_streak = max(max_win_streak, current_streak)
                        else:
                            max_loss_streak = max(max_loss_streak, current_streak)
                        current_type = result
                        current_streak = 1

                # Don't forget last streak
                if current_type == 1:
                    max_win_streak = max(max_win_streak, current_streak)
                else:
                    max_loss_streak = max(max_loss_streak, current_streak)

                # Drawdown calculation
                equity_curve = []
                running_pnl = 0
                for t in trades:
                    running_pnl += t.get('pnl', 0) or 0
                    equity_curve.append(running_pnl)

                peak = 0
                max_drawdown = 0
                for value in equity_curve:
                    if value > peak:
                        peak = value
                    drawdown = peak - value
                    if drawdown > max_drawdown:
                        max_drawdown = drawdown

                # Drawdown as percentage of peak
                max_drawdown_pct = (max_drawdown / peak * 100) if peak > 0 else 0

                # Sharpe ratio (simplified)
                if pnls:
                    import statistics
                    avg_return = statistics.mean(pnls)
                    std_return = statistics.stdev(pnls) if len(pnls) > 1 else 1
                    daily_sharpe = avg_return / std_return if std_return > 0 else 0
                    annualized_sharpe = daily_sharpe * (252 ** 0.5)  # Annualize
                else:
                    annualized_sharpe = 0

                # Consecutive profitable days
                daily_pnl = {}
                for t in trades:
                    if t.get('exit_time'):
                        try:
                            dt = datetime.fromisoformat(t['exit_time'].replace('Z', '+00:00'))
                            date_key = dt.date()
                            if date_key not in daily_pnl:
                                daily_pnl[date_key] = 0
                            daily_pnl[date_key] += t.get('pnl', 0) or 0
                        except (ValueError, TypeError):
                            pass

                sorted_dates = sorted(daily_pnl.keys())
                max_profitable_streak = 0
                current_profitable = 0

                for date in sorted_dates:
                    if daily_pnl[date] > 0:
                        current_profitable += 1
                        max_profitable_streak = max(max_profitable_streak, current_profitable)
                    else:
                        current_profitable = 0

                return {
                    'total_trades': total,
                    'wins': len(wins),
                    'losses': len(losses),
                    'win_rate': win_rate,
                    'total_pnl': total_pnl,
                    'profit_factor': profit_factor,
                    'symbols_traded': len(symbols),
                    'long_trades': len(longs),
                    'short_trades': len(shorts),
                    'trading_days': trading_days,
                    'max_win_streak': max_win_streak,
                    'max_loss_streak': max_loss_streak,
                    'max_drawdown_pct': max_drawdown_pct,
                    'sharpe_ratio': annualized_sharpe,
                    'consecutive_profitable_days': max_profitable_streak,
                    'avg_win': sum(win_pnls) / len(win_pnls) if win_pnls else 0,
                    'avg_loss': sum(loss_pnls) / len(loss_pnls) if loss_pnls else 0,
                }

        except Exception as e:
            print(f"Error reading stats: {e}")
            return {}

    def check_readiness(self) -> ReadinessReport:
        """Run complete readiness check."""
        stats = self.get_paper_trading_stats()
        checks: List[CheckResult] = []
        warnings: List[str] = []
        blockers: List[str] = []
        recommendations: List[str] = []

        if not stats or stats.get('total_trades', 0) == 0:
            return ReadinessReport(
                overall_level=ReadinessLevel.NOT_READY,
                score=0,
                checks=[],
                warnings=[],
                blockers=["No paper trading history found. Trade paper first!"],
                recommendations=["Start paper trading with: python paper_trader.py --auto"]
            )

        # Check 1: Minimum trades
        check = self._check_metric(
            name="Minimum Trades",
            value=stats.get('total_trades', 0),
            target=self.REQUIREMENTS['min_trades'],
            required=True,
            higher_is_better=True
        )
        checks.append(check)
        if not check.passed:
            blockers.append(f"Need {self.REQUIREMENTS['min_trades']} trades, have {stats.get('total_trades', 0)}")

        # Check 2: Trading days
        check = self._check_metric(
            name="Trading Days",
            value=stats.get('trading_days', 0),
            target=self.REQUIREMENTS['min_days'],
            required=True,
            higher_is_better=True
        )
        checks.append(check)
        if not check.passed:
            blockers.append(f"Need {self.REQUIREMENTS['min_days']} days of paper trading")

        # Check 3: Win rate
        check = self._check_metric(
            name="Win Rate",
            value=stats.get('win_rate', 0),
            target=self.REQUIREMENTS['min_win_rate'],
            required=True,
            higher_is_better=True,
            unit="%"
        )
        checks.append(check)
        if not check.passed:
            blockers.append(f"Win rate {stats.get('win_rate', 0):.1f}% below {self.REQUIREMENTS['min_win_rate']}% threshold")
            recommendations.append("Review losing trades and refine entry criteria")

        # Check 4: Profit factor
        check = self._check_metric(
            name="Profit Factor",
            value=stats.get('profit_factor', 0),
            target=self.REQUIREMENTS['min_profit_factor'],
            required=True,
            higher_is_better=True
        )
        checks.append(check)
        if not check.passed:
            blockers.append("Profit factor too low - wins don't compensate for losses")
            recommendations.append("Focus on larger winners or tighter stops")

        # Check 5: Max drawdown
        check = self._check_metric(
            name="Max Drawdown",
            value=stats.get('max_drawdown_pct', 0),
            target=self.REQUIREMENTS['max_drawdown'],
            required=True,
            higher_is_better=False,
            unit="%"
        )
        checks.append(check)
        if not check.passed:
            blockers.append(f"Drawdown {stats.get('max_drawdown_pct', 0):.1f}% exceeds {self.REQUIREMENTS['max_drawdown']}% limit")
            recommendations.append("Reduce position size or improve stop loss placement")

        # Check 6: Sharpe ratio
        check = self._check_metric(
            name="Sharpe Ratio",
            value=stats.get('sharpe_ratio', 0),
            target=self.REQUIREMENTS['min_sharpe'],
            required=False,
            higher_is_better=True
        )
        checks.append(check)
        if not check.passed:
            warnings.append("Sharpe ratio below optimal - consider strategy refinement")

        # Check 7: Consecutive losses
        check = self._check_metric(
            name="Max Loss Streak",
            value=stats.get('max_loss_streak', 0),
            target=self.REQUIREMENTS['max_consecutive_losses'],
            required=False,
            higher_is_better=False
        )
        checks.append(check)
        if not check.passed:
            warnings.append(f"Experienced {stats.get('max_loss_streak', 0)} consecutive losses - test psychological resilience")

        # Check 8: Diversification
        check = self._check_metric(
            name="Symbols Traded",
            value=stats.get('symbols_traded', 0),
            target=self.REQUIREMENTS['min_symbols_traded'],
            required=False,
            higher_is_better=True
        )
        checks.append(check)
        if not check.passed:
            warnings.append("Limited symbol diversification in testing")

        # Check 9: Long trades tested
        check = self._check_metric(
            name="Long Trades",
            value=stats.get('long_trades', 0),
            target=self.REQUIREMENTS['min_long_trades'],
            required=True,
            higher_is_better=True
        )
        checks.append(check)
        if not check.passed:
            blockers.append("Need more long trade experience")

        # Check 10: Profitable days streak
        check = self._check_metric(
            name="Profitable Days Streak",
            value=stats.get('consecutive_profitable_days', 0),
            target=self.REQUIREMENTS['min_consecutive_profitable_days'],
            required=False,
            higher_is_better=True
        )
        checks.append(check)
        if not check.passed:
            warnings.append("Haven't demonstrated consistent daily profitability")

        # Calculate overall score
        required_checks = [c for c in checks if c.required]
        optional_checks = [c for c in checks if not c.required]

        required_score = sum(1 for c in required_checks if c.passed) / len(required_checks) * 70 if required_checks else 0
        optional_score = sum(1 for c in optional_checks if c.passed) / len(optional_checks) * 30 if optional_checks else 0
        total_score = required_score + optional_score

        # Determine level
        if blockers:
            level = ReadinessLevel.NOT_READY
        elif total_score >= 85:
            level = ReadinessLevel.READY
        elif total_score >= 70:
            level = ReadinessLevel.ALMOST_READY
        else:
            level = ReadinessLevel.NEEDS_WORK

        # Additional recommendations
        if level == ReadinessLevel.READY:
            recommendations.append("Consider starting with 25-50% of intended position size")
            recommendations.append("Set up real-time monitoring before first live trade")
            recommendations.append("Have a pre-defined daily loss limit")
        elif level == ReadinessLevel.ALMOST_READY:
            recommendations.append("Continue paper trading while addressing warnings")
            recommendations.append("Run system health check: python system_health.py")

        return ReadinessReport(
            overall_level=level,
            score=total_score,
            checks=checks,
            warnings=warnings,
            blockers=blockers,
            recommendations=recommendations
        )

    def _check_metric(
        self,
        name: str,
        value: Any,
        target: Any,
        required: bool,
        higher_is_better: bool,
        unit: str = ""
    ) -> CheckResult:
        """Check a single metric."""
        if higher_is_better:
            passed = value >= target
            comparison = ">=" if passed else "<"
        else:
            passed = value <= target
            comparison = "<=" if passed else ">"

        value_str = f"{value:.2f}{unit}" if isinstance(value, float) else f"{value}{unit}"
        target_str = f"{target}{unit}"

        message = f"{value_str} {comparison} {target_str}"

        recommendation = None
        if not passed:
            if higher_is_better:
                recommendation = f"Need to improve from {value_str} to at least {target_str}"
            else:
                recommendation = f"Need to reduce from {value_str} to at most {target_str}"

        return CheckResult(
            name=name,
            passed=passed,
            required=required,
            value=value,
            target=target,
            message=message,
            recommendation=recommendation
        )

    def print_report(self, report: ReadinessReport):
        """Print readiness report."""
        print("\n" + "=" * 70)
        print("  LIVE TRADING READINESS CHECK")
        print(f"  {report.timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 70)

        # Overall status
        level_icons = {
            ReadinessLevel.NOT_READY: "[XX] NOT READY",
            ReadinessLevel.NEEDS_WORK: "[!!] NEEDS WORK",
            ReadinessLevel.ALMOST_READY: "[~~] ALMOST READY",
            ReadinessLevel.READY: "[OK] READY FOR LIVE"
        }

        print(f"\n  Status: {level_icons[report.overall_level]}")
        print(f"  Score:  {report.score:.0f}/100")

        # Blockers
        if report.blockers:
            print("\n  BLOCKERS (must fix before going live):")
            print("-" * 70)
            for blocker in report.blockers:
                print(f"  [X] {blocker}")

        # Warnings
        if report.warnings:
            print("\n  WARNINGS (should address):")
            print("-" * 70)
            for warning in report.warnings:
                print(f"  [!] {warning}")

        # Check details
        print("\n  METRICS:")
        print("-" * 70)
        print(f"  {'Check':<25} {'Status':>8} {'Value':>12} {'Target':>12}")
        print("-" * 70)

        for check in report.checks:
            status = "[OK]" if check.passed else ("[XX]" if check.required else "[!!]")
            req = "*" if check.required else " "

            value_str = f"{check.value:.2f}" if isinstance(check.value, float) else str(check.value)
            target_str = f"{check.target:.2f}" if isinstance(check.target, float) else str(check.target)

            print(f"  {check.name:<24}{req} {status:>8} {value_str:>12} {target_str:>12}")

        print("-" * 70)
        print("  * = Required for live trading")

        # Recommendations
        if report.recommendations:
            print("\n  RECOMMENDATIONS:")
            print("-" * 70)
            for i, rec in enumerate(report.recommendations, 1):
                print(f"  {i}. {rec}")

        print("\n" + "=" * 70)

    def print_live_trading_checklist(self):
        """Print interactive checklist for going live."""
        print("\n" + "=" * 70)
        print("  LIVE TRADING CHECKLIST")
        print("=" * 70)

        checklist = [
            ("STRATEGY", [
                "Paper trading profitable for 2+ weeks",
                "Win rate > 55% with 50+ trades",
                "Profit factor > 1.3",
                "Maximum drawdown < 15%",
                "Strategy works in current market regime"
            ]),
            ("RISK MANAGEMENT", [
                "Position size rules defined (max 20% per position)",
                "Daily loss limit set (max 5%)",
                "Stop loss rules clear and tested",
                "Trailing stop strategy validated",
                "Correlation check before new positions"
            ]),
            ("TECHNICAL SETUP", [
                "IBKR account funded and approved",
                "TWS/Gateway installed and configured",
                "Market data subscription active ($10-20/mo)",
                "API permissions enabled in IBKR",
                "Telegram notifications working"
            ]),
            ("MONITORING", [
                "System health check passes",
                "Position monitor configured",
                "Alert thresholds set appropriately",
                "Backup monitoring method available",
                "Emergency contact info documented"
            ]),
            ("PSYCHOLOGICAL", [
                "Comfortable with maximum potential loss",
                "Can handle 5 consecutive losing trades",
                "Won't revenge trade after losses",
                "Understand real money feels different",
                "Have written trading rules to follow"
            ]),
            ("FIRST LIVE TRADE PLAN", [
                "Start with 25-50% of intended size",
                "First trade will be watched manually",
                "Have exit plan before entry",
                "Know maximum loss I'll accept today",
                "Will review trade regardless of outcome"
            ])
        ]

        for category, items in checklist:
            print(f"\n  {category}:")
            print("-" * 70)
            for item in items:
                print(f"  [ ] {item}")

        print("\n" + "=" * 70)
        print("  Complete all items before your first live trade!")
        print("=" * 70)

    def print_requirements(self):
        """Print minimum requirements for live trading."""
        print("\n" + "=" * 70)
        print("  MINIMUM REQUIREMENTS FOR LIVE TRADING")
        print("=" * 70)

        print("\n  REQUIRED (must meet all):")
        print("-" * 70)
        print(f"  Minimum trades:        {self.REQUIREMENTS['min_trades']}")
        print(f"  Minimum trading days:  {self.REQUIREMENTS['min_days']}")
        print(f"  Minimum win rate:      {self.REQUIREMENTS['min_win_rate']}%")
        print(f"  Minimum profit factor: {self.REQUIREMENTS['min_profit_factor']}")
        print(f"  Maximum drawdown:      {self.REQUIREMENTS['max_drawdown']}%")
        print(f"  Minimum long trades:   {self.REQUIREMENTS['min_long_trades']}")

        print("\n  RECOMMENDED (should meet most):")
        print("-" * 70)
        print(f"  Minimum Sharpe ratio:  {self.REQUIREMENTS['min_sharpe']}")
        print(f"  Max consecutive losses: {self.REQUIREMENTS['max_consecutive_losses']}")
        print(f"  Symbols traded:        {self.REQUIREMENTS['min_symbols_traded']}")
        print(f"  Profitable day streak: {self.REQUIREMENTS['min_consecutive_profitable_days']}")

        print("\n" + "=" * 70)

    def generate_approval_report(self) -> str:
        """Generate formal approval report for live trading."""
        report = self.check_readiness()
        stats = self.get_paper_trading_stats()

        lines = [
            "=" * 70,
            "LIVE TRADING APPROVAL REPORT",
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "=" * 70,
            "",
            f"DECISION: {'APPROVED' if report.overall_level == ReadinessLevel.READY else 'NOT APPROVED'}",
            f"Score: {report.score:.0f}/100",
            "",
            "PAPER TRADING SUMMARY:",
            "-" * 70,
            f"Total Trades: {stats.get('total_trades', 0)}",
            f"Win Rate: {stats.get('win_rate', 0):.1f}%",
            f"Profit Factor: {stats.get('profit_factor', 0):.2f}",
            f"Total P&L: ${stats.get('total_pnl', 0):,.2f}",
            f"Max Drawdown: {stats.get('max_drawdown_pct', 0):.1f}%",
            f"Sharpe Ratio: {stats.get('sharpe_ratio', 0):.2f}",
            f"Trading Days: {stats.get('trading_days', 0)}",
            "",
        ]

        if report.blockers:
            lines.extend([
                "BLOCKERS:",
                "-" * 70,
                *[f"- {b}" for b in report.blockers],
                ""
            ])

        if report.warnings:
            lines.extend([
                "WARNINGS:",
                "-" * 70,
                *[f"- {w}" for w in report.warnings],
                ""
            ])

        lines.extend([
            "RECOMMENDATIONS:",
            "-" * 70,
            *[f"- {r}" for r in report.recommendations],
            "",
            "=" * 70
        ])

        return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description='Live trading readiness check')
    parser.add_argument('--checklist', '-c', action='store_true',
                        help='Show interactive checklist')
    parser.add_argument('--metrics', '-m', action='store_true',
                        help='Show required metrics')
    parser.add_argument('--risks', '-r', action='store_true',
                        help='Risk assessment')
    parser.add_argument('--approve', '-a', action='store_true',
                        help='Generate approval report')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    checker = LiveReadinessChecker()

    if args.checklist:
        checker.print_live_trading_checklist()
        return

    if args.metrics:
        checker.print_requirements()
        return

    if args.approve:
        print(checker.generate_approval_report())
        return

    # Default: run readiness check
    report = checker.check_readiness()

    if args.json:
        data = {
            'level': report.overall_level.value,
            'score': report.score,
            'blockers': report.blockers,
            'warnings': report.warnings,
            'recommendations': report.recommendations,
            'checks': [
                {
                    'name': c.name,
                    'passed': c.passed,
                    'required': c.required,
                    'value': c.value,
                    'target': c.target
                }
                for c in report.checks
            ]
        }
        print(json.dumps(data, indent=2))
    else:
        checker.print_report(report)


if __name__ == '__main__':
    main()
