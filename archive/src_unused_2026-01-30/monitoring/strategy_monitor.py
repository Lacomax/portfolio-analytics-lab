#!/usr/bin/env python3
"""
Strategy Monitor v2.0
=====================
Monitors strategy health and automatically pauses trading when things go wrong.

Auto-pause conditions:
- 5 consecutive losses
- Drawdown > 10% in a week
- Win rate < 35% in last 20 trades
- Profit factor < 0.8 in last 20 trades
- 3 days of consecutive losses

Auto-reduce size (50%):
- 3 consecutive losses
- Drawdown > 5%
- VIX spike > 20%
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class HealthStatus(Enum):
    HEALTHY = "HEALTHY"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
    PAUSED = "PAUSED"


@dataclass
class StrategyHealth:
    """Current strategy health status"""

    status: HealthStatus
    consecutive_losses: int
    consecutive_wins: int
    recent_win_rate: float
    recent_profit_factor: float
    current_drawdown: float
    weekly_drawdown: float
    days_losing: int
    size_multiplier: float
    should_trade: bool
    pause_reason: Optional[str]
    warnings: List[str]
    last_check: datetime


class StrategyMonitor:
    """
    Monitors strategy performance and health.

    Automatically pauses or reduces size based on performance.
    """

    def __init__(
        self,
        max_consecutive_losses: int = 5,
        max_weekly_drawdown: float = 10.0,
        min_win_rate: float = 35.0,
        min_profit_factor: float = 0.8,
        recent_trades_lookback: int = 20,
        reduce_size_after_losses: int = 3,
        reduce_size_drawdown: float = 5.0,
    ):
        self.max_consecutive_losses = max_consecutive_losses
        self.max_weekly_drawdown = max_weekly_drawdown
        self.min_win_rate = min_win_rate
        self.min_profit_factor = min_profit_factor
        self.recent_trades_lookback = recent_trades_lookback
        self.reduce_size_after_losses = reduce_size_after_losses
        self.reduce_size_drawdown = reduce_size_drawdown

        # State tracking
        self.is_paused = False
        self.pause_reason = None
        self.pause_time = None

    def check_health(
        self,
        trades: List[Dict],
        current_drawdown: float,
        equity_history: List[Tuple[datetime, float]] = None,
    ) -> StrategyHealth:
        """
        Check strategy health based on recent performance.

        Args:
            trades: List of recent trades with 'pnl', 'exit_time' keys
            current_drawdown: Current drawdown percentage
            equity_history: Optional list of (datetime, equity) for weekly DD

        Returns:
            StrategyHealth with full analysis
        """
        warnings = []
        status = HealthStatus.HEALTHY
        should_trade = True
        pause_reason = None
        size_multiplier = 1.0

        # Calculate consecutive losses/wins
        consecutive_losses = 0
        consecutive_wins = 0

        if trades:
            for trade in reversed(trades):
                if trade.get("pnl", 0) > 0:
                    if consecutive_losses == 0:
                        consecutive_wins += 1
                    break
                else:
                    if consecutive_wins == 0:
                        consecutive_losses += 1
                    else:
                        break

        # Calculate recent metrics
        recent_trades = trades[-self.recent_trades_lookback :] if trades else []
        recent_wins = sum(1 for t in recent_trades if t.get("pnl", 0) > 0)
        recent_win_rate = (
            (recent_wins / len(recent_trades) * 100) if recent_trades else 50.0
        )

        recent_gross_profit = sum(
            t["pnl"] for t in recent_trades if t.get("pnl", 0) > 0
        )
        recent_gross_loss = abs(
            sum(t["pnl"] for t in recent_trades if t.get("pnl", 0) <= 0)
        )
        recent_pf = (
            recent_gross_profit / recent_gross_loss
            if recent_gross_loss > 0
            else float("inf")
        )

        # Calculate weekly drawdown
        weekly_drawdown = 0.0
        if equity_history:
            week_ago = datetime.now() - timedelta(days=7)
            week_equities = [e for dt, e in equity_history if dt >= week_ago]
            if week_equities:
                peak = max(week_equities)
                current = week_equities[-1]
                weekly_drawdown = ((peak - current) / peak) * 100 if peak > 0 else 0

        # Calculate consecutive losing days
        days_losing = 0
        if trades:
            today = datetime.now().date()
            for day_offset in range(7):
                check_date = today - timedelta(days=day_offset)
                day_trades = [
                    t
                    for t in trades
                    if t.get("exit_time")
                    and (
                        t["exit_time"].date()
                        if hasattr(t["exit_time"], "date")
                        else check_date
                    )
                    == check_date
                ]
                if day_trades:
                    day_pnl = sum(t.get("pnl", 0) for t in day_trades)
                    if day_pnl < 0:
                        days_losing += 1
                    else:
                        break
                else:
                    break

        # === CHECK PAUSE CONDITIONS ===

        # 1. Consecutive losses
        if consecutive_losses >= self.max_consecutive_losses:
            should_trade = False
            pause_reason = f"{consecutive_losses} consecutive losses"
            status = HealthStatus.PAUSED

        # 2. Weekly drawdown
        if weekly_drawdown >= self.max_weekly_drawdown:
            should_trade = False
            pause_reason = (
                f"Weekly drawdown {weekly_drawdown:.1f}% >= {self.max_weekly_drawdown}%"
            )
            status = HealthStatus.PAUSED

        # 3. Recent win rate
        if len(recent_trades) >= 10 and recent_win_rate < self.min_win_rate:
            should_trade = False
            pause_reason = f"Win rate {recent_win_rate:.1f}% < {self.min_win_rate}%"
            status = HealthStatus.PAUSED

        # 4. Recent profit factor
        if len(recent_trades) >= 10 and recent_pf < self.min_profit_factor:
            should_trade = False
            pause_reason = f"Profit factor {recent_pf:.2f} < {self.min_profit_factor}"
            status = HealthStatus.PAUSED

        # 5. Consecutive losing days
        if days_losing >= 3:
            should_trade = False
            pause_reason = f"{days_losing} consecutive losing days"
            status = HealthStatus.PAUSED

        # === CHECK WARNING/REDUCE CONDITIONS ===

        if should_trade:
            # Reduce after losses
            if consecutive_losses >= self.reduce_size_after_losses:
                size_multiplier = 0.5
                warnings.append(f"{consecutive_losses} losses - reducing size 50%")
                status = HealthStatus.WARNING

            # Reduce at drawdown threshold
            if current_drawdown >= self.reduce_size_drawdown:
                size_multiplier = min(size_multiplier, 0.5)
                warnings.append(f"Drawdown {current_drawdown:.1f}% - reducing size 50%")
                status = HealthStatus.WARNING

            # General warnings
            if recent_win_rate < 45 and len(recent_trades) >= 5:
                warnings.append(f"Low win rate: {recent_win_rate:.1f}%")
                status = HealthStatus.WARNING

            if consecutive_losses >= 2:
                warnings.append(f"{consecutive_losses} consecutive losses")

        # Update pause state
        if not should_trade:
            self.is_paused = True
            self.pause_reason = pause_reason
            self.pause_time = datetime.now()
        elif self.is_paused:
            # Check if we can unpause
            if consecutive_wins >= 2:
                self.is_paused = False
                self.pause_reason = None

        return StrategyHealth(
            status=status,
            consecutive_losses=consecutive_losses,
            consecutive_wins=consecutive_wins,
            recent_win_rate=recent_win_rate,
            recent_profit_factor=recent_pf if recent_pf != float("inf") else 99.9,
            current_drawdown=current_drawdown,
            weekly_drawdown=weekly_drawdown,
            days_losing=days_losing,
            size_multiplier=size_multiplier,
            should_trade=should_trade,
            pause_reason=pause_reason,
            warnings=warnings,
            last_check=datetime.now(),
        )

    def should_trade_now(
        self, trades: List[Dict], current_drawdown: float
    ) -> Tuple[bool, str, float]:
        """
        Quick check: should we trade now?

        Returns:
            (should_trade, reason, size_multiplier)
        """
        health = self.check_health(trades, current_drawdown)
        return (
            health.should_trade,
            health.pause_reason or "OK",
            health.size_multiplier,
        )

    def unpause(self) -> bool:
        """Manually unpause trading."""
        self.is_paused = False
        self.pause_reason = None
        return True


class PerformanceTracker:
    """
    Tracks strategy performance over time.
    """

    def __init__(self, db_path: str = None):
        self.trades: List[Dict] = []
        self.equity_history: List[Tuple[datetime, float]] = []
        self.daily_pnl: Dict[str, float] = {}

    def add_trade(self, trade: Dict):
        """Record a completed trade."""
        self.trades.append({**trade, "recorded_at": datetime.now()})

        # Update daily P&L
        exit_time = trade.get("exit_time", datetime.now())
        if hasattr(exit_time, "strftime"):
            day_key = exit_time.strftime("%Y-%m-%d")
        else:
            day_key = datetime.now().strftime("%Y-%m-%d")

        self.daily_pnl[day_key] = self.daily_pnl.get(day_key, 0) + trade.get("pnl", 0)

    def record_equity(self, equity: float):
        """Record current equity."""
        self.equity_history.append((datetime.now(), equity))

        # Keep last 30 days only
        cutoff = datetime.now() - timedelta(days=30)
        self.equity_history = [(dt, e) for dt, e in self.equity_history if dt >= cutoff]

    def get_recent_trades(self, n: int = 20) -> List[Dict]:
        """Get N most recent trades."""
        return self.trades[-n:] if self.trades else []

    def get_daily_performance(self, days: int = 7) -> Dict[str, float]:
        """Get daily P&L for last N days."""
        result = {}
        today = datetime.now().date()
        for i in range(days):
            day = today - timedelta(days=i)
            day_key = day.strftime("%Y-%m-%d")
            result[day_key] = self.daily_pnl.get(day_key, 0)
        return result

    def get_statistics(self) -> Dict:
        """Get overall statistics."""
        if not self.trades:
            return {
                "total_trades": 0,
                "win_rate": 0,
                "total_pnl": 0,
                "profit_factor": 0,
            }

        wins = [t for t in self.trades if t.get("pnl", 0) > 0]
        losses = [t for t in self.trades if t.get("pnl", 0) <= 0]

        gross_profit = sum(t["pnl"] for t in wins)
        gross_loss = abs(sum(t["pnl"] for t in losses))

        return {
            "total_trades": len(self.trades),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate": len(wins) / len(self.trades) * 100,
            "total_pnl": sum(t.get("pnl", 0) for t in self.trades),
            "profit_factor": gross_profit / gross_loss
            if gross_loss > 0
            else float("inf"),
            "avg_win": gross_profit / len(wins) if wins else 0,
            "avg_loss": -gross_loss / len(losses) if losses else 0,
        }


def print_health_status(health: StrategyHealth):
    """Print formatted health status."""
    print("\n" + "=" * 60)
    print("STRATEGY HEALTH")
    print("=" * 60)

    status_emoji = {
        HealthStatus.HEALTHY: "HEALTHY",
        HealthStatus.WARNING: "WARNING",
        HealthStatus.CRITICAL: "CRITICAL",
        HealthStatus.PAUSED: "PAUSED",
    }

    print(f"\n  Status: {status_emoji[health.status]}")
    print(f"  Should Trade: {health.should_trade}")
    print(f"  Size Multiplier: {health.size_multiplier:.0%}")

    if health.pause_reason:
        print(f"\n  PAUSE REASON: {health.pause_reason}")

    print("\n[METRICS]")
    print(f"  Consecutive Losses: {health.consecutive_losses}")
    print(f"  Consecutive Wins: {health.consecutive_wins}")
    print(f"  Recent Win Rate: {health.recent_win_rate:.1f}%")
    print(f"  Recent Profit Factor: {health.recent_profit_factor:.2f}")
    print(f"  Current Drawdown: {health.current_drawdown:.1f}%")
    print(f"  Weekly Drawdown: {health.weekly_drawdown:.1f}%")
    print(f"  Days Losing: {health.days_losing}")

    if health.warnings:
        print("\n[WARNINGS]")
        for w in health.warnings:
            print(f"  - {w}")

    print("=" * 60)


if __name__ == "__main__":
    # Test with sample trades
    sample_trades = [
        {"pnl": 50, "exit_time": datetime.now() - timedelta(hours=8)},
        {"pnl": -30, "exit_time": datetime.now() - timedelta(hours=6)},
        {"pnl": -40, "exit_time": datetime.now() - timedelta(hours=4)},
        {"pnl": -25, "exit_time": datetime.now() - timedelta(hours=2)},
        {"pnl": 60, "exit_time": datetime.now() - timedelta(hours=1)},
    ]

    monitor = StrategyMonitor()
    health = monitor.check_health(sample_trades, current_drawdown=3.5)

    print_health_status(health)
