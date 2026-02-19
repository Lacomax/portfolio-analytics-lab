"""
Backtest Decision Logger
=========================
JSONL decision logging for backtests - mirrors live trader format.

Enables comparison between backtest and live decisions:
- Why did backtest skip a signal that live trader took?
- What were the entry conditions in backtest vs live?
- Decision flow analysis

Usage:
    from backtests.utils.decision_logger import BacktestDecisionLogger

    logger = BacktestDecisionLogger('backtests/logs/my_backtest.jsonl')

    # Log signal
    logger.log_signal(
        portfolio='SMART',
        symbol='AAPL',
        bar_idx=100,
        score=45.2,
        quality='EXCELLENT',
        direction='LONG'
    )

    # Log skip
    logger.log_skip(
        portfolio='SMART',
        symbol='AAPL',
        bar_idx=100,
        reason='MAX_POSITIONS',
        details='Already have 5 positions'
    )

    # Log entry
    logger.log_entry(
        portfolio='SMART',
        symbol='AAPL',
        bar_idx=100,
        price=150.25,
        shares=10,
        stop_loss=145.00,
        target=158.00
    )

    # Log exit
    logger.log_exit(
        portfolio='SMART',
        symbol='AAPL',
        bar_idx=200,
        price=155.50,
        pnl=52.50,
        reason='TARGET_HIT'
    )
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class BacktestDecisionLogger:
    """
    JSONL logger for backtest trading decisions.

    Mirrors the format used by paper_trader_v3.py for consistency.
    """

    def __init__(self, output_path: str, enabled: bool = True):
        """
        Initialize decision logger.

        Args:
            output_path: Path to JSONL log file
            enabled: If False, logging is no-op (for performance)
        """
        self.output_path = Path(output_path)
        self.enabled = enabled
        self.current_timestamp = None  # Set by backtest engine

        if enabled:
            # Create directory
            self.output_path.parent.mkdir(parents=True, exist_ok=True)

            # Clear existing file
            if self.output_path.exists():
                self.output_path.unlink()

            logger.info(f"📝 Backtest decision logger initialized: {self.output_path}")

    def set_timestamp(self, timestamp: datetime):
        """Set current backtest timestamp (called by engine on each bar)."""
        self.current_timestamp = timestamp

    def _log(self, decision_type: str, portfolio: str, symbol: str, **kwargs):
        """
        Log a decision to JSONL file.

        Args:
            decision_type: Type of decision (SIGNAL, SKIP, ENTER, EXIT)
            portfolio: Portfolio name (AGG, CON, HYBRID, SMART, CARVER, REDDIT)
            symbol: Stock/crypto symbol
            **kwargs: Additional fields
        """
        if not self.enabled:
            return

        try:
            entry = {
                "timestamp": self.current_timestamp.isoformat()
                if self.current_timestamp
                else datetime.now().isoformat(),
                "type": decision_type,
                "portfolio": portfolio,
                "symbol": symbol,
            }
            entry.update(kwargs)

            with open(self.output_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")

        except Exception as e:
            logger.warning(f"Error logging decision: {e}")

    def log_signal(
        self,
        portfolio: str,
        symbol: str,
        bar_idx: int,
        score: float,
        quality: str,
        direction: str,
        price: float,
        stop_loss: float,
        target: float,
        **kwargs,
    ):
        """
        Log signal detection.

        Args:
            portfolio: Portfolio name
            symbol: Symbol
            bar_idx: Bar index in backtest
            score: Signal score
            quality: Signal quality (EXCELLENT, GOOD, FAIR, POOR)
            direction: LONG or SHORT
            price: Current price
            stop_loss: Stop loss price
            target: Target price
            **kwargs: Additional fields
        """
        self._log(
            "SIGNAL",
            portfolio,
            symbol,
            bar_idx=bar_idx,
            score=score,
            quality=quality,
            direction=direction,
            price=price,
            stop_loss=stop_loss,
            target=target,
            **kwargs,
        )

    def log_skip(
        self,
        portfolio: str,
        symbol: str,
        bar_idx: int,
        reason: str,
        details: Optional[str] = None,
        **kwargs,
    ):
        """
        Log decision to skip entry.

        Args:
            portfolio: Portfolio name
            symbol: Symbol
            bar_idx: Bar index
            reason: Skip reason (MAX_POSITIONS, CORRELATION, LOW_SCORE, etc.)
            details: Additional details
            **kwargs: Additional fields
        """
        self._log(
            "SKIP",
            portfolio,
            symbol,
            bar_idx=bar_idx,
            reason=reason,
            details=details,
            **kwargs,
        )

    def log_entry(
        self,
        portfolio: str,
        symbol: str,
        bar_idx: int,
        price: float,
        shares: float,
        stop_loss: float,
        target: float,
        position_size_pct: float,
        **kwargs,
    ):
        """
        Log position entry.

        Args:
            portfolio: Portfolio name
            symbol: Symbol
            bar_idx: Bar index
            price: Entry price
            shares: Number of shares
            stop_loss: Stop loss price
            target: Target price
            position_size_pct: Position size as % of equity
            **kwargs: Additional fields (e.g., fees, regime)
        """
        self._log(
            "ENTER",
            portfolio,
            symbol,
            bar_idx=bar_idx,
            price=price,
            shares=shares,
            stop_loss=stop_loss,
            target=target,
            position_size_pct=position_size_pct,
            **kwargs,
        )

    def log_exit(
        self,
        portfolio: str,
        symbol: str,
        bar_idx: int,
        price: float,
        pnl: float,
        pnl_pct: float,
        reason: str,
        hold_bars: int,
        **kwargs,
    ):
        """
        Log position exit.

        Args:
            portfolio: Portfolio name
            symbol: Symbol
            bar_idx: Bar index
            price: Exit price
            pnl: Profit/loss in dollars
            pnl_pct: Profit/loss as percentage
            reason: Exit reason (TARGET_HIT, STOP_HIT, TRAILING_STOP, etc.)
            hold_bars: Number of bars held
            **kwargs: Additional fields
        """
        self._log(
            "EXIT",
            portfolio,
            symbol,
            bar_idx=bar_idx,
            price=price,
            pnl=pnl,
            pnl_pct=pnl_pct,
            reason=reason,
            hold_bars=hold_bars,
            **kwargs,
        )

    def log_trailing_reset(
        self,
        portfolio: str,
        symbol: str,
        bar_idx: int,
        old_stop: float,
        new_stop: float,
        current_price: float,
        reset_count: int,
        **kwargs,
    ):
        """
        Log trailing stop reset (signal-aware trailing).

        Args:
            portfolio: Portfolio name
            symbol: Symbol
            bar_idx: Bar index
            old_stop: Previous stop price
            new_stop: New stop price
            current_price: Current price
            reset_count: Number of resets for this position
            **kwargs: Additional fields
        """
        self._log(
            "TRAILING_RESET",
            portfolio,
            symbol,
            bar_idx=bar_idx,
            old_stop=old_stop,
            new_stop=new_stop,
            current_price=current_price,
            reset_count=reset_count,
            **kwargs,
        )

    def get_stats(self) -> Dict[str, Any]:
        """
        Get statistics from logged decisions.

        Returns:
            Dictionary with counts by type and portfolio
        """
        if not self.enabled or not self.output_path.exists():
            return {}

        stats = {"total": 0, "by_type": {}, "by_portfolio": {}}

        try:
            with open(self.output_path, encoding="utf-8") as f:
                for line in f:
                    entry = json.loads(line)
                    stats["total"] += 1

                    # Count by type
                    decision_type = entry.get("type", "UNKNOWN")
                    stats["by_type"][decision_type] = (
                        stats["by_type"].get(decision_type, 0) + 1
                    )

                    # Count by portfolio
                    portfolio = entry.get("portfolio", "UNKNOWN")
                    stats["by_portfolio"][portfolio] = (
                        stats["by_portfolio"].get(portfolio, 0) + 1
                    )

        except Exception as e:
            logger.warning(f"Error reading decision log: {e}")

        return stats


# =============================================================================
# Convenience Functions
# =============================================================================


def analyze_decisions(log_path: str) -> Dict[str, Any]:
    """
    Analyze decisions from a backtest log.

    Args:
        log_path: Path to JSONL decision log

    Returns:
        Analysis dictionary with skip reasons, entry/exit counts, etc.
    """
    log_path = Path(log_path)

    if not log_path.exists():
        logger.warning(f"Decision log not found: {log_path}")
        return {}

    analysis = {
        "total_decisions": 0,
        "signals": 0,
        "skips": 0,
        "entries": 0,
        "exits": 0,
        "skip_reasons": {},
        "exit_reasons": {},
        "by_portfolio": {},
    }

    try:
        with open(log_path, encoding="utf-8") as f:
            for line in f:
                entry = json.loads(line)
                analysis["total_decisions"] += 1

                decision_type = entry.get("type")
                portfolio = entry.get("portfolio", "UNKNOWN")

                # Initialize portfolio stats
                if portfolio not in analysis["by_portfolio"]:
                    analysis["by_portfolio"][portfolio] = {
                        "signals": 0,
                        "skips": 0,
                        "entries": 0,
                        "exits": 0,
                    }

                # Count by type
                if decision_type == "SIGNAL":
                    analysis["signals"] += 1
                    analysis["by_portfolio"][portfolio]["signals"] += 1

                elif decision_type == "SKIP":
                    analysis["skips"] += 1
                    analysis["by_portfolio"][portfolio]["skips"] += 1

                    reason = entry.get("reason", "UNKNOWN")
                    analysis["skip_reasons"][reason] = (
                        analysis["skip_reasons"].get(reason, 0) + 1
                    )

                elif decision_type == "ENTER":
                    analysis["entries"] += 1
                    analysis["by_portfolio"][portfolio]["entries"] += 1

                elif decision_type == "EXIT":
                    analysis["exits"] += 1
                    analysis["by_portfolio"][portfolio]["exits"] += 1

                    reason = entry.get("reason", "UNKNOWN")
                    analysis["exit_reasons"][reason] = (
                        analysis["exit_reasons"].get(reason, 0) + 1
                    )

    except Exception as e:
        logger.error(f"Error analyzing decisions: {e}")

    # Calculate skip rate
    if analysis["signals"] > 0:
        analysis["skip_rate"] = analysis["skips"] / analysis["signals"]
    else:
        analysis["skip_rate"] = 0.0

    return analysis


def print_decision_summary(log_path: str):
    """
    Print summary of decisions from backtest log.

    Args:
        log_path: Path to JSONL decision log
    """
    analysis = analyze_decisions(log_path)

    if not analysis:
        print("No decision data found")
        return

    print("\n" + "=" * 60)
    print("BACKTEST DECISION SUMMARY")
    print("=" * 60)

    print("\n📊 Overall Statistics:")
    print(f"  Total decisions: {analysis['total_decisions']:,}")
    print(f"  Signals: {analysis['signals']:,}")
    print(f"  Skips: {analysis['skips']:,} ({analysis['skip_rate']:.1%})")
    print(f"  Entries: {analysis['entries']:,}")
    print(f"  Exits: {analysis['exits']:,}")

    if analysis["skip_reasons"]:
        print("\n🚫 Skip Reasons:")
        for reason, count in sorted(
            analysis["skip_reasons"].items(), key=lambda x: x[1], reverse=True
        ):
            pct = count / analysis["skips"] * 100 if analysis["skips"] > 0 else 0
            print(f"  {reason:20}: {count:4} ({pct:5.1f}%)")

    if analysis["exit_reasons"]:
        print("\n📤 Exit Reasons:")
        for reason, count in sorted(
            analysis["exit_reasons"].items(), key=lambda x: x[1], reverse=True
        ):
            pct = count / analysis["exits"] * 100 if analysis["exits"] > 0 else 0
            print(f"  {reason:20}: {count:4} ({pct:5.1f}%)")

    if analysis["by_portfolio"]:
        print("\n📈 By Portfolio:")
        for portfolio, stats in analysis["by_portfolio"].items():
            print(f"  {portfolio}:")
            print(
                f"    Signals: {stats['signals']:4}  Skips: {stats['skips']:4}  "
                f"Entries: {stats['entries']:4}  Exits: {stats['exits']:4}"
            )

    print()


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        # Analyze a log file
        log_file = sys.argv[1]
        print_decision_summary(log_file)
    else:
        print("Usage: python decision_logger.py <path/to/decisions.jsonl>")
        print("\nExample:")
        print("  python decision_logger.py backtests/logs/my_backtest.jsonl")
